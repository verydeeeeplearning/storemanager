"""Share one delayed physical source across independent later demand periods."""

import hashlib
import json
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, localcontext
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.inventory_demand import supplier_source_quantity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter
from src.infrastructure.persistence.stock_reservations import create_reservation, quantity_text


@dataclass(frozen=True, slots=True)
class InventoryReallocationAuthority:
    case_id: str
    run_version: int
    lease_owner: str
    tool_call_ref: str
    policy_refs: tuple[str, ...]
    authorization_digest: str


def reallocation_item(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "source_allocation_id": str(row["source_allocation_id"]),
        "source_demand_id": str(row["source_demand_id"]),
        "demand_id": str(row["demand_id"]),
        "allocation_id": str(row["allocation_id"]),
        "quantity": quantity_text(row["canonical_quantity"]),
        "source_received_before": quantity_text(row["source_received_before"]),
        "source_released_before": quantity_text(row["source_released_before"]),
        "source_unallocated_before": quantity_text(row["source_unallocated_before"]),
        "expected_arrival": row["expected_arrival"],
        "source_ref": row["source_ref"],
        "evidence_basis": "recorded_pending_reallocation",
        "external_effect": False,
        "stock_movement_created": False,
        "quantity_acceptance": False,
        **(
            {
                "previous_allocation_id": str(row["previous_allocation_id"]),
                "previous_received_before": quantity_text(row["previous_received_before"]),
                "previous_released_before": quantity_text(row["previous_released_before"]),
            }
            if row.get("previous_allocation_id") is not None
            else {}
        ),
    }


def transfer_pending_balance(  # noqa: PLR0913
    cur: Any,
    writer: LedgerWriter,
    *,
    source_allocation_id: str,
    target_demand_id: str,
    expected_pending_quantity: Decimal,
    transfer_quantity: Decimal | None = None,
    unit: str,
    source_ref: str,
    idempotency_key: str,
    authority: InventoryReallocationAuthority | None = None,
) -> dict[str, Any]:
    from src.infrastructure.persistence.inventory_demands import demand_item, load

    if (writer.run_id is not None) != (authority is not None):
        raise PermissionDenied("pending reassignment requires its bound writer authority")
    quantity = transfer_quantity if transfer_quantity is not None else expected_pending_quantity
    if not quantity.is_finite() or not 0 < quantity <= expected_pending_quantity:
        raise InvalidValue("transfer quantity must be within the observed pending balance")
    cur.execute("SELECT app.lock_inventory_stock(%s,%s)", (writer.tenant_id, writer.store_id))
    digest = hashlib.sha256(
        json.dumps(
            {
                "source": source_allocation_id,
                "target": target_demand_id,
                "quantity": quantity_text(expected_pending_quantity),
                **(
                    {"transfer_quantity": quantity_text(quantity)}
                    if transfer_quantity is not None
                    else {}
                ),
                "unit": unit,
                "source_ref": source_ref,
                "actor": writer.actor_id,
                **({"run": writer.run_id} if writer.run_id is not None else {}),
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    previous = cur.execute(
        "SELECT * FROM inventory_pending_reallocations WHERE tenant_id=%s AND store_id=%s "
        "AND idempotency_key=%s",
        (writer.tenant_id, writer.store_id, idempotency_key),
    ).fetchall()
    if previous:
        if any(row["content_hash"] != digest for row in previous):
            raise ManagerContractConflict("pending source was reassigned with other content")
        row = previous[0]
    else:
        prior = cur.execute(
            "SELECT x.source_allocation_id,x.demand_id,a.received,a.released,"
            "app.inventory_transferable_pending(x.tenant_id,x.store_id,x.allocation_id) "
            "AS transferable FROM inventory_pending_reallocations x "
            "JOIN manager_demand_allocations a ON a.tenant_id=x.tenant_id "
            "AND a.allocation_id=x.allocation_id WHERE x.tenant_id=%s AND x.store_id=%s "
            "AND x.allocation_id=%s",
            (writer.tenant_id, writer.store_id, source_allocation_id),
        ).fetchone()
        prior_allocation_id = source_allocation_id if prior is not None else None
        prior_need = None
        if prior is not None:
            prior_need = DemandLedgerSql.require(cur, writer, str(prior["demand_id"]))
            if prior["transferable"] != expected_pending_quantity:
                raise ManagerContractConflict("assigned share or its delayed schedule changed")
            released = DemandLedgerSql.release(
                cur, writer, prior_need.demand_id, source_allocation_id, quantity
            )
            if not released.applied:
                raise ManagerContractConflict("assigned pending share cannot be released")
            source_allocation_id = str(prior["source_allocation_id"])
        bound = cur.execute(
            "SELECT b.*,s.sku AS demand_sku,s.unit AS demand_unit,"
            "d.needed_until AS original_deadline,r.canonical_quantity AS actual_quantity,"
            "app.inventory_source_released_quantity(b.tenant_id,b.store_id,b.allocation_id) "
            "+coalesce((SELECT sum(x.canonical_quantity-x.source_unallocated_before) "
            "FROM inventory_pending_reallocations x WHERE x.tenant_id=b.tenant_id "
            "AND x.source_allocation_id=b.allocation_id),0) AS prior_release,"
            "app.inventory_transferable_pending(b.tenant_id,b.store_id,b.allocation_id) "
            "AS actual_pending,(SELECT x.demand_id FROM inventory_pending_reallocations x "
            "WHERE x.tenant_id=b.tenant_id AND x.source_allocation_id=b.allocation_id "
            "ORDER BY x.created_at DESC,x.id DESC LIMIT 1) AS risk_demand_id "
            "FROM inventory_order_allocations b JOIN inventory_demand_specs s "
            "ON s.tenant_id=b.tenant_id AND s.demand_id=b.demand_id "
            "JOIN manager_demands d ON d.tenant_id=b.tenant_id AND d.demand_id=b.demand_id "
            "JOIN inventory_order_reconciliations r ON r.tenant_id=b.tenant_id "
            "AND r.allocation_id=b.allocation_id "
            "WHERE b.tenant_id=%s AND b.store_id=%s AND b.allocation_id=%s",
            (writer.tenant_id, writer.store_id, source_allocation_id),
        ).fetchone()
        if bound is None:
            raise PermissionDenied("pending source needs its own store's recorded actual order")
        original_id = str(bound["demand_id"])
        for demand_id in sorted({original_id, target_demand_id}):
            DemandLedgerSql.require(cur, writer, demand_id)
        original = load(cur, writer, original_id)
        target = load(cur, writer, target_demand_id)
        if original is None or target is None:
            raise PermissionDenied("pending assignment needs inventory demands of the same store")
        source = original[0].allocation(source_allocation_id)
        assert source is not None
        with localcontext() as ctx:
            ctx.prec = 48
            additional = (
                quantity if prior is not None else max(Decimal(0), quantity - source.pending)
            )
            target_risk = target[1]["unallocated_supply_quantity"]
            # This move consumes its own unassigned pending source; other orders
            # and unassigned physical receipts still occupy the target's room.
            if str(bound["risk_demand_id"]) == target_demand_id:
                target_risk -= max(Decimal(0), bound["actual_pending"] - source.pending)
        if unit != bound["demand_unit"] or target[1]["unit"] != unit:
            raise InvalidValue("pending reassignment keeps the same canonical unit")
        if (
            original_id == target_demand_id
            or source.released != bound["prior_release"]
            or (prior is None and bound["actual_pending"] != expected_pending_quantity)
            or bound["sku"] != bound["demand_sku"]
            or bound["demand_sku"] != target[1]["sku"]
            or target[0].needed_from <= original[0].needed_until
            or (prior_need is not None and target[0].needed_from <= prior_need.needed_until)
            or quantity > target[0].room - target_risk
        ):
            raise ManagerContractConflict("pending source or independent target basis changed")
        promise = cur.execute(
            "SELECT * FROM app.current_inventory_delivery_promise(%s,%s,%s)",
            (writer.tenant_id, writer.store_id, source_allocation_id),
        ).fetchone()
        if promise is not None:
            expected_arrival = promise["expected_arrival"]
        else:
            expected_arrival = cur.execute(
                "SELECT expected_arrival FROM manual_order_attestations WHERE tenant_id=%s "
                "AND store_id=%s AND proposal_id=%s AND proposal_version=%s",
                (
                    writer.tenant_id,
                    writer.store_id,
                    bound["proposal_id"],
                    bound["proposal_version"],
                ),
            ).fetchone()["expected_arrival"]
        now = cur.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        if target[0].needed_until > now + timedelta(days=14):
            raise ManagerContractConflict(
                "pending reassignment exceeds the 14-day stock hold window"
            )
        if (
            expected_arrival is None
            or expected_arrival <= original[0].needed_until
            or expected_arrival < now
            or expected_arrival > target[0].needed_until
            or (prior_need is not None and expected_arrival <= prior_need.needed_until)
        ):
            raise ManagerContractConflict("pending reassignment needs a current later-period ETA")
        supplier_source_quantity(quantity, bound["ordered_quantity"], bound["canonical_quantity"])
        ident = str(uuid5(NAMESPACE_URL, f"inventory-pending:{writer.tenant_id}:{idempotency_key}"))
        decision = DemandLedgerSql.allocate(
            cur,
            writer,
            target_demand_id,
            source_ref=f"inventory-pending:{ident}",
            quantity=quantity,
            available_at=expected_arrival,
        )
        if not decision.allocated or decision.allocation is None:
            raise ManagerContractConflict("target demand cannot hold this pending balance")
        if quantity > additional:
            released = DemandLedgerSql.release(
                cur, writer, original_id, source_allocation_id, quantity - additional
            )
            assert released.applied
        row = cur.execute(
            "INSERT INTO inventory_pending_reallocations(id,tenant_id,store_id,"
            "source_allocation_id,source_demand_id,demand_id,allocation_id,canonical_quantity,"
            "source_received_before,expected_arrival,source_ref,idempotency_key,content_hash,"
            "created_by,created_by_run_id,authority_basis,case_id,producer_run_version,"
            "producer_lease_owner,tool_call_ref,delegation_policy_refs,authorization_digest,"
            "source_released_before,source_unallocated_before,previous_allocation_id,"
            "previous_received_before,previous_released_before) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
            "%s,%s,%s) "
            "RETURNING *",
            (
                ident,
                writer.tenant_id,
                writer.store_id,
                source_allocation_id,
                original_id,
                target_demand_id,
                decision.allocation.allocation_id,
                quantity,
                source.received,
                expected_arrival,
                source_ref,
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
                source.released,
                additional,
                prior_allocation_id,
                prior["received"] if prior is not None else None,
                prior["released"] if prior is not None else None,
            ),
        ).fetchone()
        if source.confirmed_pending > 0:
            DemandLedgerSql.confirm(
                cur, writer, target_demand_id, decision.allocation.allocation_id
            )
    from_demand_id = row["source_demand_id"]
    if row.get("previous_allocation_id") is not None:
        from_demand_id = cur.execute(
            "SELECT demand_id FROM manager_demand_allocations "
            "WHERE tenant_id=%s AND store_id=%s AND allocation_id=%s",
            (writer.tenant_id, writer.store_id, row["previous_allocation_id"]),
        ).fetchone()["demand_id"]
    original = load(cur, writer, str(from_demand_id))
    target = load(cur, writer, str(row["demand_id"]))
    assert original is not None and target is not None
    return {
        "item": reallocation_item(row),
        "source_demand": demand_item(*original),
        "demand": demand_item(*target),
    }


def other_source_occupation(cur: Any, writer: LedgerWriter, source_allocation_id: str) -> Decimal:
    row = cur.execute(
        "SELECT coalesce(sum(a.quantity-a.released),0) AS quantity "
        "FROM inventory_pending_reallocations x JOIN manager_demand_allocations a "
        "ON a.tenant_id=x.tenant_id AND a.allocation_id=x.allocation_id "
        "WHERE x.tenant_id=%s AND x.store_id=%s AND x.source_allocation_id=%s",
        (writer.tenant_id, writer.store_id, source_allocation_id),
    ).fetchone()
    return row["quantity"]


def settle_reallocated_receipt(cur: Any, writer: LedgerWriter, receipt: Any) -> None:
    for x in _assignments(cur, writer, str(receipt["allocation_id"])):
        _settle_receipt(cur, writer, receipt, x)


def _settle_receipt(cur: Any, writer: LedgerWriter, receipt: Any, x: Any) -> None:
    target = DemandLedgerSql.require(cur, writer, str(x["demand_id"]))
    allocation = target.allocation(str(x["allocation_id"]))
    assert allocation is not None
    received, released = Decimal(0), Decimal(0)
    if receipt["arrived_at"] > target.needed_until:
        released = allocation.pending
        if released > 0:
            DemandLedgerSql.release(cur, writer, target.demand_id, allocation.allocation_id)
    else:
        used = cur.execute(
            "SELECT coalesce(sum(received_quantity),0) AS quantity "
            "FROM inventory_reallocation_settlements WHERE tenant_id=%s AND source_receipt_id=%s",
            (writer.tenant_id, receipt["id"]),
        ).fetchone()["quantity"]
        received = min(allocation.pending, receipt["surplus_quantity"] - used)
        if received > 0:
            DemandLedgerSql.receive(
                cur, writer, target.demand_id, allocation.allocation_id, received
            )
    raw = supplier_source_quantity(received, receipt["quantity"], receipt["canonical_quantity"])
    now = cur.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    reservation_id = None
    if received > 0 and target.needed_until > now:
        source_ref = f"inventory-pending-receipt:{_settlement_id(x, str(receipt['id']), None)}"
        hold = create_reservation(
            cur,
            tenant_id=writer.tenant_id,
            store_id=writer.store_id,
            actor_id=writer.actor_id,
            sku=receipt["sku"],
            quantity=raw,
            unit=receipt["unit"],
            expires_at=target.needed_until,
            source_ref=source_ref,
            idempotency_key=source_ref,
            now=now,
        )
        reservation_id = hold.reservation_id
    _save_settlement(
        cur,
        writer,
        x,
        received,
        released,
        raw,
        receipt_id=str(receipt["id"]),
        reservation_id=reservation_id,
    )


def settle_reallocated_supplier_fact(cur: Any, writer: LedgerWriter, event: Any) -> None:
    # Preserve earlier needs when only part of the shared source is cancelled.
    for x in reversed(_assignments(cur, writer, str(event["allocation_id"]))):
        _settle_supplier_fact(cur, writer, event, x)


def _settle_supplier_fact(cur: Any, writer: LedgerWriter, event: Any, x: Any) -> None:
    target = DemandLedgerSql.require(cur, writer, str(x["demand_id"]))
    allocation = target.allocation(str(x["allocation_id"]))
    assert allocation is not None
    if event["kind"] == "accepted":
        if allocation.pending > 0:
            DemandLedgerSql.confirm(cur, writer, target.demand_id, allocation.allocation_id)
        return
    ack = cur.execute(
        "SELECT max(occurred_at) AS latest FROM inventory_supplier_events WHERE tenant_id=%s "
        "AND allocation_id=%s AND kind='accepted'",
        (writer.tenant_id, x["source_allocation_id"]),
    ).fetchone()["latest"]
    used = cur.execute(
        "SELECT coalesce(sum(released_quantity),0) AS quantity "
        "FROM inventory_reallocation_settlements WHERE tenant_id=%s "
        "AND source_supplier_event_id=%s",
        (writer.tenant_id, event["id"]),
    ).fetchone()["quantity"]
    released = (
        Decimal(0)
        if ack is not None and event["occurred_at"] < ack
        else min(
            allocation.pending, event["cancelled_quantity"] - event["released_quantity"] - used
        )
    )
    if released > 0:
        DemandLedgerSql.release(cur, writer, target.demand_id, allocation.allocation_id, released)
    _save_settlement(cur, writer, x, Decimal(0), released, Decimal(0), event_id=str(event["id"]))


def _assignments(cur: Any, writer: LedgerWriter, source: str) -> list[Any]:
    return cur.execute(
        "SELECT x.* FROM inventory_pending_reallocations x JOIN manager_demands d "
        "ON d.tenant_id=x.tenant_id AND d.demand_id=x.demand_id "
        "WHERE x.tenant_id=%s AND x.store_id=%s AND x.source_allocation_id=%s "
        "ORDER BY d.needed_until,x.created_at,x.id",
        (writer.tenant_id, writer.store_id, source),
    ).fetchall()


def _save_settlement(  # noqa: PLR0913
    cur: Any,
    writer: LedgerWriter,
    assignment: Any,
    received: Decimal,
    released: Decimal,
    source_quantity: Decimal,
    *,
    receipt_id: str | None = None,
    event_id: str | None = None,
    reservation_id: str | None = None,
) -> None:
    cur.execute(
        "INSERT INTO inventory_reallocation_settlements(id,tenant_id,store_id,reallocation_id,"
        "demand_id,allocation_id,source_receipt_id,source_supplier_event_id,received_quantity,"
        "released_quantity,source_quantity,created_by,reservation_id) "
        "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            _settlement_id(assignment, receipt_id, event_id),
            writer.tenant_id,
            writer.store_id,
            assignment["id"],
            assignment["demand_id"],
            assignment["allocation_id"],
            receipt_id,
            event_id,
            received,
            released,
            source_quantity,
            writer.actor_id,
            reservation_id,
        ),
    )


def _settlement_id(assignment: Any, receipt_id: str | None, event_id: str | None) -> str:
    return str(uuid5(NAMESPACE_URL, f"reallocated:{assignment['id']}:{receipt_id}:{event_id}"))
