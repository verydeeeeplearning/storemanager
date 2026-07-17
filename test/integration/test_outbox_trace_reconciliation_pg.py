"""Durable outbox terminal-trace reconciliation and lease-generation proofs."""

from __future__ import annotations

import uuid

import pytest
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.composition import build_active_runtime_tracer
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.observability.runtime_trace import PostgresTrajectoryStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.tick import run_tick

from test.builders import make_identity, make_policy

pytestmark = pytest.mark.integration


class _EmptyQueue:
    def claim_due(  # noqa: ARG002
        self, _worker_id, _scope, *, limit, exclude_run_ids=()
    ):
        return []


class _SuccessfulExporter:
    def export(self, *_args, **_kwargs):
        return True


class _SuccessfulLangSmith:
    def record_run(self, *_args, **_kwargs):
        return True


class _CrashBeforeTraceMark(OutboxService):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.mark_calls = 0

    def _mark_trace_emitted(self, job, scope):  # noqa: ANN001
        self.mark_calls += 1
        if self.mark_calls == 1:
            raise RuntimeError("process crash before trace emitted CAS")
        return super()._mark_trace_emitted(job, scope)


def _row(pg_admin, outbox_id: str):
    return pg_admin.execute(
        "SELECT status,attempts,trace_status,trace_attempts,trace_lease_owner,"
        "trace_lease_expires_at,trace_last_error,trace_emitted_at "
        "FROM outbox WHERE id=%s",
        (outbox_id,),
    ).fetchone()


def _seed_trace_run(seed_tenants, app_conn_factory, scope):
    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=seed_tenants["tenant_a"],
        store_id=seed_tenants["store_a"],
        run_id=run_id,
    )
    policy = make_policy(tenant_id=seed_tenants["tenant_a"])
    PostgresRunStateStore(app_conn_factory).create(
        identity,
        policy,
        scope,
        RunStatus.RUNNING,
        capability="mon03",
    )
    tracer = build_active_runtime_tracer(
        app_conn_factory,
        trace_exporter=_SuccessfulExporter(),
        langsmith_tracer=_SuccessfulLangSmith(),
    )
    tracer.record_run(run_id, scope.tenant_id, "agent.run", "run:start")
    return run_id, tracer


def test_hook_failure_leaves_durable_trace_for_next_tick_reconciliation(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    hook_calls = 0
    effect_calls = 0

    def flaky_hook(_job, _status, _raw_ref):
        nonlocal hook_calls
        hook_calls += 1
        if hook_calls == 1:
            raise RuntimeError("sink unavailable with sensitive details")

    def provider(_payload_ref):
        nonlocal effect_calls
        effect_calls += 1
        return "provider:terminal-1"

    service = OutboxService(app_conn_factory, trace_hook=flaky_hook)
    outbox_id = service.enqueue(
        idempotency_key="trace-reconcile:failure",
        job_type="notify",
        payload_ref="payload:trace-reconcile",
        scope=scope_a,
    )
    assert outbox_id is not None

    assert service.dispatch(scope_a, provider, worker_id="effect-worker") == 1
    failed = _row(pg_admin, outbox_id)
    assert failed["status"] == "dispatched"
    assert failed["trace_status"] == "failed"
    assert failed["trace_attempts"] == 1
    assert failed["trace_last_error"] == "trace_hook:RuntimeError"
    assert "sensitive" not in failed["trace_last_error"]

    report = run_tick(
        queue=_EmptyQueue(),
        run_store=object(),
        outbox=service,
        driver=lambda *_: pytest.fail("empty queue must not drive a run"),
        dispatcher=lambda *_: pytest.fail("terminal effect must not be replayed"),
        scope=scope_a,
        worker_id="next-tick",
    )
    assert report.dispatched == 0
    emitted = _row(pg_admin, outbox_id)
    assert emitted["trace_status"] == "emitted"
    assert emitted["trace_attempts"] == 2
    assert emitted["trace_last_error"] is None
    assert emitted["trace_emitted_at"] is not None
    assert effect_calls == 1
    assert hook_calls == 2


def test_hook_success_then_mark_crash_replays_deterministic_active_trace_only(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    run_id, tracer = _seed_trace_run(seed_tenants, app_conn_factory, scope_a)
    effect_calls = 0

    def provider(_payload_ref):
        nonlocal effect_calls
        effect_calls += 1
        return "provider:trace-crash"

    crashing = _CrashBeforeTraceMark(
        app_conn_factory,
        trace_hook=tracer.record_outbox,
    )
    outbox_id = crashing.enqueue(
        idempotency_key=f"act:{run_id}",
        job_type="capability_act",
        payload_ref="payload:trace-crash",
        scope=scope_a,
    )
    assert outbox_id is not None

    with pytest.raises(RuntimeError, match="process crash"):
        crashing.dispatch(scope_a, provider, worker_id="crashing-worker")
    leased = _row(pg_admin, outbox_id)
    assert leased["status"] == "dispatched"
    assert leased["trace_status"] == "leased"
    assert effect_calls == 1
    assert tuple(
        event.event_name
        for event in PostgresTrajectoryStore(app_conn_factory).list_run(
            tenant_id=scope_a.tenant_id,
            run_id=run_id,
        )
    ) == ("agent.run", "outbox.dispatch", "trace.persist")

    pg_admin.execute(
        "UPDATE outbox SET trace_lease_expires_at=now()-interval '1 second' WHERE id=%s",
        (outbox_id,),
    )
    recovered = OutboxService(app_conn_factory, trace_hook=tracer.record_outbox)
    assert (
        recovered.dispatch(
            scope_a,
            lambda *_: pytest.fail("terminal provider effect must not be replayed"),
            worker_id="recovery-worker",
        )
        == 0
    )
    row = _row(pg_admin, outbox_id)
    assert row["trace_status"] == "emitted"
    assert row["trace_attempts"] == 2
    assert effect_calls == 1
    events = PostgresTrajectoryStore(app_conn_factory).list_run(
        tenant_id=scope_a.tenant_id,
        run_id=run_id,
    )
    assert tuple(event.event_name for event in events) == (
        "agent.run",
        "outbox.dispatch",
        "trace.persist",
    )
    assert len({event.span_id for event in events}) == 3


def test_active_trace_lease_excludes_concurrent_claim_and_rejects_stale_cas(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    effect_calls = 0

    def provider(_payload_ref):
        nonlocal effect_calls
        effect_calls += 1
        return "provider:trace-lease"

    producer = OutboxService(app_conn_factory)
    outbox_id = producer.enqueue(
        idempotency_key="trace-lease:one",
        job_type="notify",
        payload_ref="payload:trace-lease",
        scope=scope_a,
    )
    assert outbox_id is not None
    assert producer.dispatch(scope_a, provider) == 1
    assert _row(pg_admin, outbox_id)["trace_status"] == "pending"

    hook_calls = 0

    def hook(_job, _status, _raw_ref):
        nonlocal hook_calls
        hook_calls += 1

    consumer = OutboxService(app_conn_factory, trace_hook=hook)
    first = consumer._claim_trace_jobs(scope_a, worker_id="trace-a", lease_seconds=300, limit=1)
    assert len(first) == 1
    assert (
        consumer._claim_trace_jobs(scope_a, worker_id="trace-b", lease_seconds=300, limit=1) == []
    )
    pg_admin.execute(
        "UPDATE outbox SET trace_lease_expires_at=now()-interval '1 second' WHERE id=%s",
        (outbox_id,),
    )
    second = consumer._claim_trace_jobs(scope_a, worker_id="trace-b", lease_seconds=300, limit=1)
    assert len(second) == 1
    assert first[0]["trace_attempts"] == 1
    assert second[0]["trace_attempts"] == 2

    assert not consumer._mark_trace_emitted(first[0], scope_a)
    hook(second[0], second[0]["status"], second[0]["trace_raw_ref"])
    assert consumer._mark_trace_emitted(second[0], scope_a)
    assert _row(pg_admin, outbox_id)["trace_status"] == "emitted"
    assert effect_calls == 1
    assert hook_calls == 1


def test_unrelated_no_run_job_is_acknowledged_without_fabricating_trajectory(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    tracer = build_active_runtime_tracer(
        app_conn_factory,
        trace_exporter=_SuccessfulExporter(),
        langsmith_tracer=_SuccessfulLangSmith(),
    )
    service = OutboxService(app_conn_factory, trace_hook=tracer.record_outbox)
    outbox_id = service.enqueue(
        idempotency_key="unrelated:no-run",
        job_type="notify",
        payload_ref="payload:no-run",
        scope=scope_a,
    )
    assert outbox_id is not None
    assert service.dispatch(scope_a, lambda _ref: "provider:no-run") == 1
    assert _row(pg_admin, outbox_id)["trace_status"] == "emitted"
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM agent_trajectory_events").fetchone()["n"] == 0
    )


def test_trace_columns_keep_outbox_rls_acl_and_existing_cleanup_contract(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    service = OutboxService(app_conn_factory)
    outbox_id = service.enqueue(
        idempotency_key="trace-rls:tenant-a",
        job_type="notify",
        payload_ref="payload:tenant-a",
        scope=scope_a,
    )
    assert outbox_id is not None
    scope_b = GucTenantScope(seed_tenants["tenant_b"])
    with app_conn_factory() as conn, conn.transaction():
        scope_b.apply(conn)
        assert (
            conn.execute("SELECT trace_status FROM outbox WHERE id=%s", (outbox_id,)).fetchone()
            is None
        )

    catalog = pg_admin.execute(
        "SELECT c.relrowsecurity,c.relforcerowsecurity,"
        "has_table_privilege('app','outbox','SELECT') AS can_select,"
        "has_column_privilege('app','outbox','trace_status','UPDATE') AS can_update "
        "FROM pg_class c WHERE c.oid='outbox'::regclass"
    ).fetchone()
    assert catalog == {
        "relrowsecurity": True,
        "relforcerowsecurity": True,
        "can_select": True,
        "can_update": True,
    }
