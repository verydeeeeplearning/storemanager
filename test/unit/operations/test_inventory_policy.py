"""PLAN_40 WP6-B deterministic inventory/unit/policy contract."""

from __future__ import annotations

from datetime import date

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
