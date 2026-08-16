"""온보딩 모의 어댑터 (PLAN_47 1.3·1.7).

## 🔒 이 파일이 지키는 것 — 하나가 압도적으로 중요하다

**모의가 운영에서 조립되지 않는다.** 모의 PG 가 prod 에서 돌면 전원이 결제 없이 유료
기능을 쓰고, 그 사실은 청구가 안 나가는 것으로 **한참 뒤에** 드러난다. 모의 지도가
prod 에서 돌면 지어낸 좌표가 확정 매장에 박힌다.

나머지는 실 어댑터로 갈아탈 때 화면이 처음 발화하는 일을 막기 위한 것이다 — 모의가
성공만 돌려주면 "카드 거절 화면"이 존재하는지조차 알 수 없다.
"""

from __future__ import annotations

import pytest
from src.domain.interfaces.ports import (
    MapSearchPort,
    PaymentGatewayPort,
    PaymentOutcome,
)
from src.infrastructure.drivers.onboarding_mock import (
    MockAdapterInProduction,
    MockMapSearchAdapter,
    MockPaymentGatewayAdapter,
)

_DEV: dict[str, str] = {"APP_ENV": "dev"}


class TestProductionRefusal:
    @pytest.mark.parametrize("prod_value", ["prod", "production"])
    def test_neither_mock_assembles_in_production(self, prod_value: str) -> None:
        """🔒 `production` 별칭도 막는다 — 별칭 하나가 새면 가드가 통째로 꺼진다."""
        env = {"APP_ENV": prod_value}
        with pytest.raises(MockAdapterInProduction):
            MockMapSearchAdapter(env=env)
        with pytest.raises(MockAdapterInProduction):
            MockPaymentGatewayAdapter(env=env)

    def test_the_refusal_happens_at_assembly_not_at_first_call(self) -> None:
        """호출 시점이면 이미 "결제 가능한 서버"로 기동한 뒤다 — 첫 요청까지 아무도 모른다."""
        with pytest.raises(MockAdapterInProduction):
            MockPaymentGatewayAdapter(env={"APP_ENV": "prod"})

    def test_dev_still_assembles(self) -> None:
        """공허한 통과 방지 — 전부 거부하는 구현도 위 테스트들을 통과한다."""
        assert MockMapSearchAdapter(env=_DEV) is not None
        assert MockPaymentGatewayAdapter(env=_DEV) is not None


class TestPortConformance:
    def test_the_mocks_satisfy_the_port_protocols(self) -> None:
        assert isinstance(MockMapSearchAdapter(env=_DEV), MapSearchPort)
        assert isinstance(MockPaymentGatewayAdapter(env=_DEV), PaymentGatewayPort)


class TestMapSearch:
    def test_it_returns_several_candidates_not_one(self) -> None:
        """🔒 한 건만 주면 UI 가 확정으로 취급하기 쉬워지고, 후보 선택 화면이 실 어댑터에서
        처음 발화한다 — 가장 늦게 발견되는 종류의 버그다."""
        candidates = MockMapSearchAdapter(env=_DEV).search(query="서울 성동구 성수동")
        assert len(candidates) > 1

    def test_it_honours_the_limit(self) -> None:
        assert len(MockMapSearchAdapter(env=_DEV).search(query="성수동", limit=1)) == 1

    @pytest.mark.parametrize("empty", ["", "   "])
    def test_no_result_is_not_an_error(self, empty: str) -> None:
        # 신축·미등록 상가가 실제로 있다. 그때 사용자는 지도에서 직접 찍는다.
        assert MockMapSearchAdapter(env=_DEV).search(query=empty) == ()

    def test_candidates_carry_a_place_ref_to_persist(self) -> None:
        candidates = MockMapSearchAdapter(env=_DEV).search(query="성수동")
        assert all(candidate.place_ref for candidate in candidates)
        assert len({candidate.place_ref for candidate in candidates}) == len(candidates)


class TestPaymentGateway:
    def _register(self, token: str = "tok_ok") -> object:
        return MockPaymentGatewayAdapter(env=_DEV).register(
            tenant_id="t1", payment_method_token=token, plan_ref="plan_basic"
        )

    def test_a_successful_registration_opens_the_gate(self) -> None:
        result = self._register()
        assert result.outcome is PaymentOutcome.SUCCEEDED  # type: ignore[attr-defined]
        assert result.opens_the_gate is True  # type: ignore[attr-defined]

    def test_a_decline_is_distinguishable_from_an_outage(self) -> None:
        """🔒 둘을 같은 화면으로 처리하면 장애 중에 "카드를 확인하세요"를 띄운다."""
        declined = self._register("tok_decline_1")
        unavailable = self._register("tok_unavailable_1")
        assert declined.outcome is PaymentOutcome.DECLINED  # type: ignore[attr-defined]
        assert unavailable.outcome is PaymentOutcome.UNAVAILABLE  # type: ignore[attr-defined]

    def test_neither_failure_opens_the_gate(self) -> None:
        for token in ("tok_decline_1", "tok_unavailable_1"):
            assert self._register(token).opens_the_gate is False  # type: ignore[attr-defined]

    def test_an_outage_yields_no_customer_ref(self) -> None:
        # 🔒 장애인데 토큰이 서면 다음 청구가 불가능한 구독이 활성으로 남는다.
        assert self._register("tok_unavailable_1").customer_ref is None  # type: ignore[attr-defined]

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_missing_fields_do_not_silently_succeed(self, blank: str) -> None:
        adapter = MockPaymentGatewayAdapter(env=_DEV)
        for kwargs in (
            {"tenant_id": blank, "payment_method_token": "tok_ok", "plan_ref": "p"},
            {"tenant_id": "t1", "payment_method_token": blank, "plan_ref": "p"},
            {"tenant_id": "t1", "payment_method_token": "tok_ok", "plan_ref": blank},
        ):
            assert adapter.register(**kwargs).opens_the_gate is False  # type: ignore[arg-type]

    def test_cancel_refuses_a_blank_reference(self) -> None:
        adapter = MockPaymentGatewayAdapter(env=_DEV)
        assert adapter.cancel(tenant_id="t1", customer_ref="") is False
        assert adapter.cancel(tenant_id="t1", customer_ref="mock-cus-t1") is True
