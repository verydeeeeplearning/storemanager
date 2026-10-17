"""P71-F027 세무 담당자 전달 파일: 기간 자료를 CSV 행으로 바꾸는 순수 규칙.

연동 없이 점주가 직접 내려받아 세무 담당자에게 넘기는 참고 자료다. 이 모듈은 I/O, 데이터베이스,
시계를 쓰지 않는다. 일별 숫자는 호출자(저장소)가 마진 화면의 읽기 모델과 같은 함수로 만들어
넘기므로, 같은 기간의 매출과 직접 재료비는 화면과 파일에서 다를 수 없다.

원칙은 다음과 같다.

- 이 파일은 세무 신고서가 아니며 확정 금액도 아니다. 전문가 검토 전 자료임을 안내 행으로 밝힌다.
- 금액 열(`금액_원`)은 구분마다 한 가지 기준만 담아 열을 합산해도 이중 계산이 생기지 않는다.
  다른 기준의 금액(기록된 결제 금액)은 `대조_금액_원` 열에 점검 행으로만 둔다.
- 빠진 자료는 0원으로 채우지 않고 점검 행으로 드러낸다.
- 점주가 입력한 문자열은 표 계산 프로그램에서 수식으로 실행되지 않도록 무력화한다.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from typing import Literal

from src.domain.errors import InvalidValue
from src.domain.services.csv_safety import safe_cell

FORMAT_KEY = "tax-handoff-csv-v1"
MAX_PERIOD_DAYS = 62

CSV_HEADER: tuple[str, ...] = (
    "일자",
    "구분",
    "항목",
    "수량",
    "금액_원",
    "대조_금액_원",
    "산정_기준",
    "근거",
    "메모",
)

#: 점검(gap) 코드의 앞부분. 화면 라벨 표(`web/lib/tax-handoff.ts`)가 같은 목록을 가져야 하며
#: `test/harness/test_tax_handoff_vocab_parity.py`가 둘을 맞댄다.
#: 코드 뒤에는 `:날짜`나 `:품목`이 붙는다.
GAP_CODE_PREFIXES: tuple[str, ...] = (
    "no_sales_day",
    "partial_day",
    "invalid_sales_rows",
    "menu_not_priced",
    "amount_missing_rows",
    "sales_amount_differs",
    "purchase_cost_missing",
    "arrival_discrepancy",
    "no_purchase_records",
    "fixed_cost_not_set",
)

SALES_BASIS = "판매가 설정 x 판매 수량 (마진 화면과 같은 정의)"
DIRECT_COST_BASIS = "메뉴 원가 설정 x 판매 수량 (추정, 실제 매입 금액 아님)"
VARIABLE_COST_BASIS = "메뉴별 변동비 설정 x 판매 수량 (추정)"
FIXED_COST_BASIS = "매장 월 고정비 설정 (일할 계산 아님)"
PURCHASE_BASIS = "발주 제안 단가 x 입고 수량 (공급자 청구서·세금계산서 금액 아님)"

_NOTICES: tuple[tuple[str, str], ...] = (
    (
        "이 파일은 참고 자료입니다",
        "세무 신고서나 확정 금액이 아닙니다. "
        "매출·매입·비용은 Store OS에 입력된 자료로 만든 값입니다.",
    ),
    (
        "전문가 검토 전 자료입니다",
        "세무 담당자의 검토를 거치지 않았습니다. 신고 전에 원본 증빙과 대조해 주십시오.",
    ),
    (
        "금액 열은 구분마다 한 가지 기준입니다",
        "산정_기준 열을 확인하십시오. 기록된 결제 금액은 대조_금액_원 열에 점검 행으로만 있습니다.",
    ),
)


class HandoffSection(StrEnum):
    NOTICE = "안내"
    SALES = "매출"
    COST = "비용"
    PURCHASE = "매입"
    CHECK = "점검"


@dataclass(frozen=True)
class MenuFigure:
    """마진 화면 한 줄과 같은 값. `sales_krw`는 판매가 설정 x 수량이다."""

    menu_id: str
    name: str
    units_sold: int
    sales_krw: int
    direct_cost_krw: int
    #: 변동비를 입력하지 않은 메뉴는 `None`이다. 0원이 아니다.
    variable_cost_krw: int | None
    refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExcludedMenu:
    """판매 기록은 있으나 원가·판매가가 없어 금액을 계산하지 못한 메뉴."""

    menu_id: str
    units_sold: int


@dataclass(frozen=True)
class DayFigures:
    business_date: date
    status: Literal["complete", "partial", "blocked"]
    menus: tuple[MenuFigure, ...]
    excluded_menus: tuple[ExcludedMenu, ...]
    #: 반영된 판매 기록의 금액 열 합계. 금액이 있는 행이 하나도 없으면 `None`이다.
    observed_amount_krw: int | None
    amount_missing_row_count: int
    missing_fields: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class PurchaseFigure:
    arrived_on: date
    supplier_id: str
    sku: str
    unit: str
    quantity: int
    #: 발주 제안에 단가가 없으면 `None`이다.
    unit_cost_krw: int | None
    event_type: str
    evidence_ref: str


@dataclass(frozen=True)
class FixedCostSetting:
    monthly_fixed_cost_krw: int
    operating_days_per_month: int | None
    effective_from: date


@dataclass(frozen=True)
class HandoffInput:
    store_id: str
    period_start: date
    period_end: date
    days: tuple[DayFigures, ...]
    purchases: tuple[PurchaseFigure, ...]
    fixed_cost: FixedCostSetting | None


@dataclass(frozen=True)
class HandoffRow:
    business_date: str
    section: str
    item: str
    quantity: int | None = None
    amount_krw: int | None = None
    compare_amount_krw: int | None = None
    basis: str = ""
    evidence: str = ""
    memo: str = ""


@dataclass(frozen=True)
class HandoffGap:
    code: str
    detail: str


@dataclass(frozen=True)
class HandoffTotals:
    day_count: int
    days_with_sales: int
    sales_krw: int
    #: 반영된 판매 기록의 금액 열 합계. 마진 화면의 판매가 기준 매출과 다른 기준이다.
    observed_amount_krw: int | None
    direct_ingredient_cost_krw: int
    variable_cost_krw: int
    purchase_krw: int
    purchase_line_count: int


@dataclass(frozen=True)
class TaxHandoff:
    store_id: str
    period_start: date
    period_end: date
    format_key: str
    rows: tuple[HandoffRow, ...]
    totals: HandoffTotals
    gaps: tuple[HandoffGap, ...] = field(default=())


def validate_period(period_start: date, period_end: date) -> None:
    if period_start > period_end:
        raise InvalidValue("tax handoff period start must not be after its end")
    if period_end - period_start > timedelta(days=MAX_PERIOD_DAYS - 1):
        raise InvalidValue(f"tax handoff period must be at most {MAX_PERIOD_DAYS} days")


def build_handoff(source: HandoffInput) -> TaxHandoff:
    validate_period(source.period_start, source.period_end)
    gaps: list[HandoffGap] = []
    notice_rows = [
        HandoffRow(
            business_date=f"{source.period_start.isoformat()}~{source.period_end.isoformat()}",
            section=HandoffSection.NOTICE.value,
            item=item,
            memo=memo,
        )
        for item, memo in _NOTICES
    ]
    sales_rows: list[HandoffRow] = []
    cost_rows: list[HandoffRow] = []
    check_rows: list[HandoffRow] = []

    sales_total = direct_total = variable_total = 0
    observed_total: int | None = None
    days_with_sales = 0
    unpriced_days: dict[str, int] = {}

    for day in sorted(source.days, key=lambda item: item.business_date):
        iso = day.business_date.isoformat()
        day_sales = sum(menu.sales_krw for menu in day.menus)
        day_direct = sum(menu.direct_cost_krw for menu in day.menus)
        day_variable_menus = [m for m in day.menus if m.variable_cost_krw is not None]
        day_variable = sum(m.variable_cost_krw or 0 for m in day_variable_menus)
        sales_total += day_sales
        direct_total += day_direct
        variable_total += day_variable

        if day.menus:
            days_with_sales += 1
        if not day.menus and not day.excluded_menus:
            gaps.append(
                HandoffGap(f"no_sales_day:{iso}", "이 날의 매출 기록이 없거나 계산할 수 없습니다")
            )
            check_rows.append(
                HandoffRow(
                    business_date=iso,
                    section=HandoffSection.CHECK.value,
                    item="매출 기록 없음",
                    memo=(
                        "이 날의 매출 기록이 없거나 쓸 수 있는 기록이 없습니다. "
                        "휴무일이면 그대로 두십시오."
                    ),
                )
            )
        invalid_rows = [field for field in day.missing_fields if field.startswith("sales.row:")]
        if invalid_rows:
            gaps.append(
                HandoffGap(
                    f"invalid_sales_rows:{iso}",
                    f"판매 기록 {len(invalid_rows)}건을 계산에서 제외했습니다",
                )
            )
            check_rows.append(
                HandoffRow(
                    business_date=iso,
                    section=HandoffSection.CHECK.value,
                    item="계산에서 제외된 판매 기록",
                    quantity=len(invalid_rows),
                    memo="결제 단말기 품질 확인이 끝나지 않았거나 필수 값이 없는 기록입니다.",
                )
            )
        if day.status == "partial":
            gaps.append(HandoffGap(f"partial_day:{iso}", "일부 입력이 빠져 일부 줄만 계산했습니다"))
            check_rows.append(
                HandoffRow(
                    business_date=iso,
                    section=HandoffSection.CHECK.value,
                    item="일부만 계산된 날",
                    memo="빠진 입력이 있어 계산된 줄의 합계만 담았습니다.",
                )
            )

        for menu in day.menus:
            sales_rows.append(
                HandoffRow(
                    business_date=iso,
                    section=HandoffSection.SALES.value,
                    item=f"{menu.name} ({menu.menu_id})",
                    quantity=menu.units_sold,
                    amount_krw=menu.sales_krw,
                    basis=SALES_BASIS,
                    evidence=",".join(menu.refs),
                )
            )
        for excluded in day.excluded_menus:
            unpriced_days[excluded.menu_id] = unpriced_days.get(excluded.menu_id, 0) + 1
            check_rows.append(
                HandoffRow(
                    business_date=iso,
                    section=HandoffSection.CHECK.value,
                    item=f"원가·판매가 없는 메뉴 ({excluded.menu_id})",
                    quantity=excluded.units_sold,
                    memo="판매 기록은 있으나 원가나 판매가가 없어 매출 금액에 넣지 못했습니다.",
                )
            )
        if day.menus:
            cost_rows.append(
                HandoffRow(
                    business_date=iso,
                    section=HandoffSection.COST.value,
                    item="직접 재료비",
                    quantity=sum(menu.units_sold for menu in day.menus),
                    amount_krw=day_direct,
                    basis=DIRECT_COST_BASIS,
                )
            )
        if day_variable_menus:
            cost_rows.append(
                HandoffRow(
                    business_date=iso,
                    section=HandoffSection.COST.value,
                    item="변동비(포장·소모품·기타)",
                    quantity=sum(menu.units_sold for menu in day_variable_menus),
                    amount_krw=day_variable,
                    basis=VARIABLE_COST_BASIS,
                    memo=(
                        ""
                        if len(day_variable_menus) == len(day.menus)
                        else "변동비를 입력한 메뉴만 포함합니다."
                    ),
                )
            )
        if day.observed_amount_krw is not None:
            observed_total = (observed_total or 0) + day.observed_amount_krw
            check_rows.append(
                HandoffRow(
                    business_date=iso,
                    section=HandoffSection.CHECK.value,
                    item="기록된 결제 금액 합계",
                    compare_amount_krw=day.observed_amount_krw,
                    basis="판매 기록의 금액 열 합계",
                    memo="판매가 기준 매출과 다른 기준입니다. 합산하지 마십시오.",
                )
            )
            if day.observed_amount_krw != day_sales:
                gaps.append(
                    HandoffGap(
                        f"sales_amount_differs:{iso}",
                        "기록된 결제 금액과 판매가 기준 매출이 다릅니다",
                    )
                )
        if day.amount_missing_row_count:
            gaps.append(
                HandoffGap(
                    f"amount_missing_rows:{iso}",
                    f"금액이 없는 판매 기록 {day.amount_missing_row_count}건",
                )
            )

    for menu_id, count in sorted(unpriced_days.items()):
        gaps.append(
            HandoffGap(f"menu_not_priced:{menu_id}", f"{count}일 동안 원가·판매가가 없습니다")
        )

    purchase_rows: list[HandoffRow] = []
    purchase_total = 0
    for line in sorted(source.purchases, key=lambda p: (p.arrived_on, p.supplier_id, p.sku)):
        amount = None if line.unit_cost_krw is None else line.quantity * line.unit_cost_krw
        if amount is None:
            gaps.append(
                HandoffGap(f"purchase_cost_missing:{line.sku}", "발주 제안에 단가가 없습니다")
            )
        else:
            purchase_total += amount
        if line.event_type == "discrepancy":
            gaps.append(
                HandoffGap(
                    f"arrival_discrepancy:{line.evidence_ref}", "입고 불일치로 기록된 건입니다"
                )
            )
        purchase_rows.append(
            HandoffRow(
                business_date=line.arrived_on.isoformat(),
                section=HandoffSection.PURCHASE.value,
                item=f"{line.sku} ({line.unit})",
                quantity=line.quantity,
                amount_krw=amount,
                basis=PURCHASE_BASIS,
                evidence=line.evidence_ref,
                memo=f"공급자 {line.supplier_id}, 입고 유형 {line.event_type}",
            )
        )
    if not source.purchases:
        gaps.append(HandoffGap("no_purchase_records", "이 기간에 입고 기록이 없습니다"))
        check_rows.append(
            HandoffRow(
                business_date=source.period_end.isoformat(),
                section=HandoffSection.CHECK.value,
                item="입고 기록 없음",
                memo=(
                    "이 기간에 Store OS에 기록된 입고가 없습니다. "
                    "실제 매입 증빙은 별도로 확인하십시오."
                ),
            )
        )

    if source.fixed_cost is None:
        gaps.append(HandoffGap("fixed_cost_not_set", "매장 월 고정비가 설정되지 않았습니다"))
        check_rows.append(
            HandoffRow(
                business_date=source.period_end.isoformat(),
                section=HandoffSection.CHECK.value,
                item="월 고정비 미설정",
                memo="고정비 설정이 없어 비용에 넣지 않았습니다. 0원이 아닙니다.",
            )
        )
    else:
        fixed = source.fixed_cost
        days_note = (
            ""
            if fixed.operating_days_per_month is None
            else f", 월 영업일 {fixed.operating_days_per_month}일"
        )
        cost_rows.append(
            HandoffRow(
                business_date=source.period_end.isoformat(),
                section=HandoffSection.COST.value,
                item="월 고정비 설정값",
                amount_krw=fixed.monthly_fixed_cost_krw,
                basis=FIXED_COST_BASIS,
                memo=(
                    f"적용 시작일 {fixed.effective_from.isoformat()}{days_note}. "
                    "기간에 맞춰 나누지 않았습니다."
                ),
            )
        )

    totals = HandoffTotals(
        day_count=len(source.days),
        days_with_sales=days_with_sales,
        sales_krw=sales_total,
        observed_amount_krw=observed_total,
        direct_ingredient_cost_krw=direct_total,
        variable_cost_krw=variable_total,
        purchase_krw=purchase_total,
        purchase_line_count=len(source.purchases),
    )
    return TaxHandoff(
        store_id=source.store_id,
        period_start=source.period_start,
        period_end=source.period_end,
        format_key=FORMAT_KEY,
        rows=(*notice_rows, *sales_rows, *cost_rows, *purchase_rows, *check_rows),
        totals=totals,
        gaps=tuple(gaps),
    )


def _number(value: int | None) -> str:
    return "" if value is None else str(value)


def render_csv(handoff: TaxHandoff) -> str:
    """RFC 4180 CSV 본문. 파일로 내려줄 때 호출자가 UTF-8 BOM을 붙인다."""

    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    for row in handoff.rows:
        writer.writerow(
            (
                row.business_date,
                row.section,
                safe_cell(row.item),
                _number(row.quantity),
                _number(row.amount_krw),
                _number(row.compare_amount_krw),
                safe_cell(row.basis),
                safe_cell(row.evidence),
                safe_cell(row.memo),
            )
        )
    return output.getvalue()
