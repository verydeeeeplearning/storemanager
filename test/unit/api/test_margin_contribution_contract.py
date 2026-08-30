"""공헌이익·손익분기가 **계약에 어떻게 실리는가** (PLAN_56 Phase 3 · 항목 3.2·3.4).

## 🔴 이 파일이 지키는 두 가지

1. **미입력은 0이 아니다.** 변동비를 안 넣은 줄은 새 필드가 전부 `None` 이고, 화면은
   그 칸을 **비운다.** 0원을 그리면 *"변동비가 없는 메뉴"* 라는 거짓이 된다.
2. **벽을 넘지 않고 고쳐 적는다(D3b).** `operating_profit` 금지는 그대로 살아 있고,
   손익분기는 **별도 이름으로 명시 허용**한다. 무엇을 주장해도 되는지가 산문이 아니라
   계약에 남아야, 화면을 옮길 때 같이 따라간다.

⚠️ **`payment_fees`·`delivery_fees` 는 `excluded_costs` 에서 빠지지 않는다**(PLAN_56 §0.5.1).
   결제 수수료율·배달 수수료율은 v1 범위 밖이므로, 그것들을 뺐다고 말하면 거짓이 된다.
"""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError
from src.domain.entities.contribution import BREAK_EVEN_BASIS, CONTRIBUTION_METRIC_SCOPE
from src.infrastructure.api.finance import (
    _EXCLUDED_COSTS,
    BreakEvenDTO,
    MarginContributionDTO,
    MarginLineDTO,
    MarginReadModelDTO,
    VariableCostBreakdownDTO,
)


def _line(**overrides: object) -> MarginLineDTO:
    base: dict[str, object] = {
        "menu_id": "m1",
        "name": "아메리카노",
        "units_sold": 40,
        "sell_price_krw": 4_500,
        "direct_ingredient_cost_per_unit_krw": 1_200,
        "sales_krw": 180_000,
        "direct_ingredient_cost_krw": 48_000,
        "direct_cost_margin_krw": 132_000,
        "direct_cost_margin_rate": 0.733333,
        "zone": "healthy",
        "cost_basis_kind": "menu_cost",
        "cost_input_ref": "menu_costs:m1",
        "sales_input_refs": ("sales:s1",),
    }
    return MarginLineDTO(**{**base, **overrides})  # type: ignore[arg-type]


def _read_model(**overrides: object) -> MarginReadModelDTO:
    base: dict[str, object] = {
        "store_id": "aaaaaaaa-1111-1111-1111-111111111111",
        "business_date": date(2026, 8, 25),
        "included_costs": ("direct_ingredient_cost",),
        "excluded_costs": _EXCLUDED_COSTS,
        "calculation_status": "complete",
        "totals_scope": "all_priced_sales",
        "lines": (_line(),),
        "total_sales_krw": 180_000,
        "total_direct_ingredient_cost_krw": 48_000,
        "total_direct_cost_margin_krw": 132_000,
        "direct_cost_margin_rate": 0.733333,
        "input_quality_score": 1.0,
        "input_completeness_ratio": 1.0,
        "missing_fields": (),
        "excluded_menu_ids": (),
        "accuracy_warnings": (),
        "forbidden_claims": ("operating_profit", "settlement_complete", "cash_reconciled"),
    }
    return MarginReadModelDTO(**{**base, **overrides})  # type: ignore[arg-type]


class TestLineCarriesContribution:
    def test_new_fields_are_none_when_nothing_was_entered(self) -> None:
        """🔴 **입력이 없으면 전부 `None`.** 0으로 채우면 화면이 없는 사실을 그린다."""
        line = _line()
        assert line.variable_cost_krw is None
        assert line.variable_cost_breakdown is None
        assert line.contribution_margin_krw is None
        assert line.contribution_margin_rate is None

    def test_carries_the_breakdown_when_it_was_entered(self) -> None:
        line = _line(
            variable_cost_krw=420,
            variable_cost_breakdown=VariableCostBreakdownDTO(
                packaging_krw=300, supplies_krw=120, other_krw=0
            ),
            contribution_margin_krw=115_200,
            contribution_margin_rate=0.64,
        )
        assert line.variable_cost_breakdown is not None
        assert line.variable_cost_breakdown.total_krw == 420
        assert line.contribution_margin_krw == 115_200

    def test_a_loss_making_menu_keeps_its_negative_contribution(self) -> None:
        """⚠️ 음수를 막지 않는다 — 팔수록 손해인 메뉴를 찾아 주는 것이 이 값의 일이다."""
        line = _line(contribution_margin_krw=-3_200, contribution_margin_rate=-0.16)
        assert line.contribution_margin_krw == -3_200

    def test_rejects_a_negative_variable_cost(self) -> None:
        """🔒 음수 변동비는 비용이 아니라 수익이다 — 계약이 마지막 방어선이다."""
        with pytest.raises(ValidationError):
            VariableCostBreakdownDTO(packaging_krw=-1, supplies_krw=0, other_krw=0)


class TestReadModelCarriesContribution:
    def test_contribution_block_is_absent_when_nothing_was_entered(self) -> None:
        """🔴 **구획 자체가 없다.** 0원 합계를 내면 *"변동비가 없다"* 가 되어 이익이 커 보인다."""
        assert _read_model().contribution is None

    def test_contribution_block_says_what_it_subtracted(self) -> None:
        """🔒 재료비만 뺀 숫자와 **같은 화면**에 나온다 — 스스로 다른 값임을 말해야 한다."""
        contribution = MarginContributionDTO(
            total_contribution_margin_krw=115_200,
            contribution_margin_rate=0.64,
            total_variable_cost_krw=16_800,
            covered_menu_count=1,
            total_menu_count=1,
            totals_scope="all_priced_sales",
            break_even=None,
        )
        model = _read_model(contribution=contribution)
        assert model.contribution is not None
        assert model.contribution.metric_scope == CONTRIBUTION_METRIC_SCOPE
        assert model.contribution.metric_scope != model.metric_scope

    def test_break_even_records_that_it_came_from_declared_fixed_costs(self) -> None:
        estimate = BreakEvenDTO(
            monthly_fixed_cost_krw=6_000_000,
            monthly_break_even_sales_krw=10_000_000,
            daily_break_even_sales_krw=400_000,
            operating_days_per_month=25,
        )
        assert estimate.basis == BREAK_EVEN_BASIS

    def test_partial_input_says_how_many_menus_it_covered(self) -> None:
        """⚠️ 합계 옆에 *"N개 중 M개"* 가 나와야 점주가 그 숫자를 얼마나 믿을지 안다."""
        contribution = MarginContributionDTO(
            total_contribution_margin_krw=115_200,
            contribution_margin_rate=0.64,
            total_variable_cost_krw=16_800,
            covered_menu_count=1,
            total_menu_count=4,
            totals_scope="included_lines_only",
            break_even=None,
        )
        assert contribution.uncovered_menu_count == 3


class TestClaimBoundary:
    def test_operating_profit_is_still_forbidden(self) -> None:
        """🔴 벽은 그대로다. 고정비를 **뺀 적이 없으므로** 영업이익이라 부를 수 없다."""
        assert "operating_profit" in _read_model().forbidden_claims

    def test_break_even_is_explicitly_allowed(self) -> None:
        """🔒 D3b — 넘는 것이 아니라 **고쳐 적는다.** 허용도 계약에 값으로 남는다."""
        assert "break_even_estimate_from_declared_fixed_costs" in _read_model().allowed_claims

    def test_the_allowed_claim_is_not_a_synonym_for_the_forbidden_one(self) -> None:
        """⚠️ 두 목록이 겹치면 어느 쪽이 이기는지 알 수 없다 — 겹치면 실패."""
        model = _read_model()
        assert not set(model.allowed_claims) & set(model.forbidden_claims)

    def test_payment_and_delivery_fees_stay_excluded(self) -> None:
        """⚠️ 수수료**율**은 v1 범위 밖이다(§0.5.1) — 뺐다고 말하면 거짓이 된다."""
        excluded = set(_read_model().excluded_costs)
        assert {"payment_fees", "delivery_fees"} <= excluded

    def test_variable_cost_moves_out_of_excluded_only_for_what_we_actually_subtract(
        self,
    ) -> None:
        """🔒 우리가 **실제로 뺀** 것만 `included_costs` 에 실린다."""
        contribution = MarginContributionDTO(
            total_contribution_margin_krw=115_200,
            contribution_margin_rate=0.64,
            total_variable_cost_krw=16_800,
            covered_menu_count=1,
            total_menu_count=1,
            totals_scope="all_priced_sales",
            break_even=None,
        )
        assert set(contribution.included_costs) == {
            "direct_ingredient_cost",
            "packaging",
            "supplies",
            "other_variable",
        }
