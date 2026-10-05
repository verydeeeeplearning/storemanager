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
    PostgresApprovalStatusReader,
)
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_run_context

pytestmark = [pytest.mark.integration]


def _context(conn_factory, scope, *, tenant_id: str, store_id: str, run_id: str):
    caller = str(uuid.uuid4())
    ctx = make_run_context(
        tenant_id=tenant_id,
        run_id=run_id,
        store_id=store_id,
        actor_id=caller,
        actor_role="owner",
        caller_actor_id=caller,
    )
    PostgresRunStateStore(conn_factory).create(
        ctx.identity, ctx.policy, scope, capability=ctx.capability
    )
    return ctx


def _executor(conn_factory, scope, *, tenant_id: str, store_id: str, run_id: str):
    ctx = _context(conn_factory, scope, tenant_id=tenant_id, store_id=store_id, run_id=run_id)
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


# ─────────────────────────────────────────────────────────────────────────────
# 승인 왕복 — seam이 만든 봉투가 **점주가 실제로 누르는 경로**로 승인되는가
#
# 이 테스트가 없었다면 못 봤을 것: seam의 정산 분기를 "승인되면 enqueue한다"로 짰는데,
# 실제로는 `/v1/approvals`가 승인하는 그 트랜잭션에서 이미 enqueue가 끝나 있었다.
# 접합부는 **양쪽에 다 꽂아봐야** 검증된다.
# ─────────────────────────────────────────────────────────────────────────────


def _park_waiting(conn_factory, scope, run_id: str) -> None:
    """`_decide`는 waiting_approval run만 결정할 수 있다 — 승인 전 상태로 옮긴다."""
    with conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute("UPDATE graph_runs SET status='waiting_approval' WHERE run_id=%s", (run_id,))


@pytest.mark.security
def test_an_approved_execute_reports_the_outbox_job_the_owner_approved(
    seed_tenants, app_conn_factory
):
    """🚨 점주 승인 → 재개된 tool이 **이미 나간** job을 가리킨다 (enqueue를 또 하지 않는다).

    승인 시점에 `PostgresApprovalProcessor._decide`가 승인 CAS·outbox insert·graph_runs
    전이를 한 트랜잭션에서 끝낸다. 재개된 seam은 그 job을 조회할 뿐이다 — outbox 행은
    **정확히 1개**여야 한다.
    """
    from src.domain.entities.core import Actor
    from src.infrastructure.agents.executor_seam import OUTBOX_RECEIPT_PREFIX
    from src.infrastructure.kernel.approval_reader import (
        PostgresApprovalOutboxRef,
        PostgresApprovalProcessor,
    )

    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    run_id = str(uuid.uuid4())

    ctx = _context(app_conn_factory, scope, tenant_id=tenant_id, store_id=store_id, run_id=run_id)
    executor = ApprovalBoundExecutor(
        ctx=ctx,
        scope=scope,
        stage_approval=PostgresApprovalStager(app_conn_factory),
        approval_status=PostgresApprovalStatusReader(app_conn_factory),
        outbox_ref=PostgresApprovalOutboxRef(app_conn_factory),
    )

    pending = executor.execute(None, "공고 게시", "지원금 공고를 올린다")
    approval_id = pending.removeprefix(APPROVAL_RECEIPT_PREFIX)
    assert pending.startswith(APPROVAL_RECEIPT_PREFIX)

    # 점주가 검토함에서 승인한다 — 이 트랜잭션이 outbox job을 만든다.
    _park_waiting(app_conn_factory, scope, run_id)
    PostgresApprovalProcessor(app_conn_factory).approve(
        approval_id,
        scope,
        approver=Actor(id=str(uuid.uuid4()), role="tenant", tenant_id=tenant_id),
    )

    # 도너 HITL이 재개하며 tool을 다시 부른다 (실측: executor 1회).
    settled = executor.execute(None, "공고 게시", "지원금 공고를 올린다")

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT id, payload_ref FROM outbox WHERE approval_request_id=%s", (approval_id,)
            )
            jobs = cur.fetchall()

    assert len(jobs) == 1  # 재호출이 두 번째 job을 만들지 않았다
    assert settled == f"{OUTBOX_RECEIPT_PREFIX}{jobs[0]['id']}"
    assert jobs[0]["payload_ref"].startswith("agent-execute:sha256:")


@pytest.mark.security
def test_a_rejected_execute_is_refused_on_resume(seed_tenants, app_conn_factory):
    """🔒 점주가 거부하면 재개된 tool은 거부당한다 — 나가는 것이 없다."""
    from src.domain.entities.core import Actor
    from src.domain.errors import PermissionDenied
    from src.infrastructure.kernel.approval_reader import (
        PostgresApprovalOutboxRef,
        PostgresApprovalProcessor,
    )

    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    run_id = str(uuid.uuid4())

    ctx = _context(app_conn_factory, scope, tenant_id=tenant_id, store_id=store_id, run_id=run_id)
    executor = ApprovalBoundExecutor(
        ctx=ctx,
        scope=scope,
        stage_approval=PostgresApprovalStager(app_conn_factory),
        approval_status=PostgresApprovalStatusReader(app_conn_factory),
        outbox_ref=PostgresApprovalOutboxRef(app_conn_factory),
    )

    pending = executor.execute(None, "공고 게시", "내용")
    approval_id = pending.removeprefix(APPROVAL_RECEIPT_PREFIX)
    _park_waiting(app_conn_factory, scope, run_id)
    PostgresApprovalProcessor(app_conn_factory).reject(
        approval_id,
        scope,
        approver=Actor(id=str(uuid.uuid4()), role="tenant", tenant_id=tenant_id),
    )

    with pytest.raises(PermissionDenied, match="rejected"):
        executor.execute(None, "공고 게시", "내용")

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT count(*) AS n FROM outbox WHERE approval_request_id=%s", (approval_id,)
            )
            count = cur.fetchone()["n"]
    assert count == 0


@pytest.mark.security
def test_blank_historical_run_cannot_supply_new_agent_proposer_authority(
    seed_tenants, app_conn_factory
):
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    scope, run_id, caller = GucTenantScope(tenant_id), str(uuid.uuid4()), str(uuid.uuid4())
    # Explicit historical fixture: no frozen identity. Do not upgrade that row.
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status) "
            "VALUES (%s,%s,%s,0,'created')",
            (run_id, tenant_id, store_id),
        )
    ctx = make_run_context(
        tenant_id=tenant_id,
        run_id=run_id,
        store_id=store_id,
        actor_id=caller,
        actor_role="owner",
        caller_actor_id=caller,
    )
    executor = ApprovalBoundExecutor(
        ctx=ctx, scope=scope, stage_approval=PostgresApprovalStager(app_conn_factory)
    )
    with pytest.raises(ApprovalStateConflict, match="active frozen caller authority"):
        executor.execute(None, "공고 게시", "내용")
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        assert conn.execute("SELECT count(*) FROM approval_requests").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0
        assert (
            conn.execute(
                "SELECT runtime_identity FROM graph_runs WHERE run_id=%s", (run_id,)
            ).fetchone()[0]
            is None
        )
