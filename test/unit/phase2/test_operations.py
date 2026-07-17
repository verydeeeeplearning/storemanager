from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from src.application.use_cases import phase2_operations as operations
from src.domain.entities.margin import ParkingReserve
from src.domain.entities.phase2_operations import (
    BrandMembership,
    BrandScope,
    InventoryPosition,
    LocationChecklistRule,
    ObjectionStatus,
    OrderExecutionPolicy,
    OrderExecutionStatus,
    RoadmapStage,
    StaffSummary,
    TaxEstimateInput,
    TaxReviewStatus,
    WorkspaceItem,
)
from src.domain.errors import ConsentRequired, CrossTenantAccess, PermissionDenied
from src.domain.value_objects.approval import ApprovalContract, ExactApproval
from src.domain.value_objects.enums import Role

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


def _order_approval(*, contract: ApprovalContract = ApprovalContract.A2) -> ExactApproval:
    recommendation = _recommendation()
    return ExactApproval(
        approval_ref="approval:order-1",
        contract=contract,
        tenant_id=TENANT,
        target_kind="supplier_order",
        target_id=recommendation.item_id,
        payload_hash=operations.order_approval_payload_hash(recommendation),
    )


def test_approved_order_requires_exact_a2_before_callback():
    calls: list[int] = []

    execution = operations.execute_approved_order(
        tenant_id=TENANT,
        recommendation=_recommendation(),
        policy=OrderExecutionPolicy(tenant_id=TENANT, max_order_krw=6_000),
        approval=_order_approval(),
        executor=lambda rec: calls.append(rec.quantity) or "receipt-1",
    )

    assert calls == [6]
    assert execution.status is OrderExecutionStatus.PROVIDER_ACCEPTED
    assert execution.receipt_ref == "receipt-1"

    calls.clear()
    with pytest.raises(PermissionDenied):
        operations.execute_approved_order(
            tenant_id=TENANT,
            recommendation=_recommendation(),
            policy=OrderExecutionPolicy(
                tenant_id=TENANT, max_order_krw=10_000, kill_switch=True
            ),
            approval=_order_approval(),
            executor=lambda rec: calls.append(rec.quantity) or "must-not-run",
        )
    assert calls == []


def test_approved_order_rejects_non_a2_or_changed_payload():
    calls: list[int] = []
    with pytest.raises(PermissionDenied, match="exact A2"):
        operations.execute_approved_order(
            tenant_id=TENANT,
            recommendation=_recommendation(),
            policy=OrderExecutionPolicy(tenant_id=TENANT, max_order_krw=6_000),
            approval=_order_approval(contract=ApprovalContract.A1),
            executor=lambda rec: calls.append(rec.quantity) or "must-not-run",
        )

    changed = operations.recommend_order(
        tenant_id=TENANT,
        inventory=InventoryPosition(
            tenant_id=TENANT,
            item_id="beans",
            on_hand_units=2,
            daily_usage_units=2,
            unit_cost_krw=1_000,
            lead_time_days=2,
            target_cover_days=3,
        ),
        as_of=date(2026, 7, 13),
    )
    with pytest.raises(PermissionDenied, match="exact A2"):
        operations.execute_approved_order(
            tenant_id=TENANT,
            recommendation=changed,
            policy=OrderExecutionPolicy(tenant_id=TENANT, max_order_krw=20_000),
            approval=_order_approval(),
            executor=lambda rec: calls.append(rec.quantity) or "must-not-run",
        )
    assert calls == []


def test_approved_order_rejects_amount_above_cap():
    with pytest.raises(PermissionDenied):
        operations.execute_approved_order(
            tenant_id=TENANT,
            recommendation=_recommendation(),
            policy=OrderExecutionPolicy(tenant_id=TENANT, max_order_krw=5_999),
            approval=_order_approval(),
            executor=lambda _rec: "must-not-run",
        )


def test_approved_order_can_cancel_through_injected_callback():
    execution = operations.execute_approved_order(
        tenant_id=TENANT,
        recommendation=_recommendation(),
        policy=OrderExecutionPolicy(tenant_id=TENANT, max_order_krw=6_000),
        approval=_order_approval(),
        executor=lambda _rec: "receipt-1",
    )
    rolled_back: list[str] = []

    result = operations.cancel_approved_order(
        tenant_id=TENANT,
        execution=execution,
        rollback=lambda receipt: rolled_back.append(receipt),
    )

    assert rolled_back == ["receipt-1"]
    assert result.status is OrderExecutionStatus.CANCEL_CONFIRMED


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


def _tax_input(*, tenant_id: str = TENANT) -> TaxEstimateInput:
    return TaxEstimateInput(
        tenant_id=tenant_id,
        gross_sales_krw=10_000_000,
        deductible_expenses_krw=4_000_000,
        estimated_rate=Decimal("0.10"),
        parking_reserve=ParkingReserve(
            base_krw=2_000_000,
            rate=0.1,
            suggested_krw=200_000,
            disclaimer="기존 MON-02 산식",
        ),
    )


def test_tax_work_fails_closed_without_legal_approval():
    with pytest.raises(PermissionDenied):
        operations.prepare_tax_review_package(
            tenant_id=TENANT,
            inputs=_tax_input(),
            legal_review_approved=False,
            tax_accountant_id="tax-pro-1",
            rule_ref="tax-rule-2026",
        )


def test_tax_output_is_human_review_package_and_reuses_parking_reserve():
    inputs = _tax_input()
    package = operations.prepare_tax_review_package(
        tenant_id=TENANT,
        inputs=inputs,
        legal_review_approved=True,
        tax_accountant_id="tax-pro-1",
        rule_ref="tax-rule-2026",
    )

    assert package.estimate.taxable_base_krw == 6_000_000
    assert package.estimate.estimated_tax_krw == 600_000
    assert package.parking_reserve is inputs.parking_reserve
    assert package.status is TaxReviewStatus.AWAITING_TAX_ACCOUNTANT
    assert package.filing_allowed is False
    assert package.submission_allowed is False
    assert not any(
        name.startswith(("submit", "file_tax"))
        for name in dir(operations)
        if not name.startswith("_")
    )


def test_tax_package_rejects_cross_tenant_input():
    with pytest.raises(CrossTenantAccess):
        operations.prepare_tax_review_package(
            tenant_id=TENANT,
            inputs=_tax_input(tenant_id="tenant-b"),
            legal_review_approved=True,
            tax_accountant_id="tax-pro-1",
            rule_ref="tax-rule-2026",
        )


def _membership(
    *,
    role: Role = Role.STAFF,
    consent_ref: str = "consent-1",
    objection_status: ObjectionStatus = ObjectionStatus.NONE,
) -> BrandMembership:
    return BrandMembership(
        tenant_id=TENANT,
        user_id="staff-1" if role is Role.STAFF else "manager-1",
        role=role,
        scopes=(BrandScope("brand-1", ("store-1", "store-2")),),
        consent_ref=consent_ref,
        monitoring_notice_ref="notice-1",
        objection_status=objection_status,
    )


def _work_item(*, tenant_id: str = TENANT, brand_id: str = "brand-1") -> WorkspaceItem:
    return WorkspaceItem(
        tenant_id=tenant_id,
        brand_id=brand_id,
        store_id="store-1",
        assignee_id="staff-1",
        item_id="task-1",
        kind="photo",
        status="pending",
    )


def test_staff_workspace_enforces_consent_and_open_objection():
    with pytest.raises(ConsentRequired):
        operations.build_staff_workspace(
            tenant_id=TENANT,
            membership=_membership(consent_ref=""),
            brand_id="brand-1",
            store_id="store-1",
            items=(_work_item(),),
        )

    with pytest.raises(PermissionDenied):
        operations.build_staff_workspace(
            tenant_id=TENANT,
            membership=_membership(objection_status=ObjectionStatus.OPEN),
            brand_id="brand-1",
            store_id="store-1",
            items=(_work_item(),),
        )

    string_objection = BrandMembership(
        tenant_id=TENANT,
        user_id="staff-1",
        role=Role.STAFF,
        scopes=(BrandScope("brand-1", ("store-1",)),),
        consent_ref="consent-1",
        monitoring_notice_ref="notice-1",
        objection_status="open",  # type: ignore[arg-type] - serialized boundary input
    )
    with pytest.raises(PermissionDenied):
        operations.build_staff_workspace(
            tenant_id=TENANT,
            membership=string_objection,
            brand_id="brand-1",
            store_id="store-1",
            items=(_work_item(),),
        )


def test_staff_workspace_enforces_tenant_brand_store_and_assignee_scope():
    workspace = operations.build_staff_workspace(
        tenant_id=TENANT,
        membership=_membership(),
        brand_id="brand-1",
        store_id="store-1",
        items=(_work_item(),),
    )
    assert workspace.user_id == "staff-1"
    assert workspace.items[0].item_id == "task-1"

    with pytest.raises(CrossTenantAccess):
        operations.build_staff_workspace(
            tenant_id=TENANT,
            membership=_membership(),
            brand_id="brand-1",
            store_id="store-1",
            items=(_work_item(tenant_id="tenant-b"),),
        )

    with pytest.raises(PermissionDenied):
        operations.build_staff_workspace(
            tenant_id=TENANT,
            membership=_membership(),
            brand_id="brand-2",
            store_id="store-1",
            items=(),
        )


def test_manager_view_enforces_scope_staff_consent_and_objection():
    manager = _membership(role=Role.STORE_MGR)
    summary = StaffSummary(
        tenant_id=TENANT,
        brand_id="brand-1",
        store_id="store-1",
        staff_id="staff-1",
        pending_tasks=2,
        attendance_status="working",
        consent_ref="consent-1",
    )

    view = operations.build_manager_view(
        tenant_id=TENANT,
        membership=manager,
        brand_id="brand-1",
        staff=(summary,),
    )
    assert view.store_ids == ("store-1",)
    assert view.staff == (summary,)

    with pytest.raises(ConsentRequired):
        operations.build_manager_view(
            tenant_id=TENANT,
            membership=manager,
            brand_id="brand-1",
            staff=(StaffSummary(**{**summary.__dict__, "consent_ref": ""}),),
        )

    with pytest.raises(PermissionDenied):
        operations.build_manager_view(
            tenant_id=TENANT,
            membership=manager,
            brand_id="brand-1",
            staff=(
                StaffSummary(
                    **{
                        **summary.__dict__,
                        "objection_status": ObjectionStatus.OPEN,
                    }
                ),
            ),
        )

    with pytest.raises(PermissionDenied):
        operations.build_manager_view(
            tenant_id=TENANT,
            membership=manager,
            brand_id="brand-outside-scope",
            staff=(),
        )
