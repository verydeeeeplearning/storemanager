"""도너 집행 접합부 ↔ 실 승인 저장소 (PLAN_45 C1).

`test_executor_seam.py`가 fake stager로 계약을 고정한다면, 여기서는 **실 PostgreSQL의
`PostgresApprovalStager`**에 붙여 봉투가 실제로 결속되는지 본다. fake만 통과하는 접합은
접합이 아니다.

가장 중요한 것: **한 run 안에서 payload를 바꿔치기할 수 없다.** 승인 행은 run당 1건
(`idempotency_key=approve:{run_id}`)이고, 재호출 시 불변 봉투가 다르면 `ApprovalStateConflict`다.
"""

from __future__ import annotations

import uuid

import pytest
from psycopg.rows import dict_row
from src.infrastructure.agents.executor_seam import (
    APPROVAL_RECEIPT_PREFIX,
    ApprovalBoundExecutor,
)
from src.infrastructure.kernel.approval_reader import (
    ApprovalStateConflict,
    PostgresApprovalDecisionReader,
    PostgresApprovalStager,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_run_context

pytestmark = [pytest.mark.integration]


def _seed_run(conn_factory, scope, run_id: str, store_id: str) -> None:
    with conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "INSERT INTO graph_runs(run_id, tenant_id, store_id, run_version, status) "
            "VALUES (%s, %s, %s, 0, 'created') ON CONFLICT (run_id) DO NOTHING",
            (run_id, scope.tenant_id, store_id),
        )


def _executor(conn_factory, scope, *, tenant_id: str, store_id: str, run_id: str):
    # make_run_context 는 남은 kwargs 를 make_identity 로 그대로 넘긴다.
    ctx = make_run_context(
        tenant_id=tenant_id,
        run_id=run_id,
        store_id=store_id,
        actor_id=str(uuid.uuid4()),
        actor_role="owner",
    )
    return ApprovalBoundExecutor(
        ctx=ctx, scope=scope, stage_approval=PostgresApprovalStager(conn_factory)
    )


def test_execute_stages_a_real_pending_approval_bound_to_its_payload(
    seed_tenants, app_conn_factory
):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    run_id = str(uuid.uuid4())
    _seed_run(app_conn_factory, scope, run_id, store_id)

    receipt = _executor(
        app_conn_factory, scope, tenant_id=tenant_id, store_id=store_id, run_id=run_id
    ).execute("donor-supplied-store", "공고 게시", "지원금 공고를 올린다")

    assert receipt.startswith(APPROVAL_RECEIPT_PREFIX)
    approval_id = receipt.removeprefix(APPROVAL_RECEIPT_PREFIX)

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT status, store_id, target_kind, action_risk_tier, required_role, "
                "payload_ref, outbox_job_type, outbox_idempotency_key "
                "FROM approval_requests WHERE id=%s",
                (approval_id,),
            )
            row = cur.fetchone()

    assert row is not None
    assert row["status"] == "pending"  # 승인 전 — 아무 효과도 없다
    assert str(row["store_id"]) == store_id  # 도너가 준 값이 아니라 frozen identity
    assert row["target_kind"] == "agent_execute"
    assert row["action_risk_tier"] == "R3"
    assert row["required_role"] == "store_mgr"
    assert row["payload_ref"].startswith("agent-execute:sha256:")
    assert row["outbox_job_type"] == "agent_execute"

    # 아직 승인 전이므로 런타임은 재개되지 않는다(INV-3: pending -> None).
    assert PostgresApprovalDecisionReader(app_conn_factory).decision_for_run(run_id, scope) is None


def test_same_payload_is_idempotent_and_creates_exactly_one_approval(
    seed_tenants, app_conn_factory
):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    run_id = str(uuid.uuid4())
    _seed_run(app_conn_factory, scope, run_id, store_id)
    executor = _executor(
        app_conn_factory, scope, tenant_id=tenant_id, store_id=store_id, run_id=run_id
    )

    first = executor.execute(None, "공고 게시", "내용")
    second = executor.execute(None, "공고 게시", "내용")

    assert first == second
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT count(*) AS n FROM approval_requests WHERE run_id=%s", (run_id,))
            count = cur.fetchone()["n"]
    assert count == 1


def test_changing_the_payload_after_staging_is_rejected(seed_tenants, app_conn_factory):
    """🔒 승인 대기 중 payload를 바꿔치기할 수 없다.

    승인 행은 run당 1건이다. 도너 에이전트가 같은 run에서 다른 내용으로 다시 집행을
    시도하면, 골격이 불변 봉투 불일치를 잡아 `ApprovalStateConflict`로 거부한다 —
    점주가 본 미리보기와 다른 것이 승인될 수 없다.
    """
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    run_id = str(uuid.uuid4())
    _seed_run(app_conn_factory, scope, run_id, store_id)
    executor = _executor(
        app_conn_factory, scope, tenant_id=tenant_id, store_id=store_id, run_id=run_id
    )

    executor.execute(None, "공고 게시", "원래 내용")

    with pytest.raises(ApprovalStateConflict, match="immutable envelope"):
        executor.execute(None, "공고 게시", "바꿔치기한 내용")

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        rows = conn.execute(
            "SELECT payload_ref FROM approval_requests WHERE run_id=%s", (run_id,)
        ).fetchall()
    assert len(rows) == 1  # 두 번째 시도가 행을 만들지 못했다
