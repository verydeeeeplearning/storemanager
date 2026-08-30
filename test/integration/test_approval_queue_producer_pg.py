"""승인 대기열 생산자가 **실 PG 에 행을 만드는가** (PLAN_54 C3 Phase 3·4).

🔴 `approval_requests` 는 운영에서 0행이었고 검토함은 언제나 비어 있었다. 조각은 전부
   있었지만 `src/` 어디에서도 이어지지 않았다 — `PostgresApprovalStager` 의 호출자는
   테스트뿐이었고 `ApprovalBoundExecutor` 는 조립되는 곳이 없었다.

🔒 **조립을 조립대로 검증한다.** `build_run_executor` 를 그대로 부른다 — 테스트가 stager 를
   직접 만들면 "생산자가 조립돼 있다" 가 아니라 "stager 가 동작한다" 를 재는 것이 되고,
   그 둘의 차이가 정확히 이 결함이었다(`[[seam-verification-both-sides]]`).
"""

from __future__ import annotations

import uuid

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.agents.executor_seam import APPROVAL_RECEIPT_PREFIX
from src.infrastructure.composition import build_run_executor
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]

_ACTION = "발주 확정"
_DETAIL = "수성점 우유 12L 발주를 확정합니다."


class _Ctx:
    """`ApprovalBoundExecutor` 가 쓰는 것만 들고 있는 최소 컨텍스트.

    ⚠️ executor 는 `ctx.identity` 에서 권위를 읽고 도너가 넘긴 `store_id` 는 버린다.
    """

    def __init__(self, run_id: str, actor_id: str, store_id: str | None) -> None:
        self.run_id = run_id
        self.identity = _Identity(run_id, actor_id, store_id)


class _Identity:
    def __init__(self, run_id: str, actor_id: str, store_id: str | None) -> None:
        self.run_id = run_id
        self.actor_id = actor_id
        self.store_id = store_id


def _seed_run(conn_factory, scope, run_id: str, store_id: str | None) -> None:
    with conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "INSERT INTO graph_runs(run_id, tenant_id, store_id, run_version, status) "
            "VALUES (%s, %s, %s, 0, 'created') ON CONFLICT (run_id) DO NOTHING",
            (run_id, scope.tenant_id, store_id),
        )


def _count(conn_factory, scope) -> int:
    with conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        row = conn.execute("SELECT count(*) FROM approval_requests").fetchone()
    return int(row[0])


def test_the_assembled_producer_creates_an_approval_row(seed_tenants, app_conn_factory):
    """🔴 0행이던 자리에 행이 생긴다 — 이것이 이 Phase 의 전부다."""

    tenant_id = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant_id)
    run_id = str(uuid.uuid4())
    actor_id = str(uuid.uuid4())
    _seed_run(app_conn_factory, scope, run_id, None)

    # 🔒 출발이 0 이어야 아래 단언이 "이번 호출이 만들었다" 를 뜻한다.
    assert _count(app_conn_factory, scope) == 0

    executor = build_run_executor(app_conn_factory)(_Ctx(run_id, actor_id, None), scope)
    receipt = executor.execute("무시되는-매장", _ACTION, _DETAIL)

    assert receipt.startswith(APPROVAL_RECEIPT_PREFIX), receipt
    assert _count(app_conn_factory, scope) == 1

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        row = conn.execute(
            "SELECT run_id::text, status, action_risk_tier, required_role, "
            "requester_actor_id::text, idempotency_key FROM approval_requests"
        ).fetchone()
    assert row is not None
    assert row[0] == run_id
    # 🔒 **아직 아무것도 나가지 않았다.** 대기 상태여야 점주의 결정이 의미를 갖는다.
    assert row[1] == "pending"
    assert row[2] == "R3"
    assert row[3] == "store_mgr"
    assert row[4] == actor_id
    # 멱등 열쇠는 run 단위다 — 같은 run 이 다시 stage 해도 한 행이다.
    assert row[5] == f"approve:{run_id}"


def test_staging_twice_stays_one_row(seed_tenants, app_conn_factory):
    """🔒 재개된 run 이 같은 도구를 다시 부른다 — 그때 승인이 둘로 늘면 안 된다."""

    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_id = str(uuid.uuid4())
    _seed_run(app_conn_factory, scope, run_id, None)
    executor = build_run_executor(app_conn_factory)(_Ctx(run_id, str(uuid.uuid4()), None), scope)

    first = executor.execute(None, _ACTION, _DETAIL)
    second = executor.execute(None, _ACTION, _DETAIL)

    assert first == second
    assert _count(app_conn_factory, scope) == 1


def test_a_rejected_approval_stops_the_action(seed_tenants, app_conn_factory):
    """🔴 거부는 **거부여야 한다.** 여기서 조용히 영수증을 돌려주면 모델은 나가지 않은
    행동을 나갔다고 믿는다."""

    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_id = str(uuid.uuid4())
    _seed_run(app_conn_factory, scope, run_id, None)
    executor = build_run_executor(app_conn_factory)(_Ctx(run_id, str(uuid.uuid4()), None), scope)
    executor.execute(None, _ACTION, _DETAIL)

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute("UPDATE approval_requests SET status='rejected'")

    with pytest.raises(PermissionDenied, match="rejected"):
        executor.execute(None, _ACTION, _DETAIL)


def test_an_approved_action_without_a_linked_outbox_job_fails_loudly(
    seed_tenants, app_conn_factory
):
    """🔒 승인은 났는데 결속된 outbox job 이 없다 — **있을 수 없는 상태**다.

    `_decide` 가 승인 CAS 와 outbox insert 를 한 트랜잭션에서 하므로 approved 면 job 이
    반드시 있다. 없는데 성공 영수증을 지어내면 모델은 나가지 않은 발송을 나갔다고 믿는다.
    """

    from src.infrastructure.agents.executor_seam import ApprovalSettlementBroken

    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_id = str(uuid.uuid4())
    _seed_run(app_conn_factory, scope, run_id, None)
    executor = build_run_executor(app_conn_factory)(_Ctx(run_id, str(uuid.uuid4()), None), scope)
    executor.execute(None, _ACTION, _DETAIL)

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute("UPDATE approval_requests SET status='approved'")

    with pytest.raises(ApprovalSettlementBroken):
        executor.execute(None, _ACTION, _DETAIL)


@pytest.mark.security
def test_the_row_lands_in_the_run_tenant_not_the_argument(seed_tenants, app_conn_factory):
    """🔒 도너가 넘긴 매장 인자는 **버린다** — 권위는 frozen identity 에서만 온다.

    인자를 믿으면 모델이 고른 문자열이 곧 승인 범위가 된다.
    """

    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_id = str(uuid.uuid4())
    _seed_run(app_conn_factory, scope, run_id, None)
    executor = build_run_executor(app_conn_factory)(_Ctx(run_id, str(uuid.uuid4()), None), scope)

    executor.execute(str(uuid.uuid4()), _ACTION, _DETAIL)

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        row = conn.execute("SELECT store_id FROM approval_requests").fetchone()
    assert row is not None
    # run 이 매장 없는 테넌트 범위였으므로 승인도 매장 없이 남는다.
    assert row[0] is None
