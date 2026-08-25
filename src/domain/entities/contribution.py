"""공헌이익 · 손익분기 값객체 (PLAN_56 Phase 3 · 피드백 P3).

## 🔴 왜 재료비만으로는 부족한가

`margin.py` 는 **재료비 하나만** 뺀다(`sales_minus_direct_ingredient_cost`). 커피 한 잔에
같이 나가는 컵·뚜껑·홀더·시럽 펌프는 세지 않는다 — 그래서 마진이 실제보다 높게 보이고,
점주가 그 숫자로 가격을 정하면 손해를 본다.

## 🔒 재료비를 쪼개지 않는다 (D2a)

`menu_costs.unit_cost_krw` 는 **그대로 둔다.** 변동비는 그 옆에 더한다. 기존 F05 화면과
저장 계약이 손대지 않은 채로 남고, 공헌이익은 그 위에 얹히는 **또 하나의 관점**이다.

## ⚠️ 이 값들은 영업이익이 아니다

공헌이익 = 매출 − 변동비. 고정비(임대료·인건비·공과금)는 **빼지 않았다.** 손익분기는
점주가 *직접 신고한* 고정비를 나눈 **추정**이고, 그 사실이 `BreakEvenEstimate.basis` 에
값으로 남는다 — 문장으로만 적으면 화면을 옮길 때 사라진다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

#: 공헌이익이 무엇을 뺀 값인지. `MenuMargin.metric_scope` 와 **다른 값**이어야 한다 —
#: 같으면 두 숫자가 같은 뜻으로 읽히고, 그것이 정확히 이 Phase 가 고치려는 오독이다.
#:
#: 🔒 `Final` 이라 mypy 가 **리터럴 타입**으로 좁힌다 — 계약(`Literal[...]`)의
#:    기본값으로 그대로 쓸 수 있어, 같은 문자열을 두 곳에 적지 않아도 된다.
CONTRIBUTION_METRIC_SCOPE: Final = "sales_minus_ingredient_and_declared_variable_cost"

#: 손익분기 추정의 근거. 🔒 **영업이익이 아니라 *신고 고정비 기준 추정*** 임을 값으로 남긴다.
BREAK_EVEN_BASIS: Final = "declared_fixed_costs"


@dataclass(frozen=True)
class VariableCost:
    """메뉴 1건에 재료비 **말고** 더 나가는 돈.

    🔒 **음수는 비용이 아니라 수익이다.** 그런 입력은 실수이므로 값객체가 거부한다.
    """

    packaging_krw: int
    supplies_krw: int
    other_krw: int

    def __post_init__(self) -> None:
        for label, amount in (
            ("포장비", self.packaging_krw),
            ("부자재비", self.supplies_krw),
            ("기타 변동비", self.other_krw),
        ):
            if amount < 0:
                raise ValueError(f"{label}는 0 이상이어야 합니다 (받은 값: {amount})")

    @property
    def total_krw(self) -> int:
        return self.packaging_krw + self.supplies_krw + self.other_krw


@dataclass(frozen=True)
class ContributionLine:
    """메뉴 1건의 공헌이익.

    ⚠️ **음수일 수 있고, 그것이 정상이다.** 팔수록 손해인 메뉴를 찾아 주는 것이 이 값의
    일이다 — `LossZone.LOSS` 가 이미 같은 사실을 다른 관점에서 말한다.
    """

    menu_id: str
    name: str
    sell_price_krw: int
    direct_ingredient_cost_per_unit_krw: int
    variable: VariableCost
    units_sold: int
    contribution_per_unit_krw: int
    contribution_margin_krw: int
    #: 판매가가 0이면 **`None`** — 비율이 *없는 것*과 *0%*는 다른 뜻이다.
    contribution_margin_rate: float | None

    @property
    def metric_scope(self) -> str:
        return CONTRIBUTION_METRIC_SCOPE

    @property
    def variable_cost_per_unit_krw(self) -> int:
        """재료비까지 포함한 단위 변동비 — 손익분기 화면이 그대로 그린다."""
        return self.direct_ingredient_cost_per_unit_krw + self.variable.total_krw


class TotalsScope(StrEnum):
    """합계가 **무엇을 덮고 있나**.

    🔒 **값은 `MarginReadModelDTO.totals_scope` 와 글자까지 같다.** 같은 질문에 두 벌의
       어휘를 두면 화면이 둘을 다른 뜻으로 그리게 되고, 그때 어느 쪽이 맞는지 알 길이
       없다(`[[one-field-two-questions]]`). 도메인 값이 그대로 계약으로 나간다.

    🔴 **`UNAVAILABLE` 과 합계 0원은 정반대의 뜻이다.** 하나도 안 넣었는데 0원을 그리면
       *"변동비가 없다"* 로 읽히고, 그 화면은 실제보다 이익이 커 보인다.
    """

    UNAVAILABLE = "unavailable"  # 입력이 하나도 없다 — 숫자를 그리지 않는다
    INCLUDED_LINES_ONLY = "included_lines_only"  # 일부만 — "N개 중 M개" 를 같이 그린다
    ALL_PRICED_SALES = "all_priced_sales"  # 팔린 메뉴 전부가 입력됐다


@dataclass(frozen=True)
class ContributionTotals:
    """변동비를 **입력한 메뉴들**의 공헌이익 합계.

    🔒 미입력 메뉴는 0으로 채우지 않고 **빠진다.** 대신 `covered_menu_count` 와
    `total_menu_count` 가 얼마나 빠졌는지를 화면에 그대로 드러낸다.
    """

    total_revenue_krw: int
    #: 🔴 입력이 하나도 없으면 `None`. 0이 아니다.
    total_contribution_krw: int | None
    contribution_margin_rate: float | None
    covered_menu_count: int
    total_menu_count: int
    totals_scope: TotalsScope

    @property
    def metric_scope(self) -> str:
        return CONTRIBUTION_METRIC_SCOPE

    @property
    def uncovered_menu_count(self) -> int:
        return max(0, self.total_menu_count - self.covered_menu_count)


@dataclass(frozen=True)
class BreakEvenEstimate:
    """신고 고정비 기준 손익분기 **추정**.

    ⚠️ 이것은 영업이익 계산이 아니다. 점주가 직접 적은 고정비를 공헌이익률로 나눈 값이고,
    그 근거가 `basis` 에 값으로 남는다.
    """

    monthly_fixed_cost_krw: int
    contribution_margin_rate: float
    monthly_break_even_sales_krw: int
    #: 영업일수를 **신고했을 때만** 채워진다. 🔒 30일로 짐작하지 않는다.
    daily_break_even_sales_krw: int | None
    operating_days_per_month: int | None

    @property
    def basis(self) -> str:
        return BREAK_EVEN_BASIS
