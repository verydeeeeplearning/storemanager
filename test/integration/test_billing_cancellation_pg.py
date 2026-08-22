"""해지 — **그 상태로 가는 길이 있는가** (PLAN_54 C4 Phase 5).

## 무엇이 있었나 (실측 2026-08-23)

C4 Phase 4 가 다섯 정산 상태에 각각 다른 안내를 붙였다. 그런데 그중 둘은
**구조적으로 도달할 수 없었다.**

  · 상태기계는 완비돼 있다 — `_BILLING` 에 9개 전이(네 상태에서의 `CANCEL`,
    `ACTIVE →(PAYMENT_FAILED)→ PAST_DUE` 포함).
  · 그런데 `transition_billing` 의 **`src/infrastructure/` 호출자가 0건**이었다.
  · `billing_subscriptions.state` 를 쓰는 곳은 등록 경로 둘뿐이고, 둘 다
    `ACTIVE`·`DECLINED`·`PENDING` 만 쓴다.

즉 `PAST_DUE` 와 `CANCELLED` 는 **어떤 경로로도 만들어지지 않았다.** 이 레포가 반복해 겪은
*"읽는 곳 N, 쓰는 곳 0"* 이고, 이번에는 Phase 4 가 만든 문구가 **일어날 수 없는 상태**를
설명하고 있었다.

## 이 파일이 고정하는 것

해지는 **사용자 행동**이므로 지금 열 수 있다. 판정은 화면이 아니라 컬럼과 게이트로 한다 —
"해지했습니다" 라고 적어 놓고 기능이 계속 열려 있으면 그것이 가장 나쁜 형태다.

⚠️ 연체(`PAST_DUE`)는 여기서 열지 않는다. 그 전이를 일으키는 것은 **PG 의 정기청구
   실패**이고, PG 벤더는 B1(사람) 뒤다. 전이 자체는 도메인이 이미 갖고 있으므로 빠진 것은
   **방아쇠**다 — 그 공백은 아래 마지막 테스트가 등재한다.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.onboarding import BillingState
from src.domain.errors import PermissionDenied
from src.infrastructure.api.onboarding import (
    BillingAlreadyCancelled,
    BillingSubscriptionNotFound,
)

pytestmark = [pytest.mark.integration]

_OWNER = "66666666-6666-6666-6666-666666666666"
_STAFF = "77777777-7777-7777-7777-777777777777"


def _identity(tenant_id: str, actor_id: str = _OWNER, role: str = "owner") -> ProductIdentity:
    return ProductIdentity(tenant_id, actor_id, role)


def _seed_billing(pg_admin: Any, *, tenant_id: str, state: str, stores: int = 2) -> None:
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state,billable_stores,pg_customer_ref) "
        "VALUES (%s,%s,%s,%s,'pg-cus-1') "
        "ON CONFLICT (tenant_id) DO UPDATE SET state=EXCLUDED.state, "
        "billable_stores=EXCLUDED.billable_stores",
        (str(uuid4()), tenant_id, state, stores),
    )


def _state(pg_admin: Any, tenant_id: str) -> str:
    row = pg_admin.execute(
        "SELECT state FROM billing_subscriptions WHERE tenant_id=%s", (tenant_id,)
    ).fetchone()
    return str(row["state"]) if row else ""


def _service(app_conn_factory: Any, admin_conn_factory: Any):
    from src.infrastructure.api.onboarding import PostgresOnboardingService
    from src.infrastructure.drivers.onboarding_mock import (
        MockMapSearchAdapter,
        MockPaymentGatewayAdapter,
    )
    from src.infrastructure.onboarding_config import grace_policy_from_env

    return PostgresOnboardingService(
        app_conn_factory,
        billing_conn_factory=admin_conn_factory,
        payment_gateway=MockPaymentGatewayAdapter(),
        map_search=MockMapSearchAdapter(),
        grace_policy=grace_policy_from_env(),
        phone_pepper="local-dev-pepper-at-least-16-chars",
    )


def test_an_active_subscription_can_be_cancelled(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔴 이 경로가 없어서 `CANCELLED` 는 어떤 방법으로도 만들어지지 않았다."""

    tenant_id = seed_tenants["tenant_a"]
    _seed_billing(pg_admin, tenant_id=tenant_id, state=BillingState.ACTIVE)

    result = _service(app_conn_factory, admin_conn_factory).cancel_subscription(
        _identity(tenant_id)
    )

    assert result.state == BillingState.CANCELLED
    assert _state(pg_admin, tenant_id) == BillingState.CANCELLED


def test_cancelling_locks_the_paid_features(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 **판정은 화면이 아니라 게이트로.**

    "해지했습니다" 라고 적어 놓고 기능이 계속 열려 있는 것이 가장 나쁜 형태다 —
    점주는 안 낸다고 믿고 우리는 계속 열어 준다.
    """

    from src.domain.entities.onboarding import StoreOnboardingState
    from src.domain.services.feature_gate import evaluate_feature_access

    tenant_id = seed_tenants["tenant_a"]
    _seed_billing(pg_admin, tenant_id=tenant_id, state=BillingState.ACTIVE)

    def gate(billing_state: str):
        return evaluate_feature_access(
            feature="F05",
            tenant_id=tenant_id,
            store_tenant_id=tenant_id,
            store_onboarding_state=StoreOnboardingState.ACTIVE,
            billing_state=billing_state,
            # ⚠️ 게이트의 `role` 은 **계정 역할**(`AccountRole`)이지 멤버십 역할이 아니다.
            #    같은 이름의 두 어휘라, 섞어 넣으면 fail-closed 로 전 기능이 조용히 잠긴다.
            role="ADMIN",
        )

    # 🔒 양성 대조 — 해지 전에는 열려 있어야 아래 잠금이 의미를 갖는다.
    assert gate(BillingState.ACTIVE).allowed is True

    _service(app_conn_factory, admin_conn_factory).cancel_subscription(_identity(tenant_id))

    decision = gate(_state(pg_admin, tenant_id))
    assert decision.allowed is False
    assert decision.reason == "payment_required"


def test_cancelling_keeps_the_records(seed_tenants, pg_admin, app_conn_factory, admin_conn_factory):
    """🔒 **[P3] 잠금이지 삭제가 아니다.** 화면이 "기록은 보관됩니다" 라고 약속한다.

    구독 행도, 과금 대상 수도 지우지 않는다 — 다시 등록하면 이어서 쓸 수 있어야 한다.
    """

    tenant_id = seed_tenants["tenant_a"]
    _seed_billing(pg_admin, tenant_id=tenant_id, state=BillingState.ACTIVE, stores=7)

    _service(app_conn_factory, admin_conn_factory).cancel_subscription(_identity(tenant_id))

    row = pg_admin.execute(
        "SELECT billable_stores, pg_customer_ref FROM billing_subscriptions WHERE tenant_id=%s",
        (tenant_id,),
    ).fetchone()
    assert row is not None, "해지가 구독 행을 지웠다 — 그러면 재개가 신규 가입이 된다"
    assert row["billable_stores"] == 7
    assert row["pg_customer_ref"] == "pg-cus-1"


def test_cancelling_twice_is_a_distinct_signal_not_a_crash(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """⚠️ 두 번 누르는 것은 흔하다. 500 을 주면 사용자는 해지가 안 된 줄 안다.

    🔒 그리고 조용히 성공으로 접지도 않는다 — 그러면 "방금 해지됐다" 와 "이미 해지돼
       있었다" 가 같은 화면이 되고, 언제 끊겼는지 알 수 없다.
    """

    tenant_id = seed_tenants["tenant_a"]
    _seed_billing(pg_admin, tenant_id=tenant_id, state=BillingState.CANCELLED)

    with pytest.raises(BillingAlreadyCancelled):
        _service(app_conn_factory, admin_conn_factory).cancel_subscription(_identity(tenant_id))


def test_only_the_billing_owner_may_cancel(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    """🔒 정산은 **테넌트 단위**다 — 직원이 끊으면 전 매장이 잠긴다."""

    tenant_id = seed_tenants["tenant_a"]
    _seed_billing(pg_admin, tenant_id=tenant_id, state=BillingState.ACTIVE)

    with pytest.raises(PermissionDenied):
        _service(app_conn_factory, admin_conn_factory).cancel_subscription(
            _identity(tenant_id, _STAFF, "staff")
        )
    assert _state(pg_admin, tenant_id) == BillingState.ACTIVE


def test_cancelling_without_a_subscription_is_refused(
    seed_tenants, app_conn_factory, admin_conn_factory
):
    """구독이 없는데 해지가 성공하면 화면은 "해지됨" 을 보여 주고 실제로는 아무 일도 없다."""

    with pytest.raises(BillingSubscriptionNotFound):
        _service(app_conn_factory, admin_conn_factory).cancel_subscription(
            _identity(seed_tenants["tenant_b"])
        )


def test_the_overdue_trigger_is_still_missing_and_that_gap_is_registered() -> None:
    """⬜ **등재된 공백** — 연체는 여기서 열지 않는다.

    `ACTIVE →(PAYMENT_FAILED)→ PAST_DUE` 전이는 도메인이 이미 갖고 있다. 빠진 것은
    **방아쇠**이고, 그것은 PG 의 정기청구 실패 통지다 — PG 벤더는 B1(사람) 뒤다.

    🔒 문서가 아니라 단언으로 둔다. 청구 웹훅이 생기는 순간 이 검사가 빨개지고, 그때
       `PAST_DUE` 로 가는 경로가 실제로 잠그는지(위 게이트 테스트와 같은 방식으로)
       확인하는 것이 그 작업의 일부가 된다.
    """

    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "src" / "infrastructure"
    callers = {
        path.relative_to(root.parent.parent).as_posix()
        for path in root.rglob("*.py")
        if "PAYMENT_FAILED" in ast.unparse(ast.parse(path.read_text(encoding="utf-8")))
    }
    assert callers == set(), (
        f"`PAYMENT_FAILED` 를 적용하는 곳이 생겼다: {sorted(callers)}. 연체 경로가 열렸다면 "
        f"그것이 **실제로 잠그는지**와 **기록을 지우지 않는지**를 해지와 같은 방식으로 "
        f"확인하고 이 등재를 지워라."
    )
