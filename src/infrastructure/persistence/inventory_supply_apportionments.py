"""Assign already recorded surplus once; never create another physical stock receipt."""

import hashlib
import json
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal, localcontext
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.errors import UniqueViolation

from src.domain.entities.inventory_ledger import convert_stock_units, stock_quantity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter
from src.infrastructure.persistence.inventory_demands import (
    assignable_receipt_surplus,
    demand_item,
    load,
    spec_from_row,
)
from src.infrastructure.persistence.stock_reservations import (
    StockReservationConflict,
    create_reservation,
    quantity_text,
)


@dataclass(frozen=True, slots=True)
class InventoryApportionmentAuthority:
    case_id: str
    run_version: int
    lease_owner: str
    tool_call_ref: str
    policy_refs: tuple[str, ...]
    authorization_digest: str


def list_received_surplus(
    cur: Any, writer: LedgerWriter, *, sku: str | None = None
) -> dict[str, Any]:
    rows = cur.execute(
        "SELECT r.*,s.unit AS canonical_unit,a.evidence_ref,"
        "app.inventory_receipt_assigned_quantity(r.tenant_id,r.id) AS used "
        "FROM inventory_supply_receipts r JOIN inventory_demand_specs s "
        "ON s.tenant_id=r.tenant_id AND s.demand_id=r.demand_id "
        "JOIN order_arrival_events a ON a.tenant_id=r.tenant_id AND a.id=r.arrival_event_id "
        "WHERE r.tenant_id=%s AND r.store_id=%s AND (%s::text IS NULL OR r.sku=%s) "
        "AND app.inventory_receipt_assigned_quantity(r.tenant_id,r.id)*r.canonical_quantity"
        "<r.surplus_quantity*r.quantity "
        "ORDER BY r.arrived_at DESC,r.id DESC LIMIT 101",
        (writer.tenant_id, writer.store_id, sku, sku),
    ).fetchall()
    items = []
    capacities: dict[str, Any] = {}
    for row in rows[:100]:
        receipt_limit, precision_limited = assignable_receipt_surplus(row)
        if row["sku"] not in capacities:
            capacities[row["sku"]] = cur.execute(
                "SELECT available,unit FROM app.stock_reservation_capacity(%s,%s,%s)",
                (writer.tenant_id, writer.store_id, row["sku"]),
            ).fetchone()
        capacity = capacities[row["sku"]]
        physical = None
        if capacity is not None and capacity["available"] is not None:
            try:
                physical = convert_stock_units(capacity["available"], capacity["unit"], row["unit"])
            except InvalidValue:
                pass  # An unsupported unit is unverified capacity, never an invented conversion.
        with localcontext() as ctx:
            ctx.prec = 48
            possible = min(receipt_limit, physical) if physical is not None else Decimal(0)
            assignable = possible.quantize(Decimal("0.000000001"), rounding=ROUND_DOWN)
            precision_limited |= assignable != possible
        items.append(
            {
                "id": str(row["id"]),
                "sku": row["sku"],
                "unit": row["unit"],
                "assignable_quantity": quantity_text(assignable),
                "receipt_quantity_limit": quantity_text(receipt_limit),
                "physical_available_quantity": quantity_text(physical)
                if physical is not None
                else None,
                "physical_capacity_status": "known" if physical is not None else "unverified",
                "source_ref": row["evidence_ref"],
                "arrived_at": row["arrived_at"],
                "source_demand_id": str(row["demand_id"]),
                "source_precision_limited": precision_limited,
                "evidence_basis": "recorded_surplus_receipt",
                "provider_receipt": False,
            }
        )
    return {
        "items": items,
        "truncated": len(rows) > 100,
        "scope": "recorded_surplus_receipts",
        "external_effect": False,
    }


def apportionment_item(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "allocation_id": str(row["allocation_id"]),
        "demand_id": str(row["demand_id"]),
        "source_receipt_ref": f"state:inventory_supply_receipts:{row['source_receipt_id']}",
        "quantity": quantity_text(row["quantity"]),
        "unit": row["unit"],
        "canonical_quantity": quantity_text(row["canonical_quantity"]),
        "evidence_basis": "recorded_surplus_apportionment",
        "external_effect": False,
        "stock_movement_created": False,
        "reservation_ref": f"state:inventory_reservations:{row['reservation_id']}"
        if row.get("reservation_id") is not None
        else None,
        "received_quantity_before": (
            quantity_text(row["received_quantity_before"])
            if row["received_quantity_before"] is not None
            else None
        ),
    }


def apportion_received_stock(  # noqa: PLR0913
    cur: Any,
    writer: LedgerWriter,
    *,
    demand_id: str,
    source_receipt_id: str,
    quantity: Decimal,
    unit: str,
    idempotency_key: str,
    authority: InventoryApportionmentAuthority | None = None,
) -> dict[str, Any]:
    if stock_quantity(quantity) <= 0:
        raise InvalidValue("stock apportionment quantity must be positive")
    digest = hashlib.sha256(
        json.dumps(
            {
                "store": writer.store_id,
                "actor": writer.actor_id,
                "demand": demand_id,
                "source": source_receipt_id,
                "quantity": quantity_text(quantity),
                "unit": unit,
                "run": writer.run_id,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    cur.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
        (f"{writer.tenant_id}:inventory-apportion-key:{idempotency_key}",),
    )
    previous = cur.execute(
        "SELECT * FROM inventory_supply_apportionments WHERE tenant_id=%s AND idempotency_key=%s",
        (writer.tenant_id, idempotency_key),
    ).fetchone()
    if previous is not None:
        if previous["content_hash"] != digest:
            raise ManagerContractConflict("stock assignment key is bound to another request")
        saved = load(cur, writer, demand_id)
        if saved is None:
            raise PermissionDenied("stock assignment demand is outside the current store")
        return {"item": apportionment_item(previous), "demand": demand_item(*saved)}
    cur.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended("
        "%s::uuid::text||':inventory-receipt:'||%s::uuid::text,0))",
        (writer.tenant_id, source_receipt_id),
    )
    receipt = cur.execute(
        "SELECT * FROM inventory_supply_receipts WHERE tenant_id=%s AND store_id=%s AND id=%s",
        (writer.tenant_id, writer.store_id, source_receipt_id),
    ).fetchone()
    if receipt is None:
        raise PermissionDenied("receipt is outside the current store")
    DemandLedgerSql.require(cur, writer, demand_id)
    saved = load(cur, writer, demand_id)
    if saved is None:
        raise PermissionDenied("target is not this store's inventory demand")
    if unit != receipt["unit"]:
        raise InvalidValue("stock assignment uses the original receipt unit")
    available = cur.execute(
        "SELECT (%s::numeric+app.inventory_receipt_assigned_quantity(%s,%s))*%s::numeric "
        "<= %s::numeric*%s::numeric AS capacity",
        (
            quantity,
            writer.tenant_id,
            source_receipt_id,
            receipt["canonical_quantity"],
            receipt["surplus_quantity"],
            receipt["quantity"],
        ),
    ).fetchone()["capacity"]
    # Cross multiplication avoids rounding a substitute's inverse equivalence.
    if not available:
        raise ManagerContractConflict("the receipt surplus is already assigned or insufficient")
    canonical = spec_from_row(saved[1]).equivalent(receipt["sku"], quantity, unit)
    identifier = str(
        uuid5(NAMESPACE_URL, f"store-os:inventory-apportion:{writer.tenant_id}:{idempotency_key}")
    )
    now = cur.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    if saved[0].needed_until <= now:
        raise StockReservationConflict("stock assignment needs a demand that is still current")
    hold = create_reservation(
        cur,
        tenant_id=writer.tenant_id,
        store_id=writer.store_id,
        actor_id=writer.actor_id,
        sku=receipt["sku"],
        quantity=quantity,
        unit=unit,
        expires_at=saved[0].needed_until,
        source_ref=f"inventory-apportion:{identifier}",
        idempotency_key=f"inventory-apportion:{identifier}",
        now=now,
    )
    decision = DemandLedgerSql.allocate(
        cur,
        writer,
        demand_id,
        source_ref=f"inventory-stock:{identifier}",
        quantity=canonical,
        available_at=receipt["arrived_at"],
    )
    if not decision.allocated or decision.allocation is None:
        raise ManagerContractConflict("this need is already occupied or the receipt was late")
    try:
        row = cur.execute(
            "INSERT INTO inventory_supply_apportionments(id,tenant_id,store_id,demand_id,"
            "allocation_id,source_receipt_id,quantity,unit,canonical_quantity,"
            "idempotency_key,content_hash,created_by,created_by_run_id,authority_basis,"
            "case_id,producer_run_version,producer_lease_owner,tool_call_ref,"
            "delegation_policy_refs,authorization_digest,received_quantity_before,reservation_id) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (
                identifier,
                writer.tenant_id,
                writer.store_id,
                demand_id,
                decision.allocation.allocation_id,
                source_receipt_id,
                quantity,
                unit,
                canonical,
                idempotency_key,
                digest,
                writer.actor_id,
                writer.run_id,
                "standing_delegation" if authority else "human_command",
                authority.case_id if authority else None,
                authority.run_version if authority else None,
                authority.lease_owner if authority else None,
                authority.tool_call_ref if authority else None,
                list(authority.policy_refs) if authority else [],
                authority.authorization_digest if authority else None,
                saved[0].received,
                hold.reservation_id,
            ),
        ).fetchone()
    except UniqueViolation as exc:
        raise ManagerContractConflict("stock assignment was already recorded") from exc
    received = DemandLedgerSql.receive(
        cur, writer, demand_id, decision.allocation.allocation_id, canonical
    )
    assert received.applied and row is not None
    refreshed = load(cur, writer, demand_id)
    assert refreshed is not None
    return {"item": apportionment_item(row), "demand": demand_item(*refreshed)}
