"""온보딩 모의 어댑터 — 지도 · 결제 PG (PLAN_47 1.3·1.7).

계획서가 **모의 먼저**를 명시했다: *"모의 어댑터 먼저"*(1.3), *"모의 PG로 M1을 완성하고
벤더 전환은 설정 교체로 흡수한다"*(1.7). 실 벤더는 B1(요금·PG 선정, 사람) 뒤다.

## 🔒 모의의 진짜 위험은 "틀린 값"이 아니라 "운영에서 켜짐"이다

- 모의 PG 가 운영에서 돌면 **전원이 결제 없이 유료 기능을 쓴다**. D-day 게이트가
  통째로 무의미해지고, 그 사실은 청구가 안 나가는 것으로 **한참 뒤에** 드러난다.
- 모의 지도가 운영에서 돌면 **지어낸 좌표가 확정 매장에 박힌다**. 점주는 자기 매장이
  거기 있다고 믿는다.

그래서 두 어댑터 모두 **생성 시점에** `APP_ENV=prod` 를 거부한다. 호출 시점이 아니라
생성 시점인 이유는, 조립이 성공해 버리면 그 프로세스는 이미 "결제 가능한 서버"로
기동한 뒤이기 때문이다 — 첫 결제 요청이 올 때까지 아무도 모른다.

`pos_sales.py` 의 선례와 같은 원칙이다: *"확정 전에는 fake 를 위장하지 않는다."*
차이는 여기서는 모의가 **계획상 승인된 단계**라는 것뿐이고, 그래서 경계를 env 로 친다.
"""

from __future__ import annotations

from collections.abc import Mapping

from src.domain.interfaces.ports.onboarding import (
    MapCandidate,
    PaymentOutcome,
    PaymentRegistration,
    PaymentSetup,
)
from src.infrastructure.app_env import is_prod

_DECLINE_TOKEN_PREFIX = "tok_decline"
_UNAVAILABLE_TOKEN_PREFIX = "tok_unavailable"


class MockAdapterInProduction(RuntimeError):
    """🔒 모의 어댑터가 운영에서 조립되려 했다. 기동을 막는다."""


def _refuse_in_prod(what: str, env: Mapping[str, str] | None) -> None:
    if is_prod(env):
        raise MockAdapterInProduction(
            f"{what} is a mock adapter and must not run with APP_ENV=prod"
        )


class MockMapSearchAdapter:
    """`MapSearchPort` 모의 — 질의를 그대로 반영한 후보를 만든다.

    🔒 **여러 건**을 돌려준다. 한 건만 주면 UI 가 "확정"으로 취급하기 쉬워지고, 그러면
    실 어댑터로 바꿨을 때 후보 선택 화면이 처음 발화한다 — 가장 늦게 발견되는 종류의 버그다.
    """

    def __init__(self, *, env: Mapping[str, str] | None = None) -> None:
        _refuse_in_prod("MockMapSearchAdapter", env)

    def search(self, *, query: str, limit: int = 5) -> tuple[MapCandidate, ...]:
        cleaned = query.strip()
        if not cleaned or limit <= 0:
            # 0건은 오류가 아니다 — 신축·미등록 상가가 실제로 있다(포트 docstring).
            return ()
        return tuple(
            MapCandidate(
                place_ref=f"mock-place-{index}",
                name=f"{cleaned} 후보 {index + 1}",
                address=cleaned,
                latitude=None,
                longitude=None,
            )
            for index in range(min(limit, 3))
        )


class MockPaymentGatewayAdapter:
    """`PaymentGatewayPort` 모의 — 토큰 접두사로 결과를 고른다.

    거절·장애를 **호출자가 재현할 수 있어야** 두 경로가 화면까지 이어졌는지 확인할 수
    있다. 성공만 돌려주는 모의는 "카드 거절 화면"이 존재하는지조차 알려주지 않는다.
    """

    def __init__(self, *, env: Mapping[str, str] | None = None) -> None:
        _refuse_in_prod("MockPaymentGatewayAdapter", env)
        self._cancelled: set[str] = set()

    def setup(self, *, tenant_id: str) -> PaymentSetup:
        """모의 벤더 — 화면은 `vendor == "mock"` 을 보고 개발용 모의 결제 버튼만 그린다."""
        cleaned = tenant_id.strip()
        if not cleaned:
            raise ValueError("payment setup requires a tenant id")
        return PaymentSetup(vendor="mock", customer_key=f"mock-cus-{cleaned}")

    def register(
        self, *, tenant_id: str, payment_method_token: str, plan_ref: str
    ) -> PaymentRegistration:
        if payment_method_token.startswith(_UNAVAILABLE_TOKEN_PREFIX):
            # 🔒 customer_ref 를 주지 않는다 — 장애인데 토큰이 서면 게이트가 열린다.
            return PaymentRegistration(outcome=PaymentOutcome.UNAVAILABLE)
        if payment_method_token.startswith(_DECLINE_TOKEN_PREFIX):
            return PaymentRegistration(
                outcome=PaymentOutcome.DECLINED, decline_reason="mock_declined"
            )
        if not tenant_id.strip() or not payment_method_token.strip() or not plan_ref.strip():
            return PaymentRegistration(
                outcome=PaymentOutcome.DECLINED, decline_reason="missing_field"
            )
        return PaymentRegistration(
            outcome=PaymentOutcome.SUCCEEDED,
            customer_ref=f"mock-cus-{tenant_id}",
        )

    def register_method(self, *, tenant_id: str, payment_method_token: str) -> PaymentRegistration:
        """결제수단만 등록. 🔒 플랜을 요구하지 않는다 — 구독을 만드는 연산이 아니다."""
        if payment_method_token.startswith(_UNAVAILABLE_TOKEN_PREFIX):
            return PaymentRegistration(outcome=PaymentOutcome.UNAVAILABLE)
        if payment_method_token.startswith(_DECLINE_TOKEN_PREFIX):
            return PaymentRegistration(
                outcome=PaymentOutcome.DECLINED, decline_reason="mock_declined"
            )
        if not tenant_id.strip() or not payment_method_token.strip():
            return PaymentRegistration(
                outcome=PaymentOutcome.DECLINED, decline_reason="missing_field"
            )
        return PaymentRegistration(
            outcome=PaymentOutcome.SUCCEEDED, customer_ref=f"mock-cus-{tenant_id}"
        )

    def cancel(self, *, tenant_id: str, customer_ref: str) -> bool:
        if not customer_ref.strip():
            return False
        self._cancelled.add(customer_ref)
        return True
