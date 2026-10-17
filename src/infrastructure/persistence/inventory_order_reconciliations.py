"""Bind actual manual order quantities without rewriting the original supply allocation."""

from decimal import Decimal, localcontext
from typing import Any
from uuid import uuid4

from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter


def reconcile_manual_order(
    cur: Any,
    writer: LedgerWriter,
    *,
    proposal_id: str,
    version: int,
) -> None:
    attestation = cur.execute(
        "SELECT * FROM manual_order_attestations WHERE tenant_id=%s AND store_id=%s "
        "AND proposal_id=%s AND proposal_version=%s",
        (writer.tenant_id, writer.store_id, proposal_id, version),
    ).fetchone()
    if attestation is None:
        return
    bindings = cur.execute(
        "SELECT * FROM inventory_order_allocations WHERE tenant_id=%s AND store_id=%s "
        "AND proposal_id=%s AND proposal_version=%s ORDER BY demand_id,allocation_id",
        (writer.tenant_id, writer.store_id, proposal_id, version),
    ).fetchall()
    for bound in bindings:
        allocation_id, demand_id = str(bound["allocation_id"]), str(bound["demand_id"])
        demand = DemandLedgerSql.require(cur, writer, demand_id)
        if cur.execute(
            "SELECT 1 FROM inventory_order_reconciliations WHERE tenant_id=%s "
            "AND allocation_id=%s AND attestation_id=%s",
            (writer.tenant_id, allocation_id, attestation["id"]),
        ).fetchone():
            continue
        actual = next(
            (line for line in attestation["edited_lines"] if line["sku"] == bound["sku"]),
            {"quantity": bound["ordered_quantity"], "unit": bound["unit"]},
        )
        canonical = cur.execute(
            "SELECT app.inventory_supply_equivalent(%s,%s,%s,%s,%s,%s) AS quantity",
            (
                writer.tenant_id,
                writer.store_id,
                demand_id,
                bound["sku"],
                actual["quantity"],
                actual["unit"],
            ),
        ).fetchone()["quantity"]
        allocation = demand.allocation(allocation_id)
        assert allocation is not None
        with localcontext() as ctx:
            ctx.prec = 48
            released = max(
                Decimal(0), allocation.pending - max(Decimal(0), canonical - allocation.received)
            )
        if released > 0:
            DemandLedgerSql.release(cur, writer, demand_id, allocation_id, released)
        cur.execute(
            "INSERT INTO inventory_order_reconciliations(id,tenant_id,store_id,demand_id,"
            "allocation_id,attestation_id,quantity,unit,canonical_quantity,released_quantity,"
            "ordered_at,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                writer.tenant_id,
                writer.store_id,
                demand_id,
                allocation_id,
                attestation["id"],
                actual["quantity"],
                actual["unit"],
                canonical,
                released,
                attestation["ordered_at"],
                writer.actor_id,
            ),
        )
