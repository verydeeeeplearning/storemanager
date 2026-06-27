"""PostgresApprovalDecisionReader PG — approval_requests tri-state (PLAN_38 F-D-3 6.1, INV-3).

State Plane PG. DB 미가용 시 skip(STOREOS_REQUIRE_PG=1이면 fail).
"""

import uuid

import pytest
from src.infrastructure.kernel.approval_reader import PostgresApprovalDecisionReader
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]


def _insert_approval(conn_factory, scope, run_id, status, *, idem):
    with conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) "
            "VALUES (%s, %s, 0, 'created') ON CONFLICT (run_id) DO NOTHING",
            (run_id, scope.tenant_id),
        )
        conn.execute(
            "INSERT INTO approval_requests(id, tenant_id, run_id, tool_call_id, "
            "requester_actor_id, required_role, action_risk_tier, target_kind, target_id, "
            "action_hash, preview_hash, idempotency_key, status) "
            "VALUES (gen_random_uuid(), %s, %s, gen_random_uuid(), gen_random_uuid(), "
            "'tenant', 'R2', 'manual', %s, %s, 'ph', %s, %s)",
            (scope.tenant_id, run_id, f"t:{idem}", f"ah:{idem}", idem, status),
        )


def test_no_row_is_none_then_approved_is_yes(seed_tenants, app_conn_factory):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    reader = PostgresApprovalDecisionReader(app_conn_factory)
    run_id = str(uuid.uuid4())

    assert reader.decision_for_run(run_id, scope) is None  # 승인행 없음 → 미결
    _insert_approval(app_conn_factory, scope, run_id, "approved", idem=f"{run_id}:1")
    assert reader.decision_for_run(run_id, scope) == "yes"


def test_rejected_maps_to_no(seed_tenants, app_conn_factory):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    reader = PostgresApprovalDecisionReader(app_conn_factory)
    run_id = str(uuid.uuid4())
    _insert_approval(app_conn_factory, scope, run_id, "rejected", idem=f"{run_id}:1")
    assert reader.decision_for_run(run_id, scope) == "no"


def test_pending_is_none(seed_tenants, app_conn_factory):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    reader = PostgresApprovalDecisionReader(app_conn_factory)
    run_id = str(uuid.uuid4())
    _insert_approval(app_conn_factory, scope, run_id, "pending", idem=f"{run_id}:1")
    assert reader.decision_for_run(run_id, scope) is None
