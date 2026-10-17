"""Current physical capacity and the exact reservation fence the receipt assignment."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from psycopg.errors import CheckViolation
from psycopg.rows import dict_row
from src.infrastructure.api.internal_operations import (
    InventoryMovementBody,
    StockReservationBody,
    StockReservationEventBody,
)
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_inventory_apportion_stock_pg import env as env
from test.integration.test_inventory_apportion_stock_pg import inventory as inventory
from test.integration.test_inventory_apportion_stock_pg import parent as parent
from test.integration.test_inventory_apportion_stock_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def hold(item, key, *, quantity="7", unit="kg", expiry=None, source=None):
    return item.product.create_stock_reservation(
        item.owner,
        body=StockReservationBody(
            storeId=UUID(item.store),
            sku="beans",
            quantity=Decimal(quantity),
            unit=unit,
            expiresAt=expiry or datetime.now(UTC) + timedelta(hours=1),
            sourceRef=source or f"synthetic:hold:{key}",
            idempotencyKey=f"hold:{key}",
        ),
    )


def waste(item, key, quantity="7", *, before_count=False):
    item.product.record_inventory_movement(
        item.owner,
        body=InventoryMovementBody(
            storeId=UUID(item.store),
            sku="beans",
            quantity=-Decimal(quantity),
            unit="kg",
            kind="waste",
            occurredAt=datetime.now(UTC) - timedelta(hours=1 if before_count else 0),
            sourceRef=f"synthetic:waste:{key}",
            idempotencyKey=f"waste:{key}",
        ),
    )


@pytest.mark.parametrize("state", ["spent", "reserved", "unknown", "precision"])
def test_surplus_choices_expose_current_capacity_without_calling_unknown_zero(inventory, state):
    item = inventory
    if state == "spent":
        waste(item, state)
    elif state == "reserved":
        hold(item, state)
    elif state == "unknown":
        waste(item, state, "1", before_count=True)
    else:
        hold(item, state, quantity="6999.999999999", unit="g")
    item_row = item.product.list_inventory_received_surplus(
        item.owner, store_id=item.store, sku="beans"
    )["items"][0]
    assert item_row["assignable_quantity"] == "0"
    assert item_row["receipt_quantity_limit"] == "7"
    assert item_row["physical_available_quantity"] == (
        None if state == "unknown" else "0.000000000001" if state == "precision" else "0"
    )
    assert item_row["physical_capacity_status"] == ("unverified" if state == "unknown" else "known")
    assert item_row["source_precision_limited"] is (state == "precision")


@pytest.mark.parametrize(
    "defect", ["missing", "quantity", "expiry", "source_ref", "released", "lost_capacity", "valid"]
)
def test_sql_requires_the_same_current_complete_hold(inventory, defect):
    item = inventory
    ident = str(uuid4())
    deadline = (
        item.env["admin"]
        .execute(
            "SELECT needed_until FROM manager_demands WHERE demand_id=%s", (item.request.demand_id,)
        )
        .fetchone()["needed_until"]
    )
    hold_id = None
    if defect != "missing":
        stored = hold(
            item,
            ident,
            quantity="6" if defect == "quantity" else "7",
            expiry=deadline - timedelta(hours=1) if defect == "expiry" else deadline,
            source="synthetic:other-purpose"
            if defect == "source_ref"
            else f"inventory-apportion:{ident}",
        )
        hold_id = stored["id"]
        if defect == "released":
            item.product.record_stock_reservation_event(
                item.owner,
                reservation_id=hold_id,
                body=StockReservationEventBody(
                    kind="release",
                    quantity=Decimal(1),
                    unit="kg",
                    occurredAt=datetime.now(UTC),
                    sourceRef="synthetic:partial-release",
                    idempotencyKey=f"release:{ident}",
                ),
            )
        if defect == "lost_capacity":
            waste(item, ident)
    with item.env["app"]() as conn, conn.transaction(force_rollback=True):
        GucTenantScope(item.owner.tenant_id, item.owner.actor_id, "owner").apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            writer = LedgerWriter(item.owner.tenant_id, item.store, item.owner.actor_id)
            receipt = cur.execute(
                "SELECT arrived_at FROM inventory_supply_receipts WHERE id=%s",
                (item.request.source_receipt_id,),
            ).fetchone()
            allocation = DemandLedgerSql.allocate(
                cur,
                writer,
                item.request.demand_id,
                source_ref=f"inventory-stock:{ident}",
                quantity=Decimal(7),
                available_at=receipt["arrived_at"],
            )
            assert allocation.allocated and allocation.allocation is not None

            def insert():
                cur.execute(
                    "INSERT INTO inventory_supply_apportionments(id,tenant_id,store_id,demand_id,"
                    "allocation_id,source_receipt_id,quantity,unit,canonical_quantity,idempotency_key,"
                    "content_hash,created_by,received_quantity_before,reservation_id) "
                    "VALUES(%s,%s,%s,%s,%s,%s,7,'kg',7,%s,%s,%s,0,%s)",
                    (
                        ident,
                        item.owner.tenant_id,
                        item.store,
                        item.request.demand_id,
                        allocation.allocation.allocation_id,
                        item.request.source_receipt_id,
                        f"assign:{ident}",
                        "a" * 64,
                        item.owner.actor_id,
                        hold_id,
                    ),
                )

            if defect == "valid":
                insert()
                assert DemandLedgerSql.receive(
                    cur,
                    writer,
                    item.request.demand_id,
                    allocation.allocation.allocation_id,
                    Decimal(7),
                ).applied
                cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
            else:
                with pytest.raises(CheckViolation, match="current complete physical hold"):
                    with conn.transaction():
                        insert()
