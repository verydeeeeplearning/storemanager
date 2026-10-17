"""Stock evidence keeps physical counts, movements and reservations separate."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from typing import Literal

from src.domain.errors import InvalidValue

CONVERSION_VERSION = "metric-stock-v1"
SnapshotBasis = Literal["physical_count", "explicit", "unknown"]
StockState = Literal["complete", "inclusion_unknown", "negative_balance", "over_reserved"]
_METRIC_UNITS = {
    "g": ("mass", Decimal(1)),
    "kg": ("mass", Decimal(1000)),
    "ml": ("volume", Decimal(1)),
    "l": ("volume", Decimal(1000)),
}


def stock_quantity(value: Decimal, *, derived: bool = False) -> Decimal:
    # Raw facts have nine meaningful places; metric conversion and bounded sums may add three.
    bound = Decimal("100000000000000000000") if derived else Decimal("1000000000000")
    if not value.is_finite() or value.copy_abs() > bound:
        raise InvalidValue("stock quantity exceeds the supported range or decimal precision")
    with localcontext() as context:
        context.prec = 48
        if value != value.quantize(Decimal(1).scaleb(-12 if derived else -9)):
            raise InvalidValue("stock quantity exceeds the supported decimal precision")
    return value


def convert_stock_units(quantity: Decimal, source: str, target: str) -> Decimal:
    stock_quantity(quantity, derived=True)
    if source == target:
        return quantity
    left, right = _METRIC_UNITS.get(source.lower()), _METRIC_UNITS.get(target.lower())
    if left is None or right is None or left[0] != right[0]:
        raise InvalidValue("stock unit conversion is unavailable")
    with localcontext() as context:
        context.prec = 48
        return stock_quantity(quantity * left[1] / right[1], derived=True)


def _aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue("stock evidence time must be timezone aware")


@dataclass(frozen=True)
class StockMovement:
    ref: str
    tenant_id: str
    store_id: str
    sku: str
    quantity: Decimal
    unit: str
    occurred_at: datetime
    recorded_revision: int

    def __post_init__(self) -> None:
        if not all((self.ref, self.tenant_id, self.store_id, self.sku, self.unit)):
            raise InvalidValue("stock movement requires its source and scope")
        if stock_quantity(self.quantity) == 0 or self.recorded_revision <= 0:
            raise InvalidValue("stock movement requires nonzero quantity and positive revision")
        _aware(self.occurred_at)


@dataclass(frozen=True)
class StockSnapshot:
    tenant_id: str
    store_id: str
    sku: str
    quantity: Decimal
    unit: str
    observed_at: datetime
    known_revision: int
    basis: SnapshotBasis
    included_refs: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not all((self.tenant_id, self.store_id, self.sku, self.unit)):
            raise InvalidValue("stock snapshot requires its scope")
        if stock_quantity(self.quantity) < 0 or self.known_revision < 0:
            raise InvalidValue("stock snapshot cannot start with negative quantity or revision")
        if self.basis not in {"physical_count", "explicit", "unknown"}:
            raise InvalidValue("stock snapshot inclusion basis is unsupported")
        _aware(self.observed_at)


@dataclass(frozen=True)
class StockBalance:
    on_hand: Decimal
    reserved: Decimal
    available: Decimal | None
    state: StockState
    uncertain_refs: tuple[str, ...]


def reconcile_stock(
    snapshot: StockSnapshot, movements: tuple[StockMovement, ...], *, reserved: Decimal = Decimal(0)
) -> StockBalance:
    with localcontext() as context:
        context.prec = 48
        if stock_quantity(reserved, derived=True) < 0:
            raise InvalidValue("reserved stock cannot be negative")
        quantity = snapshot.quantity
        seen: set[str] = set()
        uncertain: list[str] = []
        for movement in movements:
            if (movement.tenant_id, movement.store_id, movement.sku) != (
                snapshot.tenant_id,
                snapshot.store_id,
                snapshot.sku,
            ):
                raise InvalidValue("stock movement scope differs from its snapshot")
            if movement.ref in seen:
                raise InvalidValue("duplicate stock movement reference")
            seen.add(movement.ref)
            before_count = movement.occurred_at <= snapshot.observed_at
            known = movement.recorded_revision <= snapshot.known_revision
            included = known and (
                (snapshot.basis == "physical_count" and before_count)
                or (snapshot.basis == "explicit" and movement.ref in snapshot.included_refs)
            )
            if included:
                continue
            if before_count and (not known or snapshot.basis == "unknown"):
                uncertain.append(movement.ref)
                continue
            quantity += convert_stock_units(movement.quantity, movement.unit, snapshot.unit)
        state: StockState = (
            "inclusion_unknown"
            if uncertain
            else "negative_balance"
            if quantity < 0
            else "over_reserved"
            if reserved > quantity
            else "complete"
        )
        return StockBalance(
            quantity,
            reserved,
            quantity - reserved if state == "complete" else None,
            state,
            tuple(sorted(uncertain)),
        )
