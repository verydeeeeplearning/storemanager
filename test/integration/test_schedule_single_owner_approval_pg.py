"""Actual single-owner F03 API -> approval -> queue resume -> aggregate -> own read.

No fabricated graph completion or resume rows. Synthetic Postgres only.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.run_context import RunContextResolver
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.composition import build_agent_tick_driver, build_prepared_decision_driver
from src.infrastructure.kernel.approval_resume import PostgresApprovalResumeAcknowledger
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    PostgresTrajectoryStore,
    RuntimeTracePublisher,
)
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateSagaWorker,
    PostgresAggregateDispatchAuthorizer,
)
from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.schedule_approval import build_schedule_aggregate_registry

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_product_workflow_gateway_pg import _OWNER, _gateway, _seed_runtime
from test.integration.test_schedule_api_pg import _NOW, _auth, _create_cycle, _draft_payload
from test.integration.test_schedule_api_pg import schedule_client as schedule_client

pytestmark = pytest.mark.integration


def _tick_driver(app_conn_factory, tracer=None):
    def forbidden(*_a, **_kw):
        pytest.fail("F03 prepared approval must not invoke a model or a donor graph")

    return build_agent_tick_driver(
        resolve_context=RunContextResolver(
            run_store=PostgresRunStateStore(app_conn_factory)
        ).resolve,
        approvals=forbidden,
        gateway=forbidden,
        instruction_for=forbidden,
        prepared_decision_for=build_prepared_decision_driver(app_conn_factory),
        checkpointer_for=forbidden,
        kernel_tools_for=forbidden,
        approval_resume=PostgresApprovalResumeAcknowledger(app_conn_factory),
        tracer=tracer,
    )


def _real_tracer(app_conn_factory):
    trajectory = PostgresTrajectoryStore(app_conn_factory)
    return ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(
            trajectory_store=trajectory, otel_exporter=OtelTraceExporter(tracer=None)
        ),
        trajectory_store=trajectory,
        run_store=PostgresRunStateStore(app_conn_factory),
        conn_factory=app_conn_factory,
    )


def _settle(queue, claim, scope, outcome):
    assert queue.settle(
        claim.run_id,
        scope,
        worker_id=claim.lease_owner,
        run_version=claim.run_version,
        done=outcome.done,
        termination_reason=outcome.termination_reason,
        event_name=outcome.event_name,
        payload_ref=outcome.payload_ref,
    )


def _staged(schedule_client, app_conn_factory, *, single_owner=True, tracer=None):
    client, admin = schedule_client
    cycle = _create_cycle(client)
    available = client.put(
        f"/v1/schedules/cycles/{cycle}/availability/me",
        headers=_auth("staff-a"),
        json={
            "expected_version": 0,
            "available_windows": [
                {
                    "start_at": "2026-07-13T00:00:00Z",
                    "end_at": "2026-07-13T08:00:00Z",
                }
            ],
            "idempotency_key": "single-owner:availability",
        },
    )
    assert available.status_code == 200, available.text
    drafted = client.post(
        f"/v1/schedules/cycles/{cycle}/drafts",
        headers=_auth("manager"),
        json=_draft_payload(0, key="single-owner:draft"),
    )
    assert drafted.status_code == 201 and drafted.json()["approval_ready"], drafted.text
    _seed_runtime(
        admin, tenant_id=DB_TENANT_A, store_id=DB_STORE_A, allowed_tools='["schedule_confirm"]'
    )
    if single_owner:
        admin.execute(
            "DELETE FROM tenant_memberships WHERE tenant_id=%s "
            "AND role IN ('owner','hq_admin','store_manager') AND user_id<>%s",
            (DB_TENANT_A, _OWNER),
        )
        approver = _OWNER
    else:
        approver = str(uuid4())
        admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'owner','active')",
            (str(uuid4()), DB_TENANT_A, approver, DB_STORE_A),
        )
    identities = {
        "requester": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "approver": ProductIdentity(DB_TENANT_A, approver, "owner", DB_STORE_A),
    }
    runtime = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            product_approval_service=PostgresProductApprovalService(app_conn_factory),
            schedule_service=PostgresScheduleService(
                app_conn_factory,
                clock=lambda: _NOW,
                runtime_gateway=_gateway(app_conn_factory),
            ),
        )
    )
    prepared = runtime.post(
        f"/v1/schedules/drafts/{drafted.json()['id']}/approval-request",
        headers=_auth("requester"),
        json={
            "channel": "app",
            "expected_cost_per_recipient_krw": 0,
            "execute_before": (datetime.now(UTC) + timedelta(hours=2)).isoformat(),
            "idempotency_key": "single-owner:prepare",
        },
    )
    assert prepared.status_code == 201, prepared.text
    scope = GucTenantScope(DB_TENANT_A)
    queue = PostgresRunQueue(app_conn_factory)
    (claim,) = queue.claim_due("single-owner-stage", scope, limit=1)
    assert claim.run_id == prepared.json()["run_id"]
    driver = _tick_driver(app_conn_factory, tracer)
    outcome = driver(claim, scope)
    assert outcome.termination_reason == "waiting_approval" and not outcome.done
    _settle(queue, claim, scope, outcome)
    approval = admin.execute(
        "SELECT * FROM approval_requests WHERE run_id=%s", (claim.run_id,)
    ).fetchone()
    assert approval["status"] == "pending"
    assert admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
    assert admin.execute("SELECT count(*) AS n FROM shifts").fetchone()["n"] == 0
    return SimpleNamespace(
        client=client,
        runtime=runtime,
        admin=admin,
        scope=scope,
        queue=queue,
        driver=driver,
        run_id=claim.run_id,
        approval=approval,
        prepared=prepared.json(),
        approver=approver,
    )


def _approve(state):
    response = state.runtime.post(
        f"/v1/approvals/approval:{state.approval['id']}/decision",
        headers=_auth("approver"),
        json={"decision": "approve", "expected_preview_hash": state.approval["preview_hash"]},
    )
    assert response.status_code == 200, response.text
    assert state.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 1
    assert state.admin.execute("SELECT count(*) AS n FROM shifts").fetchone()["n"] == 0


def _dispatch(state, app_conn_factory):
    worker = AggregateSagaWorker(
        PostgresAggregateSagaService(app_conn_factory),
        build_schedule_aggregate_registry(app_conn_factory),
        PostgresAggregateDispatchAuthorizer(app_conn_factory),
    )
    count = worker.dispatch(state.scope, worker_id="single-owner-aggregate")
    assert count == 2
    assert worker.dispatch(state.scope, worker_id="single-owner-replay") == 0
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_confirmations").fetchone()["n"] == 1
    )
    shifts = state.admin.execute("SELECT status,shift_id FROM shifts").fetchall()
    assert len(shifts) == 1 and shifts[0]["status"] == "committed"
    assert (
        state.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"]
        == 1
    )
    staff = state.client.get(
        "/v1/schedules/me",
        headers=_auth("staff-a"),
        params={
            "store_id": DB_STORE_A,
            "date_from": "2026-07-13",
            "date_to": "2026-07-19",
        },
    )
    assert staff.status_code == 200, staff.text
    assert staff.json()["data"]["cycle_state"] == "published"
    assert [s["shift_id"] for s in staff.json()["data"]["shifts"]] == ["assignment-a"]


def test_single_owner_sees_agent_proposal_and_real_resume_commits_own_staff_schedule(
    schedule_client, app_conn_factory
):
    state = _staged(schedule_client, app_conn_factory)
    assert str(state.approval["requester_actor_id"]) != _OWNER
    assert str(state.approval["caller_actor_id"]) == _OWNER
    assert state.approval["auth_type"] == "on_behalf_of"
    assert (
        state.admin.execute(
            "SELECT count(*) AS n FROM tenant_memberships WHERE tenant_id=%s "
            "AND status='active' AND role IN ('owner','hq_admin','store_manager')",
            (DB_TENANT_A,),
        ).fetchone()["n"]
        == 1
    )
    items = state.runtime.get("/v1/approvals", headers=_auth("approver"))
    assert items.status_code == 200, items.text
    assert [item["id"] for item in items.json()["items"]] == [f"approval:{state.approval['id']}"]
    _approve(state)
    (resumed,) = state.queue.claim_due("single-owner-resume", state.scope, limit=1)
    assert resumed.status == "resuming"
    completed = state.driver(resumed, state.scope)
    assert completed.done and completed.termination_reason == "completed"
    _settle(state.queue, resumed, state.scope, completed)
    assert state.admin.execute("SELECT count(*) AS n FROM graph_resumes").fetchone()["n"] == 1
    assert not state.queue.claim_due("single-owner-terminal", state.scope, limit=1)
    _dispatch(state, app_conn_factory)


def test_approved_preparation_resumes_without_reparking_even_with_distinct_human_approver(
    schedule_client, app_conn_factory
):
    state = _staged(schedule_client, app_conn_factory, single_owner=False)
    _approve(state)
    (resumed,) = state.queue.claim_due("prepared-real-resume", state.scope, limit=1)
    completed = state.driver(resumed, state.scope)
    assert completed.done and completed.termination_reason == "completed"
    _settle(state.queue, resumed, state.scope, completed)
    assert state.admin.execute("SELECT count(*) AS n FROM graph_resumes").fetchone()["n"] == 1
    _dispatch(state, app_conn_factory)


def test_restart_after_nonce_commit_before_settlement_consumes_one_binding_and_dispatches_once(
    schedule_client, app_conn_factory
):
    state = _staged(schedule_client, app_conn_factory, single_owner=False)
    _approve(state)
    (first,) = state.queue.claim_due("prepared-before-restart", state.scope, limit=1)
    completed = state.driver(first, state.scope)
    assert completed.done and completed.termination_reason == "completed"
    assert state.admin.execute("SELECT count(*) AS n FROM graph_resumes").fetchone()["n"] == 1
    assert state.admin.execute("SELECT count(*) AS n FROM shifts").fetchone()["n"] == 0
    # No fabricated terminal state: release the still-owned lease without settlement
    # so a fresh production driver must recover the same approved decision.
    assert state.queue.release(
        first.run_id, state.scope, worker_id=first.lease_owner, run_version=first.run_version
    )
    (second,) = state.queue.claim_due("prepared-after-restart", state.scope, limit=1)
    outcome = _tick_driver(app_conn_factory)(second, state.scope)
    assert outcome.done and outcome.termination_reason == "completed"
    _settle(state.queue, second, state.scope, outcome)
    assert state.admin.execute("SELECT count(*) AS n FROM graph_resumes").fetchone()["n"] == 1
    _dispatch(state, app_conn_factory)


def test_prepared_f03_run_has_one_root_and_a_closed_trace_across_stage_and_resume(
    schedule_client, app_conn_factory
):
    """결정론 갈래(모델 없음)의 run 도 root 하나와 닫힌 trace 를 가진다 (P71-C04b).

    승인 대기에서 root, step, approval.gate 를 남기고, 승인 뒤 resume 에서 root 를 다시 내도
    같은 span 이라 중복이 없으며, 종결 trace.persist 로 닫혀 커버리지가 완전하다.
    """
    tracer = _real_tracer(app_conn_factory)
    state = _staged(schedule_client, app_conn_factory, single_owner=False, tracer=tracer)

    def names():
        rows = state.admin.execute(
            "SELECT event_name,span_id,parent_span_id FROM agent_trajectory_events "
            "WHERE run_id=%s ORDER BY event_seq",
            (state.run_id,),
        ).fetchall()
        return [row["event_name"] for row in rows], rows

    staged_names, _ = names()
    assert staged_names == ["agent.run", "agent.step", "approval.gate"]

    _approve(state)
    (resumed,) = state.queue.claim_due("prepared-traced-resume", state.scope, limit=1)
    completed = state.driver(resumed, state.scope)
    assert completed.done and completed.termination_reason == "completed"

    final_names, rows = names()
    assert final_names == ["agent.run", "agent.step", "approval.gate", "trace.persist"]
    root = rows[0]["span_id"]
    assert rows[0]["parent_span_id"] is None
    assert all(row["parent_span_id"] == root for row in rows[1:])
    coverage = PostgresTrajectoryStore(app_conn_factory).coverage_for_run(
        tenant_id=DB_TENANT_A, run_id=state.run_id, terminal_status="completed"
    )
    assert coverage.complete, coverage
    assert tracer.coverage_shortfalls == 0 and tracer.dropped_events == 0
