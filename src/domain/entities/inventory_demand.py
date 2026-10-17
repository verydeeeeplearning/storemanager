"""Inventory identity and declared substitutions for the shared demand ledger."""

from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction

from src.domain.entities.inventory_ledger import convert_stock_units, stock_quantity
from src.domain.errors import InvalidValue


def supplier_source_quantity(
    canonical: Decimal, ordered: Decimal, ordered_equivalent: Decimal
) -> Decimal:
    """Invert the frozen line equivalence only when its source quantity is exact."""
    if (
        not all(value.is_finite() for value in (canonical, ordered, ordered_equivalent))
        or canonical < 0
        or ordered <= 0
        or ordered_equivalent <= 0
    ):
        raise InvalidValue("supplier conversion requires its nonnegative quantity and frozen ratio")
    scaled = Fraction(canonical) * Fraction(ordered) / Fraction(ordered_equivalent) * 10**9
    if scaled.denominator != 1:
        raise InvalidValue("supplier quantity must be exact to nine places in the order unit")
    with localcontext() as ctx:
        ctx.prec = 48
        return stock_quantity(Decimal(scaled.numerator).scaleb(-9))


def _label(value: str, maximum: int) -> None:
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or len(value) > maximum
    ):
        raise InvalidValue("inventory demand needs a bounded item and unit")


@dataclass(frozen=True)
class InventorySubstitution:
    sku: str
    unit: str
    equivalent_units: Decimal

    def __post_init__(self) -> None:
        _label(self.sku, 200)
        _label(self.unit, 30)
        if not self.equivalent_units.is_finite() or not 0 < self.equivalent_units <= 1_000_000:
            raise InvalidValue("substitution needs a positive bounded equivalence")
        stock_quantity(self.equivalent_units)


@dataclass(frozen=True)
class InventoryDemandSpec:
    sku: str
    unit: str
    substitutions: tuple[InventorySubstitution, ...] = ()

    def __post_init__(self) -> None:
        _label(self.sku, 200)
        _label(self.unit, 30)
        if not isinstance(self.substitutions, tuple) or len(self.substitutions) > 20:
            raise InvalidValue("inventory demand declares at most twenty substitutes")
        names = [item.sku for item in self.substitutions]
        if len(set(names)) != len(names) or self.sku in names:
            raise InvalidValue("substitute items are distinct from each other and the primary item")

    def equivalent(self, sku: str, quantity: Decimal, unit: str) -> Decimal:
        if stock_quantity(quantity) <= 0:
            raise InvalidValue("inventory supply quantity must be positive")
        with localcontext() as precision:
            precision.prec = 48
            if sku == self.sku:
                value = convert_stock_units(quantity, unit, self.unit)
            else:
                substitute = next((item for item in self.substitutions if item.sku == sku), None)
                if substitute is None:
                    raise InvalidValue("supply is not an allowed substitute of this demand")
                value = (
                    convert_stock_units(quantity, unit, substitute.unit)
                    * substitute.equivalent_units
                )
            # Nine source places + three metric places + nine equivalence places.
            if (
                not value.is_finite()
                or value > Decimal("1e21")
                or value != value.quantize(Decimal("1e-21"))
            ):
                raise InvalidValue("inventory supply equivalence exceeds its exact supported range")
            return value
