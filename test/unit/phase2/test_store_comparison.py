"""P71-F044: 같은 기간으로 고정한 지점 비교의 순수 규칙."""

from __future__ import annotations

from datetime import date

import pytest
from src.domain.entities.store_comparison import (
    METRIC_UNITS,
    ComparisonPeriod,
    build_store_comparison,
)
from src.domain.errors import InvalidValue

TENANT = "tenant-a"
DAY = ComparisonPeriod(date(2026, 7, 14), date(2026, 7, 14))


def _full(rate: float = 0.9, sales: float = 300_000, claims: float = 1) -> dict[str, float]:
    return {"fulfillment_rate": rate, "sales_krw": sales, "claims": claims}


def test_every_requested_store_gets_a_cell_and_missing_stores_say_no_data() -> None:
    comparison = build_store_comparison(
        TENANT, ["store-b", "store-a", "store-c"], DAY, {"store-a": _full(), "store-b": _full()}
    )

    assert [cell.store_id for cell in comparison.cells] == ["store-a", "store-b", "store-c"]
    empty = comparison.cells[2]
    assert empty.comparable is False
    assert empty.data_state == "no_data"
    assert empty.missing_metrics == ("fulfillment_rate", "sales_krw", "claims")
    assert empty.health_score is None
    assert empty.sales_krw is None


def test_only_comparable_stores_enter_the_total_and_exclusions_are_counted() -> None:
    comparison = build_store_comparison(
        TENANT,
        ["store-a", "store-b", "store-c"],
        DAY,
        {"store-a": _full(sales=300_000), "store-b": {"sales_krw": 999_999.0}},
    )

    assert comparison.total_sales_krw == 300_000
    assert comparison.comparable_store_count == 1
    assert comparison.excluded_store_count == 2


def test_a_partly_measured_store_keeps_what_it_has_but_is_not_comparable() -> None:
    comparison = build_store_comparison(
        TENANT, ["store-a"], DAY, {"store-a": {"sales_krw": 120_000.0, "claims": 0.0}}
    )

    cell = comparison.cells[0]
    assert cell.comparable is False
    assert cell.data_state == "partial"
    assert cell.missing_metrics == ("fulfillment_rate",)
    assert cell.sales_krw == 120_000
    assert cell.claims == 0
    assert cell.fulfillment_rate is None
    assert cell.health_score is None
    assert comparison.total_sales_krw is None


def test_health_score_keeps_the_existing_formula() -> None:
    comparison = build_store_comparison(
        TENANT,
        ["store-a", "store-b"],
        DAY,
        {"store-a": _full(rate=1.0, claims=0), "store-b": _full(rate=0.8, claims=2)},
    )

    assert [cell.health_score for cell in comparison.cells] == [1.0, 0.7]


def test_values_for_stores_outside_the_requested_scope_are_ignored() -> None:
    comparison = build_store_comparison(
        TENANT, ["store-a"], DAY, {"store-a": _full(sales=100), "other-store": _full(sales=900)}
    )

    assert [cell.store_id for cell in comparison.cells] == ["store-a"]
    assert comparison.total_sales_krw == 100


def test_no_stores_in_scope_is_an_empty_comparison_without_a_total() -> None:
    comparison = build_store_comparison(TENANT, [], None, {})

    assert comparison.cells == ()
    assert comparison.total_sales_krw is None
    assert comparison.period is None
    assert comparison.excluded_store_count == 0


def test_units_are_fixed_per_metric() -> None:
    assert METRIC_UNITS == {"fulfillment_rate": "ratio", "sales_krw": "KRW", "claims": "count"}


def test_period_must_not_end_before_it_starts() -> None:
    with pytest.raises(InvalidValue):
        ComparisonPeriod(date(2026, 7, 14), date(2026, 7, 13))
