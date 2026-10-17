"""PLAN_40 WP6-B deterministic inventory/unit/policy contract."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from src.application.use_cases.phase2_operations import recommend_order_with_policy
from src.domain.entities.phase2_operations import InventoryPolicy, InventorySnapshotLine
from src.domain.errors import CrossTenantAccess, InvalidValue


def _policy() -> InventoryPolicy:
    return InventoryPolicy(
        tenant_id="tenant-a",
        store_id="store-a",
        item_id="beans",
        unit="kg",
        target_cover_days=3,
        safety_stock_units=1,
        lead_time_days=2,
        pack_size=4,
        min_order_qty=6,
        supplier_id="supplier-a",
        version=1,
    )


def _line(*, unit: str = "kg") -> InventorySnapshotLine:
    return InventorySnapshotLine(
        tenant_id="tenant-a",
        item_id="beans",
        quantity=4,
        unit=unit,
        daily_usage_units=2,
        unit_cost_krw=1_000,
        confidence=0.9,
    )


def test_policy_rounds_projected_need_to_pack_and_minimum() -> None:
    projection = recommend_order_with_policy(
        tenant_id="tenant-a",
        inventory=_line(),
        policy=_policy(),
        as_of=date(2026, 7, 14),
    )

    assert projection.depletion_on == date(2026, 7, 16)
    assert projection.projected_need_units == 7
    assert projection.recommended_quantity == 8
    assert projection.expected_cost_krw == 8_000
    assert projection.formula_inputs == {
        "target_period_demand": 10,
        "safety_stock": 1,
        "usable_on_hand": 4,
        "confirmed_inbound": 0,
        "supplier_confirmed_inbound": 0,
        "potential_inbound": 0,
        "recorded_order_balance_quantity": 0,
        "uncovered_without_potential_inbound": 7,
    }
    assert projection.rounding_reason == "pack_size=4;min_order_qty=6"


def test_policy_blocks_unknown_unit_conversion_and_cross_tenant_input() -> None:
    with pytest.raises(InvalidValue, match="unit conversion"):
        recommend_order_with_policy(
            tenant_id="tenant-a",
            inventory=_line(unit="g"),
            policy=_policy(),
            as_of=date(2026, 7, 14),
        )

    with pytest.raises(CrossTenantAccess):
        recommend_order_with_policy(
            tenant_id="tenant-b",
            inventory=_line(),
            policy=_policy(),
            as_of=date(2026, 7, 14),
        )


@pytest.mark.parametrize(
    "on_hand,daily_usage,cover,lead",
    [
        ("0.999999999", 0.2, 3, 2),
        ("729999999.999999999", 1_000_000, 365, 365),
    ],
)
def test_fractional_count_crossing_pack_boundary_is_never_lost_to_float_rounding(
    on_hand,
    daily_usage,
    cover,
    lead,
) -> None:
    policy = replace(
        _policy(),
        safety_stock_units=0,
        pack_size=1,
        min_order_qty=0,
        target_cover_days=cover,
        lead_time_days=lead,
    )
    projection = recommend_order_with_policy(
        tenant_id="tenant-a",
        policy=policy,
        as_of=date(2026, 10, 16),
        inventory=replace(_line(), quantity=Decimal(on_hand), daily_usage_units=daily_usage),
    )
    assert projection.projected_need_units == Decimal("0.000000001")
    assert projection.recommended_quantity == 1


def test_large_valid_stock_has_no_fabricated_or_overflowing_depletion_date():
    projection = recommend_order_with_policy(
        tenant_id="tenant-a",
        policy=_policy(),
        as_of=date(2026, 10, 16),
        inventory=replace(_line(), quantity=Decimal("1000000000000"), daily_usage_units=1),
    )
    assert projection.recommended_quantity == 0
    assert projection.depletion_on is None and projection.reorder_on is None


def test_unknown_inbound_blocks_duplicate_order_without_claiming_confirmed_coverage():
    policy = replace(
        _policy(),
        target_cover_days=7,
        lead_time_days=0,
        safety_stock_units=0,
        pack_size=1,
        min_order_qty=0,
    )
    projection = recommend_order_with_policy(
        tenant_id="tenant-a",
        policy=policy,
        as_of=date(2026, 10, 16),
        inventory=replace(_line(), quantity=Decimal(2), daily_usage_units=1),
        confirmed_inbound=Decimal(1),
        potential_inbound=Decimal(4),
    )
    assert projection.recommended_quantity == 0
    assert projection.formula_inputs["confirmed_inbound"] == 5  # retained historical alias
    assert projection.formula_inputs["supplier_confirmed_inbound"] == 1
    assert projection.formula_inputs["potential_inbound"] == 4
    assert projection.formula_inputs["recorded_order_balance_quantity"] == 5
    assert projection.formula_inputs["uncovered_without_potential_inbound"] == 4
    assert projection.depletion_on == date(2026, 10, 18)


@pytest.mark.parametrize("quantity", [Decimal(-1), Decimal("NaN"), Decimal("Infinity")])
def test_unknown_inbound_is_a_finite_nonnegative_quantity(quantity):
    with pytest.raises(InvalidValue):
        recommend_order_with_policy(
            tenant_id="tenant-a",
            policy=_policy(),
            inventory=_line(),
            as_of=date(2026, 10, 16),
            potential_inbound=quantity,
        )
