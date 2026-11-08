"""원자적 발송 허용·이력·동시성·실패 복구를 실제 PG에서 확인합니다."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from threading import Event
from time import sleep
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.domain.errors import PermissionDenied
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.composition import build_agent_notifier

from test.integration.test_agent_notify_wiring_pg import _candidate, _deliveries, _rows, _seeded_ctx

pytestmark = pytest.mark.integration


def attempts(connect, scope):
    return _rows(
        connect,
        scope,
        "SELECT * FROM notification_reminder_attempts WHERE tenant_id=%s",
        (scope.tenant_id,),
    )


def test_default_cadence_and_replay_use_the_current_persisted_publication(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    notifier = build_agent_notifier(ctx=ctx, scope=scope_a, app_factory=app_conn_factory)
    first = notifier.send("untrusted-store", "cadence", _candidate())

    def forbidden_io(_):
        raise AssertionError("replay must read its committed receipt")

    restarted = replace(
        build_agent_notifier(ctx=ctx, scope=scope_a, app_factory=app_conn_factory),
        transaction_io=forbidden_io,
    )
    replay = restarted.send("ignored", "cadence", _candidate())
    held = notifier.send("ignored", "cadence", _candidate("changed wording"))
    assert first.receipt_ref == replay.receipt_ref
    assert held.status == "skipped_frequency" and held.detail == "cooldown"
    assert held.retry_at == first.evidence.published_at + timedelta(hours=6)
    assert (
        len(attempts(app_conn_factory, scope_a)) == len(_deliveries(app_conn_factory, scope_a)) == 1
    )
    allowed = notifier.send("ignored", "other-case", _candidate())
    assert allowed.status == "delivered"
    assert len(attempts(app_conn_factory, scope_a)) == 2


def test_the_configured_two_repeat_limit_is_enforced_after_real_successes(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    ctx = _seeded_ctx(
        seed_tenants,
        run_store,
        scope_a,
        app_conn_factory,
        limits={"notification_reminder_interval_seconds": 1},
    )
    notifier = build_agent_notifier(ctx=ctx, scope=scope_a, app_factory=app_conn_factory)
    for index in range(3):
        if index:
            sleep(1.05)
        assert notifier.send("ignored", "repeat-cap", _candidate(str(index))).status == "delivered"
    denied = notifier.send("ignored", "repeat-cap", _candidate("fourth"))
    assert denied.status == "skipped_frequency" and denied.detail == "repeat_limit"
    assert len(attempts(app_conn_factory, scope_a)) == 3


def test_unconfirmed_external_work_blocks_a_new_attempt_but_can_be_replayed(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    notifier = build_agent_notifier(
        ctx=ctx, scope=scope_a, app_factory=app_conn_factory, channel="kakao"
    )
    first = notifier.send("ignored", "pending", _candidate())
    replay = notifier.send("ignored", "pending", _candidate())
    denied = notifier.send("ignored", "pending", _candidate("new wording"))
    assert first.status == replay.status == "queued" and first.receipt_ref == replay.receipt_ref
    assert denied.status == "skipped_frequency" and denied.detail == "pending_outcome"
    assert len(attempts(app_conn_factory, scope_a)) == 1


def test_concurrent_runs_share_one_topic_budget(seed_tenants, run_store, scope_a, app_conn_factory):
    contexts = [_seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory) for _ in range(2)]
    assert contexts[0].identity.actor_id == contexts[1].identity.actor_id
    notifiers = [
        build_agent_notifier(ctx=c, scope=scope_a, app_factory=app_conn_factory) for c in contexts
    ]
    first_entered, release_first, second_entered = Event(), Event(), Event()
    first_io, second_io = (notifier.transaction_io for notifier in notifiers)

    def paused_io(connection):
        first_entered.set()
        assert release_first.wait(timeout=10)
        return first_io(connection)

    def observed_io(connection):
        second_entered.set()
        return second_io(connection)

    notifiers[0] = replace(notifiers[0], transaction_io=paused_io)
    notifiers[1] = replace(notifiers[1], transaction_io=observed_io)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(notifiers[0].send, "ignored", "same-topic", _candidate("first"))
        try:
            assert first_entered.wait(timeout=10)
            second = pool.submit(notifiers[1].send, "ignored", "same-topic", _candidate("second"))
            assert not second_entered.wait(timeout=0.5), "a concurrent topic entered its writer"
        finally:
            release_first.set()
        results = [first.result(timeout=10), second.result(timeout=10)]
    assert {r.status for r in results} == {"delivered", "skipped_frequency"}
    assert (
        len(attempts(app_conn_factory, scope_a)) == len(_deliveries(app_conn_factory, scope_a)) == 1
    )


def test_an_exception_after_the_local_write_rolls_back_delivery_and_admission(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    notifier = build_agent_notifier(ctx=ctx, scope=scope_a, app_factory=app_conn_factory)
    original = notifier.transaction_io

    def crashing_io(connection):
        driver, outbox = original(connection)

        class AfterWrite:
            def send(self, *args):
                driver.send(*args)
                raise RuntimeError("synthetic failure after the notification insert")

        return AfterWrite(), outbox

    broken = replace(notifier, transaction_io=crashing_io)
    with pytest.raises(RuntimeError):
        broken.send("ignored", "atomic", _candidate())
    assert attempts(app_conn_factory, scope_a) == _deliveries(app_conn_factory, scope_a) == []


@pytest.mark.security
@pytest.mark.parametrize("field", ["store", "actor", "version", "policy"])
def test_changed_runtime_authority_never_reaches_the_writer(
    seed_tenants, run_store, scope_a, app_conn_factory, field
):
    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    if field == "version":
        ctx = replace(ctx, run_version=ctx.run_version + 1)
    elif field == "policy":
        ctx = replace(
            ctx,
            policy=replace(
                ctx.policy, autonomy_limits={**ctx.policy.autonomy_limits, "changed": 1}
            ),
        )
    else:
        key = "store_id" if field == "store" else "actor_id"
        ctx = replace(ctx, identity=replace(ctx.identity, **{key: str(uuid4())}))
    notifier = build_agent_notifier(ctx=ctx, scope=scope_a, app_factory=app_conn_factory)
    with pytest.raises((PermissionDenied, VersionUnavailable)):
        notifier.send("ignored", "forged", _candidate())
    assert attempts(app_conn_factory, scope_a) == _deliveries(app_conn_factory, scope_a) == []


def test_publication_clock_is_not_the_transaction_start_time(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    ctx = _seeded_ctx(seed_tenants, run_store, scope_a, app_conn_factory)
    notifier = build_agent_notifier(ctx=ctx, scope=scope_a, app_factory=app_conn_factory)
    original = notifier.transaction_io
    seen = {}

    def delayed_io(connection):
        with connection.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT transaction_timestamp() AS started")
            seen["started"] = cur.fetchone()["started"]
        sleep(0.05)
        return original(connection)

    result = replace(notifier, transaction_io=delayed_io).send("ignored", "clock", _candidate())
    assert result.evidence.published_at - seen["started"] >= timedelta(milliseconds=40)
