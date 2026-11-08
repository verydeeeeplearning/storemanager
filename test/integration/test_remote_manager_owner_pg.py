"""Actual private intake, source authority, lease and atomic remote settlement."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4, uuid5

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.agent_execution.authority import ExecutionAuthority
from src.infrastructure.agent_execution.manager_owner import PostgresManagerExecutionOwner
from src.infrastructure.agent_execution.postgres_dispatch import PostgresDispatchQueue
from src.infrastructure.agent_execution.postgres_ledger import PostgresExecutionLedger
from src.infrastructure.agents.manager_agent import manager_agent_initial_input
from src.infrastructure.agents.manager_runner import _final_answer
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_agent_wakeup_pg import ensure
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration
BEHAVIOR = {"initial_input": manager_agent_initial_input, "final_answer": _final_answer}


@pytest.fixture
def bound(wakeups, env):
    access = env["access"]
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    scope = GucTenantScope(access.tenant_id, access.actor_id, access.role)
    run_id = ensure(wakeups, env).run_id
    owner = PostgresManagerExecutionOwner(
        connect=env["app"], scope=scope, wakeups=wakeups, **BEHAVIOR
    )
    return owner, identity, run_id, owner.scope


def admitted(bound):
    owner, identity, run_id, scope = bound
    record = owner.source.freeze(identity, run_id)
    ledger = PostgresExecutionLedger(owner.connect, scope)
    ledger.admit(record, "manager-test:" + run_id)
    authority = ExecutionAuthority(
        key=b"p6b-synthetic-execution-signing-key",
        ledger=ledger,
        current=owner.source.current,
        clock=lambda: datetime.now(UTC),
    )
    op = authority.issue(record, "start", {"input": owner.source.payload(record)})
    ledger.begin_send(op.operation_id)
    native_id = str(uuid4())
    authority.consume(
        op.token,
        action="start",
        thread_id=record.thread_id,
        graph=record.graph,
        payload_hash=op.payload_hash,
        native_run_id=native_id,
    )
    ledger.observe(op.operation_id, native_id)
    result = {
        "run_id": run_id,
        "thread_id": record.thread_id,
        "native_run_id": native_id,
        "native_status": "success",
        "stopped": False,
        "next": [],
        "tasks": [],
        "messages": [{"type": "ai", "content": "원가 자료를 확인할 수 있습니다."}],
    }
    key = str(uuid5(UUID(run_id), f"result:{record.run_version}:{native_id}"))
    return record, result, key


def test_real_remote_claim_is_frozen_once_and_legacy_queue_cannot_take_it(bound, env):
    owner, identity, run_id, scope = bound
    first = owner.source.freeze(identity, run_id)
    second = owner.source.freeze(identity, run_id)
    row = env["admin"].execute("SELECT * FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()
    assert first == second and first.run_version == row["run_version"]
    assert row["execution_backend"] == "langsmith" and row["lease_owner"]
    assert row["lease_expires_at"] > datetime.now(UTC)
    assert PostgresRunQueue(env["app"]).claim_due("legacy-worker", scope) == ()


@pytest.mark.security
def test_local_claim_wins_admission_race_without_native_receipt(bound, env):
    owner, identity, run_id, scope = bound
    assert PostgresRunQueue(env["app"]).claim_due("legacy-worker", scope)
    with pytest.raises(PermissionDenied):
        owner.source.freeze(identity, run_id)
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_remote_executions").fetchone()["n"] == 0
    )


def test_expired_remote_lease_is_not_failed_by_local_maintenance_and_can_be_renewed(bound, env):
    owner, identity, run_id, scope = bound
    record = owner.source.freeze(identity, run_id)
    env["admin"].execute(
        "UPDATE graph_runs SET lease_expires_at=now()-interval '1 second' WHERE run_id=%s",
        (run_id,),
    )
    with pytest.raises(VersionUnavailable):
        owner.context(record, require_lease=True)
    PostgresRunQueue(env["app"]).claim_due("legacy-worker", scope)
    owner.prepare(identity, run_id)
    ctx = owner.context(record, require_lease=True)
    assert ctx.run_version == record.run_version
    assert (
        env["admin"]
        .execute("SELECT outer_failure_count FROM graph_runs WHERE run_id=%s", (run_id,))
        .fetchone()["outer_failure_count"]
        == 0
    )


def test_answer_terminal_and_result_receipt_commit_once_under_concurrency(bound, env):
    owner, identity, run_id, _ = bound
    record, result, key = admitted(bound)
    with ThreadPoolExecutor(max_workers=2) as pool:
        refs = list(pool.map(lambda _: owner.apply(record, result, key), range(2)))
    assert refs[0] == refs[1] == owner.receipt(record, key)
    row = env["admin"].execute("SELECT * FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()
    assert row["status"] == row["termination_reason"] == "completed"
    assert row["lease_owner"] is None and row["run_version"] > record.run_version
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_publications")
        .fetchone()["n"]
        == 1
    )
    assert owner.completed(identity, run_id)["result_ref"] == refs[0]
    assert owner.completed(identity, run_id)["native_status"] == "success"
    assert owner.context(record, require_lease=False).lease_owner is None
    with pytest.raises(VersionUnavailable):
        owner.context(record, require_lease=True)


def test_failure_after_publication_rolls_back_answer_and_can_retry_same_result(
    bound, env, monkeypatch
):
    owner, _, run_id, _ = bound
    record, result, key = admitted(bound)
    original = owner.queue.complete

    def unavailable(*args, **kwargs):
        raise ConnectionError("synthetic commit boundary failure")

    monkeypatch.setattr(owner.queue, "complete", unavailable)
    with pytest.raises(ConnectionError):
        owner.apply(record, result, key)
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_publications")
        .fetchone()["n"]
        == 0
    )
    assert owner.receipt(record, key) is None
    monkeypatch.setattr(owner.queue, "complete", original)
    assert owner.apply(record, result, key)
    assert (
        env["admin"]
        .execute("SELECT status FROM graph_runs WHERE run_id=%s", (run_id,))
        .fetchone()["status"]
        == "completed"
    )


@pytest.mark.security
@pytest.mark.parametrize("change", ["membership", "version", "lease"])
def test_changed_authority_cannot_publish_a_completed_native_answer(bound, env, change):
    owner, _, run_id, _ = bound
    record, result, key = admitted(bound)
    if change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    elif change == "version":
        env["admin"].execute(
            "UPDATE graph_runs SET run_version=run_version+1 WHERE run_id=%s", (run_id,)
        )
    else:
        env["admin"].execute(
            "UPDATE graph_runs SET lease_owner='different-owner' WHERE run_id=%s", (run_id,)
        )
    with pytest.raises((PermissionDenied, VersionUnavailable)):
        owner.apply(record, result, key)
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_publications")
        .fetchone()["n"]
        == 0
    )


def test_actual_stop_settles_cancellation_without_publishing_success(bound, env):
    owner, identity, run_id, _ = bound
    record, result, key = admitted(bound)
    owner.source.stop(record, identity)
    result["stopped"] = True
    assert owner.apply(record, result, key)
    row = env["admin"].execute("SELECT * FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()
    assert row["status"] == "cancelled" and row["stop_consumed_at"]
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_publications")
        .fetchone()["n"]
        == 0
    )
    assert owner.completed(identity, run_id)["stopped"] is True


@pytest.mark.security
def test_result_key_cannot_accept_another_body_or_unknown_native_run(bound):
    owner, _, _, _ = bound
    record, result, key = admitted(bound)
    altered = {**result, "native_run_id": str(uuid4())}
    with pytest.raises((InvalidValue, PermissionDenied)):
        owner.apply(record, altered, key)
    owner.apply(record, result, key)
    with pytest.raises(InvalidValue):
        owner.apply(record, {**result, "messages": []}, key)


def test_manager_queue_filters_another_private_owner_before_its_bounded_scan(bound, env, wakeups):
    from test.integration.test_manager_conversations_pg import append_text, create
    from test.integration.test_manager_message_processing_pg import claim

    owner, identity, run_id, scope = bound
    other = {
        **env,
        "access": env["other"],
        "conversation": replace(
            env["conversation"], conversation_id=str(uuid4()), owner_actor_id=env["other"].actor_id
        ),
    }
    create(other)
    other["message"] = append_text(other, now=datetime.now(UTC))
    claim(other)
    ensure(wakeups, other)
    queue = PostgresDispatchQueue(
        connect=env["app"], scope=scope, identity_for=owner.identity_for, manager_only=True
    )
    assert [(item.identity.actor_id, item.run_id) for item in queue.pending(25)] == [
        (identity.actor_id, run_id)
    ]


def test_store_manager_uses_its_actual_store_grant_and_never_an_owner_default(wakeups, env):
    access = replace(env["access"], role="store_manager")
    store = env["conversation"].store_ids[0]
    env["admin"].execute(
        "UPDATE tenant_memberships SET role='store_manager',store_id=%s WHERE user_id=%s",
        (store, access.actor_id),
    )
    env["access"] = access
    run_id = ensure(wakeups, env).run_id
    scope = GucTenantScope(access.tenant_id, access.actor_id, access.role)
    with pytest.raises(PermissionDenied):
        PostgresManagerExecutionOwner(connect=env["app"], scope=scope, wakeups=wakeups, **BEHAVIOR)
    owner = PostgresManagerExecutionOwner(
        connect=env["app"], scope=scope, wakeups=wakeups, store_id=store, **BEHAVIOR
    )
    record = owner.source.freeze(
        ProductIdentity(access.tenant_id, access.actor_id, access.role), run_id
    )
    assert owner.context(record).identity.authority_context["acting_for_role"] == "store_manager"


def test_native_error_with_pending_node_is_a_failure_without_answer(bound, env):
    owner, identity, run_id, _ = bound
    record, result, key = admitted(bound)
    result.update(native_status="error", next=["model"])
    assert owner.apply(record, result, key)
    assert owner.completed(identity, run_id)["business_status"] == "failed"
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_publications")
        .fetchone()["n"]
        == 0
    )


def test_committed_result_replays_after_lost_ack_without_native_or_a_new_lease(bound, env):
    from src.infrastructure.agent_execution.dispatch import AgentDispatchWorker, AgentWork
    from src.infrastructure.api.feature_flags import Plan40FeatureFlags
    from src.infrastructure.composition.manager_execution import build_manager_execution

    owner, identity, run_id, scope = bound
    record, result, key = admitted(bound)
    receipt = owner.apply(record, result, key)

    def unavailable_native(*_args):
        pytest.fail("a committed business result must not contact Native again")

    arguments = dict(
        connect=env["app"],
        scope=scope,
        wakeups=owner.wakeups,
        client_for=unavailable_native,
        signing_key=b"p6b-synthetic-execution-signing-key",
        clock=lambda: datetime.now(UTC),
    )
    assert build_manager_execution(**arguments, flags=Plan40FeatureFlags.from_env({})) is None
    bundle = build_manager_execution(
        **arguments, flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_EXECUTION": "1"})
    )
    assert bundle is not None
    completed = bundle.service.view(identity, run_id, None)
    assert bundle.service.start(identity, run_id, "lost-ack-retry", None) == completed
    bindings = bundle.dispatch()
    outcome = AgentDispatchWorker(bindings.queues, bindings.services, bindings.owners).step(
        AgentWork(identity, run_id)
    )
    assert outcome["receipt_ref"] == completed["result_ref"] == receipt
    assert completed["business_status"] == "completed"
    row = env["admin"].execute("SELECT * FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()
    assert row["lease_owner"] is None and row["run_version"] == record.run_version + 1
