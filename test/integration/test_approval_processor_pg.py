import uuid

import pytest
from src.domain.entities.core import Actor
from src.infrastructure.kernel.approval_reader import (
    PostgresApprovalProcessor,
    PostgresApprovalStager,
)
from src.infrastructure.kernel.run_queue import PostgresRunQueue

from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))


def _actor(tenant_id=DB_TENANT_A, role="tenant") -> Actor:
    return Actor(id=str(uuid.uuid4()), role=role, tenant_id=tenant_id)


def _park(pg_admin, conn_factory, scope, run_id):
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status, capability) "
        "VALUES (%s, %s, 0, 'waiting_approval', 'mon03')",
        (run_id, DB_TENANT_A),
    )
    return PostgresApprovalStager(conn_factory)(
        run_id,
        scope,
        {
            "tool_name": "x",
            "category": "propose",
            "tier": "R2",
            "requester_actor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "auth_type": "platform_service_account",
            "caller_actor_id": "",
            "tool_call_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"tool:{run_id}")),
            "preview_ref": f"preview:{run_id}",
        },
    )


def _approval(pg_admin, run_id) -> str:
    return pg_admin.execute(
        "SELECT status FROM approval_requests WHERE run_id = %s", (run_id,)
    ).fetchone()["status"]


def _decision(pg_admin, run_id):
    return pg_admin.execute(
        "SELECT status, decided_by FROM approval_requests WHERE run_id = %s", (run_id,)
    ).fetchone()


def _run(pg_admin, run_id):
    return pg_admin.execute(
        "SELECT status, termination_reason FROM graph_runs WHERE run_id = %s", (run_id,)
    ).fetchone()


def test_approve_atomic_resuming_and_approved(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = str(uuid.uuid4())
    approval_id = _park(pg_admin, app_conn_factory, scope_a, run_id)
    approver = _actor()

    PostgresApprovalProcessor(app_conn_factory).approve(approval_id, scope_a, approver=approver)

    assert _approval(pg_admin, run_id) == "approved"
    assert str(_decision(pg_admin, run_id)["decided_by"]) == approver.id
    assert _run(pg_admin, run_id)["status"] == "resuming"
    assert len(PostgresRunQueue(app_conn_factory).claim_due("w", scope_a)) == 1


def test_reject_atomic_terminal_not_reclaimed(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = str(uuid.uuid4())
    approval_id = _park(pg_admin, app_conn_factory, scope_a, run_id)
    approver = _actor()

    PostgresApprovalProcessor(app_conn_factory).reject(approval_id, scope_a, approver=approver)

    assert _approval(pg_admin, run_id) == "rejected"
    assert str(_decision(pg_admin, run_id)["decided_by"]) == approver.id
    row = _run(pg_admin, run_id)
    assert row["status"] == "approval_rejected"
    assert row["termination_reason"] == "approval_rejected"
    assert PostgresRunQueue(app_conn_factory).claim_due("w", scope_a) == ()


def test_decision_guarded_against_non_waiting_run(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = str(uuid.uuid4())
    approval_id = _park(pg_admin, app_conn_factory, scope_a, run_id)
    pg_admin.execute("UPDATE graph_runs SET status = 'completed' WHERE run_id = %s", (run_id,))

    with pytest.raises(RuntimeError, match="waiting_approval"):
        PostgresApprovalProcessor(app_conn_factory).approve(
            approval_id, scope_a, approver=_actor()
        )

    assert _run(pg_admin, run_id)["status"] == "completed"
    assert _approval(pg_admin, run_id) == "pending"


def test_unauthorized_role_cannot_approve(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = str(uuid.uuid4())
    approval_id = _park(pg_admin, app_conn_factory, scope_a, run_id)

    with pytest.raises(PermissionError):
        PostgresApprovalProcessor(app_conn_factory).approve(
            approval_id, scope_a, approver=_actor(role="staff")
        )

    decision = _decision(pg_admin, run_id)
    assert decision["status"] == "pending"
    assert decision["decided_by"] is None
    assert _run(pg_admin, run_id)["status"] == "waiting_approval"


def test_store_manager_cannot_elevate_to_tenant_required_approval(
    _seed, pg_admin, app_conn_factory, scope_a
):
    run_id = str(uuid.uuid4())
    approval_id = _park(pg_admin, app_conn_factory, scope_a, run_id)

    with pytest.raises(PermissionError, match="denied"):
        PostgresApprovalProcessor(app_conn_factory).approve(
            approval_id, scope_a, approver=_actor(role="store_mgr")
        )

    assert _approval(pg_admin, run_id) == "pending"
    assert _run(pg_admin, run_id)["status"] == "waiting_approval"


def test_cross_tenant_actor_cannot_approve(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = str(uuid.uuid4())
    approval_id = _park(pg_admin, app_conn_factory, scope_a, run_id)

    with pytest.raises(PermissionError):
        PostgresApprovalProcessor(app_conn_factory).approve(
            approval_id,
            scope_a,
            approver=_actor("22222222-2222-2222-2222-222222222222"),
        )

    decision = _decision(pg_admin, run_id)
    assert decision["status"] == "pending"
    assert decision["decided_by"] is None
