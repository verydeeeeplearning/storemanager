from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from psycopg.errors import CheckViolation
from src.domain.entities.core import Actor
from src.domain.value_objects.manager import CancelOutcome
from src.infrastructure.kernel.approval_reader import (
    ApprovalStateConflict,
    PostgresApprovalProcessor,
    PostgresApprovalStager,
)
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateSagaToolRegistry,
    AggregateSagaToolSpec,
    AggregateSagaWorker,
)
from src.infrastructure.outbox.aggregate_saga import (
    AggregateSagaConflict,
    PostgresAggregateSagaService,
)
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = pytest.mark.integration


def _actor(tenant_id: str) -> Actor:
    return Actor(id=str(uuid4()), role="tenant", tenant_id=tenant_id)


def _stage_aggregate(pg_admin, app_conn_factory, seed_tenants, *, deadline):
    run_id = str(uuid4())
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status) "
        "VALUES (%s,%s,%s,0,'waiting_approval')",
        (run_id, tenant_id, store_id),
    )
    approval_id = PostgresApprovalStager(app_conn_factory)(
        run_id,
        scope,
        {
            "tool_name": "aggregate_saga",
            "category": "commit",
            "tier": "R3",
            "preview_ref": f"preview:{run_id}",
            "requester_actor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "auth_type": "platform_service_account",
            "caller_actor_id": "",
            "store_id": store_id,
            "tool_call_id": str(uuid5(NAMESPACE_URL, f"aggregate:{run_id}")),
            "execute_before": deadline,
            "aggregate_steps": [
                {
                    "step_kind": "notify",
                    "tool_name": "notify_send",
                    "tool_schema_hash": "sha256:notify-v1",
                    "risk_tier": "R3",
                    "target_ref": "staff:one",
                    "payload_ref": f"payload:{run_id}:1",
                    "idempotency_key": f"aggregate:{run_id}:1",
                },
                {
                    "step_kind": "commit",
                    "tool_name": "schedule_confirm",
                    "tool_schema_hash": "sha256:schedule-v1",
                    "risk_tier": "R3",
                    "target_ref": "schedule:one",
                    "payload_ref": f"payload:{run_id}:2",
                    "idempotency_key": f"aggregate:{run_id}:2",
                },
            ],
        },
    )
    PostgresApprovalProcessor(app_conn_factory).approve(
        approval_id,
        scope,
        approver=_actor(tenant_id),
    )
    return scope, approval_id, run_id


def _make_dispatchable(pg_admin, app_conn_factory, scope, approval_id, run_id):
    PostgresRunStateStore(app_conn_factory).consume_resume_nonce(
        run_id,
        approval_id,
        f"{run_id}:resume",
        scope,
    )
    pg_admin.execute(
        "UPDATE graph_runs SET status='completed',run_version=run_version+1 "
        "WHERE run_id=%s AND status='resuming'",
        (run_id,),
    )


def test_approve_materializes_one_outbox_and_all_steps_atomically(
    pg_admin, app_conn_factory, seed_tenants
):
    deadline = datetime.now(UTC) + timedelta(hours=1)
    scope, approval_id, run_id = _stage_aggregate(
        pg_admin, app_conn_factory, seed_tenants, deadline=deadline
    )
    row = pg_admin.execute(
        "SELECT approval.status,run.status AS run_status,count(DISTINCT outbox.id) AS outboxes,"
        "count(step.step_id) AS steps FROM approval_requests approval "
        "JOIN graph_runs run ON run.run_id=approval.run_id "
        "JOIN outbox ON outbox.approval_request_id=approval.id "
        "JOIN approved_action_steps step ON step.aggregate_outbox_id=outbox.id "
        "WHERE approval.id=%s GROUP BY approval.status,run.status",
        (approval_id,),
    ).fetchone()
    assert row == {"status": "approved", "run_status": "resuming", "outboxes": 1, "steps": 2}
    assert OutboxService(app_conn_factory).dispatch(scope, lambda _: "forbidden") == 0
    with pytest.raises(CheckViolation, match="step envelope is immutable"):
        pg_admin.execute(
            "UPDATE approved_action_steps SET payload_ref='tampered' "
            "WHERE approval_request_id=%s",
            (approval_id,),
        )
    assert run_id


def test_expired_approval_atomically_terminalizes_without_outbox_or_steps(
    pg_admin, app_conn_factory, seed_tenants
):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status) "
        "VALUES (%s,%s,%s,0,'waiting_approval')",
        (run_id, tenant_id, store_id),
    )
    approval_id = PostgresApprovalStager(app_conn_factory)(
        run_id,
        scope,
        {
            "tool_name": "aggregate_saga",
            "category": "commit",
            "tier": "R3",
            "preview_ref": f"preview:{run_id}",
            "requester_actor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "auth_type": "platform_service_account",
            "caller_actor_id": "",
            "store_id": store_id,
            "tool_call_id": str(uuid5(NAMESPACE_URL, f"aggregate:{run_id}")),
            "execute_before": datetime.now(UTC) - timedelta(seconds=1),
            "aggregate_steps": [
                {
                    "step_kind": "notify",
                    "tool_name": "notify_send",
                    "tool_schema_hash": "sha256:notify-v1",
                    "risk_tier": "R3",
                    "target_ref": "staff:one",
                    "payload_ref": f"payload:{run_id}:1",
                    "idempotency_key": f"aggregate:{run_id}:1",
                }
            ],
        },
    )
    with pytest.raises(ApprovalStateConflict, match="deadline expired"):
        PostgresApprovalProcessor(app_conn_factory).approve(
            approval_id, scope, approver=_actor(tenant_id)
        )
    row = pg_admin.execute(
        "SELECT approval.status,run.status AS run_status,"
        "(SELECT count(*) FROM outbox WHERE approval_request_id=approval.id) AS outboxes,"
        "(SELECT count(*) FROM approved_action_steps "
        "WHERE approval_request_id=approval.id) AS steps "
        "FROM approval_requests approval JOIN graph_runs run ON run.run_id=approval.run_id "
        "WHERE approval.id=%s",
        (approval_id,),
    ).fetchone()
    assert row == {"status": "expired", "run_status": "timed_out", "outboxes": 0, "steps": 0}


def test_aggregate_dispatches_in_order_and_only_after_current_authorization(
    pg_admin, app_conn_factory, seed_tenants
):
    deadline = datetime.now(UTC) + timedelta(hours=1)
    scope, approval_id, run_id = _stage_aggregate(
        pg_admin, app_conn_factory, seed_tenants, deadline=deadline
    )
    _make_dispatchable(pg_admin, app_conn_factory, scope, approval_id, run_id)
    saga = PostgresAggregateSagaService(app_conn_factory)
    checked = []

    first = saga.claim_next(scope, worker_id="aggregate-worker")
    assert first is not None and first.step_index == 0
    assert saga.confirm_dispatch(
        first, scope, authorization_guard=lambda row: checked.append(row["step_id"])
    )
    saga.finish_step(first, scope, outcome="completed", receipt_ref="receipt:1")
    second = saga.claim_next(scope, worker_id="aggregate-worker")
    assert second is not None and second.step_index == 1
    assert saga.confirm_dispatch(
        second, scope, authorization_guard=lambda row: checked.append(row["step_id"])
    )
    saga.finish_step(second, scope, outcome="completed", receipt_ref="receipt:2")

    status = pg_admin.execute(
        "SELECT status FROM outbox WHERE approval_request_id=%s", (approval_id,)
    ).fetchone()["status"]
    assert status == "dispatched"
    assert checked == [first.step_id, second.step_id]


def test_bound_worker_uses_exact_handlers_and_persists_each_receipt(
    pg_admin, app_conn_factory, seed_tenants
):
    deadline = datetime.now(UTC) + timedelta(hours=1)
    scope, approval_id, run_id = _stage_aggregate(
        pg_admin, app_conn_factory, seed_tenants, deadline=deadline
    )
    _make_dispatchable(pg_admin, app_conn_factory, scope, approval_id, run_id)
    handled: list[str] = []

    class _AllowCurrentAuthority:
        def authorize(self, claim, _scope, _spec, *, step_row):
            assert step_row["step_id"] == claim.step_id

    def _handler(claim, _scope):
        handled.append(claim.tool_name)
        return f"receipt:{claim.tool_name}"

    worker = AggregateSagaWorker(
        PostgresAggregateSagaService(app_conn_factory),
        AggregateSagaToolRegistry(
            (
                AggregateSagaToolSpec(
                    "notify_send", "sha256:notify-v1", "R3", _handler
                ),
                AggregateSagaToolSpec(
                    "schedule_confirm", "sha256:schedule-v1", "R3", _handler
                ),
            )
        ),
        _AllowCurrentAuthority(),
    )

    assert worker.dispatch(scope, worker_id="bound-aggregate-worker") == 2
    assert handled == ["notify_send", "schedule_confirm"]
    rows = pg_admin.execute(
        "SELECT tool_name,status,receipt_ref FROM approved_action_steps "
        "WHERE approval_request_id=%s ORDER BY step_index",
        (approval_id,),
    ).fetchall()
    assert rows == [
        {
            "tool_name": "notify_send",
            "status": "completed",
            "receipt_ref": "receipt:notify_send",
        },
        {
            "tool_name": "schedule_confirm",
            "status": "completed",
            "receipt_ref": "receipt:schedule_confirm",
        },
    ]


def test_expiry_and_cancel_each_beat_an_unstarted_claim(
    pg_admin, app_conn_factory, seed_tenants
):
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    scope, approval_id, run_id = _stage_aggregate(
        pg_admin, app_conn_factory, seed_tenants, deadline=deadline
    )
    _make_dispatchable(pg_admin, app_conn_factory, scope, approval_id, run_id)
    saga = PostgresAggregateSagaService(app_conn_factory)
    claim = saga.claim_next(
        scope,
        worker_id="aggregate-worker",
        now=deadline - timedelta(minutes=1),
    )
    assert claim is not None
    assert not saga.confirm_dispatch(
        claim,
        scope,
        authorization_guard=lambda _row: pytest.fail("expired step reached authorization"),
        now=deadline + timedelta(seconds=1),
    )
    assert pg_admin.execute(
        "SELECT status FROM outbox WHERE approval_request_id=%s", (approval_id,)
    ).fetchone()["status"] == "expired_unexecuted"

    scope, approval_id, run_id = _stage_aggregate(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        deadline=datetime.now(UTC) + timedelta(hours=1),
    )
    _make_dispatchable(pg_admin, app_conn_factory, scope, approval_id, run_id)
    claim = saga.claim_next(scope, worker_id="aggregate-worker")
    assert claim is not None
    assert saga.request_cancel(approval_id, scope) is CancelOutcome.CONFIRMED
    with pytest.raises(AggregateSagaConflict, match="outbox lease lost"):
        saga.confirm_dispatch(claim, scope, authorization_guard=lambda _row: None)


def test_cross_tenant_cannot_claim_or_cancel_aggregate(
    pg_admin, app_conn_factory, seed_tenants
):
    scope, approval_id, run_id = _stage_aggregate(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        deadline=datetime.now(UTC) + timedelta(hours=1),
    )
    _make_dispatchable(pg_admin, app_conn_factory, scope, approval_id, run_id)
    other = GucTenantScope(seed_tenants["tenant_b"])
    saga = PostgresAggregateSagaService(app_conn_factory)
    assert saga.claim_next(other, worker_id="other-tenant-worker") is None
    with pytest.raises(KeyError):
        saga.request_cancel(approval_id, other)
