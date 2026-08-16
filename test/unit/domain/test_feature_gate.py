"""기능 5+ 게이트 — 무엇이 열고 무엇이 잠그는가 (PLAN_47 1.5 · `21` §3.1 · D1·D10).

D10으로 1단(매장 잠금 해제)의 술어가 통째로 바뀌었다:

    이전: CLAIM_ACTIVE + GRANT_ACTIVE   (법적 권원)
    이후: STORE_ACTIVE + PAYMENT_ACTIVE (매장 확정 + 결제)   ← D1

2단(사용자 접근 · Role·위임)은 **형태 그대로**다. 즉 이 게이트는 두 질문을 순서대로 묻는다:
**"이 매장이 열려 있나"** 그리고 **"이 사람이 이 기능에 닿을 수 있나"**.

## 🔒 이 파일이 지키는 것

- 결제가 없으면 **매장이 안 열린다** — D-day 게이트가 결제다(D1).
  여기가 뚫리면 유료 기능이 공짜가 된다.
- Lite 기능은 **결제와 무관하게** 열린다 — 유예기간의 존재 이유다.
  여기가 막히면 체험이 성립하지 않는다.
- F09(사고 접수)는 **항상 열린다** — `71` P1 권고. 안전 관련이라 결제로 막지 않는다.
- 다른 tenant의 매장은 **열리지 않는다** — 여기가 뚫리면 결제만으로 남의 매장이 열린다.
- 모르는 상태·모르는 기능은 **잠근다** — fail-closed. "모르면 통과"가 있으면
  새 상태를 추가할 때마다 조용히 구멍이 난다.

정책 기본값은 `71` P1·P5의 **보수적 기본값**이다(§C.4: 확정 전까지 이 값으로 구현한다).
"""

from __future__ import annotations

import pytest
from src.domain.entities.onboarding import (
    BillingState,
    EntitlementState,
    StoreOnboardingState,
)
from src.domain.errors import CrossTenantAccess
from src.domain.services.feature_gate import (
    ALWAYS_OPEN_FEATURES,
    LITE_FEATURES,
    PAID_FEATURES,
    AccountRole,
    GateDecision,
    entitlements_for,
    evaluate_feature_access,
)

_TENANT = "tenant-1"
_OTHER = "tenant-2"


def _access(
    *,
    feature: str = "F05",
    tenant: str = _TENANT,
    store_tenant: str = _TENANT,
    store_state: str = StoreOnboardingState.ACTIVE,
    billing: str = BillingState.ACTIVE,
    role: str = AccountRole.ADMIN,
) -> GateDecision:
    return evaluate_feature_access(
        feature=feature,
        tenant_id=tenant,
        store_tenant_id=store_tenant,
        store_onboarding_state=store_state,
        billing_state=billing,
        role=role,
    )


class TestPaidFeatures:
    def test_opens_when_the_store_is_active_and_billing_is_active(self) -> None:
        assert _access().allowed is True

    def test_stays_locked_without_payment(self) -> None:
        """🔒 D-day 게이트 본체. 여기가 뚫리면 유료 기능이 공짜가 된다."""
        for state in (
            BillingState.PENDING,
            BillingState.DECLINED,
            BillingState.PAST_DUE,
            BillingState.CANCELLED,
        ):
            decision = _access(billing=state)
            assert decision.allowed is False, state
            assert decision.reason == "payment_required"

    def test_stays_locked_while_the_store_is_still_a_draft(self) -> None:
        decision = _access(store_state=StoreOnboardingState.DRAFT)
        assert decision.allowed is False
        assert decision.reason == "store_not_active"


class TestLiteFeatures:
    def test_lite_features_open_without_payment(self) -> None:
        # 🔒 유예기간의 존재 이유다. 여기가 막히면 체험이 성립하지 않는다.
        for feature in LITE_FEATURES:
            decision = _access(feature=feature, billing=BillingState.PENDING)
            assert decision.allowed is True, feature

    def test_always_open_features_ignore_payment_and_store_state(self) -> None:
        # `71` P1: F09 접수는 안전 관련이라 결제로 막지 않는다.
        for feature in ALWAYS_OPEN_FEATURES:
            decision = _access(
                feature=feature,
                billing=BillingState.CANCELLED,
                store_state=StoreOnboardingState.DRAFT,
            )
            assert decision.allowed is True, feature


class TestTenantBoundary:
    def test_another_tenants_store_never_opens(self) -> None:
        """🔒 여기가 뚫리면 결제만으로 남의 매장이 열린다."""
        decision = _access(store_tenant=_OTHER)
        assert decision.allowed is False
        assert decision.reason == "store_not_in_tenant"

    def test_the_tenant_boundary_beats_an_always_open_feature(self) -> None:
        # 🔒 "항상 열림"은 **내 매장에 한해서**다. 이걸 놓치면 F09가 교차 테넌트 구멍이 된다.
        decision = _access(feature=next(iter(ALWAYS_OPEN_FEATURES)), store_tenant=_OTHER)
        assert decision.allowed is False
        assert decision.reason == "store_not_in_tenant"


class TestRoleLayer:
    def test_operator_cannot_reach_owner_only_features(self) -> None:
        decision = _access(feature="F05", role=AccountRole.OPERATOR)
        assert decision.allowed is False
        assert decision.reason == "role_not_allowed"

    @pytest.mark.parametrize("feature", ["F02", "F03", "F04", "F09"])
    def test_operator_reaches_exactly_the_staff_surfaces(self, feature: str) -> None:
        """`32` §3 이 명시한 목록 — *"배정된 매장의 일상 업무(F02·F03·F04·F09 수행)"*."""
        decision = _access(feature=feature, role=AccountRole.OPERATOR, billing=BillingState.PENDING)
        assert decision.allowed is True, feature

    def test_operator_does_not_get_the_owner_briefing(self) -> None:
        """🔒 F01 은 Lite 지만 `41` 이 `(owner)/today` — **점주** 화면으로 못박았다.

        "Lite = OPERATOR" 로 뭉치면 매니저가 점주의 결정 카드·승인 대기를 보게 된다.
        """
        decision = _access(feature="F01", role=AccountRole.OPERATOR)
        assert decision.allowed is False
        assert decision.reason == "role_not_allowed"


class TestFailClosed:
    def test_an_unknown_feature_is_locked(self) -> None:
        decision = _access(feature="F99")
        assert decision.allowed is False
        assert decision.reason == "unknown_feature"

    def test_an_unknown_state_is_locked_rather_than_ignored(self) -> None:
        assert _access(store_state="TOTALLY_DONE").allowed is False
        assert _access(billing="DEFINITELY_PAID").allowed is False

    def test_an_unknown_role_is_locked(self) -> None:
        assert _access(role="superuser").allowed is False

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_blank_identifiers_are_locked(self, blank: str) -> None:
        assert _access(tenant=blank, store_tenant=blank).allowed is False


class TestInventoryIsNotEmpty:
    """공허한 통과 방지 — 목록이 비면 위 테스트들이 아무것도 검사하지 않는다.

    위 테스트 다수가 `for feature in LITE_FEATURES:` 형태다. 목록이 비면 루프가 0회 돌고
    **통과한다**. 그러면 "Lite 가 열린다"도 "결제가 막는다"도 아무 근거가 없어진다.
    """

    def test_feature_inventories_are_populated(self) -> None:
        assert len(LITE_FEATURES) >= 4
        assert len(ALWAYS_OPEN_FEATURES) >= 1
        assert len(PAID_FEATURES) >= 1

    def test_the_three_buckets_do_not_overlap(self) -> None:
        """겹치면 판정이 순서에 의존한다 — 같은 기능이 두 규칙에 걸리면 안 된다."""
        assert not LITE_FEATURES & PAID_FEATURES
        assert not LITE_FEATURES & ALWAYS_OPEN_FEATURES
        assert not PAID_FEATURES & ALWAYS_OPEN_FEATURES


class TestEntitlements:
    """🔒 잠긴 기능도 **숨기지 않는다** — 자물쇠와 해제 조건을 함께 노출한다 (1.5)."""

    def _states(self, **kwargs: str) -> dict[str, EntitlementState]:
        defaults = {
            "tenant_id": _TENANT,
            "store_tenant_id": _TENANT,
            "store_onboarding_state": str(StoreOnboardingState.ACTIVE),
            "billing_state": str(BillingState.ACTIVE),
            "role": str(AccountRole.ADMIN),
        }
        return {
            entitlement.feature: entitlement.state
            for entitlement in entitlements_for(**{**defaults, **kwargs})  # type: ignore[arg-type]
        }

    def test_every_known_feature_appears_even_when_locked(self) -> None:
        # 목록에서 빼면 점주는 "없는 기능"으로 이해하고 해제 조건을 볼 기회가 사라진다.
        locked = self._states(billing_state=str(BillingState.PENDING))
        assert set(locked) == LITE_FEATURES | ALWAYS_OPEN_FEATURES | PAID_FEATURES

    def test_the_lock_says_which_key_opens_it(self) -> None:
        pending_payment = self._states(billing_state=str(BillingState.PENDING))
        assert pending_payment["F05"] is EntitlementState.LOCKED_PAYMENT
        assert pending_payment["F02"] is EntitlementState.UNLOCKED

        draft_store = self._states(store_onboarding_state=str(StoreOnboardingState.DRAFT))
        # 결제가 아니라 **사용자가 할 일**이 남은 상태다 — 다른 자물쇠여야 한다.
        assert draft_store["F05"] is EntitlementState.LOCKED_PENDING

        operator = self._states(role=str(AccountRole.OPERATOR))
        # 결제해도 안 열린다. 결제 안내를 띄우면 돈만 쓰고 안 열린다.
        assert operator["F05"] is EntitlementState.LOCKED_POLICY

    def test_all_three_lock_kinds_are_reachable(self) -> None:
        """공허한 통과 방지 — 전부 한 종류로 뭉개도 개별 검사는 통과할 수 있다."""
        observed = {
            self._states(billing_state=str(BillingState.PENDING))["F05"],
            self._states(store_onboarding_state=str(StoreOnboardingState.DRAFT))["F05"],
            self._states(role=str(AccountRole.OPERATOR))["F05"],
            self._states()["F05"],
        }
        assert observed == set(EntitlementState)

    def test_another_tenants_store_yields_no_list_at_all(self) -> None:
        """🔒 전 기능 LOCKED 로 돌려주면 그 매장의 **존재와 결제 상태**가 샌다."""
        with pytest.raises(CrossTenantAccess):
            self._states(store_tenant_id=_OTHER)

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_blank_identifiers_yield_no_list(self, blank: str) -> None:
        with pytest.raises(CrossTenantAccess):
            self._states(tenant_id=blank, store_tenant_id=blank)

    def test_an_unrecognised_reason_falls_to_the_most_closed_lock(self) -> None:
        """새 사유가 생겨도 열리지 않는다 — 매핑 누락이 개방으로 새면 안 된다."""
        unknown = self._states(role="superuser")
        assert set(unknown.values()) == {EntitlementState.LOCKED_POLICY}
