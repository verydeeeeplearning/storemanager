"""PostgresApprovalProcessor — 원자적 승인/거부 (PLAN_38 F-D-4 deferrable ⑤·②).

승인 결정이 approval_requests.status + graph_runs 전이를 한 트랜잭션에서 처리해 RESUMING↔WAITING
바운스를 막고(⑤), 거부는 WAITING_APPROVAL→APPROVAL_REJECTED(허용 terminal)로 직접 종료해 재claim
0(②)임을 단언한다. DB 미가용 시 graceful skip.
"""

import uuid

import pytest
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


def _park(pg_admin, conn_factory, scope, run_id):
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status, capability) "
        "VALUES (%s, %s, 0, 'waiting_approval', 'mon03')",
        (run_id, DB_TENANT_A),
    )
    PostgresApprovalStager(conn_factory)(
        run_id, scope, {"tool_name": "x", "category": "propose", "tier": "R2"}
    )


def _approval(pg_admin, run_id) -> str:
    return pg_admin.execute(
        "SELECT status FROM approval_requests WHERE run_id = %s", (run_id,)
    ).fetchone()["status"]


def _run(pg_admin, run_id):
    return pg_admin.execute(
        "SELECT status, termination_reason FROM graph_runs WHERE run_id = %s", (run_id,)
    ).fetchone()


def test_approve_atomic_resuming_and_approved(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = str(uuid.uuid4())
    _park(pg_admin, app_conn_factory, scope_a, run_id)
    PostgresApprovalProcessor(app_conn_factory).approve(run_id, scope_a)
    assert _approval(pg_admin, run_id) == "approved"
    assert _run(pg_admin, run_id)["status"] == "resuming"  # claimable
    # 승인된 run은 재claim 가능(다음 tick이 durable resume)
    assert len(PostgresRunQueue(app_conn_factory).claim_due("w", scope_a)) == 1


def test_reject_atomic_terminal_not_reclaimed(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = str(uuid.uuid4())
    _park(pg_admin, app_conn_factory, scope_a, run_id)
    PostgresApprovalProcessor(app_conn_factory).reject(run_id, scope_a)
    assert _approval(pg_admin, run_id) == "rejected"
    row = _run(pg_admin, run_id)
    assert row["status"] == "approval_rejected"  # ② 허용 terminal 전이
    assert row["termination_reason"] == "approval_rejected"
    # 거부 run은 terminal → 재claim 0(starvation/바운스 없음)
    assert PostgresRunQueue(app_conn_factory).claim_due("w", scope_a) == ()


def test_decision_guarded_against_non_waiting_run(_seed, pg_admin, app_conn_factory, scope_a):
    # WAITING_APPROVAL이 아니면(completed 등) graph_runs 전이는 no-op(오전이 방지).
    run_id = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) "
        "VALUES (%s, %s, 0, 'completed')",
        (run_id, DB_TENANT_A),
    )
    PostgresApprovalProcessor(app_conn_factory).approve(run_id, scope_a)
    assert _run(pg_admin, run_id)["status"] == "completed"  # 미주차 → 전이 안 함
