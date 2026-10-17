"""P71-F051 판매 원천 의미와 대사: 원천 분류, 이중 집계 차단, 일치·차이·원천 누락 판정.

입력 행은 전부 합성이다. 행 모양은 `PostgresFinanceService._read_inputs`가 돌려주는 사전과 같다.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from src.domain.services.sales_source_reconciliation import (
    DEFAULT_PRECEDENCE,
    POS_SOURCE_VALUES,
    SOURCE_SEMANTICS,
    SalesSourceKind,
    classify_source,
    reconcile_day,
    select_counted_rows,
)
from src.domain.value_objects.sales_import import SalesBasis


def _row(row_id, menu, units, source, *, amount=None, blocked=False):
    return {
        "id": row_id,
        "menu_id": menu,
        "units_sold": units,
        "qty": units,
        "amount": amount,
        "source": source,
        "pos_quality_blocked": blocked,
    }


def test_source_values_map_to_exactly_one_kind():
    assert classify_source("user_input") is SalesSourceKind.MANUAL_ENTRY
    assert classify_source(None) is SalesSourceKind.MANUAL_ENTRY
    assert classify_source("csv") is SalesSourceKind.FILE_IMPORT
    assert classify_source("manual_attestation") is SalesSourceKind.CORRECTION
    for value in POS_SOURCE_VALUES:
        assert classify_source(value) is SalesSourceKind.POS
        assert classify_source(value.upper()) is SalesSourceKind.POS
    # 모르는 값은 수기로 본다. 마진 계산의 `_source_mode` 기본값과 같다.
    assert classify_source("something-new") is SalesSourceKind.MANUAL_ENTRY


def test_every_kind_declares_a_basis_a_rank_and_a_stable_label_key():
    assert set(SOURCE_SEMANTICS) == set(SalesSourceKind)
    ranks = [SOURCE_SEMANTICS[kind].rank for kind in DEFAULT_PRECEDENCE]
    assert ranks == sorted(ranks) and len(set(ranks)) == len(ranks)
    assert DEFAULT_PRECEDENCE == (
        SalesSourceKind.POS,
        SalesSourceKind.FILE_IMPORT,
        SalesSourceKind.MANUAL_ENTRY,
    )
    assert all(item.basis is SalesBasis.SALE for item in SOURCE_SEMANTICS.values())
    assert SOURCE_SEMANTICS[SalesSourceKind.CORRECTION].rank is None


def test_same_menu_from_two_sources_counts_only_the_highest_ranked_source():
    rows = [
        _row("pos-1", "americano", 5, "tossplace"),
        _row("pos-2", "americano", 2, "tossplace"),
        _row("file-1", "americano", 7, "csv"),
        _row("man-1", "americano", 9, "user_input"),
    ]
    counted = select_counted_rows(rows)
    assert [row["id"] for row in counted] == ["pos-1", "pos-2"]


def test_sources_are_chosen_per_menu_not_per_day():
    rows = [
        _row("pos-a", "americano", 5, "toss"),
        _row("file-a", "americano", 5, "csv"),
        _row("file-l", "latte", 3, "csv"),
        _row("man-l", "latte", 4, "user_input"),
        _row("man-t", "tea", 1, "user_input"),
    ]
    assert [row["id"] for row in select_counted_rows(rows)] == ["pos-a", "file-l", "man-t"]


def test_a_quarantined_pos_row_does_not_hide_a_lower_ranked_source():
    rows = [
        _row("pos-bad", "americano", 5, "tossplace", blocked=True),
        _row("file-1", "americano", 4, "csv"),
    ]
    counted = select_counted_rows(rows)
    # 격리 행은 그대로 흘려 보내 기존 품질 집계가 세게 하고, 파일 행이 집계에 들어간다.
    assert [row["id"] for row in counted] == ["pos-bad", "file-1"]


def test_corrections_are_always_counted_and_rows_without_a_menu_pass_through():
    rows = [
        _row("pos-1", "americano", 5, "tossplace"),
        _row("fix-1", "americano", 1, "manual_attestation"),
        _row("nomenu", "", 3, "user_input"),
    ]
    assert [row["id"] for row in select_counted_rows(rows)] == ["pos-1", "fix-1", "nomenu"]


def test_selection_preserves_input_order_and_is_a_pure_function():
    rows = [_row("b", "m", 1, "user_input"), _row("a", "m", 1, "csv")]
    snapshot = [dict(row) for row in rows]
    assert [row["id"] for row in select_counted_rows(rows)] == ["a"]
    assert rows == snapshot


def test_a_custom_precedence_changes_the_winner_without_changing_the_rule():
    rows = [_row("pos-1", "m", 5, "tossplace"), _row("man-1", "m", 6, "user_input")]
    order = (SalesSourceKind.MANUAL_ENTRY, SalesSourceKind.POS, SalesSourceKind.FILE_IMPORT)
    assert [row["id"] for row in select_counted_rows(rows, precedence=order)] == ["man-1"]


def test_empty_day_has_no_data_status():
    day = reconcile_day([], business_date="2026-09-01")
    assert day.status == "no_data" and day.menus == () and day.kinds_present == ()


def test_single_source_day_is_reported_as_such_without_claiming_a_match():
    day = reconcile_day(
        [_row("1", "americano", 3, "user_input"), _row("2", "latte", 1, "user_input")],
        business_date="2026-09-01",
    )
    assert day.status == "single_source"
    assert day.kinds_present == ("manual_entry",)
    assert {menu.status for menu in day.menus} == {"single_source"}
    assert day.counted_units_total == 4


def test_two_sources_with_equal_units_match_and_only_one_is_counted():
    day = reconcile_day(
        [
            _row("p1", "americano", 2, "tossplace"),
            _row("p2", "americano", 3, "tossplace"),
            _row("f1", "americano", 5, "csv"),
        ],
        business_date="2026-09-01",
    )
    (menu,) = day.menus
    assert day.status == "match" and menu.status == "match"
    assert menu.counted_kind == "pos" and menu.counted_units == 5
    assert day.counted_units_total == 5, "같은 판매가 두 번 세어지면 안 된다"
    assert {item.kind: (item.row_count, item.units) for item in menu.by_kind} == {
        "pos": (2, 5),
        "file_import": (1, 5),
    }


def test_different_units_are_a_difference_and_the_spread_is_reported():
    day = reconcile_day(
        [_row("p1", "americano", 5, "tossplace"), _row("f1", "americano", 7, "csv")],
        business_date="2026-09-01",
    )
    (menu,) = day.menus
    assert day.status == "difference" and menu.status == "difference"
    assert menu.units_spread == 2
    assert menu.counted_kind == "pos" and menu.counted_units == 5


def test_a_menu_missing_from_one_active_source_is_reported_as_missing_not_as_zero():
    day = reconcile_day(
        [
            _row("p1", "americano", 5, "tossplace"),
            _row("p2", "latte", 2, "tossplace"),
            _row("f1", "americano", 5, "csv"),
        ],
        business_date="2026-09-01",
    )
    by_menu = {menu.menu_id: menu for menu in day.menus}
    assert by_menu["americano"].status == "match"
    assert by_menu["latte"].status == "missing_in_source"
    assert by_menu["latte"].missing_kinds == ("file_import",)
    assert day.status == "missing_source"
    assert day.counts == {"match": 1, "difference": 0, "missing_in_source": 1, "single_source": 0}


def test_difference_outranks_missing_in_the_day_status():
    day = reconcile_day(
        [
            _row("p1", "a", 5, "tossplace"),
            _row("f1", "a", 6, "csv"),
            _row("p2", "b", 1, "tossplace"),
        ],
        business_date="2026-09-01",
    )
    assert day.status == "difference"


def test_quarantined_pos_rows_are_listed_but_do_not_make_pos_an_active_source():
    day = reconcile_day(
        [_row("p1", "a", 5, "tossplace", blocked=True), _row("f1", "a", 5, "csv")],
        business_date="2026-09-01",
    )
    assert day.blocked_row_count == 1
    assert day.kinds_present == ("file_import",)
    assert day.status == "single_source"


def test_corrections_do_not_create_a_difference_but_are_shown():
    day = reconcile_day(
        [
            _row("p1", "a", 5, "tossplace"),
            _row("f1", "a", 5, "csv"),
            _row("c1", "a", 1, "manual_attestation"),
        ],
        business_date="2026-09-01",
    )
    (menu,) = day.menus
    assert menu.status == "match"
    assert {item.kind for item in menu.by_kind} == {"pos", "file_import", "correction"}
    assert menu.counted_units == 6, "정정 행은 항상 집계에 들어간다"


@pytest.mark.parametrize(
    "pos_amount,file_amount,expected",
    [
        (Decimal("13500"), Decimal("13500"), "match"),
        (Decimal("13500"), Decimal("12000"), "difference"),
        (Decimal("13500"), None, "not_comparable"),
        (None, None, "not_comparable"),
    ],
)
def test_amounts_are_compared_only_when_every_active_source_supplies_them(
    pos_amount, file_amount, expected
):
    day = reconcile_day(
        [
            _row("p1", "a", 3, "tossplace", amount=pos_amount),
            _row("f1", "a", 3, "csv", amount=file_amount),
        ],
        business_date="2026-09-01",
    )
    assert day.menus[0].amount_status == expected
    assert day.menus[0].status == "match", (
        "수량이 같으면 금액 차이는 별도 표시이며 수량 판정을 바꾸지 않는다"
    )
    if expected == "difference":
        assert day.amount_status == "difference"


def test_rows_with_missing_units_fall_back_to_qty_like_the_margin_reader():
    row = {"id": "x", "menu_id": "a", "units_sold": None, "qty": 4, "source": "csv", "amount": None}
    day = reconcile_day([row], business_date="2026-09-01")
    assert day.menus[0].by_kind[0].units == 4
