"""기능 5+ 게이트 — 2단 평가 (PLAN_47 1.5 · `21` §3.1 · D1·D10).

순수 도메인이다. I/O 없음, 외부 의존 없음 — 상태 값만 받아 판정한다.

## 무엇이 바뀌었나

D10으로 **1단(매장 잠금 해제)의 술어가 통째로 교체**됐다:

    이전: CLAIM_ACTIVE + GRANT_ACTIVE   (법적 권원 — 명의 증명·명의자 동의)
    이후: STORE_ACTIVE + PAYMENT_ACTIVE (매장 확정 + 결제)   ← D1

**2단(사용자 접근 · Role·위임)은 형태 그대로다.** 평가식의 구조가 아니라 1단이 묻는 질문만
바뀌었다 — 그래서 나중에 합류한 ADMIN·위임받은 매니저는 여전히 2단에서 접근을 얻는다.

## 정책값의 출처

기능 목록(P1)과 역할 권한(P5)은 **아직 확정 전**이다. `71` §C.4가 *"절차가 확정될 때까지
보수적 기본값으로 두고 구현한다"* 고 정했으므로 그 기본값을 여기 박는다:

- **P1** — Lite = F01~F04, 기능 5+ = F05~F10. **F09(사고 접수)는 결제와 무관하게 개방**
  (안전 관련이라 돈으로 막지 않는다).
- **P5** — ADMIN = 게이트 통과 시 전부, OPERATOR = **Lite 대응 기능의 실행 표면만**.

확정되면 **이 파일의 상수만** 바꾸면 된다. 판정 로직은 그대로다.

🔒 **fail-closed**: 모르는 기능·상태·역할은 잠근다. "모르면 통과"가 있으면 새 상태를
추가할 때마다 조용히 구멍이 난다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from src.domain.entities.onboarding import (
    BillingState,
    Entitlement,
    EntitlementState,
    StoreOnboardingState,
)
from src.domain.errors import CrossTenantAccess


class AccountRole(StrEnum):
    """`32` §3 의 계정 역할. 확정 전까지 2-role 로 시작한다 (P5 보수적 기본값).

    ⚠️ `src.domain.value_objects.enums.Role`(SPEC §5.4 RBAC — platform/tenant/store_mgr/
    staff/agent)과 **다른 축**이다. 같은 이름을 쓰면 다음 사람이 둘을 섞어 넣고, 이
    게이트는 fail-closed 라 전 기능이 조용히 잠긴다. 이름을 갈라 두는 것이 방어다.
    """

    ADMIN = "ADMIN"
    OPERATOR = "OPERATOR"


LITE_FEATURES: Final[frozenset[str]] = frozenset({"F01", "F02", "F03", "F04"})
"""결제 없이 열리는 기능 (P1 보수적 기본값). 유예기간이 성립하려면 이게 열려 있어야 한다."""

ALWAYS_OPEN_FEATURES: Final[frozenset[str]] = frozenset({"F09"})
"""🔒 결제·매장 상태와 무관하게 열리는 기능 — 사고 접수는 안전 관련이라 돈으로 막지 않는다.

단 **테넌트 경계는 넘지 않는다.** "항상 열림"은 *내 매장에 한해서*다.
"""

PAID_FEATURES: Final[frozenset[str]] = frozenset({"F05", "F06", "F07", "F08", "F10"})
"""결제 후 열리는 기능 (P1 보수적 기본값). F09 는 위에서 별도로 개방된다."""

_KNOWN_FEATURES: Final[frozenset[str]] = LITE_FEATURES | ALWAYS_OPEN_FEATURES | PAID_FEATURES

_OPERATOR_FEATURES: Final[frozenset[str]] = frozenset({"F02", "F03", "F04", "F09"})
"""P5 보수적 기본값 — `32` §3 이 명시한 목록 그대로다: *"배정된 매장의 일상 업무
(F02·F03·F04·F09 수행)"*.

🔒 **F01 은 빠진다.** Lite 이지만 `41` 이 `(owner)/today` — **점주** 브리핑으로 못박고
있다(F02·F03·F04·F09 는 `(staff)` 화면이다). "Lite = OPERATOR" 로 뭉치면 매니저가
점주의 결정 카드·승인 대기를 보게 된다.
"""


@dataclass(frozen=True)
class GateDecision:
    """판정 + 사유. 사유는 화면이 "왜 잠겼는지"를 말하는 근거다."""

    allowed: bool
    reason: str


_ALLOWED = GateDecision(True, "allowed")


def _blank(value: str | None) -> bool:
    return not (value or "").strip()


def evaluate_store_feature_access(
    *, feature: str, store_onboarding_state: str, billing_state: str
) -> GateDecision:
    """매장·결제 자격만 평가한다. 호출자가 역할·tenant/store 인가를 먼저 강제한다.

    API의 ProductIdentity 역할과 화면의 AccountRole은 다른 계약이다. 이 1단을
    공유하되 API의 기존 매니저·감사자 권한을 화면 역할로 다시 판정하지 않는다.
    """
    if feature not in _KNOWN_FEATURES:
        return GateDecision(False, "unknown_feature")
    if feature in ALWAYS_OPEN_FEATURES:
        return _ALLOWED
    if store_onboarding_state != StoreOnboardingState.ACTIVE:
        return GateDecision(False, "store_not_active")
    if feature in LITE_FEATURES:
        return _ALLOWED
    if billing_state != BillingState.ACTIVE:
        return GateDecision(False, "payment_required")
    return _ALLOWED


def evaluate_feature_access(
    *,
    feature: str,
    tenant_id: str,
    store_tenant_id: str,
    store_onboarding_state: str,
    billing_state: str,
    role: str,
) -> GateDecision:
    """기능 접근 판정. 순서가 곧 의미다 — 먼저 묻는 것이 먼저 잠근다.

    1. **모르는 것**은 잠근다(fail-closed).
    2. **테넌트 경계** — 남의 매장은 무엇으로도 열리지 않는다.
    3. **역할** — 이 사람이 이 기능에 닿을 수 있나(2단).
    4. **매장·결제** — 이 매장이 열려 있나(1단). `ALWAYS_OPEN_FEATURES` 는 여기서 면제된다.
    """
    if feature not in _KNOWN_FEATURES:
        return GateDecision(False, "unknown_feature")
    if role not in set(AccountRole):
        return GateDecision(False, "unknown_role")
    if _blank(tenant_id) or _blank(store_tenant_id):
        return GateDecision(False, "store_not_in_tenant")

    # 🔒 테넌트 경계가 먼저다. 이걸 뒤에 두면 "항상 열림" 기능이 교차 테넌트 구멍이 된다.
    if tenant_id != store_tenant_id:
        return GateDecision(False, "store_not_in_tenant")

    # 2단 — 사용자 접근(Role·위임). D10 이후에도 형태가 그대로인 층이다.
    if role == AccountRole.OPERATOR and feature not in _OPERATOR_FEATURES:
        return GateDecision(False, "role_not_allowed")

    return evaluate_store_feature_access(
        feature=feature,
        store_onboarding_state=store_onboarding_state,
        billing_state=billing_state,
    )


_LOCK_KIND: Final[dict[str, EntitlementState]] = {
    "payment_required": EntitlementState.LOCKED_PAYMENT,
    "store_not_active": EntitlementState.LOCKED_PENDING,
    "role_not_allowed": EntitlementState.LOCKED_POLICY,
    "unknown_feature": EntitlementState.LOCKED_POLICY,
    "unknown_role": EntitlementState.LOCKED_POLICY,
}
"""판정 사유 → 화면이 그릴 자물쇠. `store_not_in_tenant` 는 **의도적으로 없다**(아래)."""


def entitlements_for(
    *,
    tenant_id: str,
    store_tenant_id: str,
    store_onboarding_state: str,
    billing_state: str,
    role: str,
) -> tuple[Entitlement, ...]:
    """이 사용자가 이 매장에서 보는 **전 기능의 자물쇠 상태**.

    🔒 잠긴 기능을 목록에서 빼지 않는다(PLAN_47 1.5). 빼면 점주는 "없는 기능"으로
    이해하고, 해제 조건을 볼 기회 자체가 사라진다 — 그건 잠금이 아니라 은폐다.

    Raises:
        CrossTenantAccess: 남의 매장이면 **목록 자체를 만들지 않는다.** 전 기능을
            `LOCKED_*` 로 돌려주면 "그 매장이 존재한다"는 사실이 새고, 자물쇠 종류가
            그 매장의 결제 상태까지 알려준다.
    """
    if _blank(tenant_id) or _blank(store_tenant_id) or tenant_id != store_tenant_id:
        raise CrossTenantAccess("entitlements are only computed within the caller's tenant")

    entitlements = []
    for feature in sorted(_KNOWN_FEATURES):
        decision = evaluate_feature_access(
            feature=feature,
            tenant_id=tenant_id,
            store_tenant_id=store_tenant_id,
            store_onboarding_state=store_onboarding_state,
            billing_state=billing_state,
            role=role,
        )
        state = (
            EntitlementState.UNLOCKED
            if decision.allowed
            # 모르는 사유는 가장 닫힌 쪽으로 떨어진다 — 새 사유가 생겨도 열리지 않는다.
            else _LOCK_KIND.get(decision.reason, EntitlementState.LOCKED_POLICY)
        )
        entitlements.append(Entitlement(feature=feature, state=state))
    return tuple(entitlements)
