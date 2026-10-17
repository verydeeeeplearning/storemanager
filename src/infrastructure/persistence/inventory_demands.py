"""Inventory identity on the shared, conserved demand ledger; caller owns the transaction."""

import hashlib
import json
from datetime import datetime
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import Any
from uuid import uuid4

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from src.domain.entities.demand_allocation import MAX_QUANTITY, Demand, DemandKind
from src.domain.entities.inventory_demand import InventoryDemandSpec, InventorySubstitution
from src.domain.entities.inventory_demand_timing import inventory_demand_timing
from src.domain.entities.inventory_supply_timing import InboundLot
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter
from src.infrastructure.persistence.inventory_order_reconciliations import reconcile_manual_order
from src.infrastructure.persistence.inventory_pending_reallocations import (
    reallocation_item,
    settle_reallocated_receipt,
)
from src.infrastructure.persistence.stock_reservations import quantity_text


def substitution_rows(spec: InventoryDemandSpec) -> list[dict[str, str]]:
    return [
        {
            "sku": item.sku,
            "unit": item.unit,
            "equivalent_units": quantity_text(item.equivalent_units),
        }
        for item in sorted(spec.substitutions, key=lambda item: item.sku)
    ]


def spec_from_row(row: Any) -> InventoryDemandSpec:
    return InventoryDemandSpec(
        row["sku"],
        row["unit"],
        tuple(
            InventorySubstitution(item["sku"], item["unit"], Decimal(item["equivalent_units"]))
            for item in row["substitutions"]
        ),
    )


def demand_item(demand: Demand, row: Any) -> dict[str, Any]:
    with localcontext() as ctx:
        ctx.prec = 48
        effective_room = max(Decimal(0), demand.room - row["unallocated_supply_quantity"])
    return {
        "demand_id": demand.demand_id,
        "sku": row["sku"],
        "unit": row["unit"],
        "quantity": quantity_text(demand.quantity),
        "allowed_surplus": quantity_text(demand.allowed_surplus),
        "needed_from": demand.needed_from,
        "needed_until": demand.needed_until,
        "substitutions": row["substitutions"],
        "source_ref": row["source_ref"],
        "occupied_quantity": quantity_text(demand.occupied),
        "received_quantity": quantity_text(demand.received),
        "unallocated_quantity": quantity_text(demand.unmet),
        "potential_pending_quantity": quantity_text(demand.potential_pending),
        "confirmed_pending_quantity": quantity_text(demand.confirmed_pending),
        "room_quantity": quantity_text(demand.room),
        "fulfilled": demand.fulfilled,
        "expired": demand.needed_until < row["observed_at"],
        "demand_timing": inventory_demand_timing(
            demand,
            tuple(
                InboundLot(a.pending, a.confirmed_pending, _delivery_time(a.allocation_id, row))
                for a in demand.allocations
            ),
            observed_at=row["observed_at"],
        ),
        "allocations": [
            {
                "allocation_id": a.allocation_id,
                "source_ref": a.source_ref,
                "quantity": quantity_text(a.quantity),
                "available_at": a.available_at,
                "state": a.state.value,
                "received": quantity_text(a.received),
                "released": quantity_text(a.released),
                "pending_quantity": quantity_text(a.pending),
                "confirmed_pending_quantity": quantity_text(a.confirmed_pending),
                "potential_pending_quantity": quantity_text(a.potential_pending),
                "settled": a.settled,
                "order": row.get("bound_orders", {}).get(a.allocation_id),
            }
            for a in demand.allocations
        ],
        "evidence_basis": "manual_request",
        "supply_receipts": row.get("supply_receipts", []),
        "receipts_truncated": row.get("receipts_truncated", False),
        "supplier_events": row.get("supplier_events", []),
        "supplier_events_truncated": row.get("supplier_events_truncated", False),
        "delivery_promises": row.get("delivery_promises", []),
        "delivery_promises_truncated": row.get("delivery_promises_truncated", False),
        "pending_reallocations": row.get("pending_reallocations", []),
        "reallocations_truncated": row.get("reallocations_truncated", False),
        "reallocation_settlements": row.get("reallocation_settlements", []),
        "reallocation_settlements_truncated": row.get("reallocation_settlements_truncated", False),
        "stock_apportionments": row.get("stock_apportionments", []),
        "apportionments_truncated": row.get("apportionments_truncated", False),
        "unallocated_supply_quantity": quantity_text(row["unallocated_supply_quantity"]),
        "effective_room_quantity": quantity_text(effective_room),
        "external_effect": False,
    }


def _delivery_time(allocation_id: str, row: Any) -> datetime | None:
    order = row["bound_orders"].get(allocation_id)
    if order is None:
        # A planned allocation without an order or delivery fact is still only occupancy.
        return None
    promise = order["current_delivery_promise"]
    return promise["expected_arrival"] if promise is not None else order["expected_arrival"]


def load(cur: Any, writer: LedgerWriter, demand_id: str) -> tuple[Demand, Any] | None:
    row = cur.execute(
        "SELECT s.*,d.source_ref,transaction_timestamp() AS observed_at "
        "FROM inventory_demand_specs s JOIN manager_demands d "
        "ON d.tenant_id=s.tenant_id AND d.demand_id=s.demand_id WHERE s.tenant_id=%s "
        "AND s.store_id=%s AND s.demand_id=%s",
        (writer.tenant_id, writer.store_id, demand_id),
    ).fetchone()
    if row is None:
        return None
    demand = DemandLedgerSql.read(cur, writer, demand_id)
    assert demand is not None
    receipts = cur.execute(
        "SELECT r.*,a.evidence_ref AS arrival_evidence_ref,"
        "app.inventory_receipt_assigned_quantity(r.tenant_id,r.id) AS used "
        "FROM inventory_supply_receipts r "
        "JOIN order_arrival_events a ON a.tenant_id=r.tenant_id AND a.id=r.arrival_event_id "
        "WHERE r.tenant_id=%s AND r.store_id=%s AND r.demand_id=%s "
        "ORDER BY r.created_at DESC,r.id DESC LIMIT 101",
        (writer.tenant_id, writer.store_id, demand_id),
    ).fetchall()
    supplier_events = cur.execute(
        "SELECT * FROM inventory_supplier_events WHERE tenant_id=%s "
        "AND store_id=%s AND demand_id=%s ORDER BY created_at DESC,id DESC LIMIT 101",
        (writer.tenant_id, writer.store_id, demand_id),
    ).fetchall()
    apportionments = cur.execute(
        "SELECT p.*,r.sku,r.arrived_at,a.evidence_ref FROM inventory_supply_apportionments p "
        "JOIN inventory_supply_receipts r ON r.tenant_id=p.tenant_id AND r.id=p.source_receipt_id "
        "JOIN order_arrival_events a ON a.tenant_id=r.tenant_id AND a.id=r.arrival_event_id "
        "WHERE p.tenant_id=%s AND p.store_id=%s AND p.demand_id=%s "
        "ORDER BY p.created_at DESC,p.id DESC LIMIT 101",
        (writer.tenant_id, writer.store_id, demand_id),
    ).fetchall()
    promises = cur.execute(
        "SELECT * FROM inventory_delivery_promises WHERE tenant_id=%s AND store_id=%s "
        "AND demand_id=%s ORDER BY occurred_at DESC,created_at DESC,id DESC LIMIT 101",
        (writer.tenant_id, writer.store_id, demand_id),
    ).fetchall()
    orders = cur.execute(
        "SELECT coalesce(x.allocation_id,b.allocation_id) AS allocation_id,"
        "b.allocation_id AS source_allocation_id,b.proposal_id,b.proposal_version,b.sku,b.unit,"
        "b.ordered_quantity,v.supplier_id,r.quantity AS actual_quantity,"
        "nullif(app.inventory_transferable_pending(b.tenant_id,b.store_id,"
        "coalesce(x.allocation_id,b.allocation_id)),0) "
        "AS source_pending_quantity,"
        "r.released_quantity AS reconciled_release,m.expected_arrival,"
        "p.id AS promise_id,p.expected_arrival AS promise_expected_arrival,"
        "p.occurred_at AS promise_occurred_at,p.source_ref AS promise_source_ref,"
        "ack.id AS accepted_event_id,ack.accepted_quantity,ack.occurred_at AS accepted_at "
        "FROM inventory_order_allocations b "
        "LEFT JOIN inventory_pending_reallocations x ON x.tenant_id=b.tenant_id "
        "AND x.source_allocation_id=b.allocation_id AND x.demand_id=%s "
        "JOIN order_proposal_versions v ON v.tenant_id=b.tenant_id AND v.store_id=b.store_id "
        "AND v.proposal_id=b.proposal_id AND v.version=b.proposal_version "
        "LEFT JOIN inventory_order_reconciliations r ON r.tenant_id=b.tenant_id "
        "AND r.allocation_id=b.allocation_id "
        "LEFT JOIN manual_order_attestations m ON m.tenant_id=b.tenant_id "
        "AND m.store_id=b.store_id AND m.id=r.attestation_id "
        "LEFT JOIN LATERAL app.current_inventory_delivery_promise(b.tenant_id,b.store_id,"
        "b.allocation_id) p ON true "
        "LEFT JOIN LATERAL (SELECT e.id,e.accepted_quantity,e.occurred_at "
        "FROM inventory_supplier_events e WHERE e.tenant_id=b.tenant_id "
        "AND e.store_id=b.store_id AND e.allocation_id=b.allocation_id AND e.kind='accepted' "
        "ORDER BY e.occurred_at DESC,e.created_at DESC,e.id DESC LIMIT 1) ack ON true "
        "WHERE b.tenant_id=%s AND b.store_id=%s AND (b.demand_id=%s OR x.demand_id=%s)",
        (demand_id, writer.tenant_id, writer.store_id, demand_id, demand_id),
    ).fetchall()
    reallocations = cur.execute(
        "SELECT x.* FROM inventory_pending_reallocations x WHERE x.tenant_id=%s AND x.store_id=%s "
        "AND (x.demand_id=%s OR x.source_demand_id=%s OR EXISTS("
        "SELECT 1 FROM manager_demand_allocations prior WHERE prior.tenant_id=x.tenant_id "
        "AND prior.store_id=x.store_id AND prior.demand_id=%s "
        "AND prior.allocation_id=x.previous_allocation_id)) "
        "ORDER BY x.created_at DESC,x.id DESC LIMIT 101",
        (writer.tenant_id, writer.store_id, demand_id, demand_id, demand_id),
    ).fetchall()
    reallocated_events = cur.execute(
        "SELECT k.*,coalesce(r.arrived_at,e.occurred_at) AS occurred_at,"
        "coalesce(v.evidence_ref,e.source_ref) AS source_ref,"
        "r.quantity AS linked_arrival_quantity,r.unit AS linked_arrival_unit,"
        "r.arrival_event_id AS linked_arrival_id "
        "FROM inventory_reallocation_settlements k "
        "LEFT JOIN inventory_supply_receipts r ON r.tenant_id=k.tenant_id "
        "AND r.id=k.source_receipt_id "
        "LEFT JOIN order_arrival_events v ON v.tenant_id=r.tenant_id AND v.id=r.arrival_event_id "
        "LEFT JOIN inventory_supplier_events e ON e.tenant_id=k.tenant_id "
        "AND e.id=k.source_supplier_event_id "
        "WHERE k.tenant_id=%s AND k.store_id=%s AND k.demand_id=%s "
        "ORDER BY k.created_at DESC,k.id DESC LIMIT 101",
        (writer.tenant_id, writer.store_id, demand_id),
    ).fetchall()
    risk = cur.execute(
        "SELECT app.inventory_demand_unallocated_supply(%s,%s,%s) AS quantity",
        (writer.tenant_id, writer.store_id, demand_id),
    ).fetchone()["quantity"]
    row = {
        **dict(row),
        "supply_receipts": [receipt_item(item) for item in receipts[:100]],
        "receipts_truncated": len(receipts) > 100,
        "supplier_events": [supplier_event_item(item) for item in supplier_events[:100]],
        "supplier_events_truncated": len(supplier_events) > 100,
        "delivery_promises": [delivery_promise_item(item) for item in promises[:100]],
        "delivery_promises_truncated": len(promises) > 100,
        "stock_apportionments": [
            {
                "id": str(item["id"]),
                "allocation_id": str(item["allocation_id"]),
                "source_receipt_ref": (
                    f"state:inventory_supply_receipts:{item['source_receipt_id']}"
                ),
                "source_ref": item["evidence_ref"],
                "source_sku": item["sku"],
                "arrived_at": item["arrived_at"],
                "quantity": quantity_text(item["quantity"]),
                "unit": item["unit"],
                "canonical_quantity": quantity_text(item["canonical_quantity"]),
                "evidence_basis": "recorded_surplus_apportionment",
                "stock_movement_created": False,
                "reservation_ref": f"state:inventory_reservations:{item['reservation_id']}"
                if item.get("reservation_id") is not None
                else None,
            }
            for item in apportionments[:100]
        ],
        "apportionments_truncated": len(apportionments) > 100,
        "unallocated_supply_quantity": risk,
        "pending_reallocations": [reallocation_item(item) for item in reallocations[:100]],
        "reallocations_truncated": len(reallocations) > 100,
        "reallocation_settlements": [
            {
                "id": str(item["id"]),
                "allocation_id": str(item["allocation_id"]),
                "received_quantity": quantity_text(item["received_quantity"]),
                "released_quantity": quantity_text(item["released_quantity"]),
                "occurred_at": item["occurred_at"],
                "source_ref": item["source_ref"],
                "evidence_basis": "linked_actual_receipt"
                if item["source_receipt_id"] is not None
                else "linked_supplier_fact",
                "linked_arrival_quantity": quantity_text(item["linked_arrival_quantity"])
                if item["linked_arrival_quantity"] is not None
                else None,
                "linked_arrival_unit": item["linked_arrival_unit"],
                "linked_arrival_ref": f"state:order_arrival_events:{item['linked_arrival_id']}"
                if item["linked_arrival_id"] is not None
                else None,
                "allocation_additional_stock_quantity": "0",
                "stock_movement_created": False,
                "reservation_ref": f"state:inventory_reservations:{item['reservation_id']}"
                if item["reservation_id"] is not None
                else None,
                "provider_receipt": False,
            }
            for item in reallocated_events[:100]
        ],
        "reallocation_settlements_truncated": len(reallocated_events) > 100,
        "bound_orders": {
            str(item["allocation_id"]): {
                "source_allocation_id": str(item["source_allocation_id"]),
                "proposal_id": str(item["proposal_id"]),
                "proposal_version": item["proposal_version"],
                "sku": item["sku"],
                "unit": item["unit"],
                "quantity": quantity_text(
                    item["actual_quantity"]
                    if item["actual_quantity"] is not None
                    else item["ordered_quantity"]
                ),
                "proposal_quantity": quantity_text(item["ordered_quantity"]),
                "reconciled_released_quantity": quantity_text(
                    item["reconciled_release"] or Decimal(0)
                ),
                "reallocatable_pending_quantity": quantity_text(item["source_pending_quantity"])
                if item["actual_quantity"] is not None
                and item["source_pending_quantity"] is not None
                else None,
                "quantity_basis": "manual_order"
                if item["actual_quantity"] is not None
                else "proposal",
                "supplier_id": item["supplier_id"],
                "recorded_supplier_accepted_quantity": quantity_text(item["accepted_quantity"])
                if item["accepted_quantity"] is not None
                else None,
                "recorded_supplier_accepted_unit": row["unit"]
                if item["accepted_quantity"] is not None
                else None,
                "recorded_supplier_acceptance_ref": (
                    f"state:inventory_supplier_events:{item['accepted_event_id']}"
                    if item["accepted_event_id"] is not None
                    else None
                ),
                "recorded_supplier_acceptance_at": item["accepted_at"],
                "expected_arrival": item["expected_arrival"],
                "expected_arrival_basis": "manual_order"
                if item["expected_arrival"] is not None
                else "unknown",
                "current_delivery_promise": delivery_promise_item(
                    {
                        "id": item["promise_id"],
                        "allocation_id": item["allocation_id"],
                        "expected_arrival": item["promise_expected_arrival"],
                        "occurred_at": item["promise_occurred_at"],
                        "source_ref": item["promise_source_ref"],
                    }
                )
                if item["promise_id"] is not None
                else None,
            }
            for item in orders
        },
    }
    return demand, row


def delivery_promise_item(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "promise_ref": f"state:inventory_delivery_promises:{row['id']}",
        "allocation_id": str(row["allocation_id"]),
        "expected_arrival": row["expected_arrival"],
        "occurred_at": row["occurred_at"],
        "source_ref": row["source_ref"],
        "evidence_basis": "manual",
        "provider_receipt": False,
        "quantity_acceptance": False,
    }


def supplier_event_item(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "allocation_id": str(row["allocation_id"]),
        "kind": row["kind"],
        "occurred_at": row["occurred_at"],
        "source_ref": row["source_ref"],
        "attestation_ref": (
            f"state:manual_order_attestations:{row['attestation_id']}"
            if row["attestation_id"] is not None
            else None
        ),
        **{
            key: quantity_text(row[key]) if row[key] is not None else None
            for key in (
                "accepted_quantity",
                "cancelled_quantity",
                "released_quantity",
                "unallocated_accepted_quantity",
            )
        },
        "evidence_basis": "manual",
        "provider_receipt": False,
        **(
            {"accepted_quantity_basis": "cumulative_order_including_received"}
            if row["kind"] == "accepted"
            else {}
        ),
    }


def assignable_receipt_surplus(row: Any) -> tuple[Decimal, bool]:
    remaining = Fraction(row["surplus_quantity"]) * Fraction(row["quantity"]) / Fraction(
        row["canonical_quantity"]
    ) - Fraction(row["used"])
    scaled = remaining * 10**9
    with localcontext() as ctx:
        ctx.prec = 48
        assignable = Decimal(scaled.numerator // scaled.denominator).scaleb(-9)
    return assignable, scaled.denominator != 1


def receipt_item(row: Any) -> dict[str, Any]:
    assignable, precision_limited = assignable_receipt_surplus(row)
    return {
        "id": str(row["id"]),
        "allocation_id": str(row["allocation_id"]),
        "arrival_ref": f"state:order_arrival_events:{row['arrival_event_id']}",
        "source_ref": row["arrival_evidence_ref"],
        "sku": row["sku"],
        "unit": row["unit"],
        "arrived_at": row["arrived_at"],
        **{
            key: quantity_text(row[key])
            for key in (
                "quantity",
                "canonical_quantity",
                "allocated_quantity",
                "surplus_quantity",
                "released_quantity",
            )
        },
        "evidence_basis": "manual",
        "provider_receipt": False,
        "assignable_quantity": quantity_text(assignable),
        "source_precision_limited": precision_limited,
        "surplus_quantity_basis": "original_recorded_canonical_quantity",
    }


def open_demand(
    cur: Any,
    writer: LedgerWriter,
    *,
    spec: InventoryDemandSpec,
    source_ref: str,
    quantity: Decimal,
    allowed_surplus: Decimal,
    needed_from: datetime,
    needed_until: datetime,
) -> dict[str, Any]:
    demand = DemandLedgerSql.open_demand(
        cur,
        writer,
        kind=DemandKind.INVENTORY,
        subject="inventory:" + hashlib.sha256(spec.sku.encode()).hexdigest(),
        source_ref=source_ref,
        needed_from=needed_from,
        needed_until=needed_until,
        quantity=quantity,
        allowed_surplus=allowed_surplus,
    )
    substitutions = substitution_rows(spec)
    digest = hashlib.sha256(
        json.dumps(
            {"sku": spec.sku, "unit": spec.unit, "substitutions": substitutions}, sort_keys=True
        ).encode()
    ).hexdigest()
    previous = load(cur, writer, demand.demand_id)
    if previous is not None:
        if previous[1]["content_hash"] != digest:
            raise ManagerContractConflict(
                "inventory demand reference has another unit or substitution basis"
            )
        return demand_item(*previous)
    cur.execute(
        "INSERT INTO inventory_demand_specs(tenant_id,store_id,demand_id,sku,unit,"
        "substitutions,content_hash,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            writer.tenant_id,
            writer.store_id,
            demand.demand_id,
            spec.sku,
            spec.unit,
            Jsonb(substitutions),
            digest,
            writer.actor_id,
        ),
    )
    saved = load(cur, writer, demand.demand_id)
    assert saved is not None
    return demand_item(*saved)


def list_demands(
    cur: Any, writer: LedgerWriter, *, limit: int = 100, sku: str | None = None
) -> dict[str, Any]:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise InvalidValue("inventory demand preview limit must be between 1 and 100")
    if sku is not None:
        if not isinstance(sku, str) or not 1 <= len(sku.strip()) <= 200:
            raise InvalidValue("inventory demand selector needs a bounded item name")
        sku = sku.strip()
    rows = cur.execute(
        "SELECT demand_id::text FROM inventory_demand_specs "
        "WHERE tenant_id=%s AND store_id=%s AND (%s::text IS NULL OR sku=%s) "
        "ORDER BY created_at DESC,demand_id LIMIT %s",
        (writer.tenant_id, writer.store_id, sku, sku, limit + 1),
    ).fetchall()
    items = []
    for row in rows[:limit]:
        saved = load(cur, writer, row["demand_id"])
        assert saved is not None
        items.append(demand_item(*saved))
    return {"items": items, "truncated": len(rows) > limit, "external_effect": False}


def order_line_source_ref(proposal_id: str, version: int, sku: str) -> str:
    return f"inventory-order:{proposal_id}:{version}:{hashlib.sha256(sku.encode()).hexdigest()}"


def attach_order_line(
    cur: Any,
    writer: LedgerWriter,
    *,
    demand_id: str,
    version: Any,
    sku: str,
    available_at: datetime,
) -> dict[str, Any]:
    DemandLedgerSql.require(cur, writer, demand_id)
    saved = load(cur, writer, demand_id)
    if saved is None:
        raise PermissionDenied("this store has no such inventory demand")
    _, row = saved
    line = next((item for item in version["item_lines"] if item["sku"] == sku), None)
    if line is None or str(version["store_id"]) != writer.store_id:
        raise InvalidValue("inventory allocation needs a line of this store's proposal")
    prior = cur.execute(
        "SELECT demand_id FROM inventory_order_allocations WHERE tenant_id=%s "
        "AND proposal_id=%s AND proposal_version=%s AND sku=%s",
        (writer.tenant_id, version["proposal_id"], version["version"], sku),
    ).fetchone()
    if prior is not None and str(prior["demand_id"]) != demand_id:
        raise ManagerContractConflict("this physical order line already occupies another demand")
    canonical = spec_from_row(row).equivalent(sku, Decimal(str(line["quantity"])), line["unit"])
    with localcontext() as ctx:
        ctx.prec = 48
        requested_room = canonical + row["unallocated_supply_quantity"]
    if prior is None and requested_room > saved[0].room:
        raise ManagerContractConflict("unallocated supplier success already occupies this demand")
    source_ref = order_line_source_ref(str(version["proposal_id"]), version["version"], sku)
    decision = DemandLedgerSql.allocate(
        cur, writer, demand_id, source_ref=source_ref, quantity=canonical, available_at=available_at
    )
    if not decision.allocated or decision.allocation is None:
        raise ManagerContractConflict(
            "potential or confirmed supply already occupies this demand, or supply is late"
        )
    if prior is None:
        try:
            cur.execute(
                "INSERT INTO inventory_order_allocations(tenant_id,store_id,demand_id,"
                "allocation_id,proposal_id,proposal_version,sku,unit,ordered_quantity,"
                "canonical_quantity,available_at,created_by) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    writer.tenant_id,
                    writer.store_id,
                    demand_id,
                    decision.allocation.allocation_id,
                    version["proposal_id"],
                    version["version"],
                    sku,
                    line["unit"],
                    line["quantity"],
                    canonical,
                    available_at,
                    writer.actor_id,
                ),
            )
        except UniqueViolation as exc:
            raise ManagerContractConflict(
                "this physical order line already occupies another demand"
            ) from exc
    reconcile_manual_order(
        cur, writer, proposal_id=str(version["proposal_id"]), version=version["version"]
    )
    arrivals = cur.execute(
        "SELECT id,arrived_at,received_lines FROM order_arrival_events "
        "WHERE tenant_id=%s AND store_id=%s AND proposal_id=%s AND proposal_version=%s "
        "ORDER BY arrived_at,created_at,id",
        (writer.tenant_id, writer.store_id, version["proposal_id"], version["version"]),
    ).fetchall()
    for arrival in arrivals:
        receive_order_lines(
            cur,
            writer,
            proposal_id=str(version["proposal_id"]),
            version=version["version"],
            arrival_event_id=str(arrival["id"]),
            arrived_at=arrival["arrived_at"],
            lines=tuple(arrival["received_lines"]),
        )
    refreshed = load(cur, writer, demand_id)
    assert refreshed is not None
    return demand_item(*refreshed)


def receive_order_lines(
    cur: Any,
    writer: LedgerWriter,
    *,
    proposal_id: str,
    version: int,
    arrival_event_id: str,
    arrived_at: datetime,
    lines: tuple[dict[str, Any], ...],
) -> None:
    reconcile_manual_order(cur, writer, proposal_id=proposal_id, version=version)
    for line in lines:
        quantity = Decimal(str(line["quantity"]))
        if quantity == 0:
            continue
        bound = cur.execute(
            "SELECT * FROM inventory_order_allocations WHERE tenant_id=%s "
            "AND store_id=%s AND proposal_id=%s AND proposal_version=%s AND sku=%s",
            (writer.tenant_id, writer.store_id, proposal_id, version, line["sku"]),
        ).fetchone()
        if bound is None:
            continue
        demand_id, allocation_id = str(bound["demand_id"]), str(bound["allocation_id"])
        demand = DemandLedgerSql.require(cur, writer, demand_id)
        previous = cur.execute(
            "SELECT id FROM inventory_supply_receipts WHERE tenant_id=%s "
            "AND arrival_event_id=%s AND sku=%s",
            (writer.tenant_id, arrival_event_id, line["sku"]),
        ).fetchone()
        if previous is not None:
            continue  # The source event itself is immutable; its physical line is recorded once.
        saved = load(cur, writer, demand_id)
        assert saved is not None
        canonical = spec_from_row(saved[1]).equivalent(line["sku"], quantity, line["unit"])
        allocation = demand.allocation(allocation_id)
        assert allocation is not None
        before_received, released = allocation.received, Decimal(0)
        if arrived_at > demand.needed_until and allocation.pending > 0:
            released = allocation.pending
            DemandLedgerSql.release(cur, writer, demand_id, allocation_id)
        updated = DemandLedgerSql.receive(
            cur, writer, demand_id, allocation_id, min(canonical, MAX_QUANTITY)
        )
        assert updated.allocation is not None
        with localcontext() as precision:
            precision.prec = 48
            counted = updated.allocation.received - before_received
            surplus = canonical - counted
        receipt = cur.execute(
            "INSERT INTO inventory_supply_receipts(id,tenant_id,store_id,demand_id,"
            "allocation_id,arrival_event_id,sku,unit,quantity,canonical_quantity,"
            "allocated_quantity,surplus_quantity,released_quantity,arrived_at,created_by) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (
                str(uuid4()),
                writer.tenant_id,
                writer.store_id,
                demand_id,
                allocation_id,
                arrival_event_id,
                line["sku"],
                line["unit"],
                quantity_text(quantity),
                quantity_text(canonical),
                quantity_text(counted),
                quantity_text(surplus),
                quantity_text(released),
                arrived_at,
                writer.actor_id,
            ),
        ).fetchone()
        settle_reallocated_receipt(cur, writer, receipt)
