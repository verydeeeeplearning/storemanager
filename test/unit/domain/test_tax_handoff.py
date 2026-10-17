"""P71-F027 세무 담당자 전달 파일: 기간 자료를 CSV 행으로 바꾸는 순수 규칙.

입력은 합성이다. 이 시험이 고정하는 것은 다음과 같다.

1. 파일의 매출·직접 재료비 합계는 일별 입력(마진 화면의 읽기 모델과 같은 정의)의 합과 같다.
2. 파일은 신고서나 확정 금액이 아니며 전문가 검토 전 자료임을 안내 행으로 밝힌다.
3. 빠진 자료(매출 없는 날, 일부만 계산된 날, 원가 없는 메뉴, 단가 없는 입고, 고정비 미설정)는
   0원으로 채우지 않고 점검 행으로 드러낸다.
4. 점주가 입력한 문자열은 표 계산 프로그램에서 수식으로 실행되지 않는다.
5. 기간이 거꾸로이거나 너무 길면 만들지 않는다.
"""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.tax_handoff import (
    CSV_HEADER,
    MAX_PERIOD_DAYS,
    DayFigures,
    ExcludedMenu,
    FixedCostSetting,
    HandoffInput,
    MenuFigure,
    PurchaseFigure,
    build_handoff,
    render_csv,
)

STORE = "11111111-1111-4111-8111-111111111111"


def _menu(menu_id="americano", name="아메리카노", units=3, price=4500, unit_cost=1000, var=None):
    return MenuFigure(
        menu_id=menu_id,
        name=name,
        units_sold=units,
        sales_krw=price * units,
        direct_cost_krw=unit_cost * units,
        variable_cost_krw=None if var is None else var * units,
        refs=(f"sales:{menu_id}-1",),
    )


def _day(day, menus=(), *, status="complete", excluded=(), observed=None, amount_missing=0):
    return DayFigures(
        business_date=day,
        status=status,
        menus=tuple(menus),
        excluded_menus=tuple(excluded),
        observed_amount_krw=observed,
        amount_missing_row_count=amount_missing,
        missing_fields=(),
        warnings=(),
    )


def _input(days, *, purchases=(), fixed=None, start=date(2026, 9, 1), end=date(2026, 9, 2)):
    return HandoffInput(
        store_id=STORE,
        period_start=start,
        period_end=end,
        days=tuple(days),
        purchases=tuple(purchases),
        fixed_cost=fixed,
    )


def _rows(handoff):
    return list(csv.reader(io.StringIO(render_csv(handoff), newline="")))


def _complete_input():
    days = (
        _day(date(2026, 9, 1), [_menu(), _menu("latte", "라떼", 2, 5000, 1500, var=300)]),
        _day(date(2026, 9, 2), [_menu(units=1)]),
    )
    purchase = PurchaseFigure(
        arrived_on=date(2026, 9, 1),
        supplier_id="sup-1",
        sku="milk",
        unit="L",
        quantity=10,
        unit_cost_krw=2000,
        event_type="received",
        evidence_ref="delivery-note-1",
    )
    fixed = FixedCostSetting(
        monthly_fixed_cost_krw=3_000_000,
        operating_days_per_month=26,
        effective_from=date(2026, 8, 1),
    )
    return _input(days, purchases=[purchase], fixed=fixed)


def test_totals_are_the_sum_of_the_daily_inputs():
    handoff = build_handoff(_complete_input())
    totals = handoff.totals
    assert totals.sales_krw == 4500 * 3 + 5000 * 2 + 4500 * 1
    assert totals.direct_ingredient_cost_krw == 1000 * 3 + 1500 * 2 + 1000 * 1
    assert totals.variable_cost_krw == 300 * 2
    assert totals.purchase_krw == 10 * 2000
    assert totals.day_count == 2


def test_csv_header_and_every_row_has_the_same_column_count():
    rows = _rows(build_handoff(_complete_input()))
    assert tuple(rows[0]) == CSV_HEADER
    assert {len(row) for row in rows} == {len(CSV_HEADER)}


def test_amount_column_sums_match_the_totals_per_section():
    handoff = build_handoff(_complete_input())
    rows = _rows(handoff)[1:]
    amount_index = CSV_HEADER.index("금액_원")
    section_index = CSV_HEADER.index("구분")

    def total(section: str) -> int:
        return sum(
            int(row[amount_index])
            for row in rows
            if row[section_index] == section and row[amount_index]
        )

    assert total("매출") == handoff.totals.sales_krw
    assert total("매입") == handoff.totals.purchase_krw
    # 비용 구간은 직접 재료비, 변동비, 고정비 설정값을 각각 다른 항목으로 담는다.
    cost_items = {
        row[CSV_HEADER.index("항목")]: int(row[amount_index])
        for row in rows
        if row[section_index] == "비용"
        and row[amount_index]
        and row[CSV_HEADER.index("항목")].startswith("월 고정비")
    }
    assert cost_items == {"월 고정비 설정값": 3_000_000}


def test_file_states_it_is_reference_data_before_professional_review():
    rows = _rows(build_handoff(_complete_input()))
    notices = [row for row in rows[1:] if row[CSV_HEADER.index("구분")] == "안내"]
    text = " ".join(" ".join(row) for row in notices)
    assert len(notices) >= 3
    assert "전문가 검토 전" in text
    assert "신고" in text and "확정" in text
    # 안내 행은 맨 위에 모여 있다.
    assert [row[CSV_HEADER.index("구분")] for row in rows[1 : 1 + len(notices)]] == ["안내"] * len(
        notices
    )


def test_days_without_sales_are_flagged_not_filled_with_zero():
    handoff = build_handoff(
        _input([_day(date(2026, 9, 1), [_menu()]), _day(date(2026, 9, 2), [], status="blocked")])
    )
    codes = {gap.code for gap in handoff.gaps}
    assert "no_sales_day:2026-09-02" in codes
    rows = _rows(handoff)
    sales_dates = {row[0] for row in rows[1:] if row[CSV_HEADER.index("구분")] == "매출"}
    assert sales_dates == {"2026-09-01"}
    check = [row for row in rows[1:] if row[CSV_HEADER.index("구분")] == "점검"]
    assert any("2026-09-02" in row[0] and "매출 기록 없음" in " ".join(row) for row in check)


def test_partial_days_and_unpriced_menus_are_flagged_with_their_quantity():
    day = _day(
        date(2026, 9, 1),
        [_menu()],
        status="partial",
        excluded=[ExcludedMenu(menu_id="mocha", units_sold=4)],
    )
    handoff = build_handoff(_input([day]))
    codes = {gap.code for gap in handoff.gaps}
    assert "partial_day:2026-09-01" in codes
    assert "menu_not_priced:mocha" in codes
    unpriced = [row for row in _rows(handoff)[1:] if "mocha" in " ".join(row) and row[1] == "점검"]
    assert unpriced and unpriced[0][CSV_HEADER.index("수량")] == "4"
    assert unpriced[0][CSV_HEADER.index("금액_원")] == ""


def test_recorded_payment_amount_goes_to_the_comparison_column_only():
    day = _day(date(2026, 9, 1), [_menu()], observed=14000, amount_missing=1)
    handoff = build_handoff(_input([day]))
    rows = _rows(handoff)[1:]
    compare = [row for row in rows if row[CSV_HEADER.index("대조_금액_원")]]
    assert [row[CSV_HEADER.index("구분")] for row in compare] == ["점검"]
    assert compare[0][CSV_HEADER.index("대조_금액_원")] == "14000"
    assert compare[0][CSV_HEADER.index("금액_원")] == ""
    # 판매가 기준 금액(13500)과 기록 금액(14000)이 다르면 차이를 점검 사유로 남긴다.
    assert "sales_amount_differs:2026-09-01" in {gap.code for gap in handoff.gaps}
    assert "amount_missing_rows:2026-09-01" in {gap.code for gap in handoff.gaps}
    assert handoff.totals.observed_amount_krw == 14000
    assert handoff.totals.sales_krw == 13500


def test_purchases_without_unit_cost_are_listed_without_an_amount():
    purchase = PurchaseFigure(
        arrived_on=date(2026, 9, 2),
        supplier_id="sup-1",
        sku="beans",
        unit="kg",
        quantity=5,
        unit_cost_krw=None,
        event_type="partial",
        evidence_ref="note-2",
    )
    handoff = build_handoff(_input([_day(date(2026, 9, 1), [_menu()])], purchases=[purchase]))
    rows = [row for row in _rows(handoff)[1:] if row[1] == "매입"]
    assert len(rows) == 1
    assert rows[0][CSV_HEADER.index("금액_원")] == ""
    assert rows[0][CSV_HEADER.index("수량")] == "5"
    assert "purchase_cost_missing:beans" in {gap.code for gap in handoff.gaps}
    assert handoff.totals.purchase_krw == 0
    assert "공급자 청구서" in rows[0][CSV_HEADER.index("산정_기준")]


def test_no_purchase_records_and_no_fixed_cost_are_reported():
    handoff = build_handoff(_input([_day(date(2026, 9, 1), [_menu()])]))
    codes = {gap.code for gap in handoff.gaps}
    assert {"no_purchase_records", "fixed_cost_not_set"} <= codes


def test_complete_input_has_no_gaps():
    assert build_handoff(_complete_input()).gaps == ()


def test_user_text_cannot_run_as_a_spreadsheet_formula():
    day = _day(date(2026, 9, 1), [_menu(menu_id="m1", name='=HYPERLINK("http://x","y")')])
    purchase = PurchaseFigure(
        arrived_on=date(2026, 9, 1),
        supplier_id="@cmd",
        sku="+sku",
        unit="-L",
        quantity=1,
        unit_cost_krw=100,
        event_type="received",
        evidence_ref="\tnote",
    )
    rows = _rows(build_handoff(_input([day], purchases=[purchase])))
    for row in rows:
        for cell in row:
            assert not cell.startswith(("=", "+", "-", "@", "\t", "\r")), cell


def test_csv_quotes_commas_and_newlines_round_trip():
    day = _day(date(2026, 9, 1), [_menu(name='라떼, "특대"\n얼음')])
    rows = _rows(build_handoff(_input([day])))
    names = [row[CSV_HEADER.index("항목")] for row in rows if row[1] == "매출"]
    assert names == ['라떼, "특대"\n얼음 (americano)']


def test_period_validation():
    start = date(2026, 9, 1)
    with pytest.raises(InvalidValue):
        build_handoff(_input([], start=date(2026, 9, 3), end=date(2026, 9, 1)))
    # 경계: 양 끝을 포함해 62일은 허용하고 63일은 거절한다.
    build_handoff(_input([], start=start, end=start + timedelta(days=MAX_PERIOD_DAYS - 1)))
    with pytest.raises(InvalidValue):
        build_handoff(_input([], start=start, end=start + timedelta(days=MAX_PERIOD_DAYS)))


def test_output_is_deterministic_for_the_same_input():
    first = render_csv(build_handoff(_complete_input()))
    second = render_csv(build_handoff(_complete_input()))
    assert first == second


def test_blocked_day_with_unpriced_sales_is_not_called_a_day_without_sales():
    day = DayFigures(
        business_date=date(2026, 9, 1),
        status="blocked",
        menus=(),
        excluded_menus=(ExcludedMenu(menu_id="mocha", units_sold=2),),
        observed_amount_krw=None,
        amount_missing_row_count=0,
    )
    codes = {gap.code for gap in build_handoff(_input([day])).gaps}
    assert "no_sales_day:2026-09-01" not in codes
    assert "menu_not_priced:mocha" in codes


def test_rows_dropped_from_the_calculation_are_counted_in_the_check_rows():
    day = DayFigures(
        business_date=date(2026, 9, 1),
        status="partial",
        menus=(_menu(),),
        excluded_menus=(),
        observed_amount_krw=None,
        amount_missing_row_count=0,
        missing_fields=("sales.row:abc.pos_quality", "sales.row:def.menu_id_or_units_sold"),
    )
    handoff = build_handoff(_input([day]))
    assert "invalid_sales_rows:2026-09-01" in {gap.code for gap in handoff.gaps}
    row = next(r for r in _rows(handoff)[1:] if "제외된 판매 기록" in r[CSV_HEADER.index("항목")])
    assert row[CSV_HEADER.index("수량")] == "2"
