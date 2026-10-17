"""Physical stock commitments, distinct from prospective/UNKNOWN inbound supply."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from src.domain.entities.inventory_ledger import convert_stock_units, stock_quantity
from src.domain.errors import InvalidValue

ReservationEventKind = Literal["consume", "release"]


def _aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue("stock reservation times must be timezone-aware")


@dataclass(frozen=True)
class StockReservation:
    reservation_id: str
    tenant_id: str
    store_id: str
    sku: str
    quantity: Decimal
    unit: str
    created_at: datetime
    expires_at: datetime
    consumed: Decimal = Decimal(0)
    released: Decimal = Decimal(0)

    def __post_init__(self) -> None:
        if not all((self.reservation_id, self.tenant_id, self.store_id, self.sku, self.unit)):
            raise InvalidValue("stock reservation requires its identity and unit")
        if stock_quantity(self.quantity) <= 0:
            raise InvalidValue("stock reservation quantity must be positive")
        if any(stock_quantity(value, derived=True) < 0 for value in (self.consumed, self.released)):
            raise InvalidValue("stock reservation counters cannot be negative")
        if self.consumed + self.released > self.quantity:
            raise InvalidValue("consumption and release cannot exceed the commitment")
        _aware(self.created_at)
        _aware(self.expires_at)
        if not self.created_at < self.expires_at <= self.created_at + timedelta(days=14):
            raise InvalidValue("physical stock is held for at most fourteen days")

    @property
    def unsettled(self) -> Decimal:
        return self.quantity - self.consumed - self.released

    def reserved_at(self, now: datetime) -> Decimal:
        _aware(now)
        return self.unsettled if self.created_at <= now < self.expires_at else Decimal(0)


@dataclass(frozen=True)
class ReservationCommand:
    reservation_id: str
    tenant_id: str
    store_id: str
    kind: ReservationEventKind
    quantity: Decimal
    unit: str
    occurred_at: datetime


@dataclass(frozen=True)
class ReservationUpdate:
    reservation: StockReservation
    allocated_quantity: Decimal
    unallocated_quantity: Decimal
    # Canonical in the reservation's unit; persistence retains the raw physical input too.
    stock_delta: Decimal


def apply_reservation_event(
    reservation: StockReservation, command: ReservationCommand, *, now: datetime
) -> ReservationUpdate:
    if (command.reservation_id, command.tenant_id, command.store_id) != (
        reservation.reservation_id,
        reservation.tenant_id,
        reservation.store_id,
    ):
        raise InvalidValue("stock reservation event scope differs")
    _aware(now)
    _aware(command.occurred_at)
    if not reservation.created_at <= command.occurred_at <= now:
        raise InvalidValue("stock consumption or release must be an occurred fact")
    if stock_quantity(command.quantity, derived=command.kind == "release") <= 0:
        raise InvalidValue("stock reservation event quantity must be positive")
    quantity = stock_quantity(
        convert_stock_units(command.quantity, command.unit, reservation.unit), derived=True
    )
    if command.kind == "release":
        if quantity > reservation.unsettled:
            raise InvalidValue("cannot release more than the remaining commitment")
        changed = replace(reservation, released=reservation.released + quantity)
        return ReservationUpdate(changed, quantity, Decimal(0), Decimal(0))
    if command.kind != "consume":
        raise InvalidValue("stock reservation event kind is unsupported")
    allocated = (
        min(quantity, reservation.unsettled)
        if command.occurred_at < reservation.expires_at
        else Decimal(0)
    )
    changed = replace(reservation, consumed=reservation.consumed + allocated)
    return ReservationUpdate(changed, allocated, quantity - allocated, -quantity)
