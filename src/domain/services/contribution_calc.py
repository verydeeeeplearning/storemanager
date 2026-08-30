"""공헌이익 · 손익분기 계산 규칙 — 결정적(LLM 없음) (PLAN_56 Phase 3 · 피드백 P3).

도메인 순수: 외부 의존 0, `now()` 미사용. `margin_calc.py` 와 **나란히** 산다 —
저쪽은 재료비만 빼고 이쪽은 변동비까지 뺀다. 두 숫자가 같은 화면에 나오므로
`metric_scope` 로 서로 다른 값임을 스스로 말하게 했다.

🔒 **재료비를 쪼개지 않는다**(D2a). `menu_costs.unit_cost_krw` 는 여기서도 통짜로 받는다.
"""

from __future__ import annotations

from collections.abc import Sequence

from src.domain.entities.contribution import (
    BreakEvenEstimate,
    ContributionLine,
    ContributionTotals,
    TotalsScope,
    VariableCost,
)

_RATE_PRECISION = 6


def _rate(numerator: int, denominator: int) -> float | None:
    """비율. ⚠️ **분모가 0이면 `None`** — 비율이 *없는 것*과 *0%*는 다른 뜻이다."""
    if denominator <= 0:
        return None
    return round(numerator / denominator, _RATE_PRECISION)


def compute_contribution_line(
    *,
    menu_id: str,
    sell_price_krw: int,
    direct_ingredient_cost_per_unit_krw: int,
    variable: VariableCost,
    units_sold: int,
    name: str = "",
) -> ContributionLine:
    """메뉴 1건의 공헌이익.

    🔒 **부자재만으로 판매가를 넘으면 거부한다.** 4,500원짜리 커피의 포장비가 5,000원일
       수는 없으므로 거의 확실히 자릿수 실수(원↔천원)다. 이것은 *입력 위생* 검사이지
       적자 금지가 아니다 — **재료비까지 더해 음수가 되는 것은 허용**한다(아래).

    ⚠️ **음수 공헌이익은 막지 않는다.** 팔수록 손해인 메뉴는 실재하고, 그것을 찾아 주는
       것이 이 계산의 목적이다. 여기서 막으면 화면이 결함을 감춘다.
    """
    if variable.total_krw > sell_price_krw:
        raise ValueError(
            f"변동비 합({variable.total_krw:,}원)이 판매가({sell_price_krw:,}원)를 "
            "넘습니다 — 단위(원/천원)를 확인해 주세요"
        )

    per_unit = sell_price_krw - direct_ingredient_cost_per_unit_krw - variable.total_krw
    return ContributionLine(
        menu_id=menu_id,
        name=name,
        sell_price_krw=sell_price_krw,
        direct_ingredient_cost_per_unit_krw=direct_ingredient_cost_per_unit_krw,
        variable=variable,
        units_sold=units_sold,
        contribution_per_unit_krw=per_unit,
        contribution_margin_krw=per_unit * units_sold,
        contribution_margin_rate=_rate(per_unit, sell_price_krw),
    )


def contribution_totals(
    lines: Sequence[ContributionLine], *, total_menu_count: int
) -> ContributionTotals:
    """변동비를 **입력한 메뉴들**만 합산한다.

    🔴 **미입력은 0이 아니다.** 안 넣은 메뉴를 0원으로 채우면 *"그 메뉴는 변동비가 없다"* 가
       되어 합계가 실제보다 커진다. 대신 빠졌다는 사실을 `totals_scope` 와 두 개수로 드러낸다.
    """
    if not lines:
        return ContributionTotals(
            total_revenue_krw=0,
            total_contribution_krw=None,
            contribution_margin_rate=None,
            covered_menu_count=0,
            total_menu_count=total_menu_count,
            totals_scope=TotalsScope.UNAVAILABLE,
        )

    revenue = sum(line.sell_price_krw * line.units_sold for line in lines)
    contribution = sum(line.contribution_margin_krw for line in lines)
    covered = len(lines)
    return ContributionTotals(
        total_revenue_krw=revenue,
        total_contribution_krw=contribution,
        contribution_margin_rate=_rate(contribution, revenue),
        covered_menu_count=covered,
        total_menu_count=total_menu_count,
        totals_scope=(
            TotalsScope.ALL_PRICED_SALES
            if covered >= total_menu_count
            else TotalsScope.INCLUDED_LINES_ONLY
        ),
    )


def break_even(
    *,
    monthly_fixed_cost_krw: int | None,
    contribution_margin_rate: float | None,
    operating_days_per_month: int | None = None,
) -> BreakEvenEstimate | None:
    """고정비 ÷ 공헌이익률 = 손익분기 매출.

    🔴 **그릴 수 없으면 `None` 을 돌려준다 — 0을 돌려주지 않는다.**
       - 고정비 미신고: 0원으로 그리면 *"이미 흑자"* 라는 거짓이 된다.
       - 공헌이익률이 0 이하: 수학적으로 손익분기가 없다(무한대). 숫자로 그리면 거짓이다.

    🔒 **영업일수는 짐작하지 않는다.** 신고했을 때만 일 목표를 채운다 — 30일로 가정하면
       주 5일 매장의 목표가 조용히 틀어진다.
    """
    if monthly_fixed_cost_krw is not None and monthly_fixed_cost_krw < 0:
        raise ValueError(f"고정비는 0 이상이어야 합니다 (받은 값: {monthly_fixed_cost_krw})")
    if monthly_fixed_cost_krw is None:
        return None
    if contribution_margin_rate is None or contribution_margin_rate <= 0:
        return None

    monthly = round(monthly_fixed_cost_krw / contribution_margin_rate)
    daily = (
        round(monthly / operating_days_per_month)
        if operating_days_per_month and operating_days_per_month > 0
        else None
    )
    return BreakEvenEstimate(
        monthly_fixed_cost_krw=monthly_fixed_cost_krw,
        contribution_margin_rate=contribution_margin_rate,
        monthly_break_even_sales_krw=monthly,
        daily_break_even_sales_krw=daily,
        operating_days_per_month=operating_days_per_month,
    )
