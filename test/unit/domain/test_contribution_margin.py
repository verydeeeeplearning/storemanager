"""공헌이익 · 손익분기 값객체 불변식 (PLAN_56 Phase 3).

## 🔴 왜 필요한가

지금 F05 는 **재료비 하나만** 뺀다(`sales_minus_direct_ingredient_cost`). 그런데 커피
한 잔에는 컵·뚜껑·홀더·시럽 펌프가 같이 나간다 — 그것들을 안 세면 마진이 실제보다
높게 보이고, 점주가 그 숫자로 가격을 정하면 손해를 본다.

## 🔒 이 파일이 지키는 세 가지

1. **미입력은 0 이 아니다.** 변동비를 안 넣은 메뉴에 0 을 채우면 *"변동비가 없다"* 는
   거짓이 된다. 계산을 **거부**하고 그 사실을 밖으로 알린다.
2. **적자는 허용한다.** 공헌이익이 음수인 메뉴는 실재한다 — 그것이 바로 이 화면이
   찾아 주려는 것이다. 음수를 막으면 결함을 감추는 셈이다.
3. **입력 실수는 막는다.** 부자재·포장·기타의 **합이 판매가를 넘으면** 거의 확실히
   자릿수 실수다(4,500원짜리 커피의 컵이 5,000원일 수 없다). 이것과 2번은 다른
   질문이다 — 2번은 *재료비까지 더한 뒤*의 이야기다.
"""

from __future__ import annotations

import pytest
from src.domain.entities.contribution import TotalsScope, VariableCost
from src.domain.entities.margin import LossZone, MenuMargin
from src.domain.services.contribution_calc import (
    break_even,
    compute_contribution_line,
    contribution_totals,
)


def _variable(packaging: int = 300, supplies: int = 120, other: int = 0) -> VariableCost:
    return VariableCost(packaging_krw=packaging, supplies_krw=supplies, other_krw=other)


class TestVariableCost:
    def test_sums_the_three_items(self) -> None:
        assert _variable(300, 120, 50).total_krw == 470

    @pytest.mark.parametrize("field", ["packaging_krw", "supplies_krw", "other_krw"])
    def test_rejects_negative_amounts(self, field: str) -> None:
        """🔒 음수 변동비는 **비용이 아니라 수익**이다 — 그런 입력은 실수다."""
        with pytest.raises(ValueError, match="0 이상"):
            VariableCost(**{**dict(packaging_krw=0, supplies_krw=0, other_krw=0), field: -1})


class TestContributionLine:
    def test_contribution_is_price_minus_every_variable_cost(self) -> None:
        """공헌이익 = 판매가 − (재료비 + 부자재 + 포장 + 기타). 재료비도 변동비다."""
        line = compute_contribution_line(
            menu_id="m1",
            sell_price_krw=4_500,
            direct_ingredient_cost_per_unit_krw=1_200,
            variable=_variable(300, 120, 0),
            units_sold=40,
        )
        assert line.contribution_per_unit_krw == 4_500 - 1_200 - 420
        assert line.contribution_margin_krw == (4_500 - 1_200 - 420) * 40
        assert line.contribution_margin_rate == pytest.approx((4_500 - 1_620) / 4_500)

    def test_negative_contribution_is_allowed_and_is_the_point(self) -> None:
        """🔴 **적자 메뉴는 막지 않는다.** 그것을 찾아 주는 것이 이 화면의 일이다."""
        line = compute_contribution_line(
            menu_id="m1",
            sell_price_krw=2_000,
            direct_ingredient_cost_per_unit_krw=1_900,
            variable=_variable(300, 120, 0),
            units_sold=10,
        )
        assert line.contribution_per_unit_krw < 0
        assert line.contribution_margin_krw == -3_200

    def test_rejects_variable_cost_larger_than_the_price(self) -> None:
        """🔒 부자재만으로 판매가를 넘는 것은 **자릿수 실수**다 (재료비는 아직 안 더했다)."""
        with pytest.raises(ValueError, match="판매가"):
            compute_contribution_line(
                menu_id="m1",
                sell_price_krw=4_500,
                direct_ingredient_cost_per_unit_krw=1_200,
                variable=_variable(4_000, 600, 0),
                units_sold=1,
            )

    def test_rate_is_none_when_price_is_zero(self) -> None:
        """⚠️ 0으로 나누지 않는다. 비율이 없는 것과 0%는 다른 뜻이다."""
        line = compute_contribution_line(
            menu_id="m1",
            sell_price_krw=0,
            direct_ingredient_cost_per_unit_krw=0,
            variable=_variable(0, 0, 0),
            units_sold=3,
        )
        assert line.contribution_margin_rate is None

    def test_says_it_is_a_different_number_from_the_ingredient_only_margin(self) -> None:
        """🔴 두 숫자가 같은 화면에 나온다.

        `metric_scope` 가 다르지 않으면 **같은 뜻으로 읽힌다.**
        """
        line = compute_contribution_line(
            menu_id="m1",
            sell_price_krw=4_500,
            direct_ingredient_cost_per_unit_krw=1_200,
            variable=_variable(),
            units_sold=1,
        )
        ingredient_only = MenuMargin(
            menu_id="m1",
            name="",
            unit_cost_krw=1_200,
            sell_price_krw=4_500,
            units_sold=1,
            net_margin_krw=3_300,
            margin_rate=0.733333,
            zone=LossZone.HEALTHY,
        )
        assert line.metric_scope != ingredient_only.metric_scope

    def test_variable_cost_per_unit_includes_the_ingredient(self) -> None:
        """화면이 원가 막대를 그릴 때 쓰는 값 — 재료비 + 부자재 + 포장 + 기타."""
        line = compute_contribution_line(
            menu_id="m1",
            sell_price_krw=4_500,
            direct_ingredient_cost_per_unit_krw=1_200,
            variable=_variable(300, 120, 30),
            units_sold=1,
        )
        assert line.variable_cost_per_unit_krw == 1_650


class TestContributionTotals:
    def test_totals_cover_only_lines_that_have_input(self) -> None:
        """🔴 **미입력은 0 이 아니다.** 안 넣은 메뉴는 합계에서 빠지고 그 사실이 드러난다."""
        priced = compute_contribution_line(
            menu_id="m1",
            sell_price_krw=4_500,
            direct_ingredient_cost_per_unit_krw=1_200,
            variable=_variable(300, 120, 0),
            units_sold=10,
        )
        totals = contribution_totals([priced], total_menu_count=3)

        assert totals.covered_menu_count == 1
        assert totals.total_menu_count == 3
        assert totals.totals_scope is TotalsScope.INCLUDED_LINES_ONLY
        assert totals.total_contribution_krw == priced.contribution_margin_krw

    def test_scope_reuses_the_words_the_margin_contract_already_uses(self) -> None:
        """🔒 새 어휘를 만들지 않는다 — `MarginReadModelDTO.totals_scope` 와 같은 글자다."""
        lines = [
            compute_contribution_line(
                menu_id=f"m{index}",
                sell_price_krw=4_000,
                direct_ingredient_cost_per_unit_krw=1_000,
                variable=_variable(200, 100, 0),
                units_sold=5,
            )
            for index in range(2)
        ]
        totals = contribution_totals(lines, total_menu_count=2)
        assert totals.totals_scope is TotalsScope.ALL_PRICED_SALES
        assert totals.covered_menu_count == 2

    def test_no_input_at_all_is_unavailable_not_zero(self) -> None:
        """🔒 합계 0원과 *"아직 아무것도 모른다"* 는 정반대의 뜻이다."""
        totals = contribution_totals([], total_menu_count=4)
        assert totals.totals_scope is TotalsScope.UNAVAILABLE
        assert totals.total_contribution_krw is None
        assert totals.contribution_margin_rate is None


class TestBreakEven:
    def test_break_even_sales_uses_the_contribution_rate(self) -> None:
        """고정비 ÷ 공헌이익률 = 손익분기 매출."""
        estimate = break_even(monthly_fixed_cost_krw=6_000_000, contribution_margin_rate=0.6)
        assert estimate is not None
        assert estimate.monthly_break_even_sales_krw == 10_000_000

    def test_daily_target_divides_by_the_declared_operating_days(self) -> None:
        estimate = break_even(
            monthly_fixed_cost_krw=6_000_000,
            contribution_margin_rate=0.6,
            operating_days_per_month=25,
        )
        assert estimate is not None
        assert estimate.daily_break_even_sales_krw == 400_000

    @pytest.mark.parametrize("rate", [0.0, -0.1])
    def test_refuses_when_contribution_rate_is_not_positive(self, rate: float) -> None:
        """🔴 **무한대를 숫자로 그리면 거짓이다.** 공헌이익이 없으면 손익분기도 없다."""
        assert break_even(monthly_fixed_cost_krw=6_000_000, contribution_margin_rate=rate) is None

    def test_refuses_when_fixed_cost_is_missing(self) -> None:
        """🔒 고정비를 안 넣었으면 **구획 자체가 없다** — 0원으로 그리면 이미 흑자로 보인다."""
        assert break_even(monthly_fixed_cost_krw=None, contribution_margin_rate=0.6) is None

    def test_rejects_a_negative_fixed_cost(self) -> None:
        with pytest.raises(ValueError, match="0 이상"):
            break_even(monthly_fixed_cost_krw=-1, contribution_margin_rate=0.6)

    def test_records_that_the_number_came_from_declared_fixed_costs(self) -> None:
        """🔒 **주장의 근거를 값 안에 남긴다.**

        이것은 영업이익이 아니라 *신고한 고정비 기준 추정*이다.
        """
        estimate = break_even(monthly_fixed_cost_krw=6_000_000, contribution_margin_rate=0.6)
        assert estimate is not None
        assert estimate.basis == "declared_fixed_costs"
