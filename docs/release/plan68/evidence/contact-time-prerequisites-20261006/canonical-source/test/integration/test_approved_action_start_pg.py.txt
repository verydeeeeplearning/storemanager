"""Owning PG start-time mechanics tests on existing aggregate approval machinery.

Uses existing approval stager/processor/resume/saga. The parked run and direct
generic approval are fixtures; this is not default contact producer/delivery proof.
"""

from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from src.domain.value_objects.approval_saga import aggregate_payload_hash
from src.domain.value_objects.manager import CancelOutcome
from src.infrastructure.kernel.approval_reader import (
    PostgresApprovalProcessor,
    PostgresApprovalStager,
)
from src.infrastructure.outbox.aggregate_saga import (
    AggregateSagaConflict,
    PostgresAggregateSagaService,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_aggregate_approval_saga_pg import _actor, _make_dispatchable

pytestmark = [pytest.mark.integration, pytest.mark.security]


def stage(pg_admin, app_conn_factory, seed_tenants, *, not_before=None, deadline=None):
    run_id = str(uuid4())
    tenant = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant)
    deadline = deadline or datetime.now(UTC) + timedelta(hours=1)
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status) "
        "VALUES (%s,%s,%s,0,'waiting_approval')",
        (run_id, tenant, seed_tenants["store_a"]),
    )
    step = dict(
        step_kind="notify",
        tool_name="notify_send",
        tool_schema_hash="sha256:notify-v1",
        risk_tier="R3",
        target_ref="staff:synthetic",
        payload_ref=f"payload:{run_id}",
        idempotency_key=f"synthetic:{run_id}:initial",
    )
    if not_before is not None:
        step["not_before"] = not_before
    approval = PostgresApprovalStager(app_conn_factory)(
        run_id,
        scope,
        {
            "tool_name": "aggregate_saga",
            "category": "notify",
            "tier": "R3",
            "preview_ref": f"preview:{run_id}",
            "requester_actor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "auth_type": "platform_service_account",
            "caller_actor_id": "",
            "store_id": seed_tenants["store_a"],
            "tool_call_id": str(uuid4()),
            "execute_before": deadline,
            "aggregate_steps": [step],
        },
    )
    PostgresApprovalProcessor(app_conn_factory).approve(approval, scope, approver=_actor(tenant))
    assert (
        pg_admin.execute(
            "SELECT status FROM approval_requests WHERE id=%s", (approval,)
        ).fetchone()["status"]
        == "approved"
    )
    _make_dispatchable(pg_admin, app_conn_factory, scope, approval, run_id)
    return scope, approval, run_id


def steps(pg_admin, approval):
    return pg_admin.execute(
        "SELECT * FROM approved_action_steps WHERE approval_request_id=%s ORDER BY step_index",
        (approval,),
    ).fetchall()


def test_reviewed_start_is_immutable_and_matches_the_approval_envelope(
    pg_admin,
    app_conn_factory,
    seed_tenants,
):
    due = datetime.now(UTC) + timedelta(minutes=10)
    _, approval, _ = stage(pg_admin, app_conn_factory, seed_tenants, not_before=due)
    [step] = steps(pg_admin, approval)
    assert step["not_before"] == due
    envelope = pg_admin.execute(
        "SELECT aggregate_steps,aggregate_payload_hash FROM approval_requests WHERE id=%s",
        (approval,),
    ).fetchone()
    assert envelope["aggregate_steps"][0]["not_before"] == due.isoformat()
    assert aggregate_payload_hash(envelope["aggregate_steps"]) == envelope["aggregate_payload_hash"]
    with pytest.raises(CheckViolation, match="step envelope is immutable"):
        pg_admin.execute(
            "UPDATE approved_action_steps SET not_before=not_before-interval '1 second' "
            "WHERE approval_request_id=%s",
            (approval,),
        )


def test_a_fast_worker_cannot_claim_early_or_consume_any_attempt(
    pg_admin,
    app_conn_factory,
    seed_tenants,
):
    due = datetime.now(UTC) + timedelta(minutes=10)
    scope, approval, _ = stage(pg_admin, app_conn_factory, seed_tenants, not_before=due)
    service = PostgresAggregateSagaService(app_conn_factory)
    for _ in range(3):
        assert (
            service.claim_next(scope, worker_id="synthetic-fast", now=due + timedelta(seconds=5))
            is None
        )
    [step] = steps(pg_admin, approval)
    assert (step["status"], step["attempt_count"], step["started_at"]) == ("pending", 0, None)
    outbox = pg_admin.execute(
        "SELECT status,attempts FROM outbox WHERE approval_request_id=%s", (approval,)
    ).fetchone()
    assert outbox == {"status": "pending", "attempts": 0}


def test_future_oldest_work_does_not_block_later_ready_work(
    pg_admin,
    app_conn_factory,
    seed_tenants,
):
    scope, future, _ = stage(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        not_before=datetime.now(UTC) + timedelta(minutes=10),
    )
    _, ready, _ = stage(pg_admin, app_conn_factory, seed_tenants)
    claim = PostgresAggregateSagaService(app_conn_factory).claim_next(scope, worker_id="synthetic")
    assert claim is not None and claim.approval_request_id == ready
    [step] = steps(pg_admin, future)
    assert step["attempt_count"] == 0 and step["status"] == "pending"


def test_due_work_becomes_claimable_only_after_the_database_clock_reaches_its_start(
    pg_admin,
    app_conn_factory,
    seed_tenants,
):
    due = pg_admin.execute("SELECT clock_timestamp()+interval '10 seconds' AS at").fetchone()["at"]
    scope, approval, _ = stage(pg_admin, app_conn_factory, seed_tenants, not_before=due)
    service = PostgresAggregateSagaService(app_conn_factory)
    assert service.claim_next(scope, worker_id="synthetic-before") is None
    remaining = (due - datetime.now(UTC)).total_seconds()
    sleep(max(0, remaining) + 0.05)
    claim = service.claim_next(scope, worker_id="synthetic-after")
    assert claim is not None and claim.approval_request_id == approval


def test_a_prematurely_leased_generation_cannot_start_dispatch_with_a_fast_clock(
    pg_admin,
    app_conn_factory,
    seed_tenants,
):
    due = datetime.now(UTC) + timedelta(minutes=10)
    scope, approval, _ = stage(pg_admin, app_conn_factory, seed_tenants, not_before=due)
    # Operational fault injection only. Approval payload/start/deadline are unchanged.
    pg_admin.execute(
        "UPDATE outbox SET status='leased',lease_owner='synthetic',"
        "lease_expires_at=now()+interval '30 minutes' WHERE approval_request_id=%s",
        (approval,),
    )
    pg_admin.execute(
        "UPDATE approved_action_steps SET status='leased',attempt_count=1,"
        "lease_owner='synthetic',lease_expires_at=now()+interval '30 minutes' "
        "WHERE approval_request_id=%s",
        (approval,),
    )
    service = PostgresAggregateSagaService(app_conn_factory)
    [step] = steps(pg_admin, approval)
    claim = service._claim_dto(step)
    calls = []
    with pytest.raises(AggregateSagaConflict, match="start is not due"):
        service.confirm_dispatch(
            claim, scope, authorization_guard=calls.append, now=due + timedelta(seconds=5)
        )
    assert calls == []
    assert steps(pg_admin, approval)[0]["started_at"] is None


def test_cancel_can_win_before_an_approved_future_start(
    pg_admin,
    app_conn_factory,
    seed_tenants,
):
    scope, approval, _ = stage(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        not_before=datetime.now(UTC) + timedelta(minutes=10),
    )
    service = PostgresAggregateSagaService(app_conn_factory)
    assert service.request_cancel(approval, scope) is CancelOutcome.CONFIRMED
    assert service.claim_next(scope, worker_id="synthetic") is None
    assert steps(pg_admin, approval)[0]["status"] == "cancelled"


def test_old_envelopes_keep_null_start_and_immediate_claim_behavior(
    pg_admin,
    app_conn_factory,
    seed_tenants,
):
    scope, approval, _ = stage(pg_admin, app_conn_factory, seed_tenants)
    envelope = pg_admin.execute(
        "SELECT aggregate_steps FROM approval_requests WHERE id=%s", (approval,)
    ).fetchone()
    assert "not_before" not in envelope["aggregate_steps"][0]
    assert steps(pg_admin, approval)[0]["not_before"] is None
    assert PostgresAggregateSagaService(app_conn_factory).claim_next(scope, worker_id="synthetic")
