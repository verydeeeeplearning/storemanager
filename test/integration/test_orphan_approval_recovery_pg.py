"""PLAN_66 RUN-02: old zero-approval waiting runs recover without bypassing HITL."""

from __future__ import annotations

import os
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import uuid4

import pytest
from langchain_core.runnables import RunnableConfig
from psycopg.errors import RaiseException
from src.application.run_context import RunContextResolver
from src.domain.agents.value_objects.ids import StoreId
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.agents.apps import build_concierge_agent
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.executor_seam import ApprovalBoundExecutor
from src.infrastructure.agents.tick_driver import AgentGraphDriver
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.kernel.approval_expiry import PostgresApprovalExpirySweeper
from src.infrastructure.kernel.approval_reader import PostgresApprovalStager
from src.infrastructure.kernel.approval_resume import PostgresApprovalResumeAcknowledger
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.tick import run_tick

from test.builders import make_identity
from test.conftest import DB_TENANT_A, DB_TENANT_B
from test.support.models import ScriptedChatModel, final_message, tool_call_message

pytestmark = pytest.mark.integration

_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
)
_APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos")


def _orphan(
    app_conn_factory: Any,
    pg_admin: Any,
    *,
    tenant_id: str = DB_TENANT_A,
    age_seconds: int = 120,
    status: RunStatus = RunStatus.WAITING_APPROVAL,
) -> str:
    run_id = str(uuid4())
    actor_id = str(uuid4())
    identity = make_identity(
        tenant_id=tenant_id,
        run_id=run_id,
        actor_id=actor_id,
        actor_role="owner",
        auth_type="on_behalf_of",
        caller_actor_id=actor_id,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    PostgresRunStateStore(app_conn_factory).create(
        identity,
        StaticPolicyProvider().snapshot_for(identity),
        GucTenantScope(tenant_id),
        status=status,
        capability="mon03",
    )
    pg_admin.execute(
        "UPDATE graph_runs SET updated_at=now()-make_interval(secs=>%s) WHERE run_id=%s",
        (age_seconds, run_id),
    )
    return run_id


def _executor(app_conn_factory: Any, run_id: str) -> ApprovalBoundExecutor:
    scope: Any = GucTenantScope(DB_TENANT_A)
    ctx = RunContextResolver(run_store=PostgresRunStateStore(app_conn_factory)).resolve(
        run_id, scope
    )
    return ApprovalBoundExecutor(
        ctx=ctx, scope=scope, stage_approval=PostgresApprovalStager(app_conn_factory)
    )


def _row(pg_admin: Any, run_id: str) -> dict[str, Any]:
    return dict(
        pg_admin.execute(
            "SELECT status,run_version,lease_owner,lease_expires_at,termination_reason "
            "FROM graph_runs WHERE run_id=%s",
            (run_id,),
        ).fetchone()
    )


def test_old_orphan_requeues_then_stages_from_the_existing_durable_interrupt(
    seed_tenants: Any, app_conn_factory: Any, pg_admin: Any, scope_a: Any
) -> None:
    setup = build_graph_checkpointer(_ADMIN_DSN, require_durable=True, run_setup=True)
    setup.conn.close()
    run_id = _orphan(app_conn_factory, pg_admin)
    executor = _executor(app_conn_factory, run_id)
    config: RunnableConfig = {"configurable": {"thread_id": f"{DB_TENANT_A}:{run_id}"}}
    context = StoreOsContext(store_id=StoreId("store-1"))
    saver = build_graph_checkpointer(
        _APP_DSN, tenant_id=DB_TENANT_A, require_durable=True, run_setup=False
    )
    try:
        graph = build_concierge_agent(
            build_container(),
            model=ScriptedChatModel(
                responses=[tool_call_message(EXECUTE_TOOL, {"action": "Review", "detail": "Text"})]
            ),
            executor=executor,
            checkpointer=saver,
        )
        # Reproduce the old driver: checkpoint the HITL interrupt but persist no approval row.
        graph.invoke(
            {"messages": [{"role": "user", "content": "Review this"}]},
            config,
            context=context,
            durability="sync",
        )
        before = graph.get_state(config)
        assert before.next and before.interrupts
    finally:
        saver.conn.close()

    sweeper = PostgresApprovalExpirySweeper(app_conn_factory)
    report = sweeper.sweep(DB_TENANT_A)
    assert report.orphan_requeued_runs == 1
    assert _row(pg_admin, run_id)["status"] == "resuming"
    assert _row(pg_admin, run_id)["run_version"] == 1
    assert (
        pg_admin.execute("SELECT id FROM approval_requests WHERE run_id=%s", (run_id,)).fetchall()
        == []
    )
    assert (
        pg_admin.execute("SELECT id FROM graph_resumes WHERE run_id=%s", (run_id,)).fetchall() == []
    )
    assert pg_admin.execute("SELECT id FROM outbox WHERE run_id=%s", (run_id,)).fetchall() == []

    def no_seed(_claimed: Any, _scope: Any) -> dict[str, Any]:
        raise AssertionError("orphan recovery must not regenerate the graph input")

    def no_dispatch(_ref: str) -> str:
        raise AssertionError("an orphan recovery is not an approval")

    def stage(_claimed: Any, _scope: Any, action: str, detail: str) -> None:
        executor.stage(action=action, detail=detail)

    restarted = build_graph_checkpointer(
        _APP_DSN, tenant_id=DB_TENANT_A, require_durable=True, run_setup=False
    )
    try:
        recovered_graph = build_concierge_agent(
            build_container(),
            model=ScriptedChatModel(responses=[final_message("must not be called")]),
            executor=executor,
            checkpointer=restarted,
        )
        driver = AgentGraphDriver(
            graph=recovered_graph,
            context_for=lambda _c, _s: context,
            initial_input=no_seed,
            stage_for=stage,
            approval_resume=PostgresApprovalResumeAcknowledger(app_conn_factory),
        )
        result = run_tick(
            queue=PostgresRunQueue(app_conn_factory),
            run_store=PostgresRunStateStore(app_conn_factory),
            outbox=OutboxService(app_conn_factory),
            driver=driver,
            dispatcher=no_dispatch,
            scope=scope_a,
            worker_id="orphan-recovery",
            limit=1,
        )
        after = recovered_graph.get_state(config)
        assert result.driven == (run_id,) and result.completed == ()
        assert after.values == before.values and after.interrupts == before.interrupts
    finally:
        restarted.conn.close()
    approvals = pg_admin.execute(
        "SELECT status FROM approval_requests WHERE run_id=%s", (run_id,)
    ).fetchall()
    assert approvals == [{"status": "pending"}]
    assert _row(pg_admin, run_id)["status"] == "waiting_approval"
    assert _row(pg_admin, run_id)["lease_owner"] is None
    assert sweeper.sweep(DB_TENANT_A).orphan_requeued_runs == 0
    assert PostgresRunQueue(app_conn_factory).claim_due("still-no-decision", scope_a) == ()
    assert pg_admin.execute(
        "SELECT event_name FROM graph_checkpoints WHERE run_id=%s ORDER BY seq", (run_id,)
    ).fetchall() == [{"event_name": "approval.orphan_requeued"}, {"event_name": "agent.waiting"}]


def test_recovery_is_bounded_and_preserves_other_tenants_leases_stops_and_approvals(
    seed_tenants: Any, app_conn_factory: Any, pg_admin: Any
) -> None:
    first = _orphan(app_conn_factory, pg_admin, age_seconds=180)
    second = _orphan(app_conn_factory, pg_admin)
    pg_admin.execute(
        "UPDATE graph_runs SET lease_owner='expired-worker',"
        "lease_expires_at=now()-interval '1 second' WHERE run_id=%s",
        (second,),
    )
    excluded = [
        _orphan(app_conn_factory, pg_admin, tenant_id=DB_TENANT_B),
        _orphan(app_conn_factory, pg_admin, age_seconds=0),
        _orphan(app_conn_factory, pg_admin, status=RunStatus.CANCELLED),
        _orphan(app_conn_factory, pg_admin, status=RunStatus.CANCELLING),
    ]
    live = _orphan(app_conn_factory, pg_admin)
    pg_admin.execute(
        "UPDATE graph_runs SET lease_owner='live-worker',"
        "lease_expires_at=now()+interval '1 hour' WHERE run_id=%s",
        (live,),
    )
    stopped = _orphan(app_conn_factory, pg_admin)
    pg_admin.execute(
        "UPDATE graph_runs SET stop_requested_at=now(),stop_requested_by='owner',"
        "stop_reason='requested-stop',stop_requested_run_version=0 WHERE run_id=%s",
        (stopped,),
    )
    pending = _orphan(app_conn_factory, pg_admin)
    _executor(app_conn_factory, pending).stage(action="Existing", detail="Approval")
    shadow = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,status,execution_mode,updated_at) "
        "VALUES (%s,%s,'waiting_approval','shadow',now()-interval '1 hour')",
        (shadow, DB_TENANT_A),
    )
    excluded.extend([live, stopped, pending, shadow])
    before = {run_id: _row(pg_admin, run_id) for run_id in excluded}
    sweeper = PostgresApprovalExpirySweeper(app_conn_factory, batch_size=1)
    report = sweeper.sweep(DB_TENANT_A)
    assert report.orphan_requeued_runs == 1 and report.backlog_may_remain
    assert _row(pg_admin, first)["status"] == "resuming"
    assert _row(pg_admin, second)["status"] == "waiting_approval"
    assert sweeper.sweep(DB_TENANT_A).orphan_requeued_runs == 1
    second_row = _row(pg_admin, second)
    assert second_row["status"] == "resuming" and second_row["run_version"] == 1
    assert second_row["lease_owner"] is None and second_row["lease_expires_at"] is None
    assert sweeper.sweep(DB_TENANT_A).orphan_requeued_runs == 0
    assert {run_id: _row(pg_admin, run_id) for run_id in excluded} == before


def test_inflight_approval_insert_locks_out_orphan_recovery(
    seed_tenants: Any, app_conn_factory: Any, pg_admin: Any, scope_a: Any
) -> None:
    run_id = _orphan(app_conn_factory, pg_admin)
    ctx = RunContextResolver(run_store=PostgresRunStateStore(app_conn_factory)).resolve(
        run_id, scope_a
    )
    sweeper = PostgresApprovalExpirySweeper(app_conn_factory)
    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        # The stager commits its savepoint but the outer transaction retains the
        # uncommitted approval INSERT and graph-run foreign-key lock.
        executor = ApprovalBoundExecutor(
            ctx=ctx,
            scope=scope_a,
            stage_approval=PostgresApprovalStager(lambda: cast(Any, nullcontext(conn))),
        )
        executor.stage(action="Existing", detail="Approval")
        assert sweeper.sweep(DB_TENANT_A).orphan_requeued_runs == 0
        assert _row(pg_admin, run_id)["status"] == "waiting_approval"
    assert sweeper.sweep(DB_TENANT_A).orphan_requeued_runs == 0
    assert (
        len(
            pg_admin.execute(
                "SELECT id FROM approval_requests WHERE run_id=%s", (run_id,)
            ).fetchall()
        )
        == 1
    )


def test_locked_orphan_is_skipped_then_recovered_only_once(
    seed_tenants: Any, app_conn_factory: Any, pg_admin: Any, scope_a: Any
) -> None:
    run_id = _orphan(app_conn_factory, pg_admin)
    sweeper = PostgresApprovalExpirySweeper(app_conn_factory)
    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        conn.execute("SELECT run_id FROM graph_runs WHERE run_id=%s FOR UPDATE", (run_id,))
        assert sweeper.sweep(DB_TENANT_A).orphan_requeued_runs == 0
    assert sweeper.sweep(DB_TENANT_A).orphan_requeued_runs == 1
    assert sweeper.sweep(DB_TENANT_A).orphan_requeued_runs == 0
    assert _row(pg_admin, run_id)["run_version"] == 1


def test_future_sweep_clock_cannot_expire_a_live_database_lease(
    seed_tenants: Any, app_conn_factory: Any, pg_admin: Any
) -> None:
    run_id = _orphan(app_conn_factory, pg_admin)
    pg_admin.execute(
        "UPDATE graph_runs SET lease_owner='live-worker',"
        "lease_expires_at=now()+interval '1 hour' WHERE run_id=%s",
        (run_id,),
    )
    before = _row(pg_admin, run_id)
    report = PostgresApprovalExpirySweeper(app_conn_factory).sweep(
        DB_TENANT_A, now=datetime.now(UTC) + timedelta(days=1)
    )
    assert report.orphan_requeued_runs == 0
    assert _row(pg_admin, run_id) == before


def test_unavailable_legacy_snapshot_terminalizes_instead_of_regenerating_authority(
    seed_tenants: Any, app_conn_factory: Any, pg_admin: Any
) -> None:
    run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,status,updated_at) "
        "VALUES (%s,%s,'waiting_approval',now()-interval '1 hour')",
        (run_id, DB_TENANT_A),
    )
    report = PostgresApprovalExpirySweeper(app_conn_factory).sweep(DB_TENANT_A)
    assert report.orphan_requeued_runs == 0 and report.invalid_policy_runs == 1
    row = _row(pg_admin, run_id)
    assert (row["status"], row["termination_reason"]) == ("failed", "version_unavailable")
    assert pg_admin.execute(
        "SELECT event_name FROM graph_checkpoints WHERE run_id=%s", (run_id,)
    ).fetchall() == [{"event_name": "approval.orphan_version_unavailable"}]


def test_audit_failure_rolls_back_the_orphan_requeue(
    seed_tenants: Any, app_conn_factory: Any, pg_admin: Any
) -> None:
    run_id = _orphan(app_conn_factory, pg_admin)
    before = _row(pg_admin, run_id)
    pg_admin.execute(
        "CREATE FUNCTION storeos_test_orphan_audit_failure() RETURNS trigger "
        "LANGUAGE plpgsql AS $$ "
        "BEGIN IF NEW.event_name='approval.orphan_requeued' THEN "
        "RAISE EXCEPTION 'synthetic audit failure'; END IF; RETURN NEW; END; $$"
    )
    try:
        pg_admin.execute(
            "CREATE TRIGGER storeos_test_orphan_audit_failure BEFORE INSERT ON graph_checkpoints "
            "FOR EACH ROW EXECUTE FUNCTION storeos_test_orphan_audit_failure()"
        )
        with pytest.raises(RaiseException, match="synthetic audit failure"):
            PostgresApprovalExpirySweeper(app_conn_factory).sweep(DB_TENANT_A)
        assert _row(pg_admin, run_id) == before
        assert (
            pg_admin.execute(
                "SELECT id FROM graph_checkpoints WHERE run_id=%s", (run_id,)
            ).fetchall()
            == []
        )
    finally:
        pg_admin.execute(
            "DROP TRIGGER IF EXISTS storeos_test_orphan_audit_failure ON graph_checkpoints"
        )
        pg_admin.execute("DROP FUNCTION storeos_test_orphan_audit_failure()")
