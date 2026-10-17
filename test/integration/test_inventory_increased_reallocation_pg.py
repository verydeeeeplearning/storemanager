"""Move the whole actual order balance, including a recorded increase, exactly once."""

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
    native_demand_reader,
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
from test.integration.test_manager_inventory_reallocation_pg import env as env
from test.integration.test_manager_inventory_reallocation_pg import parent as parent
from test.integration.test_manager_inventory_reallocation_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def increased_pending(client, *, received_before=2):
    original, proposal = prepared_order(client, actual_quantity="9", arrival_delay_days=2)
    allocation = demand(client, original)["allocations"][0]["allocation_id"]
    arrived = client.post(
        f"/v1/order-proposals/{proposal}/arrival-events",
        headers=AUTH,
        json={
            **arrival_body("increased:before-move"),
            "receivedLines": [{"sku": "beans", "quantity": str(received_before), "unit": "kg"}],
        },
    )
    assert arrived.status_code == 201, arrived.text
    accepted = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("accepted", "increased:partial-accepted", quantity="3", unit="kg"),
    )
    assert accepted.status_code == 201, accepted.text
    eta = datetime.now(UTC) + timedelta(days=3)
    promised = client.post(
        f"/v1/inventory/allocations/{allocation}/delivery-promises",
        headers=AUTH,
        json=promise_body("increased:later", eta),
    )
    assert promised.status_code == 201, promised.text
    target = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={
            **demand_body(),
            "quantity": "7",
            "sourceRef": "synthetic:increased-later",
            "neededFrom": (eta - timedelta(hours=1)).isoformat(),
            "neededUntil": (eta + timedelta(hours=6)).isoformat(),
        },
    )
    assert target.status_code == 201, target.text
    return original, proposal, allocation, target.json()["item"]["demand_id"]


@pytest.mark.parametrize("received_before", [2, 7])
def test_recorded_increase_moves_the_actual_balance_and_keeps_original_receipts(
    client, received_before
):
    original, _, allocation, target = increased_pending(client, received_before=received_before)
    remaining = str(9 - received_before)
    before = demand(client, original)
    assert before["quantity"] == "7" and before["received_quantity"] == str(received_before)
    assert before["unallocated_supply_quantity"] == "2"
    assert before["allocations"][0]["pending_quantity"] == str(7 - received_before)
    assert before["allocations"][0]["order"]["quantity"] == "9"
    assert before["allocations"][0]["order"].get("reallocatable_pending_quantity") == remaining
    body = transfer_body(target, remaining)
    moved = client.post(url(allocation), headers=AUTH, json=body)
    assert moved.status_code == 201, moved.text
    result = moved.json()
    assert result["item"]["quantity"] == remaining
    assert result["item"]["source_unallocated_before"] == "2"
    assert result["source_demand"]["quantity"] == "7"
    assert result["source_demand"]["received_quantity"] == str(received_before)
    assert result["source_demand"]["allocations"][0]["released"] == str(7 - received_before)
    assert result["source_demand"]["unallocated_supply_quantity"] == "0"
    assert (
        result["source_demand"]["allocations"][0]["order"]["reallocatable_pending_quantity"] is None
    )
    assert result["demand"]["received_quantity"] == "0"
    confirmed = max(0, 3 - received_before)
    assert result["demand"]["confirmed_pending_quantity"] == str(confirmed)
    assert result["demand"]["potential_pending_quantity"] == str(9 - received_before - confirmed)
    assert client.post(url(allocation), headers=AUTH, json=body).json() == result


def test_increased_order_arrivals_follow_the_target_once_and_preserve_physical_holds(client):
    original, proposal, allocation, target = increased_pending(client)
    moved = client.post(url(allocation), headers=AUTH, json=transfer_body(target, "7"))
    assert moved.status_code == 201, moved.text
    for key, quantity, total in (("first", "2", "2"), ("rest", "5", "7")):
        body = {
            **arrival_body("increased:" + key),
            "receivedLines": [{"sku": "beans", "quantity": quantity, "unit": "kg"}],
        }
        for _ in range(2):
            received = client.post(
                f"/v1/order-proposals/{proposal}/arrival-events", headers=AUTH, json=body
            )
            assert received.status_code == 201, received.text
        assert demand(client, target)["received_quantity"] == total
        assert demand(client, original)["received_quantity"] == "2"
    stock = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert stock["known_on_hand_quantity"] == "9"
    assert stock["reserved_quantity"] == "7" and stock["available_quantity"] == "2"
    assert demand(client, target)["fulfilled"]


def test_increased_order_reassignment_excludes_the_supplier_cancelled_unit(client):
    original, _, allocation, target = increased_pending(client)
    cancelled = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("cancelled", "increased:before-move", quantity="1", unit="kg"),
    )
    assert cancelled.status_code == 201, cancelled.text
    moved = client.post(url(allocation), headers=AUTH, json=transfer_body(target, "6"))
    assert moved.status_code == 201, moved.text
    assert moved.json()["item"]["quantity"] == "6"
    assert moved.json()["item"]["source_released_before"] == "1"
    assert moved.json()["item"]["source_unallocated_before"] == "2"
    assert demand(client, original)["received_quantity"] == "2"
    assert demand(client, target)["occupied_quantity"] == "6"


@pytest.mark.parametrize("additional", [0, 1, 2, 3])
def test_sql_requires_the_exact_increase_and_only_releases_the_original_five_units(
    client, app_conn_factory, additional
):
    original, _, allocation, target = increased_pending(client)
    promise = demand(client, original)["allocations"][0]["order"]["current_delivery_promise"]
    eta = datetime.fromisoformat(promise["expected_arrival"])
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
                quantity=Decimal(7),
                available_at=eta,
            )
            assert child.allocated and child.allocation is not None
            assert DemandLedgerSql.release(cur, writer, original, allocation).applied

            def insert():
                cur.execute(
                    "INSERT INTO inventory_pending_reallocations(id,tenant_id,store_id,"
                    "source_allocation_id,source_demand_id,demand_id,allocation_id,"
                    "canonical_quantity,source_received_before,source_released_before,"
                    "source_unallocated_before,expected_arrival,source_ref,idempotency_key,"
                    "content_hash,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,7,2,0,%s,%s,%s,%s,%s,%s)",
                    (
                        ident,
                        DB_TENANT_A,
                        DB_STORE_A,
                        allocation,
                        original,
                        target,
                        child.allocation.allocation_id,
                        additional,
                        eta,
                        "synthetic:increased-sql",
                        "increased:sql",
                        "a" * 64,
                        "f07-owner-a",
                    ),
                )

            if additional == 2:
                insert()
                cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
            else:
                with pytest.raises(CheckViolation, match="complete balance"):
                    with conn.transaction():
                        insert()


def test_native_increased_order_reports_five_occupied_and_seven_moved_separately(parent):
    original = PostgresInternalOperationsService.attest_manual_order

    def larger(self, *args, **kwargs):
        kwargs["edited_lines"] = (
            {"sku": "beans", "unit": "kg", "quantity": 9, "unitCostKrw": 1000},
        )
        return original(self, *args, **kwargs)

    with patch.object(PostgresInternalOperationsService, "attest_manual_order", larger):
        item = seed_pending(parent)
    item.move.expected_pending_quantity = Decimal(7)
    ctx = operational(item, allowed=(ACTION,))
    result = item.service.reallocate(ctx, item.move, "increased-native")
    assert result["outcome"] == "reallocated", result
    assert result["quantity"] == "7" and result["source_unallocated_before"] == "2"
    assert result["source_allocation_pending_before"] == "5"
    assert result["source_allocation_pending_after"] == "0"
    assert result["source_received_quantity"] == "2" and not result["source_fulfilled"]
    assert item.service.reallocate(ctx, item.move, "increased-native") == result


def test_native_observation_separates_recorded_order_from_recorded_supplier_acceptance(
    client, app_conn_factory
):
    original, _, allocation, target = increased_pending(client)
    observed = native_demand_reader(app_conn_factory, demand_id=original)["items"][0]
    order = observed["allocations"][0]["order"]
    assert order.get("recorded_order_quantity") == "9"
    assert "quantity" not in order
    assert order["recorded_order_is_supplier_acceptance"] is False
    assert order["recorded_supplier_accepted_quantity"] == "3"
    assert order["recorded_supplier_accepted_unit"] == "kg"
    assert order["recorded_supplier_acceptance_ref"].startswith("state:inventory_supplier_events:")
    assert observed["confirmed_pending_quantity"] == "1"
    moved = client.post(url(allocation), headers=AUTH, json=transfer_body(target, "7"))
    assert moved.status_code == 201, moved.text
    future = native_demand_reader(app_conn_factory, demand_id=target)["items"][0]
    target_order = future["allocations"][0]["order"]
    assert target_order["recorded_order_quantity"] == "9"
    assert target_order["recorded_supplier_accepted_quantity"] == "3"
    assert future["confirmed_pending_quantity"] == "1"
    assert future["potential_pending_quantity"] == "6"


def test_native_observation_keeps_unconfirmed_supplier_acceptance_unknown(client, app_conn_factory):
    original, _ = prepared_order(client, actual_quantity="9", arrival_delay_days=2)
    observed = native_demand_reader(app_conn_factory, demand_id=original)["items"][0]
    order = observed["allocations"][0]["order"]
    assert order.get("recorded_order_quantity") == "9"
    assert order["recorded_supplier_accepted_quantity"] is None
    assert order["recorded_supplier_acceptance_ref"] is None
    assert order["recorded_order_is_supplier_acceptance"] is False
    assert observed["confirmed_pending_quantity"] == "0"
