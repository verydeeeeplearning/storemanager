"""PLAN_66 RUN-02: actual PG approval staging failures remain claimable and recover.

Only the model response and the failure at the storage boundary are scripted.
Queue, saver, staging, immutable envelope, approval and outbox use production code.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from threading import Event
from typing import Any, TypedDict
from uuid import uuid4

import psycopg
import pytest
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from src.application.run_context import RunContextResolver
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.core import Actor
from src.infrastructure.agents.apps import build_concierge_agent
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.executor_seam import ApprovalBoundExecutor
from src.infrastructure.agents.tick_driver import AgentGraphDriver
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.kernel.approval_reader import (
    PostgresApprovalDecisionReader,
    PostgresApprovalOutboxRef,
    PostgresApprovalProcessor,
    PostgresApprovalStager,
    PostgresApprovalStatusReader,
)
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.tick import run_tick

from test.builders import make_identity
from test.conftest import DB_TENANT_A
from test.support.models import ScriptedChatModel, final_message, tool_call_message

pytestmark = pytest.mark.integration

_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
)
_APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos")
_ACTION = "  Publish notice  "
_DETAIL = "  Only the reviewed text may be queued.  "
_PRIVATE_FAILURE = "database error contains synthetic-private@invalid.test"


def _drive_one(
    run_id: str,
    app_conn_factory: Any,
    scope: Any,
    dispatched: list[str],
    *,
    failure_point: str | None = None,
    initial: bool = False,
    ack_failure_point: str | None = None,
    model_calls: list[int] | None = None,
) -> Any:
    from src.infrastructure.kernel.approval_resume import PostgresApprovalResumeAcknowledger

    run_store = PostgresRunStateStore(app_conn_factory)
    ctx = RunContextResolver(run_store=run_store).resolve(run_id, scope)
    executor = ApprovalBoundExecutor(
        ctx=ctx,
        scope=scope,
        stage_approval=PostgresApprovalStager(app_conn_factory),
        approval_status=PostgresApprovalStatusReader(app_conn_factory),
        outbox_ref=PostgresApprovalOutboxRef(app_conn_factory),
    )
    saver = build_graph_checkpointer(
        _APP_DSN, tenant_id=DB_TENANT_A, require_durable=True, run_setup=False
    )

    def stage(_claimed: Any, _scope: Any, action: str, detail: str) -> None:
        assert (action, detail) == (_ACTION, _DETAIL)
        if failure_point == "before_commit":
            raise psycopg.OperationalError(_PRIVATE_FAILURE)
        executor.stage(action=action, detail=detail)
        if failure_point == "crash_after_commit":
            os._exit(31)
        if failure_point == "after_commit":
            raise psycopg.OperationalError(_PRIVATE_FAILURE)

    model: ScriptedChatModel | None = None
    real_ack = PostgresApprovalResumeAcknowledger(app_conn_factory)

    class _AckBoundary:
        def prepare(self, claimed: Any, bound_scope: Any) -> Any:
            return real_ack.prepare(claimed, bound_scope)

        def acknowledge(self, claimed: Any, bound_scope: Any, binding: Any) -> None:
            if ack_failure_point == "before_commit":
                raise psycopg.OperationalError(_PRIVATE_FAILURE)
            real_ack.acknowledge(claimed, bound_scope, binding)
            if ack_failure_point == "after_commit":
                raise psycopg.OperationalError(_PRIVATE_FAILURE)

    try:
        responses = (
            [
                tool_call_message(
                    EXECUTE_TOOL, {"store_id": "ignored", "action": _ACTION, "detail": _DETAIL}
                )
            ]
            if initial
            else []
        )
        responses.append(final_message("done"))
        model = ScriptedChatModel(responses=responses)
        graph = build_concierge_agent(
            build_container(),
            model=model,
            executor=executor,
            checkpointer=saver,
        )
        decisions = PostgresApprovalDecisionReader(app_conn_factory)
        driver = AgentGraphDriver(
            graph=graph,
            context_for=lambda _c, _s: StoreOsContext(store_id=StoreId("store-1")),
            initial_input=lambda _c, _s: {"messages": [{"role": "user", "content": "act"}]},
            resume_for=lambda c, s: decisions.decision_for_run(c.run_id, s),
            stage_for=stage,
            approval_resume=_AckBoundary(),
        )
        return run_tick(
            queue=PostgresRunQueue(app_conn_factory),
            run_store=run_store,
            outbox=OutboxService(app_conn_factory),
            driver=driver,
            dispatcher=lambda ref: dispatched.append(ref) or "synthetic-receipt",
            scope=scope,
            worker_id="approval-recovery",
            limit=1,
        )
    finally:
        if model_calls is not None and model is not None:
            model_calls.append(len(model.calls))
        saver.conn.close()


def _crash_worker(run_id: str) -> None:
    _drive_one(
        run_id,
        lambda: psycopg.connect(_APP_DSN),
        GucTenantScope(DB_TENANT_A),
        [],
        failure_point="crash_after_commit",
        initial=True,
    )


@pytest.mark.parametrize("failure_point", ["before_commit", "after_commit", "crash_after_commit"])
def test_failed_staging_reclaims_then_parks_one_approval_and_dispatches_once(
    seed_tenants: Any,
    app_conn_factory: Any,
    pg_admin: Any,
    scope_a: Any,
    failure_point: str,
    caplog: Any,
) -> None:
    setup = build_graph_checkpointer(_ADMIN_DSN, require_durable=True, run_setup=True)
    setup.conn.close()
    run_id = str(uuid4())
    caller = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        actor_id=caller,
        actor_role="owner",
        caller_actor_id=caller,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    run_store = PostgresRunStateStore(app_conn_factory)
    run_store.create(
        identity, StaticPolicyProvider().snapshot_for(identity), scope_a, capability="mon03"
    )
    dispatched: list[str] = []

    def drive(*, fail: bool = False, initial: bool = False) -> Any:
        return _drive_one(
            run_id,
            app_conn_factory,
            scope_a,
            dispatched,
            failure_point=failure_point if fail else None,
            initial=initial,
        )

    if failure_point == "crash_after_commit":
        child = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-c",
                "import sys; from test.integration.test_approval_staging_recovery_pg "
                "import _crash_worker; _crash_worker(sys.argv[1])",
                run_id,
            ],
            cwd=Path(__file__).resolve().parents[2],
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=45,
            check=False,
        )
        assert child.returncode == 31, child.stderr
        assert _PRIVATE_FAILURE not in child.stderr
    else:
        failure = drive(fail=True, initial=True)
        assert failure.retry_scheduled == (run_id,)
        assert failure.completed == () and failure.failed == ()
    assert _PRIVATE_FAILURE not in caplog.text
    row = pg_admin.execute(
        "SELECT status, lease_owner FROM graph_runs WHERE run_id=%s", (run_id,)
    ).fetchone()
    assert row["status"] == "created"
    if failure_point == "crash_after_commit":
        assert row["lease_owner"] == "approval-recovery"
        assert PostgresRunQueue(app_conn_factory).claim_due("too-early", scope_a) == ()
        pg_admin.execute(
            "UPDATE graph_runs SET lease_expires_at=now()-interval '1 second' WHERE run_id=%s",
            (run_id,),
        )
        assert PostgresRunQueue(app_conn_factory).claim_due("expiry-recovery", scope_a) == ()
        _make_retry_due(pg_admin, run_id, expected_failure_class="timeout")
    else:
        assert row["lease_owner"] is None
        assert drive().driven == ()  # Retry admission remains blocked until backoff ends.
        _make_retry_due(pg_admin, run_id)
    initial_rows = pg_admin.execute(
        "SELECT id FROM approval_requests WHERE run_id=%s", (run_id,)
    ).fetchall()
    assert len(initial_rows) == (0 if failure_point == "before_commit" else 1)
    assert dispatched == []

    recovered = drive()
    assert recovered.completed == ()
    assert run_id in recovered.driven
    rows = pg_admin.execute(
        "SELECT id::text AS id,status,action_preview FROM approval_requests WHERE run_id=%s",
        (run_id,),
    ).fetchall()
    assert len(rows) == 1 and rows[0]["status"] == "pending"
    assert _ACTION in str(rows[0]["action_preview"]) and _DETAIL in str(rows[0]["action_preview"])
    approval_id = rows[0]["id"]
    parked = pg_admin.execute(
        "SELECT status,lease_owner FROM graph_runs WHERE run_id=%s", (run_id,)
    ).fetchone()
    assert parked["status"] == "waiting_approval" and parked["lease_owner"] is None
    assert drive().driven == ()  # No graph progress while the human has not decided.
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM outbox WHERE approval_request_id=%s", (approval_id,)
        ).fetchone()["n"]
        == 0
    )

    PostgresApprovalProcessor(app_conn_factory).approve(
        approval_id,
        scope_a,
        approver=Actor(id=str(uuid4()), role="tenant", tenant_id=DB_TENANT_A),
    )
    assert run_id in drive().completed
    assert len(dispatched) == 1
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM graph_resumes "
            "WHERE run_id=%s AND approval_request_id=%s AND consumed_at IS NOT NULL",
            (run_id, approval_id),
        ).fetchone()["n"]
        == 1
    )
    assert drive().driven == ()
    assert len(dispatched) == 1
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM approval_requests WHERE run_id=%s", (run_id,)
        ).fetchone()["n"]
        == 1
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM outbox WHERE approval_request_id=%s", (approval_id,)
        ).fetchone()["n"]
        == 1
    )


@pytest.mark.parametrize("ack_failure_point", ["before_commit", "after_commit"])
def test_terminal_checkpoint_recovers_ack_failure_without_replaying_graph(
    seed_tenants: Any,
    app_conn_factory: Any,
    pg_admin: Any,
    scope_a: Any,
    ack_failure_point: str,
    caplog: Any,
) -> None:
    setup = build_graph_checkpointer(_ADMIN_DSN, require_durable=True, run_setup=True)
    setup.conn.close()
    run_id = str(uuid4())
    caller = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        actor_id=caller,
        actor_role="owner",
        caller_actor_id=caller,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    PostgresRunStateStore(app_conn_factory).create(
        identity, StaticPolicyProvider().snapshot_for(identity), scope_a, capability="mon03"
    )
    dispatched: list[str] = []
    model_calls: list[int] = []
    _drive_one(run_id, app_conn_factory, scope_a, dispatched, initial=True)
    approval_id = str(
        pg_admin.execute("SELECT id FROM approval_requests WHERE run_id=%s", (run_id,)).fetchone()[
            "id"
        ]
    )
    PostgresApprovalProcessor(app_conn_factory).approve(
        approval_id,
        scope_a,
        approver=Actor(id=str(uuid4()), role="tenant", tenant_id=DB_TENANT_A),
    )
    failed = _drive_one(
        run_id,
        app_conn_factory,
        scope_a,
        dispatched,
        ack_failure_point=ack_failure_point,
        model_calls=model_calls,
    )
    assert failed.retry_scheduled == (run_id,)
    assert failed.completed == () and failed.failed == ()
    assert _PRIVATE_FAILURE not in caplog.text
    assert model_calls == [1]
    assert dispatched == []
    assert pg_admin.execute(
        "SELECT count(*) AS n FROM graph_resumes WHERE run_id=%s",
        (run_id,),
    ).fetchone()["n"] == (1 if ack_failure_point == "after_commit" else 0)
    row = pg_admin.execute(
        "SELECT status,lease_owner FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()
    assert row["status"] == "resuming" and row["lease_owner"] is None
    _make_retry_due(pg_admin, run_id)

    final = _drive_one(run_id, app_conn_factory, scope_a, dispatched, model_calls=model_calls)
    assert final.completed == (run_id,)
    assert model_calls == [1, 0]  # Existing terminal checkpoint; acknowledgement only.
    assert len(dispatched) == 1
    assert _drive_one(run_id, app_conn_factory, scope_a, dispatched).driven == ()
    assert len(dispatched) == 1
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM graph_resumes "
            "WHERE run_id=%s AND approval_request_id=%s AND consumed_at IS NOT NULL",
            (run_id, approval_id),
        ).fetchone()["n"]
        == 1
    )


def _make_retry_due(
    pg_admin: Any,
    run_id: str,
    *,
    expected_count: int = 1,
    expected_failure_class: str = "storage_error",
) -> None:
    row = pg_admin.execute(
        "SELECT outer_failure_count, retry_not_before > now() AS delayed, last_failure "
        "FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()
    assert row["outer_failure_count"] == expected_count and row["delayed"] is True
    assert row["last_failure"]["failure_class"] == expected_failure_class
    pg_admin.execute(
        "UPDATE graph_runs SET retry_not_before=now()-interval '1 second' WHERE run_id=%s",
        (run_id,),
    )


class _ApprovalWriteState(TypedDict, total=False):
    approved: bool
    finalized: bool


def _approved_write_worker(run_id: str, phase: str, log_path: str) -> None:
    """Keep actual PG interrupt/resume markers across hard death after user-state writes."""
    from src.infrastructure.kernel.approval_resume import PostgresApprovalResumeAcknowledger

    connect = lambda: psycopg.connect(_APP_DSN)  # noqa: E731
    scope = GucTenantScope(DB_TENANT_A)
    run_store = PostgresRunStateStore(connect)
    ctx = RunContextResolver(run_store=run_store).resolve(run_id, scope)
    executor = ApprovalBoundExecutor(
        ctx=ctx, scope=scope, stage_approval=PostgresApprovalStager(connect)
    )

    def record(event: str) -> None:
        with Path(log_path).open("a", encoding="utf-8") as stream:
            stream.write(event + "\n")

    def gate(_state: _ApprovalWriteState) -> dict[str, bool]:
        record("gate_enter")
        decision = interrupt(
            {
                "action_requests": [
                    {"name": EXECUTE_TOOL, "args": {"action": _ACTION, "detail": _DETAIL}}
                ]
            }
        )
        assert decision["decisions"][0]["type"] == "approve"
        record("approved_gate")
        return {"approved": True}

    def successor(state: _ApprovalWriteState) -> dict[str, bool]:
        assert state["approved"] is True
        record("successor")
        return {"finalized": True}

    saver = build_graph_checkpointer(
        _APP_DSN, tenant_id=DB_TENANT_A, require_durable=True, run_setup=False
    )
    if phase == "crash":
        result_saved = Event()
        original_writes, original_put = saver.put_writes, saver.put

        def put_writes(config: Any, writes: Any, task_id: str, task_path: str = "") -> None:
            original_writes(config, writes, task_id, task_path)
            if any(channel == "approved" for channel, _value in writes):
                result_saved.set()

        def put(config: Any, checkpoint: Any, metadata: Any, versions: Any) -> Any:
            if checkpoint["channel_values"].get("approved"):
                # The checkpoint itself is the durable user-state boundary.
                # Persist it, then die before the successor checkpoint so the
                # next worker must resume without replaying the gate.
                original_put(config, checkpoint, metadata, versions)
                os._exit(33)
            return original_put(config, checkpoint, metadata, versions)

        saver.put_writes, saver.put = put_writes, put
    try:
        builder = StateGraph(_ApprovalWriteState)
        builder.add_node("gate", gate)
        builder.add_node("successor", successor)
        builder.add_edge(START, "gate")
        builder.add_edge("gate", "successor")
        builder.add_edge("successor", END)
        driver = AgentGraphDriver(
            graph=builder.compile(checkpointer=saver),
            context_for=lambda _c, _s: None,
            initial_input=lambda _c, _s: {},
            stage_for=lambda _c, _s, action, detail: executor.stage(action=action, detail=detail),
            approval_resume=PostgresApprovalResumeAcknowledger(connect),
        )
        run_tick(
            queue=PostgresRunQueue(connect),
            run_store=run_store,
            outbox=OutboxService(connect),
            driver=driver,
            dispatcher=lambda _ref: record("dispatch") or "receipt",
            scope=scope,
            worker_id=f"approval-writes-{phase}",
            limit=1,
        )
    finally:
        saver.conn.close()


def test_approved_result_with_old_interrupt_marker_runs_successor_before_ack(
    seed_tenants: Any, app_conn_factory: Any, pg_admin: Any, scope_a: Any, tmp_path: Path
) -> None:
    setup = build_graph_checkpointer(_ADMIN_DSN, require_durable=True, run_setup=True)
    setup.conn.close()
    run_id = str(uuid4())
    caller = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        actor_id=caller,
        actor_role="owner",
        caller_actor_id=caller,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    PostgresRunStateStore(app_conn_factory).create(
        identity, StaticPolicyProvider().snapshot_for(identity), scope_a, capability="mon03"
    )
    call_log = tmp_path / "approved-writes.txt"

    def worker(phase: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-c",
                "import sys; from test.integration.test_approval_staging_recovery_pg "
                "import _approved_write_worker; _approved_write_worker(*sys.argv[1:])",
                run_id,
                phase,
                str(call_log),
            ],
            cwd=Path(__file__).resolve().parents[2],
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=45,
            check=False,
        )

    first = worker("initial")
    assert first.returncode == 0, first.stderr
    approval_id = str(
        pg_admin.execute("SELECT id FROM approval_requests WHERE run_id=%s", (run_id,)).fetchone()[
            "id"
        ]
    )
    PostgresApprovalProcessor(app_conn_factory).approve(
        approval_id,
        scope_a,
        approver=Actor(id=str(uuid4()), role="tenant", tenant_id=DB_TENANT_A),
    )
    resumed = worker("crash")
    assert resumed.returncode == 33, resumed.stderr
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM graph_resumes WHERE run_id=%s", (run_id,)
        ).fetchone()["n"]
        == 0
    )
    assert call_log.read_text(encoding="utf-8").splitlines() == [
        "gate_enter",
        "gate_enter",
        "approved_gate",
    ]
    assert PostgresRunQueue(app_conn_factory).claim_due("too-early", scope_a) == ()
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at=now()-interval '1 second' WHERE run_id=%s",
        (run_id,),
    )
    assert PostgresRunQueue(app_conn_factory).claim_due("expiry-recovery", scope_a) == ()
    _make_retry_due(pg_admin, run_id, expected_failure_class="timeout")
    settled = worker("settle")
    assert settled.returncode == 0, settled.stderr
    assert call_log.read_text(encoding="utf-8").splitlines() == [
        "gate_enter",
        "gate_enter",
        "approved_gate",
        "successor",
        "dispatch",
    ]
    assert (
        pg_admin.execute("SELECT status FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()[
            "status"
        ]
        == "completed"
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM graph_resumes "
            "WHERE run_id=%s AND approval_request_id=%s AND consumed_at IS NOT NULL",
            (run_id, approval_id),
        ).fetchone()["n"]
        == 1
    )
