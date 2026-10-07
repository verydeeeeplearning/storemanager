from __future__ import annotations

from datetime import date

import pytest
from src.application.use_cases import phase2_operations as operations
from src.domain.entities.phase2_operations import (
    InventoryPosition,
    LocationChecklistRule,
    RoadmapStage,
)
from src.domain.errors import CrossTenantAccess

TENANT = "tenant-a"


def _inventory(*, tenant_id: str = TENANT) -> InventoryPosition:
    return InventoryPosition(
        tenant_id=tenant_id,
        item_id="beans",
        on_hand_units=4,
        daily_usage_units=2,
        unit_cost_krw=1_000,
        lead_time_days=2,
        target_cover_days=3,
    )


def _recommendation():
    return operations.recommend_order(
        tenant_id=TENANT, inventory=_inventory(), as_of=date(2026, 7, 13)
    )


def test_order_recommendation_has_depletion_timing_quantity_and_amount():
    rec = _recommendation()

    assert rec.depletion_on == date(2026, 7, 15)
    assert rec.reorder_on == date(2026, 7, 13)
    assert rec.quantity == 6
    assert rec.total_amount_krw == 6_000


def test_zero_usage_needs_no_order_and_has_no_fake_depletion_date():
    inventory = InventoryPosition(
        tenant_id=TENANT,
        item_id="cups",
        on_hand_units=10,
        daily_usage_units=0,
        unit_cost_krw=100,
        lead_time_days=2,
        target_cover_days=3,
    )

    rec = operations.recommend_order(tenant_id=TENANT, inventory=inventory, as_of=date(2026, 7, 13))

    assert rec.quantity == 0
    assert rec.depletion_on is None
    assert rec.reorder_on is None


def test_order_recommendation_rejects_cross_tenant_input():
    with pytest.raises(CrossTenantAccess):
        operations.recommend_order(
            tenant_id=TENANT,
            inventory=_inventory(tenant_id="tenant-b"),
            as_of=date(2026, 7, 13),
        )


def test_legacy_auto_order_entrypoint_is_absent():
    assert not hasattr(operations, "execute_auto_order")


def test_roadmap_consumes_plan17_brief_without_redefining_it():
    roadmap = operations.build_franchise_roadmap(
        tenant_id=TENANT,
        location_brief={
            "tenant_id": TENANT,
            "brief_id": "brief-17",
            "metrics": {"foot_traffic": 120.0, "competitor_count": 7.0},
        },
        stages=(RoadmapStage("준비", ("입지 검토 완료",)),),
        checklist_rules=(
            LocationChecklistRule("foot_traffic", "유동인구", minimum=100),
            LocationChecklistRule("competitor_count", "경쟁점 적정", minimum=10),
        ),
    )

    assert roadmap.source_brief_ref == "brief-17"
    assert [item.passed for item in roadmap.checklist] == [True, False]
    assert roadmap.stages[0].exit_criteria == ("입지 검토 완료",)


def test_roadmap_rejects_cross_tenant_plan17_brief():
    with pytest.raises(CrossTenantAccess):
        operations.build_franchise_roadmap(
            tenant_id=TENANT,
            location_brief={"tenant_id": "tenant-b", "brief_id": "b", "metrics": {}},
            stages=(RoadmapStage("준비", ("검토",)),),
            checklist_rules=(),
        )


def test_operations_module_has_no_tax_filing_or_submission_entrypoint():
    assert not any(
        name.startswith(("submit", "file_tax"))
        for name in dir(operations)
        if not name.startswith("_")
    )
