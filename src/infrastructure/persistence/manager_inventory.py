"""Native inventory writes reuse the current Case command and shared demand journal."""

import hashlib
from decimal import Decimal, localcontext
from typing import Any, Literal, cast

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_inventory import (
    APPORTION_RECEIVED_STOCK_ACTION,
    REALLOCATE_PENDING_STOCK_ACTION,
    InventoryApportionRequest,
    InventoryReallocationRequest,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerInventoryPort, RunContext
from src.infrastructure.api.feature_entitlements import require_store_feature
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.demand_ledger import LedgerWriter
from src.infrastructure.persistence.inventory_pending_reallocations import (
    InventoryReallocationAuthority,
    transfer_pending_balance,
)
from src.infrastructure.persistence.inventory_supply_apportionments import (
    InventoryApportionmentAuthority,
    apportion_received_stock,
)
from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks
from src.infrastructure.persistence.stock_reservations import (
    StockReservationConflict,
    quantity_text,
)
from src.infrastructure.persistence.wakeup_claim_repository import db_now


class PostgresManagerInventory(ManagerInventoryPort):
    def __init__(self, commands: PostgresManagerDerivedTasks) -> None:
        self._commands = commands

    def reallocate(
        self, context: RunContext, request: InventoryReallocationRequest, tool_call_id: str
    ) -> dict[str, Any]:
        case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(case_id, str) or not case_id:
            raise PermissionDenied("inventory command requires its bound Case")
        if not tool_call_id.strip() or len(tool_call_id) > 200:
            raise InvalidValue("inventory command requires a bounded injected call identity")
        try:
            with self._commands.command(context, case_id) as (cur, access, source):
                if source.current_case.feature_id != "F07":
                    return _refused("wrong_feature")
                store = str(context.identity.store_id)
                require_store_feature(
                    cur,
                    ProductIdentity(
                        access.tenant_id,
                        access.actor_id,
                        cast(Literal["owner", "hq_admin", "store_manager"], access.role),
                        store,
                    ),
                    store,
                    feature="F07",
                )
                policy = PostgresDelegationPolicyRepository.compile_for_effect_from_cursor(
                    cur,
                    tenant_id=access.tenant_id,
                    store_id=store,
                    feature_id="F07",
                    now=db_now(cur),
                )
                action = REALLOCATE_PENDING_STOCK_ACTION
                if action in policy.forbidden_actions:
                    return _refused("prohibited")
                if action not in policy.allowed_a0_actions:
                    return _refused("not_delegated")
                if source.current_case.effect_capability.value != "INTERNAL_WRITE":
                    return _refused("case_scope_read_only")
                bound = cur.execute(
                    "SELECT a.demand_id,s.unit,b.demand_id AS physical_source_demand_id "
                    "FROM manager_demand_allocations a "
                    "LEFT JOIN inventory_pending_reallocations x ON x.tenant_id=a.tenant_id "
                    "AND x.allocation_id=a.allocation_id AND x.store_id=a.store_id "
                    "JOIN inventory_order_allocations b ON b.tenant_id=a.tenant_id "
                    "AND b.store_id=a.store_id "
                    "AND b.allocation_id=coalesce(x.source_allocation_id,a.allocation_id) "
                    "JOIN inventory_demand_specs s ON s.tenant_id=a.tenant_id "
                    "AND s.demand_id=a.demand_id AND s.store_id=a.store_id "
                    "WHERE a.tenant_id=%s AND a.store_id=%s AND a.allocation_id=%s",
                    (access.tenant_id, store, request.source_allocation_id),
                ).fetchone()
                if bound is None:
                    return _refused("source_unavailable")
                if source.inventory_objective is None or source.inventory_objective[
                    "demand_id"
                ] not in {str(bound["demand_id"]), str(bound["physical_source_demand_id"])}:
                    return _refused("outside_inventory_objective")
                if context.run_version is None or context.lease_owner is None:
                    raise PermissionDenied("inventory command requires its claimed lease")
                key = hashlib.sha256(
                    f"{context.identity.run_id}:{tool_call_id}".encode()
                ).hexdigest()
                result = transfer_pending_balance(
                    cur,
                    LedgerWriter(access.tenant_id, store, access.actor_id, context.identity.run_id),
                    source_allocation_id=request.source_allocation_id,
                    target_demand_id=request.target_demand_id,
                    expected_pending_quantity=request.expected_pending_quantity,
                    transfer_quantity=request.transfer_quantity,
                    unit=bound["unit"],
                    source_ref=f"manager-inventory-reallocation:{case_id}:{key}",
                    idempotency_key=f"native-inventory-reallocation:{key}",
                    authority=InventoryReallocationAuthority(
                        case_id,
                        context.run_version,
                        context.lease_owner,
                        tool_call_id,
                        policy.policy_refs,
                        policy.compiled_authorization_digest,
                    ),
                )
                source_allocation = next(
                    allocation
                    for allocation in result["source_demand"]["allocations"]
                    if allocation["allocation_id"] == request.source_allocation_id
                )
                return {
                    "outcome": "reallocated",
                    **result["item"],
                    "source_allocation_pending_before": quantity_text(
                        Decimal(source_allocation["quantity"])
                        - Decimal(
                            result["item"].get(
                                "previous_received_before", result["item"]["source_received_before"]
                            )
                        )
                        - Decimal(
                            result["item"].get(
                                "previous_released_before", result["item"]["source_released_before"]
                            )
                        )
                    ),
                    "requested_source_allocation_id": request.source_allocation_id,
                    "source_allocation_pending_after": source_allocation["pending_quantity"],
                    "source_received_quantity": result["source_demand"]["received_quantity"],
                    "source_fulfilled": result["source_demand"]["fulfilled"],
                    "source_room_quantity": result["source_demand"]["effective_room_quantity"],
                    "target_received_quantity": result["demand"]["received_quantity"],
                    "target_room_quantity": result["demand"]["effective_room_quantity"],
                    "business_outcome_verified": False,
                }
        except ManagerContractConflict:
            return _refused("source_or_call_changed")
        except InvalidValue:
            return _refused("incompatible_source_or_quantity")

    def apportion(
        self, context: RunContext, request: InventoryApportionRequest, tool_call_id: str
    ) -> dict[str, Any]:
        case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(case_id, str) or not case_id:
            raise PermissionDenied("inventory command requires its bound Case")
        if not tool_call_id.strip() or len(tool_call_id) > 200:
            raise InvalidValue("inventory command requires a bounded injected call identity")
        try:
            with self._commands.command(context, case_id) as (cur, access, source):
                if source.current_case.feature_id != "F07":
                    return _refused("wrong_feature")
                store = str(context.identity.store_id)
                require_store_feature(
                    cur,
                    ProductIdentity(
                        access.tenant_id,
                        access.actor_id,
                        cast(Literal["owner", "hq_admin", "store_manager"], access.role),
                        store,
                    ),
                    store,
                    feature="F07",
                )
                policy = PostgresDelegationPolicyRepository.compile_for_effect_from_cursor(
                    cur,
                    tenant_id=access.tenant_id,
                    store_id=store,
                    feature_id="F07",
                    now=db_now(cur),
                )
                action = APPORTION_RECEIVED_STOCK_ACTION
                if action in policy.forbidden_actions:
                    return _refused("prohibited")
                if action not in policy.allowed_a0_actions:
                    return _refused("not_delegated")
                if source.current_case.effect_capability.value != "INTERNAL_WRITE":
                    return {
                        **_refused("case_scope_read_only"),
                        "message": "이 업무는 조회 범위입니다. 현재 위임이 있는 F07 업무를 "
                        "manager_open_task로 열면 해당 업무가 배정을 이어서 처리합니다.",
                    }
                if (
                    source.inventory_objective is None
                    or source.inventory_objective["demand_id"] != request.demand_id
                ):
                    return _refused("outside_inventory_objective")
                receipt = cur.execute(
                    "SELECT unit FROM inventory_supply_receipts "
                    "WHERE tenant_id=%s AND store_id=%s AND id=%s",
                    (access.tenant_id, store, request.source_receipt_id),
                ).fetchone()
                if receipt is None:
                    return _refused("source_unavailable")
                if (
                    cur.execute(
                        "SELECT 1 FROM inventory_demand_specs "
                        "WHERE tenant_id=%s AND store_id=%s AND demand_id=%s",
                        (access.tenant_id, store, request.demand_id),
                    ).fetchone()
                    is None
                ):
                    return _refused("demand_unavailable")
                if context.run_version is None or context.lease_owner is None:
                    raise PermissionDenied("inventory command requires its claimed lease")
                key = hashlib.sha256(
                    f"{context.identity.run_id}:{tool_call_id}".encode()
                ).hexdigest()
                result = apportion_received_stock(
                    cur,
                    LedgerWriter(access.tenant_id, store, access.actor_id, context.identity.run_id),
                    demand_id=request.demand_id,
                    source_receipt_id=request.source_receipt_id,
                    quantity=request.quantity,
                    unit=receipt["unit"],
                    idempotency_key=f"native-inventory:{key}",
                    authority=InventoryApportionmentAuthority(
                        case_id,
                        context.run_version,
                        context.lease_owner,
                        tool_call_id,
                        policy.policy_refs,
                        policy.compiled_authorization_digest,
                    ),
                )
                demand = result["demand"]
                with localcontext() as decimal_context:
                    decimal_context.prec = 48
                    missing_before = max(
                        Decimal(0),
                        Decimal(demand["quantity"])
                        - Decimal(result["item"]["received_quantity_before"]),
                    )
                    missing_after = max(
                        Decimal(0),
                        Decimal(demand["quantity"]) - Decimal(demand["received_quantity"]),
                    )
                return {
                    "outcome": "apportioned",
                    **result["item"],
                    "received_quantity": demand["received_quantity"],
                    "required_quantity": demand["quantity"],
                    "total_required_quantity": demand["quantity"],
                    "missing_quantity_before": quantity_text(missing_before),
                    "missing_quantity_after": quantity_text(missing_after),
                    "demand_unit": demand["unit"],
                    "fulfilled": demand["fulfilled"],
                    "business_outcome_verified": False,
                }
        except StockReservationConflict:
            return _refused("physical_stock_unavailable")
        except ManagerContractConflict:
            return _refused("source_or_call_changed")
        except InvalidValue:
            return _refused("incompatible_source_or_quantity")


def _refused(reason: str) -> dict[str, Any]:
    return {"outcome": "refused", "reason": reason, "external_effect": False}
