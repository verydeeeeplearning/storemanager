"""Record supplier delivery evidence without changing quantity occupation."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from psycopg.errors import UniqueViolation

from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.demand_ledger import LedgerWriter
from src.infrastructure.persistence.inventory_demands import (
    delivery_promise_item,
    demand_item,
    load,
)


def record_delivery_promise(  # noqa: PLR0913
    cur: Any,
    writer: LedgerWriter,
    *,
    allocation_id: str,
    expected_arrival: datetime | None,
    occurred_at: datetime,
    source_ref: str,
    idempotency_key: str,
) -> dict[str, Any]:
    for observed in (expected_arrival, occurred_at):
        if observed is not None and (observed.tzinfo is None or observed.utcoffset() is None):
            raise InvalidValue("delivery evidence needs its time zone")
    cur.execute("SELECT app.lock_inventory_stock(%s,%s)", (writer.tenant_id, writer.store_id))
    bound = cur.execute(
        "SELECT * FROM inventory_order_allocations WHERE tenant_id=%s AND store_id=%s "
        "AND allocation_id=%s",
        (writer.tenant_id, writer.store_id, allocation_id),
    ).fetchone()
    if bound is None:
        raise PermissionDenied("delivery source is outside the current store")
    digest = hashlib.sha256(
        json.dumps(
            {
                "allocation_id": allocation_id,
                "actor_id": writer.actor_id,
                "expected_arrival": expected_arrival.astimezone(UTC).isoformat()
                if expected_arrival is not None
                else None,
                "occurred_at": occurred_at.astimezone(UTC).isoformat(),
                "source_ref": source_ref,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    previous = cur.execute(
        "SELECT * FROM inventory_delivery_promises WHERE tenant_id=%s AND store_id=%s "
        "AND (idempotency_key=%s OR (allocation_id=%s AND source_ref=%s))",
        (writer.tenant_id, writer.store_id, idempotency_key, allocation_id, source_ref),
    ).fetchall()
    if previous:
        if any(row["content_hash"] != digest for row in previous):
            raise ManagerContractConflict("delivery evidence reference has different content")
        row = previous[0]
    else:
        order = cur.execute(
            "SELECT ordered_at FROM manual_order_attestations WHERE tenant_id=%s "
            "AND store_id=%s AND proposal_id=%s AND proposal_version=%s",
            (writer.tenant_id, writer.store_id, bound["proposal_id"], bound["proposal_version"]),
        ).fetchone()
        if order is None or occurred_at < order["ordered_at"]:
            raise ManagerContractConflict("delivery promise requires its actual order chronology")
        now = cur.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
        if occurred_at > now:
            raise InvalidValue("delivery evidence cannot occur in the future")
        try:
            row = cur.execute(
                "INSERT INTO inventory_delivery_promises(id,tenant_id,store_id,demand_id,"
                "allocation_id,expected_arrival,occurred_at,source_ref,idempotency_key,"
                "content_hash,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                (
                    str(uuid4()),
                    writer.tenant_id,
                    writer.store_id,
                    bound["demand_id"],
                    allocation_id,
                    expected_arrival,
                    occurred_at,
                    source_ref,
                    idempotency_key,
                    digest,
                    writer.actor_id,
                ),
            ).fetchone()
        except UniqueViolation as exc:
            raise ManagerContractConflict(
                "delivery evidence reference was recorded concurrently"
            ) from exc
    saved = load(cur, writer, str(bound["demand_id"]))
    assert saved is not None and row is not None
    return {"item": delivery_promise_item(row), "demand": demand_item(*saved)}
