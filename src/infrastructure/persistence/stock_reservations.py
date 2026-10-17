"""Stock reservation journal operations inside the caller's stock transaction."""

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from psycopg.errors import CheckViolation, UniqueViolation

from src.domain.entities.inventory_ledger import stock_quantity
from src.domain.entities.stock_reservations import (
    ReservationCommand,
    StockReservation,
    apply_reservation_event,
)
from src.domain.errors import InvalidValue


class StockReservationConflict(InvalidValue):
    pass


def quantity_text(value: Decimal) -> str:
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _digest(value: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def load_reservation(
    cur: Any, tenant_id: str, store_id: str, identifier: str
) -> StockReservation | None:
    cur.execute(
        "SELECT r.*,coalesce(sum(e.allocated_quantity) "
        "FILTER(WHERE e.kind='consume'),0) AS consumed,"
        "coalesce(sum(e.allocated_quantity) FILTER(WHERE e.kind='release'),0) AS released "
        "FROM inventory_reservations r LEFT JOIN inventory_reservation_events e "
        "ON e.tenant_id=r.tenant_id AND e.reservation_id=r.id "
        "WHERE r.tenant_id=%s AND r.store_id=%s AND r.id=%s GROUP BY r.id",
        (tenant_id, store_id, identifier),
    )
    row = cur.fetchone()
    if row is None:
        return None
    return StockReservation(
        str(row["id"]),
        str(row["tenant_id"]),
        str(row["store_id"]),
        row["sku"],
        row["quantity"],
        row["unit"],
        row["created_at"],
        row["expires_at"],
        row["consumed"],
        row["released"],
    )


def reservation_item(value: StockReservation, *, now: datetime) -> dict[str, Any]:
    return {
        "id": value.reservation_id,
        "sku": value.sku,
        "unit": value.unit,
        "quantity": quantity_text(value.quantity),
        "consumed_quantity": quantity_text(value.consumed),
        "released_quantity": quantity_text(value.released),
        "reserved_quantity": quantity_text(value.reserved_at(now)),
        "created_at": value.created_at,
        "expires_at": value.expires_at,
        "evidence_basis": "manual",
        "external_effect": False,
    }


def create_reservation(
    cur: Any,
    *,
    tenant_id: str,
    store_id: str,
    actor_id: str,
    sku: str,
    quantity: Decimal,
    unit: str,
    expires_at: datetime,
    source_ref: str,
    idempotency_key: str,
    now: datetime,
    validate: Callable[[], None] | None = None,
) -> StockReservation:
    stock_quantity(quantity)
    content = {
        "tenant": tenant_id,
        "store": store_id,
        "actor": actor_id,
        "sku": sku,
        "quantity": quantity_text(quantity),
        "unit": unit,
        "expires_at": expires_at.astimezone(UTC).isoformat(),
        "source_ref": source_ref,
    }
    digest = _digest(content)
    cur.execute("SELECT app.lock_inventory_stock(%s,%s)", (tenant_id, store_id))
    row = cur.execute(
        "SELECT id,content_hash FROM inventory_reservations WHERE tenant_id=%s "
        "AND idempotency_key=%s",
        (tenant_id, idempotency_key),
    ).fetchone()
    if row is not None:
        if row["content_hash"] != digest:
            raise StockReservationConflict("stock reservation request key changed")
        result = load_reservation(cur, tenant_id, store_id, str(row["id"]))
        assert result is not None
        return result
    identifier = str(uuid4())
    StockReservation(identifier, tenant_id, store_id, sku, quantity, unit, now, expires_at)
    if validate is not None:
        validate()
    try:
        cur.execute(
            "INSERT INTO inventory_reservations(id,tenant_id,store_id,sku,quantity,unit,"
            "expires_at,source_ref,idempotency_key,content_hash,created_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                identifier,
                tenant_id,
                store_id,
                sku,
                quantity.normalize(),
                unit,
                expires_at,
                source_ref,
                idempotency_key,
                digest,
                actor_id,
            ),
        )
    except (CheckViolation, UniqueViolation) as exc:
        raise StockReservationConflict(
            "stock capacity unavailable or source already reserved"
        ) from exc
    result = load_reservation(cur, tenant_id, store_id, identifier)
    assert result is not None
    return result


def record_event(
    cur: Any,
    *,
    tenant_id: str,
    store_id: str,
    actor_id: str,
    command: ReservationCommand,
    source_ref: str,
    idempotency_key: str,
    now: datetime,
) -> tuple[dict[str, Any], bool]:
    cur.execute("SELECT app.lock_inventory_stock(%s,%s)", (tenant_id, store_id))
    digest = _digest(
        {
            "actor": actor_id,
            "reservation": command.reservation_id,
            "store": store_id,
            "kind": command.kind,
            "quantity": quantity_text(command.quantity),
            "unit": command.unit,
            "occurred_at": command.occurred_at.astimezone(UTC).isoformat(),
            "source_ref": source_ref,
        }
    )
    row = cur.execute(
        "SELECT e.*,r.unit FROM inventory_reservation_events e "
        "JOIN inventory_reservations r ON r.tenant_id=e.tenant_id AND r.id=e.reservation_id "
        "WHERE e.tenant_id=%s AND e.idempotency_key=%s",
        (tenant_id, idempotency_key),
    ).fetchone()
    if row is not None:
        if row["content_hash"] != digest:
            raise StockReservationConflict("stock reservation event request key changed")
        return event_item(dict(row)), True
    current = load_reservation(cur, tenant_id, store_id, command.reservation_id)
    if current is None:
        raise InvalidValue("stock reservation not found in this store")
    expected = apply_reservation_event(current, command, now=now)
    try:
        row = cur.execute(
            "INSERT INTO inventory_reservation_events(id,tenant_id,store_id,"
            "reservation_id,kind,input_quantity,input_unit,occurred_at,source_ref,"
            "idempotency_key,content_hash,created_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (
                str(uuid4()),
                tenant_id,
                store_id,
                command.reservation_id,
                command.kind,
                quantity_text(command.quantity),
                command.unit,
                command.occurred_at,
                source_ref,
                idempotency_key,
                digest,
                actor_id,
            ),
        ).fetchone()
    except (CheckViolation, UniqueViolation) as exc:
        raise StockReservationConflict(
            "stock reservation event conflicts with current state"
        ) from exc
    assert row is not None
    if (row["allocated_quantity"], row["unallocated_quantity"]) != (
        expected.allocated_quantity,
        expected.unallocated_quantity,
    ):
        raise StockReservationConflict("stock reservation changed during event validation")
    return event_item({**dict(row), "unit": current.unit}), False


def event_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "reservation_id": str(row["reservation_id"]),
        "sku": row["sku"],
        "kind": row["kind"],
        "input_quantity": quantity_text(row["input_quantity"]),
        "input_unit": row["input_unit"],
        "unit": row["unit"],
        "quantity": quantity_text(row["quantity"]),
        "allocated_quantity": quantity_text(row["allocated_quantity"]),
        "unallocated_quantity": quantity_text(row["unallocated_quantity"]),
        "occurred_at": row["occurred_at"],
        "evidence_basis": "manual",
        "external_effect": False,
    }
