"""온보딩 엔티티와 상태머신 (PLAN_47 1.1 · `24` §4 · PLAN_48 [D10]).

순수 도메인. I/O 없음 — stdlib + `src.domain` 만.

## 전이는 여기 한 곳에 있다

`24` §4 구현 원칙 1: *"전이는 서버 단일 함수(`transition(entity, event)`)로 집중 —
**라우터에 분산 금지**."* 라우터마다 `if state == ...` 를 적으면 새 상태를 추가할 때
한 군데를 빠뜨리고, 그 한 군데가 곧 **결제 없이 열리는 경로**가 된다.

## 🔒 이 모듈이 지키는 세 가지 (`24` §4 원칙 3·4)

1. **모르는 (상태, 사건) 조합은 차단한다.** 자동 삭제·자동 이전·자동 승격 없음 [R7].
   표에 없으면 예외다 — "아무 일도 안 일어남"으로 흘리면 호출자가 성공으로 읽는다.
2. **`[구현 판단 필요]` 값은 enum 에 두되 어떤 전이도 목적지로 쓰지 않는다.**
   현재 `MATCH_MANUAL_REVIEW`[R9] · `STORE_FAILED_RETRYABLE`[R10] 둘이다.
   PoC 가 결론을 못 내면 기본값은 **존치**이므로 지우지 않고 도달 불가로 둔다.
3. **`PAYMENT_ACTIVE` 로 들어가는 문은 결제 성공 하나뿐이다.** 이게 D-day 게이트의
   실체다(D1) — 다른 사건이 여기로 들어오면 유료 기능이 공짜가 된다.

## 소멸한 것들 [D10]

`IDENTITY_*`(PASS) · `BIZ_VERIFY_*` · `PROOF_*` · `CONSENT_*` · `GRANT_*` ·
`CLAIM_*`(특히 `CLAIM_CONFLICT_HOLD`) 상태군이 전부 사라졌다. 인증을 하지 않으므로
증명할 것도, 동의받을 것도, 충돌할 희소 자원도 없다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from src.domain.errors import IllegalTransition, InvalidValue

# ---------------------------------------------------------------------------
# 상태
# ---------------------------------------------------------------------------


class StoreOnboardingState(StrEnum):
    """`stores.onboarding_state` (`0074`)."""

    DRAFT = "STORE_DRAFT"
    ACTIVE = "STORE_ACTIVE"
    FAILED_RETRYABLE = "STORE_FAILED_RETRYABLE"
    """[R10] 구현 판단 필요 — enum 에 존치하되 **어떤 전이도 여기로 오지 않는다**."""
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class MapState(StrEnum):
    """`stores.map_state` — 지도 매칭 진행 (`24` §4)."""

    PENDING = "MATCH_PENDING"
    SUGGESTED = "MATCH_SUGGESTED"
    CONFIRMED = "MATCH_CONFIRMED"
    MANUAL_REVIEW = "MATCH_MANUAL_REVIEW"
    """[R9] 구현 판단 필요 — enum 에 존치하되 **어떤 전이도 여기로 오지 않는다**."""


class BillingState(StrEnum):
    """`billing_subscriptions.state` (`0074`)."""

    PENDING = "PAYMENT_PENDING"
    ACTIVE = "PAYMENT_ACTIVE"
    DECLINED = "PAYMENT_DECLINED"
    PAST_DUE = "PAST_DUE"
    CANCELLED = "CANCELLED"


# ---------------------------------------------------------------------------
# 사건
# ---------------------------------------------------------------------------


class StoreEvent(StrEnum):
    CONFIRM = "CONFIRM_STORE"


class MapEvent(StrEnum):
    SUGGEST = "SUGGEST_CANDIDATES"
    REJECT = "REJECT_CANDIDATES"
    """사용자가 "이상 있음"을 고른 경우 — 후보를 갱신하며 SUGGESTED 에 **머무른다**."""
    CONFIRM = "CONFIRM_MATCH"


class BillingEvent(StrEnum):
    PAYMENT_SUCCEEDED = "PAYMENT_SUCCEEDED"
    PAYMENT_DECLINED = "PAYMENT_DECLINED"
    RETRY = "RETRY_PAYMENT"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    CANCEL = "CANCEL_SUBSCRIPTION"


# ---------------------------------------------------------------------------
# 전이표 — 여기 없는 조합은 전부 차단이다
# ---------------------------------------------------------------------------

_STORE: Final[dict[tuple[StoreOnboardingState, StoreEvent], StoreOnboardingState]] = {
    (StoreOnboardingState.DRAFT, StoreEvent.CONFIRM): StoreOnboardingState.ACTIVE,
}

_MAP: Final[dict[tuple[MapState, MapEvent], MapState]] = {
    (MapState.PENDING, MapEvent.SUGGEST): MapState.SUGGESTED,
    (MapState.SUGGESTED, MapEvent.SUGGEST): MapState.SUGGESTED,
    (MapState.SUGGESTED, MapEvent.REJECT): MapState.SUGGESTED,
    (MapState.SUGGESTED, MapEvent.CONFIRM): MapState.CONFIRMED,
}

_BILLING: Final[dict[tuple[BillingState, BillingEvent], BillingState]] = {
    # 🔒 ACTIVE 로 들어오는 문은 결제 성공 둘뿐이다 (신규 · 연체 회복).
    (BillingState.PENDING, BillingEvent.PAYMENT_SUCCEEDED): BillingState.ACTIVE,
    (BillingState.PAST_DUE, BillingEvent.PAYMENT_SUCCEEDED): BillingState.ACTIVE,
    (BillingState.PENDING, BillingEvent.PAYMENT_DECLINED): BillingState.DECLINED,
    (BillingState.DECLINED, BillingEvent.RETRY): BillingState.PENDING,
    (BillingState.ACTIVE, BillingEvent.PAYMENT_FAILED): BillingState.PAST_DUE,
    (BillingState.ACTIVE, BillingEvent.CANCEL): BillingState.CANCELLED,
    (BillingState.PAST_DUE, BillingEvent.CANCEL): BillingState.CANCELLED,
    (BillingState.DECLINED, BillingEvent.CANCEL): BillingState.CANCELLED,
    (BillingState.PENDING, BillingEvent.CANCEL): BillingState.CANCELLED,
    # 🔒 CANCELLED 는 종단이다. 되살리려면 새 구독을 만든다 — 해지가 조용히 풀리면 안 된다.
}

TRANSITION_TABLES: Final = (_STORE, _MAP, _BILLING)
"""센서가 훑는 표 목록. 표를 추가하고 여기 넣지 않으면 도달불가 검사가 조용히 새 표를 놓친다."""

UNREACHABLE_BY_DESIGN: Final[frozenset[str]] = frozenset(
    {StoreOnboardingState.FAILED_RETRYABLE, MapState.MANUAL_REVIEW}
)
"""[R9]·[R10] — enum 에 있으나 **의도적으로 도달 불가**. PoC 결론 전까지 존치한다."""


def _apply(table: dict, state: object, event: object, label: str) -> object:
    try:
        return table[(state, event)]
    except KeyError:
        # 🔒 표에 없으면 차단이다. "변화 없음"으로 돌려주면 호출자가 성공으로 읽는다.
        raise IllegalTransition(f"{label}: {state} cannot handle {event}") from None


def transition_store(state: StoreOnboardingState, event: StoreEvent) -> StoreOnboardingState:
    return _apply(_STORE, state, event, "store")  # type: ignore[return-value]


def transition_map(state: MapState, event: MapEvent) -> MapState:
    return _apply(_MAP, state, event, "map")  # type: ignore[return-value]


def transition_billing(state: BillingState, event: BillingEvent) -> BillingState:
    return _apply(_BILLING, state, event, "billing")  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# 엔티티
# ---------------------------------------------------------------------------


class EntitlementState(StrEnum):
    """화면이 보여줄 자물쇠 종류 (PLAN_47 1.5).

    🔒 잠긴 기능도 **숨기지 않는다.** 숨기면 점주는 "없는 기능"으로 이해하고, 그러면
    해제 조건을 볼 기회 자체가 사라진다. 자물쇠와 **해제 방법**을 함께 보여준다.
    """

    UNLOCKED = "UNLOCKED"
    LOCKED_PAYMENT = "LOCKED_PAYMENT"
    """결제하면 열린다."""
    LOCKED_PENDING = "LOCKED_PENDING"
    """매장 확정이 끝나면 열린다 — 사용자가 할 일이 남았다."""
    LOCKED_POLICY = "LOCKED_POLICY"
    """권한 밖이다 — 결제해도 안 열린다. 관리자에게 요청해야 한다."""


@dataclass(frozen=True)
class Entitlement:
    """기능 하나에 대한 판정 결과. 화면이 그대로 그린다."""

    feature: str
    state: EntitlementState

    def __post_init__(self) -> None:
        if not self.feature.strip():
            raise InvalidValue("entitlement feature must not be blank")

    @property
    def unlocked(self) -> bool:
        return self.state is EntitlementState.UNLOCKED
