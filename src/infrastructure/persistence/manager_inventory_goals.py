"""Freeze an inventory objective and verify it against the existing conserved ledger."""

from decimal import Decimal
from typing import Any

from src.domain.entities.manager_case import CompletionContract, CompletionEvidence
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter

INVENTORY_FULFILLED_FACT = "inventory_target_received"


def verify_accepted_inventory_goal(
    cur: Any,
    writer: LedgerWriter,
    goal: dict[str, str],
    snapshot_id: str,
) -> tuple[CompletionEvidence, tuple[str, ...]]:
    demand = DemandLedgerSql.read(cur, writer, goal["demand_id"], lock=True)
    verified = (
        demand is not None
        and demand.quantity == Decimal(goal["target_received_quantity"])
        and demand.fulfilled
    )
    return (
        CompletionEvidence(
            facts=frozenset({INVENTORY_FULFILLED_FACT}) if verified else frozenset()
        ),
        (f"accepted-intent:{snapshot_id}", f"inventory-demand:{goal['demand_id']}"),
    )


def freeze_inventory_goal(cur: Any, writer: LedgerWriter, demand_id: str) -> dict[str, Any] | None:
    demand = DemandLedgerSql.read(cur, writer, demand_id, lock=True)
    spec = cur.execute(
        "SELECT unit FROM inventory_demand_specs WHERE tenant_id=%s AND store_id=%s "
        "AND demand_id=%s",
        (writer.tenant_id, writer.store_id, demand_id),
    ).fetchone()
    if demand is None or spec is None or demand.fulfilled:
        return None
    return {
        "inventory_demand_id": demand_id,
        "inventory_target_quantity": demand.quantity,
        "inventory_received_at_open": demand.received,
    }


def verify_derived_inventory_goal(
    cur: Any,
    *,
    tenant_id: str,
    store_id: str,
    case_id: str,
    actor_id: str,
) -> tuple[CompletionContract, CompletionEvidence, tuple[str, ...]]:
    goal = cur.execute(
        "SELECT task_id,inventory_demand_id,inventory_target_quantity "
        "FROM agent_manager_derived_tasks WHERE tenant_id=%s AND store_id=%s "
        "AND child_case_id=%s AND feature_id='F07' AND inventory_demand_id IS NOT NULL "
        "AND completion_conditions='[]'::jsonb",
        (tenant_id, store_id, case_id),
    ).fetchone()
    if goal is None:
        raise PermissionDenied("derived inventory completion requires its frozen demand objective")
    demand = DemandLedgerSql.read(
        cur,
        LedgerWriter(tenant_id, store_id, actor_id),
        str(goal["inventory_demand_id"]),
        lock=True,
    )
    writes = cur.execute(
        "SELECT id FROM inventory_supply_apportionments WHERE tenant_id=%s AND store_id=%s "
        "AND case_id=%s AND demand_id=%s AND authority_basis='standing_delegation'",
        (tenant_id, store_id, case_id, goal["inventory_demand_id"]),
    ).fetchall()
    verified = (
        demand is not None
        and demand.quantity == goal["inventory_target_quantity"]
        and demand.fulfilled
        and bool(writes)
    )
    return (
        CompletionContract(required_facts=frozenset({INVENTORY_FULFILLED_FACT})),
        CompletionEvidence(
            facts=frozenset({INVENTORY_FULFILLED_FACT}) if verified else frozenset()
        ),
        (
            f"derived-task:{goal['task_id']}",
            f"inventory-demand:{goal['inventory_demand_id']}",
            *(f"inventory-apportionment:{row['id']}" for row in writes),
        ),
    )
