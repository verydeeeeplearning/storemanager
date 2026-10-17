"""An inventory continuation is valid only while its source basis is unchanged.

The caller owns the existing store stock lock. No volatile observation timestamp
enters the fingerprint: expiry/freshness transitions are represented as states.
"""

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any

from src.domain.services.korea_time import KST


def inventory_read_state(
    cur: Any,
    *,
    tenant_id: str,
    store_id: str,
    counts: list[Any],
    head: int,
    now: datetime,
) -> str:
    policies = cur.execute(
        "SELECT DISTINCT ON(sku) sku,version,freshness_max_hours FROM inventory_policies "
        "WHERE tenant_id=%s AND store_id=%s ORDER BY sku,version DESC",
        (tenant_id, store_id),
    ).fetchall()
    freshness = {row["sku"]: row["freshness_max_hours"] for row in policies}
    held = cur.execute(
        "SELECT r.id FROM inventory_reservations r WHERE r.tenant_id=%s AND r.store_id=%s "
        "AND r.created_at<=%s AND r.expires_at>%s AND r.quantity>"
        "(SELECT coalesce(sum(e.allocated_quantity),0) FROM inventory_reservation_events e "
        "WHERE e.tenant_id=r.tenant_id AND e.reservation_id=r.id) ORDER BY r.id",
        (tenant_id, store_id, now, now),
    ).fetchall()
    inbound = cur.execute(
        "SELECT id,expected_arrival<%s AS overdue FROM manual_order_attestations "
        "WHERE tenant_id=%s AND store_id=%s ORDER BY id",
        (now, tenant_id, store_id),
    ).fetchall()
    supply = {
        table: cur.execute(
            f"SELECT {column} FROM {table} WHERE tenant_id=%s AND store_id=%s ORDER BY {column}",
            (tenant_id, store_id),
        ).fetchall()
        for table, column in (
            ("inventory_order_allocations", "allocation_id"),
            ("inventory_order_reconciliations", "id"),
            ("inventory_supplier_events", "id"),
            ("inventory_pending_reallocations", "id"),
            ("inventory_reallocation_settlements", "id"),
        )
    }
    basis = {
        "delivery_promises": cur.execute(
            "SELECT id,expected_arrival<%s AS overdue FROM inventory_delivery_promises "
            "WHERE tenant_id=%s AND store_id=%s ORDER BY id",
            (now, tenant_id, store_id),
        ).fetchall(),
        "head": head,
        "business_date": now.astimezone(KST).date(),
        "policies": policies,
        "holds": held,
        "inbound": inbound,
        "supply": supply,
        "counts": [
            (
                row["counted_line"]["sku"],
                row["id"],
                row["known_revision"],
                row["basis"],
                row["included_refs"],
                row["observed_at"] > now,
                row["observed_at"] + timedelta(hours=freshness.get(row["counted_line"]["sku"], 24))
                < now,
            )
            for row in counts
        ],
    }
    return hashlib.sha256(json.dumps(basis, sort_keys=True, default=str).encode()).hexdigest()
