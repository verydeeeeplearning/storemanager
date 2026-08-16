"""온보딩 외부 경계 계약 — 지도 검색 · 결제 PG (PLAN_47 1.3 · PLAN_48 [D1]·[D3]).

[D10] 으로 `IdentityVerificationPort`(PASS) · `BusinessRegistryPort`(국세청) · `OcrPort`
셋이 **소멸했다.** 진위확인을 하지 않으므로 확인할 대상이 없다. 남은 외부 경계는 둘뿐이다.

## 🔒 결제 포트가 특별한 이유

결제가 **D-day 단일 관문**이다(D1). 즉 PG 장애 = 신규 가입 중단이다(`01` R-E). 그래서
이 포트는 성공/실패를 boolean 으로 뭉개지 않는다 — *"카드가 거절됐다"* 와 *"PG 에 못
닿았다"* 는 **다른 사건**이다. 앞은 사용자가 카드를 바꿔야 하고, 뒤는 사용자가 할 수 있는
일이 없다. 둘을 같은 화면으로 처리하면 장애 중에 점주에게 "카드를 확인하세요"를 띄운다.

## 🔒 지도 포트가 후보를 **여럿** 돌려주는 이유

한 건만 돌려주면 그게 곧 확정이 된다. [D3]·`24` §4 는 *"확정 전이는 사용자 액션으로만
발생"* 하도록 정했다 — 서버는 후보를 제시할 뿐 고르지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class MapCandidate:
    """지도 검색 후보 하나. `map_place_ref` 가 확정 시 `stores` 에 적히는 값이다."""

    place_ref: str
    name: str
    address: str
    latitude: float | None = None
    longitude: float | None = None


@runtime_checkable
class MapSearchPort(Protocol):
    """자기신고 주소 → 지도 후보 (`24` §5: Ready 직후 서버가 1회 자동 실행).

    🔒 **고르지 않는다.** 후보를 돌려줄 뿐이고 선택은 사용자 액션이다 [D3].
    0건이어도 오류가 아니다 — 신축·미등록 상가가 실제로 있다. 그때 사용자는 지도
    오버레이에서 직접 찍는다.
    """

    def search(self, *, query: str, limit: int = 5) -> tuple[MapCandidate, ...]: ...


class PaymentOutcome(StrEnum):
    """결제 시도 결과. 🔒 boolean 으로 뭉개면 장애와 거절이 같은 화면이 된다."""

    SUCCEEDED = "SUCCEEDED"
    DECLINED = "DECLINED"
    """카드가 거절됐다 — **사용자가** 카드를 바꾸면 된다."""
    UNAVAILABLE = "UNAVAILABLE"
    """PG 에 닿지 못했다 — 사용자가 할 수 있는 일이 없다. 재시도는 우리 몫이다."""


@dataclass(frozen=True)
class PaymentRegistration:
    """결제수단 등록 결과.

    🔒 `customer_ref` 는 **PG 토큰**이다. 카드 원문은 서버에 오지 않는다(`0074` 주석).
    """

    outcome: PaymentOutcome
    customer_ref: str | None = None
    decline_reason: str | None = None

    @property
    def opens_the_gate(self) -> bool:
        """이 결과로 `PAYMENT_ACTIVE` 로 갈 수 있는가.

        🔒 성공이면서 토큰이 없으면 **열지 않는다.** 토큰 없이 활성화하면 다음 청구가
        불가능한 구독이 서고, 그건 무료 계정을 유료로 표시하는 것과 같다.
        """
        return self.outcome is PaymentOutcome.SUCCEEDED and bool(self.customer_ref)


@runtime_checkable
class PaymentGatewayPort(Protocol):
    """D-day 관문 [D1]. 모의 어댑터로 M1 을 완성하고 벤더 전환은 설정 교체로 흡수한다.

    요금·플랜 **수치**는 이 계약에 없다 — B1(사람) 소관이다. `plan_ref` 로 참조만 한다.
    """

    def register(
        self, *, tenant_id: str, payment_method_token: str, plan_ref: str
    ) -> PaymentRegistration: ...

    def cancel(self, *, tenant_id: str, customer_ref: str) -> bool: ...
