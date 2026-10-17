"""Bounded native observations of the same inventory demand and supply journals."""

import hashlib
import json
from typing import Any
from uuid import UUID

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.korea_time import KST
from src.infrastructure.persistence.demand_ledger import LedgerWriter
from src.infrastructure.persistence.inventory_demands import demand_item, load

MAX_CATALOG = 10_000


def _uuid(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        canonical = str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise InvalidValue("inventory demand selector must be a UUID") from None
    if canonical != value:
        raise InvalidValue("inventory demand selector must be a canonical UUID")
    return canonical


def read_demand_ledger(  # noqa: PLR0913
    cur: Any,
    writer: LedgerWriter,
    *,
    sku: str | None = None,
    demand_id: str | None = None,
    after_demand_id: str | None = None,
    after_allocation_id: str | None = None,
    expected_state_ref: str | None = None,
    limit: int = 3,
) -> dict[str, Any]:
    """Caller uses a repeatable snapshot; the next page must present this exact basis."""
    demand_id, after_demand_id, after_allocation_id = (
        _uuid(demand_id),
        _uuid(after_demand_id),
        _uuid(after_allocation_id),
    )
    if (after_demand_id and (demand_id or after_allocation_id)) or (
        after_allocation_id and not demand_id
    ):
        raise InvalidValue("inventory demand continuation differs from its selected view")
    if (after_demand_id or after_allocation_id) and expected_state_ref is None:
        raise InvalidValue("inventory demand continuation needs its previous state reference")
    matched = cur.execute(
        "SELECT d.demand_id::text,d.quantity,d.allowed_surplus,d.needed_from,d.needed_until,"
        "d.needed_from<=statement_timestamp() AS started,"
        "d.needed_until<statement_timestamp() AS expired,s.sku,s.unit,s.content_hash "
        "FROM manager_demands d JOIN inventory_demand_specs s "
        "ON s.tenant_id=d.tenant_id AND s.demand_id=d.demand_id "
        "WHERE d.tenant_id=%s AND d.store_id=%s AND (%s::text IS NULL OR s.sku=%s) "
        "AND (%s::uuid IS NULL OR d.demand_id=%s::uuid) ORDER BY d.demand_id LIMIT 10001",
        (writer.tenant_id, writer.store_id, sku, sku, demand_id, demand_id),
    ).fetchall()
    if demand_id and not matched:
        raise PermissionDenied("inventory demand is outside the current store and item scope")
    if len(matched) > MAX_CATALOG:
        raise InvalidValue("inventory demand catalog exceeds this read; select a SKU or demand")
    ids = [row["demand_id"] for row in matched]
    related = cur.execute(
        "WITH roots AS (SELECT allocation_id FROM inventory_order_allocations "
        "WHERE tenant_id=%s AND store_id=%s AND demand_id=ANY(%s::uuid[]) UNION "
        "SELECT source_allocation_id FROM inventory_pending_reallocations "
        "WHERE tenant_id=%s AND store_id=%s AND demand_id=ANY(%s::uuid[])) "
        "SELECT x.source_demand_id::text,x.demand_id::text FROM inventory_pending_reallocations x "
        "JOIN roots r ON r.allocation_id=x.source_allocation_id "
        "WHERE x.tenant_id=%s AND x.store_id=%s",
        (
            writer.tenant_id,
            writer.store_id,
            ids,
            writer.tenant_id,
            writer.store_id,
            ids,
            writer.tenant_id,
            writer.store_id,
        ),
    ).fetchall()
    basis_ids = sorted(
        set(ids) | {str(r[key]) for r in related for key in ("source_demand_id", "demand_id")}
    )
    manifest: dict[str, Any] = {"projection_version": "inventory-demand.v7", "demands": matched}
    for table, columns in (
        ("manager_demand_allocations", "allocation_id,quantity,received,released,state"),
        ("inventory_order_allocations", "allocation_id,proposal_id,proposal_version"),
        ("inventory_order_reconciliations", "id"),
        ("inventory_supply_receipts", "id"),
        ("inventory_supplier_events", "id"),
        ("inventory_delivery_promises", "id"),
        ("inventory_pending_reallocations", "id"),
        ("inventory_reallocation_settlements", "id"),
    ):
        manifest[table] = cur.execute(
            f"SELECT {columns} FROM {table} WHERE tenant_id=%s AND store_id=%s "
            f"AND demand_id=ANY(%s::uuid[]) ORDER BY {columns.split(',')[0]}",
            (writer.tenant_id, writer.store_id, basis_ids),
        ).fetchall()
    manifest["inventory_supply_apportionments"] = cur.execute(
        "SELECT p.id FROM inventory_supply_apportionments p JOIN inventory_supply_receipts r "
        "ON r.tenant_id=p.tenant_id AND r.id=p.source_receipt_id "
        "WHERE p.tenant_id=%s AND p.store_id=%s "
        "AND (p.demand_id=ANY(%s::uuid[]) OR r.demand_id=ANY(%s::uuid[])) ORDER BY p.id",
        (writer.tenant_id, writer.store_id, ids, ids),
    ).fetchall()
    manifest["delivery_clock"] = cur.execute(
        "SELECT b.allocation_id,CASE WHEN p.id IS NOT NULL THEN p.expected_arrival "
        "ELSE m.expected_arrival END < transaction_timestamp() AS overdue "
        "FROM inventory_order_allocations b "
        "LEFT JOIN inventory_order_reconciliations r ON r.tenant_id=b.tenant_id "
        "AND r.allocation_id=b.allocation_id "
        "LEFT JOIN manual_order_attestations m ON m.tenant_id=b.tenant_id "
        "AND m.store_id=b.store_id AND m.id=r.attestation_id "
        "LEFT JOIN LATERAL app.current_inventory_delivery_promise(b.tenant_id,b.store_id,"
        "b.allocation_id) p ON true "
        "WHERE b.tenant_id=%s AND b.store_id=%s AND b.demand_id=ANY(%s::uuid[]) "
        "ORDER BY b.allocation_id",
        (writer.tenant_id, writer.store_id, basis_ids),
    ).fetchall()
    state_ref = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, default=str, separators=(",", ":")).encode()
    ).hexdigest()
    if expected_state_ref is not None and state_ref != expected_state_ref:
        return {
            "request_status": "source_changed",
            "restart_required": True,
            "items": [],
            "total_count": len(matched),
            "state_ref": state_ref,
            "truncated": False,
            "next_after_demand_id": None,
            "scope": "recorded_inventory_demands",
            "external_effect": False,
            "provider_receipt": False,
            "restart_query": {
                "view": "demands",
                **({"sku": sku} if sku else {}),
                **({"demand_id": demand_id} if demand_id else {}),
            },
            "reason": "source basis differs; discard prior pages and read the first page again",
        }
    if after_demand_id is not None and after_demand_id not in ids:
        raise InvalidValue("inventory demand continuation is outside its original scope")
    selected = [
        row for row in matched if after_demand_id is None or row["demand_id"] > after_demand_id
    ]
    items = []
    for row in selected[:limit]:
        saved = load(cur, writer, row["demand_id"])
        assert saved is not None
        item = demand_item(*saved)
        # A received unit still occupies its demand, but is no longer pending supply.
        item["received_and_pending_quantity"] = item.pop("occupied_quantity")
        item["pending_quantity"] = item["demand_timing"]["pending_quantity"]
        for key in ("needed_from", "needed_until"):
            item[key] = item[key].astimezone(KST).isoformat()
        allocations = item.pop("allocations")
        for allocation in allocations:
            allocation["available_at"] = allocation["available_at"].astimezone(KST).isoformat()
            order = allocation.get("order")
            if order is not None:
                quantity = order.pop("quantity")
                order["recorded_order_quantity"] = (
                    quantity if order["quantity_basis"] == "manual_order" else None
                )
                order["recorded_order_is_supplier_acceptance"] = False
                if order["recorded_supplier_acceptance_at"] is not None:
                    order["recorded_supplier_acceptance_at"] = (
                        order["recorded_supplier_acceptance_at"].astimezone(KST).isoformat()
                    )
            if order is not None and order["expected_arrival"] is not None:
                order["expected_arrival"] = order["expected_arrival"].astimezone(KST).isoformat()
            # Keep the native message inside the gateway's existing privacy scan depth.
            promise = order.pop("current_delivery_promise") if order is not None else None
            allocation["current_delivery_promise"] = promise
            if promise is not None:
                promise["occurred_at"] = promise["occurred_at"].astimezone(KST).isoformat()
                if promise["expected_arrival"] is not None:
                    promise["expected_arrival"] = (
                        promise["expected_arrival"].astimezone(KST).isoformat()
                    )
            historical_state = allocation.pop("state")
            allocation["historical_confirmation_state"] = historical_state
            allocation["supply_state"] = (
                "settled"
                if allocation["settled"]
                else "partially_confirmed_pending"
                if allocation["confirmed_pending_quantity"] != "0"
                and allocation["potential_pending_quantity"] != "0"
                else "confirmed_pending"
                if allocation["confirmed_pending_quantity"] != "0"
                else "potential_pending"
            )
        item["allocation_count"] = len(allocations)
        item["demand_ref"] = f"state:manager_demands:{row['demand_id']}"
        item["started"], item["expired"] = row["started"], row["expired"]
        item["fulfillment_basis"] = "physical_receipts_by_needed_until"
        item["quantity_coverage"] = "complete"
        if demand_id is None:
            for field in (
                "supplier_events",
                "supplier_events_truncated",
                "delivery_promises",
                "delivery_promises_truncated",
                "pending_reallocations",
                "reallocations_truncated",
                "reallocation_settlements",
                "reallocation_settlements_truncated",
                "supply_receipts",
                "receipts_truncated",
                "substitutions",
                "stock_apportionments",
                "apportionments_truncated",
            ):
                item.pop(field, None)
            item["detail_selector"] = {"view": "demands", "demand_id": row["demand_id"]}
        else:
            allocations.sort(key=lambda allocation: allocation["allocation_id"])
            if after_allocation_id and not any(
                a["allocation_id"] == after_allocation_id for a in allocations
            ):
                raise InvalidValue("inventory allocation continuation is outside this demand")
            remaining = [
                a
                for a in allocations
                if after_allocation_id is None or a["allocation_id"] > after_allocation_id
            ]
            item["allocations"] = remaining[:limit]
            item["allocations_truncated"] = len(remaining) > limit
            item["next_after_allocation_id"] = (
                remaining[limit - 1]["allocation_id"] if len(remaining) > limit else None
            )
            # Current quantities are complete; historical evidence previews are explicitly bounded.
            for field, truncated in (
                ("supplier_events", "supplier_events_truncated"),
                ("delivery_promises", "delivery_promises_truncated"),
                ("pending_reallocations", "reallocations_truncated"),
                ("reallocation_settlements", "reallocation_settlements_truncated"),
                ("supply_receipts", "receipts_truncated"),
                ("stock_apportionments", "apportionments_truncated"),
            ):
                item[truncated] = item[truncated] or len(item[field]) > 2
                item[field] = item[field][:2]
                for evidence in item[field]:
                    if field == "supply_receipts":
                        evidence["unassigned_receipt_quantity_limit"] = evidence.pop(
                            "assignable_quantity"
                        )
                    if field == "reallocation_settlements":
                        evidence["allocation_created_stock_movement"] = evidence.pop(
                            "stock_movement_created"
                        )
                    time_key = (
                        "expected_arrival"
                        if field == "pending_reallocations"
                        else "occurred_at"
                        if field
                        in {"supplier_events", "delivery_promises", "reallocation_settlements"}
                        else "arrived_at"
                    )
                    evidence[time_key] = evidence[time_key].astimezone(KST).isoformat()
                    if field == "delivery_promises" and evidence["expected_arrival"] is not None:
                        evidence["expected_arrival"] = (
                            evidence["expected_arrival"].astimezone(KST).isoformat()
                        )
            item["history_coverage"] = "bounded_evidence_preview"
        items.append(item)
    return {
        "request_status": "observed",
        "restart_required": False,
        "items": items,
        "total_count": len(matched),
        "state_ref": state_ref,
        "truncated": len(selected) > limit,
        "next_after_demand_id": selected[limit - 1]["demand_id"] if len(selected) > limit else None,
        "scope": "recorded_inventory_demands",
        "external_effect": False,
        "provider_receipt": False,
    }
