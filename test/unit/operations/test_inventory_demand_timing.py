"""A demand deadline, supplier acceptance and conserved occupancy answer different questions."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from src.domain.entities.demand_allocation import Allocation, AllocationState, Demand, DemandKind
from src.domain.entities.inventory_demand_timing import inventory_demand_timing
from src.domain.entities.inventory_supply_timing import InboundLot
from src.domain.errors import InvalidValue

NOW = datetime(2026, 10, 17, 1, tzinfo=UTC)
DEADLINE = NOW + timedelta(hours=6)


def demand(*lots, received=Decimal(2)):
    allocations = [
        Allocation(
            str(uuid4()),
            "receipt:original",
            received,
            NOW,
            AllocationState.CONFIRMED,
            received=received,
        ),
        *(
            Allocation(
                str(uuid4()),
                f"order:{i}",
                lot.quantity,
                NOW,
                AllocationState.POTENTIAL,
                confirmed_pending_quantity=lot.confirmed,
            )
            for i, lot in enumerate(lots)
        ),
    ]
    return Demand(
        str(uuid4()),
        DemandKind.INVENTORY,
        "beans",
        NOW,
        DEADLINE,
        Decimal(10),
        allocations=tuple(allocations),
    )


def test_exact_deadline_never_borrows_later_supply_or_calls_unknown_occupancy_free():
    lots = (
        InboundLot(Decimal(2), Decimal(1), DEADLINE),
        InboundLot(Decimal(2), Decimal(2), DEADLINE + timedelta(microseconds=1)),
        InboundLot(Decimal(1), Decimal(0), None),
        InboundLot(Decimal(1), Decimal(1), NOW - timedelta(microseconds=1)),
    )
    result = inventory_demand_timing(demand(*lots), lots, observed_at=NOW)
    assert result["confirmed_by_deadline_quantity"] == "1"
    assert result["potential_by_deadline_quantity"] == "1"
    assert result["after_deadline_quantity"] == "2"
    assert result["arrival_unknown_quantity"] == "1"
    assert result["overdue_quantity"] == "1"
    assert result["pending_quantity"] == "6"
    assert result["missing_received_quantity"] == "8"
    assert result["uncovered_by_confirmed_deadline_quantity"] == "7"
    assert result["received_and_pending_quantity"] == "8"
    assert result["delivery_guaranteed"] is False
    assert result["supply_basis"] == "this_demand_allocations_only"


def test_clock_crossing_removes_assured_coverage_without_releasing_the_order():
    lots = (InboundLot(Decimal(7), Decimal(7), NOW),)
    goal = demand(*lots)
    before = inventory_demand_timing(goal, lots, observed_at=NOW)
    after = inventory_demand_timing(goal, lots, observed_at=NOW + timedelta(microseconds=1))
    assert before["confirmed_by_deadline_quantity"] == "7"
    assert after["confirmed_by_deadline_quantity"] == "0"
    assert after["overdue_quantity"] == "7"
    assert before["received_and_pending_quantity"] == after["received_and_pending_quantity"] == "9"


@pytest.mark.parametrize(
    "lots",
    [(), (InboundLot(Decimal(1), Decimal(0), NOW),), (InboundLot(Decimal(2), Decimal(2), NOW),)],
)
def test_other_demand_or_partial_preview_cannot_prove_this_demand_coverage(lots):
    actual = (InboundLot(Decimal(2), Decimal(1), NOW),)
    with pytest.raises(InvalidValue, match="match"):
        inventory_demand_timing(demand(*actual), lots, observed_at=NOW)


def test_equivalent_stock_precision_is_not_rounded_to_supplier_units():
    lots = (InboundLot(Decimal("0.0000000000009"), Decimal("0.0000000000009"), DEADLINE),)
    result = inventory_demand_timing(demand(*lots), lots, observed_at=NOW)
    assert result["confirmed_by_deadline_quantity"] == "0.0000000000009"
    with pytest.raises(InvalidValue):
        inventory_demand_timing(demand(*lots), lots, observed_at=NOW.replace(tzinfo=None))
