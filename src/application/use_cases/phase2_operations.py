"""PLAN 18/19/20/22의 순수 application entrypoint."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta
from math import ceil, isfinite
from typing import Any

from src.domain.entities.phase2_operations import (
    BrandMembership,
    FranchiseRoadmap,
    InventoryOrderProjection,
    InventoryPolicy,
    InventoryPosition,
    InventorySnapshotLine,
    LocationChecklistResult,
    LocationChecklistRule,
    ManagerViewVM,
    ObjectionStatus,
    OrderExecution,
    OrderExecutionPolicy,
    OrderExecutionStatus,
    OrderRecommendation,
    RoadmapStage,
    StaffSummary,
    StaffWorkspaceVM,
    TaxEstimate,
    TaxEstimateInput,
    TaxReviewPackage,
    WorkspaceItem,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    ExecutorRequired,
    InvalidValue,
    PermissionDenied,
)
from src.domain.value_objects.approval import (
    ApprovalContract,
    ExactApproval,
    canonical_payload_hash,
)
from src.domain.value_objects.enums import Role

OrderExecutor = Callable[[OrderRecommendation], str]
OrderRollback = Callable[[str], None]


def _require_tenant(expected: str, actual: str) -> None:
    if expected != actual:
        raise CrossTenantAccess(f"tenant 불일치: expected={expected!r}, actual={actual!r}")


def recommend_order(
    *, tenant_id: str, inventory: InventoryPosition, as_of: date
) -> OrderRecommendation:
    """현재 재고와 판매속도로 소진일·발주시점·목표 재고량을 결정한다."""
    _require_tenant(tenant_id, inventory.tenant_id)
    if inventory.daily_usage_units == 0:
        return OrderRecommendation(
            tenant_id=tenant_id,
            item_id=inventory.item_id,
            depletion_on=None,
            reorder_on=None,
            quantity=0,
            unit_cost_krw=inventory.unit_cost_krw,
        )

    depletion_on = as_of + timedelta(
        days=ceil(inventory.on_hand_units / inventory.daily_usage_units)
    )
    reorder_on = max(as_of, depletion_on - timedelta(days=inventory.lead_time_days))
    target_units = ceil(
        inventory.daily_usage_units * (inventory.lead_time_days + inventory.target_cover_days)
    )
    return OrderRecommendation(
        tenant_id=tenant_id,
        item_id=inventory.item_id,
        depletion_on=depletion_on,
        reorder_on=reorder_on,
        quantity=max(target_units - inventory.on_hand_units, 0),
        unit_cost_krw=inventory.unit_cost_krw,
    )


def recommend_order_with_policy(
    *,
    tenant_id: str,
    inventory: InventorySnapshotLine,
    policy: InventoryPolicy,
    as_of: date,
    confirmed_inbound: int = 0,
) -> InventoryOrderProjection:
    """Apply exact-unit policy and deterministic pack/minimum rounding."""

    _require_tenant(tenant_id, inventory.tenant_id)
    _require_tenant(tenant_id, policy.tenant_id)
    if inventory.item_id != policy.item_id:
        raise InvalidValue("inventory item과 policy item 불일치")
    if inventory.unit != policy.unit:
        raise InvalidValue("server-owned unit conversion 없음 — 해당 line block")
    if confirmed_inbound < 0:
        raise InvalidValue("confirmed inbound는 음수 불가")

    target_period_demand = ceil(
        inventory.daily_usage_units * (policy.lead_time_days + policy.target_cover_days)
    )
    need = max(
        target_period_demand + policy.safety_stock_units - inventory.quantity - confirmed_inbound,
        0,
    )
    rounded = (
        ceil(max(need, policy.min_order_qty) / policy.pack_size) * policy.pack_size if need else 0
    )
    if inventory.daily_usage_units:
        depletion_on = as_of + timedelta(
            days=ceil(inventory.quantity / inventory.daily_usage_units)
        )
        reorder_on = max(as_of, depletion_on - timedelta(days=policy.lead_time_days))
    else:
        depletion_on = None
        reorder_on = None
    return InventoryOrderProjection(
        tenant_id=tenant_id,
        store_id=policy.store_id,
        item_id=inventory.item_id,
        unit=inventory.unit,
        supplier_id=policy.supplier_id,
        policy_version=policy.version,
        depletion_on=depletion_on,
        reorder_on=reorder_on,
        projected_need_units=need,
        recommended_quantity=rounded,
        expected_cost_krw=rounded * inventory.unit_cost_krw,
        formula_inputs={
            "target_period_demand": target_period_demand,
            "safety_stock": policy.safety_stock_units,
            "usable_on_hand": inventory.quantity,
            "confirmed_inbound": confirmed_inbound,
        },
        rounding_reason=(f"pack_size={policy.pack_size};min_order_qty={policy.min_order_qty}"),
    )


def order_approval_payload_hash(recommendation: OrderRecommendation) -> str:
    """Canonical A2 payload; changing any priced line invalidates the approval."""

    return canonical_payload_hash(
        {
            "tenant_id": recommendation.tenant_id,
            "item_id": recommendation.item_id,
            "depletion_on": (
                recommendation.depletion_on.isoformat() if recommendation.depletion_on else None
            ),
            "reorder_on": (
                recommendation.reorder_on.isoformat() if recommendation.reorder_on else None
            ),
            "quantity": recommendation.quantity,
            "unit_cost_krw": recommendation.unit_cost_krw,
            "total_amount_krw": recommendation.total_amount_krw,
        }
    )


def execute_approved_order(
    *,
    tenant_id: str,
    recommendation: OrderRecommendation,
    policy: OrderExecutionPolicy,
    approval: ExactApproval,
    executor: OrderExecutor,
) -> OrderExecution:
    """Execute only the exact supplier-order payload approved under contract A2."""
    _require_tenant(tenant_id, recommendation.tenant_id)
    _require_tenant(tenant_id, policy.tenant_id)
    _require_tenant(tenant_id, approval.tenant_id)
    if (
        approval.contract is not ApprovalContract.A2
        or approval.target_kind != "supplier_order"
        or approval.target_id != recommendation.item_id
        or approval.payload_hash != order_approval_payload_hash(recommendation)
    ):
        raise PermissionDenied("발주는 exact A2 승인 payload와 일치해야 함")
    if policy.kill_switch:
        raise PermissionDenied("발주 kill switch 활성")
    if recommendation.quantity == 0:
        raise PermissionDenied("발주 추천량 0 — 외부 실행 금지")
    if recommendation.total_amount_krw > policy.max_order_krw:
        raise PermissionDenied("승인 발주 금액 cap 초과 — 재검토 필요")
    if executor is None:
        raise ExecutorRequired("승인 발주 executor 필수")
    receipt_ref = executor(recommendation)
    if not receipt_ref.strip():
        raise InvalidValue("외부 발주 receipt_ref 필수")
    return OrderExecution(
        tenant_id=tenant_id,
        recommendation=recommendation,
        receipt_ref=receipt_ref,
    )


def cancel_approved_order(
    *, tenant_id: str, execution: OrderExecution, rollback: OrderRollback
) -> OrderExecution:
    """외부 executor가 돌려준 receipt를 이용해 실행된 발주를 명시적으로 취소한다."""
    _require_tenant(tenant_id, execution.tenant_id)
    _require_tenant(tenant_id, execution.recommendation.tenant_id)
    if execution.status is not OrderExecutionStatus.PROVIDER_ACCEPTED:
        raise PermissionDenied("provider accepted 상태의 발주만 취소 가능")
    if rollback is None:
        raise ExecutorRequired("승인 발주 cancel callback 필수")
    rollback(execution.receipt_ref)
    return OrderExecution(
        tenant_id=tenant_id,
        recommendation=execution.recommendation,
        receipt_ref=execution.receipt_ref,
        status=OrderExecutionStatus.CANCEL_CONFIRMED,
    )


def build_franchise_roadmap(
    *,
    tenant_id: str,
    location_brief: Mapping[str, Any],
    stages: Sequence[RoadmapStage],
    checklist_rules: Sequence[LocationChecklistRule],
) -> FranchiseRoadmap:
    """PLAN_17 소유 LocationBrief의 최소 mapping을 소비해 PLAN_19 산출물만 만든다."""
    _require_tenant(tenant_id, str(location_brief.get("tenant_id") or ""))
    brief_ref = str(location_brief.get("brief_id") or "")
    metrics = location_brief.get("metrics")
    if not brief_ref or not isinstance(metrics, Mapping):
        raise InvalidValue("PLAN_17 location brief에 brief_id·metrics 필수")

    checklist: list[LocationChecklistResult] = []
    for rule in checklist_rules:
        raw = metrics.get(rule.metric)
        observed = (
            float(raw)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool) and isfinite(raw)
            else None
        )
        checklist.append(
            LocationChecklistResult(
                metric=rule.metric,
                label=rule.label,
                observed=observed,
                passed=observed is not None and observed >= rule.minimum,
            )
        )
    return FranchiseRoadmap(
        tenant_id=tenant_id,
        source_brief_ref=brief_ref,
        stages=tuple(stages),
        checklist=tuple(checklist),
    )


def prepare_tax_review_package(
    *,
    tenant_id: str,
    inputs: TaxEstimateInput,
    legal_review_approved: bool,
    tax_accountant_id: str,
    rule_ref: str,
) -> TaxReviewPackage:
    """참고용 결정론 추정과 기존 ParkingReserve를 세무사 HITL 패키지로만 묶는다."""
    _require_tenant(tenant_id, inputs.tenant_id)
    if not legal_review_approved:
        raise PermissionDenied("세무사법 법률 검토 미승인 — MON-01 fail-closed")
    if not tax_accountant_id.strip() or not rule_ref.strip():
        raise InvalidValue("세무사와 tax rule reference 필수")

    taxable_base = max(inputs.gross_sales_krw - inputs.deductible_expenses_krw, 0)
    estimate = TaxEstimate(
        tenant_id=tenant_id,
        taxable_base_krw=taxable_base,
        estimated_tax_krw=int(inputs.estimated_rate * taxable_base),
        rule_ref=rule_ref,
    )
    return TaxReviewPackage(
        tenant_id=tenant_id,
        tax_accountant_id=tax_accountant_id,
        estimate=estimate,
        parking_reserve=inputs.parking_reserve,
    )


def _require_scope(
    *,
    tenant_id: str,
    membership: BrandMembership,
    brand_id: str,
    store_id: str,
    roles: tuple[Role, ...],
) -> None:
    _require_tenant(tenant_id, membership.tenant_id)
    if membership.role not in roles or not membership.allows(brand_id, store_id):
        raise PermissionDenied("membership role/brand/store scope 밖 접근")


def _require_monitoring_consent(consent_ref: str, objection: ObjectionStatus) -> None:
    if not consent_ref.strip():
        raise ConsentRequired("직원 모니터링 동의 증빙 없음")
    if objection is ObjectionStatus.OPEN:
        raise PermissionDenied("직원 이의제기 처리 전 모니터링 표면 차단")


def build_staff_workspace(
    *,
    tenant_id: str,
    membership: BrandMembership,
    brand_id: str,
    store_id: str,
    items: Sequence[WorkspaceItem],
) -> StaffWorkspaceVM:
    _require_scope(
        tenant_id=tenant_id,
        membership=membership,
        brand_id=brand_id,
        store_id=store_id,
        roles=(Role.STAFF,),
    )
    _require_monitoring_consent(membership.consent_ref, membership.objection_status)
    if not membership.monitoring_notice_ref.strip():
        raise ConsentRequired("직원 모니터링 사전 고지 증빙 없음")
    for item in items:
        _require_tenant(tenant_id, item.tenant_id)
        if (
            item.brand_id != brand_id
            or item.store_id != store_id
            or item.assignee_id != membership.user_id
        ):
            raise PermissionDenied("직원 workspace 범위 밖 항목")
    return StaffWorkspaceVM(
        tenant_id=tenant_id,
        user_id=membership.user_id,
        brand_id=brand_id,
        store_id=store_id,
        items=tuple(items),
    )


def build_manager_view(
    *,
    tenant_id: str,
    membership: BrandMembership,
    brand_id: str,
    staff: Sequence[StaffSummary],
) -> ManagerViewVM:
    _require_tenant(tenant_id, membership.tenant_id)
    if membership.role not in (Role.STORE_MGR, Role.TENANT) or not any(
        scope.brand_id == brand_id for scope in membership.scopes
    ):
        raise PermissionDenied("관리자/본사 membership 필요")
    for summary in staff:
        _require_tenant(tenant_id, summary.tenant_id)
        if summary.brand_id != brand_id or not membership.allows(
            summary.brand_id, summary.store_id
        ):
            raise PermissionDenied("manager view brand/store scope 밖 직원")
        _require_monitoring_consent(summary.consent_ref, summary.objection_status)
    return ManagerViewVM(
        tenant_id=tenant_id,
        user_id=membership.user_id,
        brand_id=brand_id,
        store_ids=tuple(sorted({summary.store_id for summary in staff})),
        staff=tuple(staff),
    )
