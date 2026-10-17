"""Supplier quantity acceptance does not establish delivery within this order period."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from src.domain.entities.inventory_supply_timing import InboundLot, inventory_supply_timing
from src.domain.errors import InvalidValue


def test_half_open_korean_period_counts_only_recorded_timely_accepted_supply():
    lots = (
        InboundLot(Decimal(3), Decimal(2), datetime(2026, 10, 15, 15, tzinfo=UTC)),
        InboundLot(Decimal(5), Decimal(4), datetime(2026, 10, 22, 15, tzinfo=UTC)),
        InboundLot(Decimal(7), Decimal(6), None),
        InboundLot(Decimal(9), Decimal(8), datetime(2026, 10, 15, 14, 59, tzinfo=UTC)),
    )
    timing = inventory_supply_timing(
        lots,
        as_of=date(2026, 10, 16),
        observed_at=datetime(2026, 10, 15, 15, tzinfo=UTC),
        horizon_days=7,
        target_quantity=Decimal(10),
        available_quantity=Decimal(1),
    )
    assert timing["period_start"] == "2026-10-16"
    assert timing["period_end_exclusive"] == "2026-10-23"
    assert timing["scheduled_in_period_quantity"] == "3"
    assert timing["confirmed_in_period_quantity"] == "2"
    assert timing["scheduled_after_period_quantity"] == "5"
    assert timing["arrival_unknown_quantity"] == "7"
    assert timing["overdue_quantity"] == "9"
    assert timing["uncovered_within_period_quantity"] == "7"
    assert timing["recorded_pending_quantity"] == "24"
    assert timing["delivery_guaranteed"] is False


def test_zero_period_and_decimal_amounts_do_not_include_its_boundary_or_round_up_supply():
    timing = inventory_supply_timing(
        (InboundLot(Decimal("0.003"), Decimal("0.001"), datetime(2026, 10, 15, 15, tzinfo=UTC)),),
        as_of=date(2026, 10, 16),
        observed_at=datetime(2026, 10, 15, 15, tzinfo=UTC),
        horizon_days=0,
        target_quantity=Decimal("0.002"),
        available_quantity=Decimal("0.001"),
    )
    assert timing["confirmed_in_period_quantity"] == "0"
    assert timing["scheduled_after_period_quantity"] == "0.003"
    assert timing["uncovered_within_period_quantity"] == "0.001"


def test_supply_scheduled_before_a_future_period_is_not_already_overdue():
    timing = inventory_supply_timing(
        (InboundLot(Decimal(7), Decimal(7), datetime(2026, 10, 16, 1, tzinfo=UTC)),),
        as_of=date(2026, 10, 17),
        observed_at=datetime(2026, 10, 16, 0, tzinfo=UTC),
        horizon_days=1,
        target_quantity=Decimal(7),
        available_quantity=Decimal(0),
    )
    assert timing["scheduled_before_period_quantity"] == "7"
    assert timing["overdue_quantity"] == "0"
    assert timing["recorded_pending_quantity"] == "7"
    assert timing["confirmed_in_period_quantity"] == "0"


@pytest.mark.parametrize(
    "quantity,confirmed",
    [
        ("NaN", "0"),
        ("1", "Infinity"),
        ("-1", "0"),
        ("1", "2"),
    ],
)
def test_invalid_source_quantities_are_rejected(quantity, confirmed):
    with pytest.raises(InvalidValue):
        InboundLot(Decimal(quantity), Decimal(confirmed), None)


def test_naive_delivery_time_and_unrepresentable_horizon_are_rejected():
    with pytest.raises(InvalidValue):
        InboundLot(Decimal(1), Decimal(1), datetime(2026, 10, 16))
    with pytest.raises(InvalidValue):
        inventory_supply_timing(
            (),
            as_of=date.max,
            observed_at=datetime(2026, 10, 15, 15, tzinfo=UTC),
            horizon_days=1,
            target_quantity=Decimal(1),
            available_quantity=Decimal(0),
        )
