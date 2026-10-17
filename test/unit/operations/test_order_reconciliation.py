"""P71-F034/F032: 주문 수량과 입고 수량을 대조하는 순수 규칙."""

from __future__ import annotations

from decimal import Decimal

from src.domain.entities.order_reconciliation import (
    OrderedLine,
    ordered_lines,
    quantity_status,
    received_totals,
    remaining_inbound,
)


def _proposal_lines() -> list[dict[str, object]]:
    return [
        {"sku": "beans", "unit": "kg", "quantity": 12},
        {"sku": "milk", "unit": "l", "quantity": 20},
    ]


def test_proposal_quantities_stand_when_the_owner_edited_nothing() -> None:
    assert ordered_lines(_proposal_lines(), []) == {
        "beans": OrderedLine("beans", "kg", 12),
        "milk": OrderedLine("milk", "l", 20),
    }


def test_edited_lines_override_only_their_own_sku() -> None:
    edited = [{"sku": "beans", "unit": "kg", "quantity": 8, "unit_cost_krw": 1000}]

    assert ordered_lines(_proposal_lines(), edited) == {
        "beans": OrderedLine("beans", "kg", 8),
        "milk": OrderedLine("milk", "l", 20),
    }


def test_received_totals_add_every_event_and_repeated_sku() -> None:
    events = [
        [{"sku": "beans", "unit": "kg", "quantity": 5}],
        [
            {"sku": "beans", "unit": "kg", "quantity": 3},
            {"sku": "beans", "unit": "kg", "quantity": 1},
            {"sku": "milk", "unit": "l", "quantity": 20},
        ],
    ]

    assert received_totals(events) == {"beans": 9, "milk": 20}


def test_fractional_deliveries_match_only_at_the_exact_ordered_quantity() -> None:
    ordered = ordered_lines([{"sku": "beans", "unit": "kg", "quantity": 1}], [])
    partial = received_totals([[{"sku": "beans", "quantity": "0.999999999"}]])
    assert quantity_status(ordered, partial) == "short"
    assert remaining_inbound(ordered, partial) == {("beans", "kg"): Decimal("0.000000001")}
    complete = received_totals(
        [
            [{"sku": "beans", "quantity": "0.999999999"}],
            [{"sku": "beans", "quantity": "0.000000001"}],
        ]
    )
    assert quantity_status(ordered, complete) == "complete"


def test_quantity_status_is_complete_only_when_every_sku_matches_exactly() -> None:
    ordered = ordered_lines(_proposal_lines(), [])

    assert quantity_status(ordered, {"beans": 12, "milk": 20}) == "complete"
    assert quantity_status(ordered, {"beans": 12}) == "short"
    assert quantity_status(ordered, {"beans": 11, "milk": 20}) == "short"
    assert quantity_status(ordered, {"beans": 12, "milk": 21}) == "excess"


def test_excess_wins_over_short_so_a_mixed_delivery_never_looks_complete() -> None:
    ordered = ordered_lines(_proposal_lines(), [])

    assert quantity_status(ordered, {"beans": 13, "milk": 1}) == "excess"


def test_a_zero_quantity_order_with_nothing_received_is_complete() -> None:
    ordered = ordered_lines(
        [{"sku": "beans", "unit": "kg", "quantity": 12}],
        [{"sku": "beans", "unit": "kg", "quantity": 0, "unit_cost_krw": 1}],
    )

    assert quantity_status(ordered, {}) == "complete"


def test_remaining_inbound_never_goes_below_zero() -> None:
    ordered = ordered_lines(_proposal_lines(), [])

    assert remaining_inbound(ordered, {"beans": 8, "milk": 25}) == {("beans", "kg"): 4}
    assert remaining_inbound(ordered, {}) == {("beans", "kg"): 12, ("milk", "l"): 20}
