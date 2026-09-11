"""Production supplier → actual tick → durable failure, without a provider call."""

from dataclasses import replace
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from src.domain.interfaces.ports import WorkflowBinding
from src.infrastructure.agents.work_engine_cutover import drive_work_engine
from src.infrastructure.composition import build_work_engine_supplier
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.runtime.tick import run_tick

from test.builders import make_run_context
from test.conftest import DB_STORE_A, DB_TENANT_A
from test.e2e.test_work_engine_unevaluated_gates import gated_plan
from test.integration.test_tick_runtime import _rt, _seed_run

pytestmark = pytest.mark.integration


class NoExternalCall:
    def __getattr__(self, name):
        raise AssertionError(f"unevaluated gate reached external boundary: {name}")


def test_production_supplier_unknown_is_durable_failed_not_success(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory, scope_a
):
    plan = replace(
        gated_plan(), tenant_id=DB_TENANT_A, store_id=DB_STORE_A, template_id=str(uuid4())
    )
    PostgresStandardsWriter(admin_conn_factory).plant(plan)
    run_id = _seed_run(pg_admin)
    ctx = replace(
        make_run_context(
            capability="exe01", tenant_id=DB_TENANT_A, store_id=DB_STORE_A, run_id=run_id
        ),
        workflow=WorkflowBinding(
            pattern_id="P1",
            declaration_ref=f"template:{plan.template_id}@1",
            subject_ref=f"store:{DB_STORE_A}",
        ),
    )
    supplier = build_work_engine_supplier(
        app_conn_factory,
        gateway=NoExternalCall(),
        tracer=NoExternalCall(),
        service_factory=admin_conn_factory,
    )
    checkpointer = InMemorySaver()
    engine, first_context = supplier(ctx, scope_a, checkpointer)
    assert first_context["plan"].gates == plan.gates
    assert first_context["plan"].content_sha256 == plan.content_sha256
    assert first_context["violated"] is None
    assert first_context["gate_evaluation_sha256"] is None
    # A previous caller's mutable context cannot become the next tick's evidence.
    first_context.update(violated=(), gate_evaluation_sha256=plan.content_sha256)
    _, fresh_context = supplier(ctx, scope_a, checkpointer)
    assert fresh_context["violated"] is None and fresh_context["gate_evaluation_sha256"] is None
    queue, run_store, outbox = _rt(app_conn_factory)
    report = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=lambda claimed, scope: drive_work_engine(
            engine, fresh_context, claimed=claimed, scope=scope, resume_for=lambda *_a: None
        ),
        dispatcher=lambda _ref: pytest.fail("no outbox dispatch is allowed"),
        scope=scope_a,
        worker_id="gate-unavailable-test",
    )
    row = pg_admin.execute(
        "SELECT status,termination_reason FROM graph_runs WHERE run_id=%s", (run_id,)
    ).fetchone()
    assert report.completed == (run_id,)  # terminal list, not a success count
    assert report.dispatched == 0
    assert row == {"status": "failed", "termination_reason": "failed"}
    assert run_store.checkpoints(run_id, scope_a) == ["work.gate_evaluation_unavailable"]
    assert queue.claim_due("another-worker", scope_a) == ()
    assert list(checkpointer.list(None)) == []


def test_finalized_historical_run_and_audit_are_not_rewritten(
    seed_tenants, pg_admin, app_conn_factory, scope_a
):
    run_id = _seed_run(pg_admin)
    queue, run_store, outbox = _rt(app_conn_factory)
    [claimed] = queue.claim_due("old-worker", scope_a)
    assert queue.complete(
        run_id,
        scope_a,
        worker_id="old-worker",
        run_version=claimed.run_version,
        termination_reason="completed",
    )
    run_store.checkpoint(run_id, "agent.completed", "historical-record", scope_a)
    before = pg_admin.execute("SELECT * FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()
    audit_before = pg_admin.execute(
        "SELECT * FROM graph_checkpoints WHERE run_id=%s", (run_id,)
    ).fetchall()
    report = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=lambda *_a: pytest.fail("a finalized historical run must never reach the guard"),
        dispatcher=lambda *_a: pytest.fail("no dispatch"),
        scope=scope_a,
        worker_id="new-worker",
    )
    assert report.completed == () and report.advanced == ()
    assert not queue.complete(
        run_id,
        scope_a,
        worker_id="old-worker",
        run_version=claimed.run_version,
        termination_reason="failed",
    )
    after = pg_admin.execute("SELECT * FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()
    audit_after = pg_admin.execute(
        "SELECT * FROM graph_checkpoints WHERE run_id=%s", (run_id,)
    ).fetchall()
    assert before == after and audit_before == audit_after
    assert after["status"] == after["termination_reason"] == "completed"
