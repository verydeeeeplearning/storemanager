"""PLAN 18/19/20/22의 순수 application entrypoint.

발주 집행, 세무 검토 패키지, 직원 작업공간, 점주 화면 함수는 `src/` 호출처가 없어
PLAN_70 Phase 2에서 지웠다. 필요하면 git 이력에서 복원한다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal, localcontext
from math import ceil, isfinite
from typing import Any

from src.domain.entities.inventory_supply_timing import InboundLot, later_demand_inbound
from src.domain.entities.phase2_operations import (
    FranchiseRoadmap,
    InventoryOrderProjection,
    InventoryPolicy,
    InventoryPosition,
    InventorySnapshotLine,
    LocationChecklistResult,
    LocationChecklistRule,
    OrderRecommendation,
    RoadmapStage,
)
from src.domain.errors import (
    CrossTenantAccess,
    InvalidValue,
)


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
    confirmed_inbound: int | Decimal = 0,
    potential_inbound: int | Decimal = 0,
    inbound_lots: tuple[InboundLot, ...] | None = None,
) -> InventoryOrderProjection:
    """Apply exact-unit policy and deterministic pack/minimum rounding."""

    with localcontext() as context:
        context.prec = 48
        _require_tenant(tenant_id, inventory.tenant_id)
        _require_tenant(tenant_id, policy.tenant_id)
        if inventory.item_id != policy.item_id:
            raise InvalidValue("inventory item과 policy item 불일치")
        if inventory.unit != policy.unit:
            raise InvalidValue("server-owned unit conversion 없음 — 해당 line block")
        for quantity in (confirmed_inbound, potential_inbound):
            if (
                isinstance(quantity, bool)
                or not isinstance(quantity, (int, Decimal))
                or not Decimal(quantity).is_finite()
                or quantity < 0
            ):
                raise InvalidValue("pending inbound quantities must be finite and nonnegative")

        other_confirmed, other_potential = Decimal(0), Decimal(0)
        if inbound_lots is not None:
            if (
                sum((lot.quantity for lot in inbound_lots), Decimal(0))
                != confirmed_inbound + potential_inbound
                or sum((lot.confirmed for lot in inbound_lots), Decimal(0)) != confirmed_inbound
            ):
                raise InvalidValue("inbound lot quantities must match the recorded source balance")
            other_confirmed, other_potential = later_demand_inbound(
                inbound_lots,
                as_of=as_of,
                horizon_days=policy.lead_time_days + policy.target_cover_days,
            )
        target_period_demand = ceil(
            Decimal(str(inventory.daily_usage_units))
            * (policy.lead_time_days + policy.target_cover_days)
        )
        uncovered_without_potential = max(
            Decimal(target_period_demand + policy.safety_stock_units)
            - Decimal(str(inventory.quantity))
            - (confirmed_inbound - other_confirmed),
            Decimal(0),
        )
        # UNKNOWN supply still occupies capacity, but never proves assured coverage.
        need = max(uncovered_without_potential - (potential_inbound - other_potential), Decimal(0))
        rounded = (
            ceil(max(need, Decimal(policy.min_order_qty)) / policy.pack_size) * policy.pack_size
            if need
            else 0
        )
        if inventory.daily_usage_units:
            days = ceil(
                Decimal(str(inventory.quantity)) / Decimal(str(inventory.daily_usage_units))
            )
            depletion_on = as_of + timedelta(days=days) if days <= (date.max - as_of).days else None
            reorder_on = (
                max(as_of, depletion_on - timedelta(days=policy.lead_time_days))
                if depletion_on is not None
                else None
            )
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
                # Historical proposals used this key for every recorded balance.
                "confirmed_inbound": confirmed_inbound + potential_inbound,
                "supplier_confirmed_inbound": confirmed_inbound,
                "potential_inbound": potential_inbound,
                "recorded_order_balance_quantity": confirmed_inbound + potential_inbound,
                "uncovered_without_potential_inbound": uncovered_without_potential,
                **(
                    {
                        "other_period_inbound_quantity": other_confirmed + other_potential,
                        "period_confirmed_inbound_quantity": confirmed_inbound - other_confirmed,
                        "period_potential_inbound_quantity": potential_inbound - other_potential,
                        "period_occupied_inbound_quantity": confirmed_inbound
                        + potential_inbound
                        - other_confirmed
                        - other_potential,
                    }
                    if other_confirmed + other_potential > 0
                    else {}
                ),
            },
            rounding_reason=(f"pack_size={policy.pack_size};min_order_qty={policy.min_order_qty}"),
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
