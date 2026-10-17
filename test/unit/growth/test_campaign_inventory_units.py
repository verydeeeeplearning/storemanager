"""F10 재고 총량은 단위가 같은 품목끼리만 합산한다 (P71-F040).

단위 규칙은 F032(재고·발주)의 규칙을 그대로 따른다. 재고 단위가 발주 정책의 단위와
정확히 같지 않으면 서버에는 환산 규칙이 없으므로 그 줄은 합산할 수 없다.
"""

from src.domain.services.campaign_opportunity import StockLine, summarize_stock_by_unit


def test_same_unit_lines_are_summed_and_report_their_unit() -> None:
    summary = summarize_stock_by_unit(
        [StockLine("beans", "kg", 100, True), StockLine("milk", "kg", 30, True)]
    )

    assert summary.summable is True
    assert summary.total_units == 130
    assert summary.unit == "kg"
    assert summary.totals_by_unit == {"kg": 130}
    assert summary.unsummable_skus == ()


def test_different_units_are_never_added_together() -> None:
    summary = summarize_stock_by_unit(
        [StockLine("beans", "kg", 100, True), StockLine("cups", "ea", 500, True)]
    )

    assert summary.summable is False
    assert summary.total_units is None
    assert summary.unit is None
    assert summary.totals_by_unit == {"ea": 500, "kg": 100}


def test_a_line_without_verified_unit_is_reported_not_silently_dropped() -> None:
    summary = summarize_stock_by_unit(
        [StockLine("beans", "kg", 100, True), StockLine("cups", "box", 7, False)]
    )

    assert summary.summable is False
    assert summary.total_units is None
    assert summary.unsummable_skus == ("cups",)
    # 검증되지 않은 줄의 수량은 어느 단위 합계에도 들어가지 않는다.
    assert summary.totals_by_unit == {"kg": 100}


def test_no_lines_is_a_summable_zero_and_negative_quantity_counts_as_zero() -> None:
    empty = summarize_stock_by_unit([])
    assert (empty.summable, empty.total_units, empty.unit) == (True, 0, None)

    clamped = summarize_stock_by_unit([StockLine("beans", "kg", -5, True)])
    assert (clamped.summable, clamped.total_units, clamped.unit) == (True, 0, "kg")
