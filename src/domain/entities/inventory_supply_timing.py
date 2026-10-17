"""Quantity acceptance and scheduled delivery within a local order period are separate facts."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext

from src.domain.errors import InvalidValue
from src.domain.services.korea_time import KST


def _nonnegative(value: Decimal) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise InvalidValue("inventory timing quantities must be finite and nonnegative")


@dataclass(frozen=True)
class InboundLot:
    quantity: Decimal
    confirmed: Decimal
    expected_at: datetime | None
    assigned_from: datetime | None = None
    assigned_quantity: Decimal = Decimal(0)
    assigned_confirmed: Decimal = Decimal(0)

    def __post_init__(self) -> None:
        _nonnegative(self.quantity)
        _nonnegative(self.confirmed)
        _nonnegative(self.assigned_quantity)
        _nonnegative(self.assigned_confirmed)
        if self.confirmed > self.quantity:
            raise InvalidValue("accepted pending supply cannot exceed recorded pending supply")
        if self.expected_at is not None and (
            self.expected_at.tzinfo is None or self.expected_at.utcoffset() is None
        ):
            raise InvalidValue("expected delivery needs its time zone")
        if (
            self.assigned_quantity > self.quantity
            or self.assigned_confirmed > min(self.confirmed, self.assigned_quantity)
            or self.assigned_quantity - self.assigned_confirmed > self.quantity - self.confirmed
        ):
            raise InvalidValue("period assignment must conserve its source quantities")
        if self.assigned_quantity > 0 and self.assigned_from is None:
            raise InvalidValue("assigned inbound needs its demand period")
        if self.assigned_from is not None and (
            self.assigned_from.tzinfo is None or self.assigned_from.utcoffset() is None
        ):
            raise InvalidValue("assigned demand period needs its time zone")


def _period_end(as_of: date, horizon_days: int) -> date:
    if type(horizon_days) is not int or not 0 <= horizon_days <= (date.max - as_of).days:
        raise InvalidValue("inventory horizon exceeds its supported calendar period")
    return as_of + timedelta(days=horizon_days)


def later_demand_inbound(
    lots: tuple[InboundLot, ...], *, as_of: date, horizon_days: int
) -> tuple[Decimal, Decimal]:
    end = _period_end(as_of, horizon_days)
    with localcontext() as ctx:
        ctx.prec = 48
        confirmed, potential = Decimal(0), Decimal(0)
        for lot in lots:
            if lot.assigned_from is not None and lot.assigned_from.astimezone(KST).date() >= end:
                confirmed += lot.assigned_confirmed
                potential += lot.assigned_quantity - lot.assigned_confirmed
        return confirmed, potential


def inventory_supply_timing(
    lots: tuple[InboundLot, ...],
    *,
    as_of: date,
    observed_at: datetime,
    horizon_days: int,
    target_quantity: Decimal,
    available_quantity: Decimal,
) -> dict[str, str | bool]:
    end = _period_end(as_of, horizon_days)
    _nonnegative(target_quantity)
    _nonnegative(available_quantity)
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise InvalidValue("supply timing observation needs its time zone")
    other_confirmed, other_potential = later_demand_inbound(
        lots, as_of=as_of, horizon_days=horizon_days
    )
    with localcontext() as ctx:
        ctx.prec = 48
        within, confirmed, after, unknown, overdue, before = (Decimal(0) for _ in range(6))
        for lot in lots:
            arrival = lot.expected_at.astimezone(KST).date() if lot.expected_at else None
            if arrival is None:
                unknown += lot.quantity
            elif lot.expected_at is not None and lot.expected_at < observed_at:
                overdue += lot.quantity
            elif arrival < as_of:
                before += lot.quantity
            elif arrival >= end:
                after += lot.quantity
            else:
                within += lot.quantity
                assigned_later = (
                    lot.assigned_from is not None
                    and lot.assigned_from.astimezone(KST).date() >= end
                )
                confirmed += lot.confirmed - (lot.assigned_confirmed if assigned_later else 0)
        quantities = {
            "recorded_pending_quantity": within + after + unknown + overdue + before,
            "scheduled_before_period_quantity": before,
            "scheduled_in_period_quantity": within,
            "confirmed_in_period_quantity": confirmed,
            "scheduled_after_period_quantity": after,
            "arrival_unknown_quantity": unknown,
            "overdue_quantity": overdue,
            "uncovered_within_period_quantity": max(
                Decimal(0), target_quantity - available_quantity - confirmed
            ),
        }
        if other_confirmed + other_potential > 0:
            quantities["other_period_inbound_quantity"] = other_confirmed + other_potential
            quantities["period_occupied_inbound_quantity"] = (
                quantities["recorded_pending_quantity"] - other_confirmed - other_potential
            )
    return {
        "period_start": as_of.isoformat(),
        "period_end_exclusive": end.isoformat(),
        "time_zone": "Asia/Seoul",
        "schedule_basis": "manual_order_and_delivery_facts",
        "quantity_basis": "recorded_pending_in_current_policy_unit",
        "delivery_guaranteed": False,
        **{
            key: format(value, "f").rstrip("0").rstrip(".")
            if "." in format(value, "f")
            else format(value, "f")
            for key, value in quantities.items()
        },
    }
