"""POS 매출 매퍼 계약 — raw → SalesSnapshot 정규화 (§5.3 · PLAN_02).

토스플레이스 raw(per-menu) → 메뉴 라인 + 통화·기간, CODEF aggregate(총매출, menu 없음) →
정규화. raw/normalized 분리, tenant 스코프. map_bizinfo_item 패턴 미러(순수함수).
"""

import sys

import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.pos_sales import (
    map_codef_card_sales,
    map_tossplace_sales,
)

_TENANT = "11111111-1111-1111-1111-111111111111"


def test_tossplace_per_menu_maps_lines_currency_period():
    raw = {
        "salesFrom": "20260601",
        "salesTo": "20260607",
        "currency": "KRW",
        "totalAmount": 65000,
        "items": [
            {"menuId": "m1", "menuName": "아메리카노", "quantity": 10, "amount": 45000},
            {"menuId": "m2", "menuName": "라떼", "quantity": 4, "amount": 20000},
        ],
    }
    snap = map_tossplace_sales(raw, tenant_id=_TENANT)
    assert snap.source == "tossplace"
    assert snap.tenant_id == _TENANT  # 테넌트 스코프(전역 아님)
    assert snap.period_start == "20260601"
    assert snap.period_end == "20260607"
    assert snap.currency == "KRW"
    assert snap.total_sales_krw == 65000
    assert [line.menu_id for line in snap.lines] == ["m1", "m2"]
    assert snap.lines[0].units_sold == 10
    assert snap.lines[0].amount_krw == 45000
    assert snap.source_url  # 출처 기록


def test_tossplace_total_falls_back_to_line_sum_when_absent():
    raw = {
        "startDate": "20260601",
        "endDate": "20260601",
        "salesList": [
            {"menu_id": "m1", "units": 2, "amount_krw": 8000},
            {"menu_id": "m2", "units": 1, "amount_krw": 2000},
        ],
    }
    snap = map_tossplace_sales(raw, tenant_id=_TENANT)
    assert snap.total_sales_krw == 10000  # 라인 합으로 폴백
    assert snap.currency == "KRW"  # 기본 통화
    assert len(snap.lines) == 2


def test_codef_aggregate_has_total_but_no_menu_lines():
    raw = {
        "data": {
            "resSalesStartDate": "20260601",
            "resSalesEndDate": "20260607",
            "resTotalAmount": "1,500,000",  # CODEF 문자열 금액
        }
    }
    snap = map_codef_card_sales(raw, tenant_id=_TENANT)
    assert snap.source == "codef"
    assert snap.tenant_id == _TENANT
    assert snap.total_sales_krw == 1_500_000  # 콤마 제거 정규화
    assert snap.lines == ()  # aggregate — 메뉴 라인 없음
    assert snap.period_start == "20260601"
    assert snap.period_end == "20260607"


def test_codef_handles_flat_amount_but_does_not_invent_missing_zero():
    snap = map_codef_card_sales({"resTotalAmount": 900000}, tenant_id=_TENANT)
    assert snap.total_sales_krw == 900000
    with pytest.raises(DriverError, match="missing"):
        map_codef_card_sales({}, tenant_id=_TENANT)


@pytest.mark.parametrize(
    "value,expected",
    [
        (0, 0),
        ("0", 0),
        (1_500_000, 1_500_000),
        ("1,500,000", 1_500_000),
        (" 1 500 000 ", 1_500_000),
        (1500.0, 1500),
        ("1500.00", 1500),
        ("9,007,199,254,740,993", 9_007_199_254_740_993),
        ("-1,500", -1500),
    ],
)
def test_integer_krw_values_are_preserved_exactly(value, expected):
    snap = map_tossplace_sales(
        {"items": [{"quantity": 1, "amount": value}], "totalAmount": value},
        tenant_id=_TENANT,
    )
    assert snap.lines[0].amount_krw == expected
    assert snap.total_sales_krw == expected
    assert (
        map_codef_card_sales({"resTotalAmount": value}, tenant_id=_TENANT).total_sales_krw
        == expected
    )


@pytest.mark.parametrize("field", ["quantity", "amount"])
@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        False,
        "",
        " ",
        "N/A",
        "NaN",
        "Infinity",
        float("nan"),
        float("inf"),
        float("-inf"),
        1.5,
        "1.5",
        "1,50",
        "1,,000",
        "1_000",
        [],
        {},
        "1e309",
    ],
)
def test_invalid_numeric_row_rejects_the_whole_batch(field, value):
    row = {"quantity": 1, "amount": 1000, field: value}
    with pytest.raises(DriverError):
        map_tossplace_sales({"items": [{"quantity": 1, "amount": 500}, row]}, tenant_id=_TENANT)


@pytest.mark.parametrize("field", ["quantity", "amount"])
def test_missing_numeric_field_is_distinct_from_invalid_numeric_field(field):
    row = {"quantity": 1, "amount": 1000}
    del row[field]
    with pytest.raises(DriverError, match="missing"):
        map_tossplace_sales({"items": [row]}, tenant_id=_TENANT)
    row[field] = "private-invalid-value"
    with pytest.raises(DriverError, match="invalid") as caught:
        map_tossplace_sales({"items": [row]}, tenant_id=_TENANT)
    assert "private-invalid-value" not in str(caught.value)


@pytest.mark.parametrize("value", [2**31, -(2**31) - 1, "2,147,483,648"])
def test_quantity_overflow_is_rejected_before_postgres(value):
    with pytest.raises(DriverError, match="range"):
        map_tossplace_sales({"items": [{"quantity": value, "amount": 0}]}, tenant_id=_TENANT)


@pytest.mark.parametrize("value", [2**31 - 1, -(2**31)])
def test_quantity_uses_existing_postgres_integer_range(value):
    snap = map_tossplace_sales({"items": [{"quantity": value, "amount": 0}]}, tenant_id=_TENANT)
    assert snap.lines[0].units_sold == value


@pytest.mark.parametrize("value", [float(2**53), -float(2**53), 1e308])
def test_money_float_with_uncertain_integer_precision_is_rejected(value):
    with pytest.raises(DriverError, match="range"):
        map_codef_card_sales({"resTotalAmount": value}, tenant_id=_TENANT)


def test_integer_conversion_bound_is_technical_and_applies_to_the_total_too():
    # Python's default conversion limit is the serialization bound, not a sales cap.
    digits = sys.int_info.default_max_str_digits
    maximum = int("9" * digits)
    snap = map_codef_card_sales({"resTotalAmount": maximum}, tenant_id=_TENANT)
    assert snap.total_sales_krw == maximum
    with pytest.raises(DriverError, match="range"):
        map_codef_card_sales({"resTotalAmount": "1" + "0" * digits}, tenant_id=_TENANT)
    with pytest.raises(DriverError, match="range"):
        map_codef_card_sales({"resTotalAmount": maximum + 1}, tenant_id=_TENANT)
    with pytest.raises(DriverError, match="range"):
        map_tossplace_sales(
            {"items": [{"quantity": 1, "amount": maximum}, {"quantity": 1, "amount": 1}]},
            tenant_id=_TENANT,
        )


@pytest.mark.parametrize("bad_row", [None, "broken", [], 0, False])
def test_non_mapping_row_cannot_disappear_from_a_successful_batch(bad_row):
    with pytest.raises(DriverError, match="row"):
        map_tossplace_sales(
            {"items": [{"quantity": 1, "amount": 1000}, bad_row]}, tenant_id=_TENANT
        )


@pytest.mark.parametrize("items", [None, False, 0, "", "broken", {}, {"quantity": 1}])
def test_invalid_item_container_is_not_an_empty_batch(items):
    with pytest.raises(DriverError, match="items"):
        map_tossplace_sales({"items": items}, tenant_id=_TENANT)


def test_missing_item_container_does_not_declare_an_empty_batch():
    with pytest.raises(DriverError, match="missing"):
        map_tossplace_sales({}, tenant_id=_TENANT)


def test_alias_selection_preserves_explicit_zero_and_empty_collection():
    snap = map_tossplace_sales(
        {"items": [{"quantity": 0, "units": 9, "amount": 0, "amount_krw": 999}], "totalAmount": 0},
        tenant_id=_TENANT,
    )
    assert snap.lines[0].units_sold == snap.lines[0].amount_krw == snap.total_sales_krw == 0
    empty = map_tossplace_sales(
        {"items": [], "salesList": [{"quantity": 1, "amount": 999}]}, tenant_id=_TENANT
    )
    assert empty.lines == ()
    assert empty.total_sales_krw == 0
    aggregate = map_codef_card_sales({"resTotalAmount": 0, "resSaleAmount": 999}, tenant_id=_TENANT)
    assert aggregate.total_sales_krw == 0


@pytest.mark.parametrize("value", [None, "", "N/A", True])
def test_invalid_primary_alias_cannot_be_replaced_by_valid_secondary(value):
    with pytest.raises(DriverError):
        map_tossplace_sales(
            {"items": [{"quantity": value, "units": 1, "amount": 0}]}, tenant_id=_TENANT
        )
    with pytest.raises(DriverError):
        map_tossplace_sales(
            {"items": [{"quantity": 1, "amount": value, "amount_krw": 0}]}, tenant_id=_TENANT
        )
    with pytest.raises(DriverError):
        map_codef_card_sales({"resTotalAmount": value, "resSaleAmount": 0}, tenant_id=_TENANT)


@pytest.mark.parametrize("total_field", ["totalAmount", "total_sales_krw"])
@pytest.mark.parametrize("total", [0, 999, None, "N/A", True, "1.5", "Infinity"])
def test_declared_total_must_be_valid_and_equal_the_exact_line_sum(total_field, total):
    with pytest.raises(DriverError):
        map_tossplace_sales(
            {"items": [{"quantity": 1, "amount": 1000}], total_field: total},
            tenant_id=_TENANT,
        )


@pytest.mark.parametrize("count_field", ["rowCount", "row_count"])
@pytest.mark.parametrize("count", [0, 2, None, True, "N/A", -1, "1.5"])
def test_declared_row_count_must_match_received_rows(count_field, count):
    with pytest.raises(DriverError, match="row"):
        map_tossplace_sales(
            {"items": [{"quantity": 1, "amount": 1000}], count_field: count}, tenant_id=_TENANT
        )


@pytest.mark.parametrize(
    "declarations",
    [{"rowCount": 1, "row_count": 2}, {"totalAmount": 1000, "total_sales_krw": 2000}],
)
def test_conflicting_local_batch_declarations_are_rejected(declarations):
    with pytest.raises(DriverError):
        map_tossplace_sales(
            {"items": [{"quantity": 1, "amount": 1000}], **declarations}, tenant_id=_TENANT
        )


@pytest.mark.parametrize("items_field", ["items", "salesList"])
def test_explicit_empty_batch_and_reconciled_batch_are_valid(items_field):
    empty = map_tossplace_sales(
        {items_field: [], "rowCount": 0, "totalAmount": 0}, tenant_id=_TENANT
    )
    assert empty.lines == ()
    assert empty.total_sales_krw == 0
    full = map_tossplace_sales(
        {
            items_field: [{"quantity": 1, "amount": 1000}, {"quantity": 0, "amount": 0}],
            "row_count": "2",
            "total_sales_krw": "1,000",
        },
        tenant_id=_TENANT,
    )
    assert len(full.lines) == 2
    assert full.total_sales_krw == sum(line.amount_krw for line in full.lines) == 1000


@pytest.mark.parametrize("data", [None, [], "", False])
def test_malformed_codef_envelope_cannot_fall_back_to_top_level(data):
    with pytest.raises(DriverError, match="data"):
        map_codef_card_sales({"data": data, "resTotalAmount": 1000}, tenant_id=_TENANT)
