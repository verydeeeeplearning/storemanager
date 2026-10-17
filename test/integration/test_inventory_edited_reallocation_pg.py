"""A smaller actual order can move its pending balance without reviving its released proposal."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from psycopg.rows import dict_row
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_inventory_delivery_promises_pg import body as promise_body
from test.integration.test_inventory_demands_pg import (
    AUTH,
    arrival_body,
    demand_body,
    prepared_order,
    supplier_event,
)
from test.integration.test_inventory_reallocations_pg import _seed as _seed
from test.integration.test_inventory_reallocations_pg import client as client
from test.integration.test_inventory_reallocations_pg import demand, transfer_body, url
from test.integration.test_manager_inventory_reallocation_pg import (
    ACTION,
    operational,
    seed_pending,
)
from test.integration.test_manager_inventory_reallocation_pg import (
    env as env,
)
from test.integration.test_manager_inventory_reallocation_pg import (
    parent as parent,
)
from test.integration.test_manager_inventory_reallocation_pg import (
    wakeups as wakeups,
)

pytestmark = pytest.mark.integration


def edited_pending(client):
    original, proposal = prepared_order(client, actual_quantity="5", arrival_delay_days=2)
    allocation = demand(client, original)["allocations"][0]["allocation_id"]
    received = client.post(
        f"/v1/order-proposals/{proposal}/arrival-events",
        headers=AUTH,
        json=arrival_body("edited:before-move"),
    )
    assert received.status_code == 201, received.text
    accepted = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("accepted", "edited:accepted", quantity="3", unit="kg"),
    )
    assert accepted.status_code == 201, accepted.text
    eta = datetime.now(UTC) + timedelta(days=3)
    promised = client.post(
        f"/v1/inventory/allocations/{allocation}/delivery-promises",
        headers=AUTH,
        json=promise_body("edited:later", eta),
    )
    assert promised.status_code == 201, promised.text
    target = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={
            **demand_body(),
            "quantity": "7",
            "sourceRef": "synthetic:edited-later",
            "neededFrom": (eta - timedelta(hours=1)).isoformat(),
            "neededUntil": (eta + timedelta(hours=6)).isoformat(),
        },
    )
    assert target.status_code == 201, target.text
    return original, proposal, allocation, target.json()["item"]["demand_id"]


def test_reduced_order_moves_only_its_three_pending_units_and_settles_arrivals_once(client):
    original, proposal, allocation, target = edited_pending(client)
    before = demand(client, original)
    assert before["allocations"][0]["released"] == "2"
    assert before["allocations"][0]["order"]["reconciled_released_quantity"] == "2"
    assert before["allocations"][0]["pending_quantity"] == "3"
    body = transfer_body(target, "3")
    moved = client.post(url(allocation), headers=AUTH, json=body)
    assert moved.status_code == 201, moved.text
    result = moved.json()
    assert result["item"]["source_released_before"] == "2"
    assert result["item"]["quantity"] == "3"
    assert result["source_demand"]["received_quantity"] == "2"
    assert result["source_demand"]["allocations"][0]["released"] == "5"
    assert result["demand"]["potential_pending_quantity"] == "2"
    assert result["demand"]["confirmed_pending_quantity"] == "1"
    assert client.post(url(allocation), headers=AUTH, json=body).json() == result
    receipt = arrival_body("edited:after-move")
    for _ in range(2):
        arrived = client.post(
            f"/v1/order-proposals/{proposal}/arrival-events", headers=AUTH, json=receipt
        )
        assert arrived.status_code == 201, arrived.text
    assert demand(client, original)["received_quantity"] == "2"
    future = demand(client, target)
    assert future["received_quantity"] == "2" and future["potential_pending_quantity"] == "1"
    cancelled = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("cancelled", "edited:rest", quantity="1", unit="kg"),
    )
    assert cancelled.status_code == 201, cancelled.text
    future = demand(client, target)
    assert future["allocations"][0]["released"] == "1"
    assert future["potential_pending_quantity"] == future["confirmed_pending_quantity"] == "0"


def test_supplier_cancellation_keeps_the_actual_order_and_moves_only_its_remaining_balance(client):
    original, _, allocation, target = edited_pending(client)
    cancelled = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("cancelled", "edited:before", quantity="1", unit="kg"),
    )
    assert cancelled.status_code == 201, cancelled.text
    moved = client.post(url(allocation), headers=AUTH, json=transfer_body(target, "2"))
    assert moved.status_code == 201, moved.text
    assert moved.json()["item"]["source_released_before"] == "3"
    assert moved.json()["item"]["source_unallocated_before"] == "0"
    assert demand(client, original)["received_quantity"] == "2"
    assert demand(client, original)["allocations"][0]["order"]["quantity"] == "5"
    assert (
        demand(client, original)["allocations"][0]["order"]["reconciled_released_quantity"] == "2"
    )
    assert demand(client, target)["occupied_quantity"] == "2"


def test_sql_requires_the_entire_pending_release_in_addition_to_the_recorded_order_reduction(
    client, app_conn_factory
):
    original, _, allocation, target = edited_pending(client)
    latest = demand(client, original)["allocations"][0]["order"]["current_delivery_promise"]
    eta = datetime.fromisoformat(latest["expected_arrival"])
    ident = str(uuid4())
    with app_conn_factory() as conn, conn.transaction(force_rollback=True):
        GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            writer = LedgerWriter(DB_TENANT_A, DB_STORE_A, "f07-owner-a")
            child = DemandLedgerSql.allocate(
                cur,
                writer,
                target,
                source_ref=f"inventory-pending:{ident}",
                quantity=Decimal(3),
                available_at=eta,
            )
            assert child.allocated and child.allocation is not None
            # Earlier reduction 2 + this incorrect move 2 must not prove a complete move of 3.
            assert DemandLedgerSql.release(cur, writer, original, allocation, Decimal(2)).applied
            with pytest.raises(CheckViolation, match="complete balance"):
                with conn.transaction():
                    cur.execute(
                        "INSERT INTO inventory_pending_reallocations(id,tenant_id,store_id,"
                        "source_allocation_id,source_demand_id,demand_id,allocation_id,"
                        "canonical_quantity,source_received_before,source_released_before,"
                        "expected_arrival,source_ref,idempotency_key,content_hash,created_by) "
                        "VALUES(%s,%s,%s,%s,%s,%s,%s,3,2,2,%s,%s,%s,%s,%s)",
                        (
                            ident,
                            DB_TENANT_A,
                            DB_STORE_A,
                            allocation,
                            original,
                            target,
                            child.allocation.allocation_id,
                            eta,
                            "synthetic:forged-short-release",
                            "edited:forged-short-release",
                            "a" * 64,
                            "f07-owner-a",
                        ),
                    )


def test_native_reduced_order_keeps_the_frozen_seven_unit_goal(parent):
    original = PostgresInternalOperationsService.attest_manual_order

    def smaller(self, *args, **kwargs):
        kwargs["edited_lines"] = (
            {"sku": "beans", "unit": "kg", "quantity": 5, "unitCostKrw": 1000},
        )
        return original(self, *args, **kwargs)

    with patch.object(PostgresInternalOperationsService, "attest_manual_order", smaller):
        item = seed_pending(parent)
    item.move.expected_pending_quantity = Decimal(3)
    ctx = operational(item, allowed=(ACTION,))
    result = item.service.reallocate(ctx, item.move, "edited-native")
    assert result["outcome"] == "reallocated", result
    assert result["quantity"] == "3" and result["source_released_before"] == "2"
    assert result["source_allocation_pending_before"] == "3"
    assert result["source_allocation_pending_after"] == "0"
    assert result["source_received_quantity"] == "2" and not result["source_fulfilled"]
    assert item.service.reallocate(ctx, item.move, "edited-native") == result
