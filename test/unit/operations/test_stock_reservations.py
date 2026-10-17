from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from src.domain.entities.stock_reservations import (
    ReservationCommand,
    StockReservation,
    apply_reservation_event,
)
from src.domain.errors import InvalidValue

NOW = datetime(2026, 10, 16, 1, tzinfo=UTC)


def reservation():
    return StockReservation(
        "r1",
        "tenant",
        "store",
        "beans",
        Decimal(3),
        "kg",
        NOW - timedelta(hours=1),
        NOW + timedelta(hours=1),
    )


def command(kind, quantity, *, unit="kg", **changes):
    return ReservationCommand(
        "r1",
        changes.get("tenant", "tenant"),
        "store",
        kind,
        Decimal(quantity),
        unit,
        changes.get("occurred_at", NOW),
    )


def test_partial_delivery_and_release_conserve_reserved_stock_with_exact_units():
    original = reservation()
    delivered = apply_reservation_event(original, command("consume", "1500", unit="g"), now=NOW)
    assert delivered.reservation.reserved_at(NOW) == Decimal("1.5")
    assert delivered.stock_delta == Decimal("-1.5") and delivered.allocated_quantity == Decimal(
        "1.5"
    )
    released = apply_reservation_event(delivered.reservation, command("release", "0.5"), now=NOW)
    assert released.reservation.reserved_at(NOW) == Decimal(1)
    assert released.stock_delta == 0 and original.reserved_at(NOW) == 3


def test_expiry_and_late_delivery_never_reopen_a_released_commitment():
    original = reservation()
    assert original.reserved_at(NOW + timedelta(hours=2)) == 0
    released = apply_reservation_event(original, command("release", "3"), now=NOW).reservation
    late = apply_reservation_event(released, command("consume", "2"), now=NOW)
    assert late.reservation.reserved_at(NOW) == 0
    assert late.allocated_quantity == 0 and late.unallocated_quantity == 2
    assert late.stock_delta == -2  # The physical fact remains recorded.


def test_overdelivery_is_physical_consumption_but_not_extra_reserved_fulfilment():
    result = apply_reservation_event(reservation(), command("consume", "4"), now=NOW)
    assert result.allocated_quantity == 3 and result.unallocated_quantity == 1
    assert result.stock_delta == -4 and result.reservation.reserved_at(NOW) == 0


def test_known_metric_conversion_keeps_twelve_derived_decimals_and_exclusive_expiry():
    tiny = apply_reservation_event(
        reservation(), command("consume", "0.000000001", unit="g"), now=NOW
    )
    assert tiny.allocated_quantity == Decimal("0.000000000001")
    assert tiny.reservation.reserved_at(NOW) == Decimal("2.999999999999")
    ended = reservation()
    boundary = apply_reservation_event(
        ended, command("consume", "1", occurred_at=ended.expires_at), now=ended.expires_at
    )
    assert boundary.allocated_quantity == 0 and boundary.unallocated_quantity == 1


@pytest.mark.parametrize(
    "event",
    [
        command("release", "4"),
        command("consume", "0"),
        command("consume", "-1"),
        command("consume", "1", tenant="foreign"),
        command("consume", "1", unit="box"),
        command("consume", "1", occurred_at=NOW + timedelta(minutes=1)),
    ],
)
def test_invalid_or_foreign_events_do_not_mutate_the_original(event):
    original = reservation()
    with pytest.raises(InvalidValue):
        apply_reservation_event(original, event, now=NOW)
    assert original.reserved_at(NOW) == 3
