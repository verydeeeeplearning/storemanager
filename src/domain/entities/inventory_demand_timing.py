"""Delivery coverage for one conserved inventory demand at its exact deadline."""

from datetime import datetime
from decimal import Decimal, localcontext

from src.domain.entities.demand_allocation import Demand
from src.domain.entities.inventory_supply_timing import InboundLot
from src.domain.errors import InvalidValue
from src.domain.services.korea_time import KST


def inventory_demand_timing(
    demand: Demand, lots: tuple[InboundLot, ...], *, observed_at: datetime
) -> dict[str, str | bool]:
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise InvalidValue("demand timing observation needs its time zone")
    with localcontext() as ctx:
        ctx.prec = 48
        pending = sum((lot.quantity for lot in lots), Decimal(0))
        accepted = sum((lot.confirmed for lot in lots), Decimal(0))
        if (
            pending != demand.confirmed_pending + demand.potential_pending
            or accepted != demand.confirmed_pending
        ):
            raise InvalidValue("delivery lots must match this demand's complete pending balance")
        confirmed, potential, after, unknown, overdue = (Decimal(0) for _ in range(5))
        for lot in lots:
            if lot.expected_at is None:
                unknown += lot.quantity
            elif lot.expected_at < observed_at:
                overdue += lot.quantity
            elif lot.expected_at > demand.needed_until:
                after += lot.quantity
            else:
                confirmed += lot.confirmed
                potential += lot.quantity - lot.confirmed
        quantities = {
            "pending_quantity": pending,
            "confirmed_by_deadline_quantity": confirmed,
            "potential_by_deadline_quantity": potential,
            "after_deadline_quantity": after,
            "arrival_unknown_quantity": unknown,
            "overdue_quantity": overdue,
            "missing_received_quantity": max(Decimal(0), demand.quantity - demand.received),
            "uncovered_by_confirmed_deadline_quantity": max(
                Decimal(0), demand.quantity - demand.received - confirmed
            ),
            "received_and_pending_quantity": demand.occupied,
        }
    return {
        "needed_from": demand.needed_from.astimezone(KST).isoformat(),
        "needed_until": demand.needed_until.astimezone(KST).isoformat(),
        "supply_basis": "this_demand_allocations_only",
        "delivery_guaranteed": False,
        **{key: format(value, "f") for key, value in quantities.items()},
    }
