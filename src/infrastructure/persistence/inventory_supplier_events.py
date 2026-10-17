"""Manual supplier facts settle existing demand allocations in the caller's transaction."""

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from typing import Any
from uuid import uuid4

from psycopg.errors import UniqueViolation

from src.domain.entities.inventory_demand import supplier_source_quantity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter
from src.infrastructure.persistence.inventory_demands import demand_item, load, supplier_event_item
from src.infrastructure.persistence.inventory_order_reconciliations import reconcile_manual_order
from src.infrastructure.persistence.inventory_pending_reallocations import (
    other_source_occupation,
    settle_reallocated_supplier_fact,
)


def record_supplier_event(  # noqa: PLR0913
    cur: Any,
    writer: LedgerWriter,
    *,
    allocation_id: str,
    kind: str,
    quantity: Decimal | None,
    unit: str | None,
    occurred_at: datetime,
    source_ref: str,
    idempotency_key: str,
) -> dict[str, Any]:
    cur.execute("SELECT app.lock_inventory_stock(%s,%s)", (writer.tenant_id, writer.store_id))
    bound = cur.execute(
        "SELECT * FROM inventory_order_allocations WHERE tenant_id=%s "
        "AND store_id=%s AND allocation_id=%s",
        (writer.tenant_id, writer.store_id, allocation_id),
    ).fetchone()
    if bound is None:
        raise PermissionDenied("this store has no such inventory allocation")
    demand_id = str(bound["demand_id"])
    demand = DemandLedgerSql.require(cur, writer, demand_id)
    digest = hashlib.sha256(
        json.dumps(
            {
                "allocation": allocation_id,
                "actor": writer.actor_id,
                "kind": kind,
                "quantity": str(quantity) if quantity is not None else None,
                "unit": unit,
                "occurred_at": occurred_at.astimezone(UTC).isoformat(),
                "source_ref": source_ref,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    previous = cur.execute(
        "SELECT * FROM inventory_supplier_events WHERE tenant_id=%s "
        "AND (idempotency_key=%s OR (allocation_id=%s AND kind=%s AND source_ref=%s))",
        (writer.tenant_id, idempotency_key, allocation_id, kind, source_ref),
    ).fetchall()
    if previous:
        if any(row["content_hash"] != digest for row in previous):
            raise ManagerContractConflict("supplier fact reference was recorded with other content")
        saved = load(cur, writer, demand_id)
        assert saved is not None
        return {"item": supplier_event_item(previous[0]), "demand": demand_item(*saved)}
    if kind not in {"accepted", "cancelled", "declined", "not_placed"}:
        raise InvalidValue("unsupported supplier fact")
    now = cur.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    if occurred_at > now:
        raise InvalidValue("supplier fact cannot occur in the future")
    attestation = cur.execute(
        "SELECT * FROM manual_order_attestations WHERE tenant_id=%s AND store_id=%s "
        "AND proposal_id=%s AND proposal_version=%s",
        (writer.tenant_id, writer.store_id, bound["proposal_id"], bound["proposal_version"]),
    ).fetchone()
    if kind == "not_placed":
        if attestation is not None or occurred_at < bound["created_at"]:
            raise ManagerContractConflict("not placed conflicts with the recorded order")
    else:
        if attestation is None or occurred_at < attestation["ordered_at"]:
            raise ManagerContractConflict(
                "supplier fact requires its recorded order and chronology"
            )
    reconcile_manual_order(
        cur, writer, proposal_id=str(bound["proposal_id"]), version=bound["proposal_version"]
    )
    demand = DemandLedgerSql.require(cur, writer, demand_id)
    actual = cur.execute(
        "SELECT canonical_quantity FROM inventory_order_reconciliations "
        "WHERE tenant_id=%s AND allocation_id=%s",
        (writer.tenant_id, allocation_id),
    ).fetchone()
    if kind != "not_placed" and actual is None:
        raise ManagerContractConflict("actual order quantity needs reconciliation")
    saved = load(cur, writer, demand_id)
    assert saved is not None
    if (quantity is None) != (unit is None) or (unit is not None and unit != saved[1]["unit"]):
        raise InvalidValue("supplier fact names its quantity in the demand unit")
    allocation = demand.allocation(allocation_id)
    assert allocation is not None
    accepted, cancelled, released, unallocated = None, Decimal(0), Decimal(0), Decimal(0)
    if kind == "accepted":
        assert actual is not None
        accepted = actual["canonical_quantity"] if quantity is None else quantity
        if accepted <= 0 or accepted > actual["canonical_quantity"]:
            raise InvalidValue("accepted quantity must be within its actual order line")
        supplier_source_quantity(accepted, bound["ordered_quantity"], bound["canonical_quantity"])
        with localcontext() as ctx:
            ctx.prec = 48
            unallocated = max(
                Decimal(0),
                accepted
                - allocation.quantity
                + allocation.released
                - other_source_occupation(cur, writer, allocation_id),
            )
        DemandLedgerSql.confirm(cur, writer, demand_id, allocation_id)
    else:
        remaining = cur.execute(
            "SELECT app.inventory_source_remaining(%s,%s,%s) AS quantity",
            (writer.tenant_id, writer.store_id, allocation_id),
        ).fetchone()["quantity"]
        cancelled = remaining if quantity is None else quantity
        if cancelled <= 0 or cancelled > remaining:
            raise ManagerContractConflict("cancellation exceeds the remaining supplier quantity")
        supplier_source_quantity(cancelled, bound["ordered_quantity"], bound["canonical_quantity"])
        latest_ack = cur.execute(
            "SELECT max(occurred_at) AS occurred_at FROM inventory_supplier_events "
            "WHERE tenant_id=%s AND allocation_id=%s AND kind='accepted'",
            (writer.tenant_id, allocation_id),
        ).fetchone()["occurred_at"]
        released = (
            Decimal(0)
            if latest_ack is not None and occurred_at < latest_ack
            else min(cancelled, allocation.pending)
        )
        if released > 0:
            DemandLedgerSql.release(cur, writer, demand_id, allocation_id, released)
    with localcontext() as ctx:
        ctx.prec = 48
        try:
            row = cur.execute(
                "INSERT INTO inventory_supplier_events(id,tenant_id,store_id,demand_id,"
                "allocation_id,kind,attestation_id,requested_quantity,requested_unit,"
                "accepted_quantity,cancelled_quantity,released_quantity,"
                "unallocated_accepted_quantity,occurred_at,source_ref,idempotency_key,"
                "content_hash,created_by) VALUES "
                "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                (
                    str(uuid4()),
                    writer.tenant_id,
                    writer.store_id,
                    demand_id,
                    allocation_id,
                    kind,
                    attestation["id"] if attestation is not None else None,
                    quantity,
                    unit,
                    accepted,
                    cancelled,
                    released,
                    unallocated,
                    occurred_at,
                    source_ref,
                    idempotency_key,
                    digest,
                    writer.actor_id,
                ),
            ).fetchone()
        except UniqueViolation as exc:
            raise ManagerContractConflict("supplier fact reference is already recorded") from exc
    settle_reallocated_supplier_fact(cur, writer, row)
    refreshed = load(cur, writer, demand_id)
    assert refreshed is not None and row is not None
    return {"item": supplier_event_item(row), "demand": demand_item(*refreshed)}
