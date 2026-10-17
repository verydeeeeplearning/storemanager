"""Partial supplier acceptance must keep the unknown balance occupying the same demand."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from src.domain.entities.demand_allocation import (
    Allocation,
    AllocationState,
    Demand,
    DemandKind,
    confirm_allocation,
    receive_allocation,
    release_allocation,
)
from src.domain.errors import InvalidValue


def demand(confirmed="3"):
    now = datetime.now(UTC)
    allocation = Allocation(
        str(uuid4()),
        "supplier:synthetic-partial",
        Decimal(7),
        now,
        AllocationState.CONFIRMED,
        confirmed_pending_quantity=Decimal(confirmed),
    )
    return Demand(
        str(uuid4()),
        DemandKind.INVENTORY,
        "원두",
        now,
        now + timedelta(hours=1),
        Decimal(7),
        allocations=(allocation,),
    )


def test_partial_ack_is_neither_full_confirmation_nor_free_capacity():
    item = demand()
    assert item.confirmed_pending == Decimal(3)
    assert item.potential_pending == Decimal(4)
    assert item.occupied == Decimal(7) and item.room == 0
    assert not item.fulfilled


def test_explicit_zero_is_not_a_current_full_ack_from_the_historical_state():
    item = demand("0")
    assert item.confirmed_pending == 0 and item.potential_pending == 7


def test_actual_receipt_counts_once_against_the_partial_confirmation():
    item = demand()
    result = receive_allocation(item, item.allocations[0].allocation_id, Decimal(2))
    assert result.applied
    assert result.demand.received == 2
    assert result.demand.confirmed_pending == 1
    assert result.demand.potential_pending == 4
    assert result.demand.occupied == 7


@pytest.mark.parametrize("cancelled,confirmed,unknown", [(1, 2, 4), (5, 0, 2)])
def test_explicit_cancellation_releases_only_its_recorded_amount(cancelled, confirmed, unknown):
    item = demand()
    result = release_allocation(item, item.allocations[0].allocation_id, Decimal(cancelled))
    assert result.applied
    assert result.demand.confirmed_pending == confirmed
    assert result.demand.potential_pending == unknown
    assert result.demand.occupied == 7 - cancelled


def test_later_full_acceptance_can_confirm_the_remaining_quantity():
    item = demand()
    result = confirm_allocation(item, item.allocations[0].allocation_id)
    assert result.applied
    assert result.demand.confirmed_pending == 7
    assert result.demand.potential_pending == 0


@pytest.mark.parametrize("quantity", ["-1", "8", "NaN"])
def test_partial_confirmation_is_a_bounded_quantity(quantity):
    with pytest.raises(InvalidValue):
        demand(quantity)
