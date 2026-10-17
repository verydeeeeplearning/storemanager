"""Receipt history cannot allocate stock that was spent or reserved by another need."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from src.infrastructure.api.internal_operations import InventoryMovementBody, StockReservationBody

from test.integration.test_manager_inventory_apportion_pg import ACTION, operational
from test.integration.test_manager_inventory_apportion_pg import env as env
from test.integration.test_manager_inventory_apportion_pg import inventory as inventory
from test.integration.test_manager_inventory_apportion_pg import parent as parent
from test.integration.test_manager_inventory_apportion_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def test_spent_physical_stock_cannot_be_reassigned_from_its_old_receipt(inventory):
    item = inventory
    item.product.record_inventory_movement(
        item.owner,
        body=InventoryMovementBody(
            storeId=UUID(item.store),
            sku="beans",
            quantity=Decimal(-7),
            unit="kg",
            kind="waste",
            occurredAt=datetime.now(UTC),
            sourceRef="synthetic:stock-already-wasted",
            idempotencyKey="apportion:stock-already-wasted",
        ),
    )
    ctx = operational(item, allowed=(ACTION,))
    result = item.service.apportion(ctx, item.request, "old-receipt-after-waste")
    assert result["outcome"] == "refused", result
    assert result["reason"] == "physical_stock_unavailable"
    assert (
        item.env["admin"]
        .execute("SELECT count(*) n FROM inventory_supply_apportionments")
        .fetchone()["n"]
        == 0
    )
    assert (
        item.env["admin"]
        .execute("SELECT sum(received) n FROM manager_demand_allocations")
        .fetchone()["n"]
        == 0
    )


def test_another_live_stock_reservation_cannot_be_borrowed_by_receipt_assignment(inventory):
    item = inventory
    item.product.create_stock_reservation(
        item.owner,
        body=StockReservationBody(
            storeId=UUID(item.store),
            sku="beans",
            quantity=Decimal(7),
            unit="kg",
            expiresAt=datetime.now(UTC) + timedelta(hours=1),
            sourceRef="synthetic:another-need",
            idempotencyKey="apportion:another-need",
        ),
    )
    ctx = operational(item, allowed=(ACTION,))
    result = item.service.apportion(ctx, item.request, "receipt-already-held")
    assert result["outcome"] == "refused", result
    assert result["reason"] == "physical_stock_unavailable"
    assert (
        item.env["admin"]
        .execute("SELECT count(*) n FROM inventory_supply_apportionments")
        .fetchone()["n"]
        == 0
    )
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM inventory_reservations").fetchone()["n"]
        == 1
    )


def test_stock_assignment_reserves_its_actual_source_quantity_once_without_another_receipt(
    inventory,
):
    item = inventory
    ctx = operational(item, allowed=(ACTION,))
    before = item.env["admin"].execute("SELECT count(*) n FROM inventory_movements").fetchone()["n"]
    result = item.service.apportion(ctx, item.request, "hold-apportioned-source")
    assert result["outcome"] == "apportioned" and result["fulfilled"]
    assert result.get("reservation_ref") is not None
    assert item.service.apportion(ctx, item.request, "hold-apportioned-source") == result
    rows = item.env["admin"].execute("SELECT * FROM inventory_reservations").fetchall()
    assert len(rows) == 1 and rows[0]["quantity"] == 7 and rows[0]["sku"] == "beans"
    assert result["reservation_ref"] == f"state:inventory_reservations:{rows[0]['id']}"
    stock = item.product.inventory_status(item.owner, store_id=item.store)["items"][0]
    assert stock["known_on_hand_quantity"] == "7"
    assert stock["reserved_quantity"] == "7" and stock["available_quantity"] == "0"
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM inventory_movements").fetchone()["n"]
        == before
    )
