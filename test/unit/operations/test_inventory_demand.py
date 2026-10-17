"""A substitute covers inventory demand only with an explicit, exact equivalence."""

from decimal import Decimal

import pytest
from src.domain.entities.inventory_demand import (
    InventoryDemandSpec,
    InventorySubstitution,
    supplier_source_quantity,
)
from src.domain.errors import InvalidValue


def test_primary_stock_uses_the_existing_metric_conversion_without_guessing_packages():
    spec = InventoryDemandSpec("beans", "kg")
    assert spec.equivalent("beans", Decimal("0.000000001"), "g") == Decimal("0.000000000001")
    with pytest.raises(InvalidValue):
        spec.equivalent("beans", Decimal(1), "box")


def test_substitute_uses_the_declared_unit_and_keeps_derived_precision():
    spec = InventoryDemandSpec(
        "beans", "kg", (InventorySubstitution("decaf", "g", Decimal("0.0009")),)
    )
    assert spec.equivalent("decaf", Decimal("0.000000001"), "g") == Decimal("0.0000000000009")
    assert spec.equivalent("decaf", Decimal(1), "kg") == Decimal("0.9")
    with pytest.raises(InvalidValue):
        spec.equivalent("different", Decimal(1), "kg")


def test_duplicate_substitutes_or_unbounded_ratios_are_not_a_conservation_basis():
    entry = InventorySubstitution("decaf", "g", Decimal("0.0009"))
    with pytest.raises(InvalidValue):
        InventoryDemandSpec("beans", "kg", (entry, entry))
    with pytest.raises(InvalidValue):
        InventorySubstitution("decaf", "g", Decimal("NaN"))


def test_cancelling_an_equivalent_quantity_never_rounds_its_supplier_stock_unit():
    assert supplier_source_quantity(Decimal("0.0009"), Decimal(7), Decimal("0.0063")) == 1
    assert supplier_source_quantity(Decimal("9e-13"), Decimal(7), Decimal("0.0063")) == Decimal(
        "1e-9"
    )
    with pytest.raises(InvalidValue, match="nine places"):
        supplier_source_quantity(Decimal("0.0001"), Decimal(7), Decimal("0.0063"))
