"""A cancellation keeps its release evidence while only current supply moves."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from psycopg.rows import dict_row
from src.infrastructure.api.internal_operations import InventorySupplierEventBody
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_inventory_demands_pg import AUTH, arrival_body, supplier_event
from test.integration.test_inventory_edited_reallocation_pg import edited_pending
from test.integration.test_inventory_increased_reallocation_pg import increased_pending
from test.integration.test_inventory_reallocations_pg import _seed as _seed
from test.integration.test_inventory_reallocations_pg import client as client
from test.integration.test_inventory_reallocations_pg import demand, prepare, transfer_body, url
from test.integration.test_manager_inventory_reallocation_pg import (
    ACTION,
    operational,
    seed_pending,
)
from test.integration.test_manager_inventory_reallocation_pg import env as env
from test.integration.test_manager_inventory_reallocation_pg import parent as parent
from test.integration.test_manager_inventory_reallocation_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ("actual_order", "cancelled", "pending", "prior_release", "unallocated"),
    [(7, 1, 4, 1, 0), (5, 1, 2, 3, 0), (9, 1, 6, 1, 2), (9, 6, 1, 5, 1)],
)
def test_only_uncancelled_pending_moves_and_arrives_once(
    client, actual_order, cancelled, pending, prior_release, unallocated
):
    seed = {7: prepare, 5: edited_pending, 9: increased_pending}[actual_order]
    original, proposal, allocation, target = seed(client)
    cancelled_response = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("cancelled", "before-transfer", quantity=str(cancelled), unit="kg"),
    )
    assert cancelled_response.status_code == 201, cancelled_response.text
    before = demand(client, original)
    assert before["allocations"][0]["released"] == str(prior_release)
    assert before["allocations"][0]["order"]["reallocatable_pending_quantity"] == str(pending)
    body = transfer_body(target, str(pending))
    moved = client.post(url(allocation), headers=AUTH, json=body)
    assert moved.status_code == 201, moved.text
    saved = moved.json()
    assert saved["item"]["quantity"] == str(pending)
    assert saved["item"]["source_released_before"] == str(prior_release)
    assert saved["item"]["source_unallocated_before"] == str(unallocated)
    assert saved["source_demand"]["received_quantity"] == "2"
    assert saved["source_demand"]["allocations"][0]["released"] == "5"
    assert saved["demand"]["confirmed_pending_quantity"] == "0"
    assert saved["demand"]["potential_pending_quantity"] == str(pending)
    assert client.post(url(allocation), headers=AUTH, json=body).json() == saved
    arrival = {
        **arrival_body("uncancelled-rest"),
        "receivedLines": [{"sku": "beans", "quantity": str(pending), "unit": "kg"}],
    }
    for _ in range(2):
        response = client.post(
            f"/v1/order-proposals/{proposal}/arrival-events", headers=AUTH, json=arrival
        )
        assert response.status_code == 201, response.text
    assert demand(client, original)["received_quantity"] == "2"
    assert demand(client, target)["received_quantity"] == str(pending)
    stock = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert stock["known_on_hand_quantity"] == str(pending + 2)
    assert stock["reserved_quantity"] == str(pending)
    assert stock["available_quantity"] == "2"


def test_native_partial_cancellation_keeps_authority_and_reports_only_four_pending(parent):
    item = seed_pending(parent)
    item.product.record_inventory_supplier_event(
        item.owner,
        allocation_id=item.original,
        body=InventorySupplierEventBody(
            kind="cancelled",
            quantity=Decimal(1),
            unit="kg",
            occurredAt=datetime.now(UTC),
            sourceRef="synthetic:cancel-one",
            idempotencyKey="cancel-one",
        ),
    )
    item.move.expected_pending_quantity = Decimal(4)
    ctx = operational(item, allowed=(ACTION,))
    result = item.service.reallocate(ctx, item.move, "cancelled-native-move")
    assert result["outcome"] == "reallocated", result
    assert result["quantity"] == "4" and result["source_released_before"] == "1"
    assert result["source_allocation_pending_before"] == "4"
    assert result["source_allocation_pending_after"] == "0"
    assert result["source_received_quantity"] == "2" and result["source_fulfilled"] is False
    assert item.service.reallocate(ctx, item.move, "cancelled-native-move") == result


def test_late_partial_acceptance_moves_only_its_unallocated_balance_without_reopening(client):
    original, _, allocation, target = prepare(client)
    endpoint = f"/v1/inventory/allocations/{allocation}/supplier-events"
    for kind, quantity in (("cancelled", None), ("accepted", "3")):
        response = client.post(
            endpoint,
            headers=AUTH,
            json=supplier_event(
                kind,
                "before-move:" + kind,
                **({"quantity": quantity, "unit": "kg"} if quantity else {}),
            ),
        )
        assert response.status_code == 201, response.text
    before = demand(client, original)
    assert before["allocations"][0]["released"] == "5"
    assert before["allocations"][0]["pending_quantity"] == "0"
    assert before["unallocated_supply_quantity"] == "1"
    moved = client.post(url(allocation), headers=AUTH, json=transfer_body(target, "1"))
    assert moved.status_code == 201, moved.text
    data = moved.json()
    assert data["item"]["source_released_before"] == "5"
    assert data["item"]["source_unallocated_before"] == "1"
    assert data["source_demand"]["allocations"][0]["released"] == "5"
    assert data["source_demand"]["received_quantity"] == "2"
    assert data["source_demand"]["unallocated_supply_quantity"] == "0"
    assert data["demand"]["confirmed_pending_quantity"] == "1"
    assert data["demand"]["potential_pending_quantity"] == "0"


@pytest.mark.parametrize("full_cancel", [False, True])
def test_a_stale_pre_cancellation_quantity_cannot_claim_cancelled_supply(client, full_cancel):
    original, _, allocation, target = prepare(client)
    body = supplier_event(
        "cancelled", "stale-before-move", **({} if full_cancel else {"quantity": "1", "unit": "kg"})
    )
    cancelled = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events", headers=AUTH, json=body
    )
    assert cancelled.status_code == 201, cancelled.text
    refused = client.post(url(allocation), headers=AUTH, json=transfer_body(target, "5"))
    assert refused.status_code == 409, refused.text
    assert demand(client, target)["occupied_quantity"] == "0"
    assert demand(client, original)["allocations"][0]["released"] == ("5" if full_cancel else "1")


@pytest.mark.parametrize(
    ("quantity", "prior_release", "outside_seat", "valid"),
    [(4, 1, 0, True), (5, 1, 1, False), (4, 2, 1, False)],
)
def test_sql_binds_current_supply_and_exact_prior_release_journal(
    client, app_conn_factory, quantity, prior_release, outside_seat, valid
):
    original, _, allocation, target = prepare(client)
    cancelled = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("cancelled", "sql-cancel-one", quantity="1", unit="kg"),
    )
    assert cancelled.status_code == 201, cancelled.text
    promise = demand(client, original)["allocations"][0]["order"]["current_delivery_promise"]
    eta = datetime.fromisoformat(promise["expected_arrival"])
    ident = str(uuid4())
    with app_conn_factory() as conn, conn.transaction(force_rollback=True):
        GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            writer = LedgerWriter(DB_TENANT_A, DB_STORE_A, "f07-owner-a")
            for tenant, store, expected in (
                (DB_TENANT_A, DB_STORE_A, Decimal(1)),
                (str(uuid4()), DB_STORE_A, None),
                (DB_TENANT_A, str(uuid4()), None),
            ):
                assert (
                    cur.execute(
                        "SELECT app.inventory_source_released_quantity(%s,%s,%s) AS quantity",
                        (tenant, store, allocation),
                    ).fetchone()["quantity"]
                    == expected
                )
            child = DemandLedgerSql.allocate(
                cur,
                writer,
                target,
                source_ref=f"inventory-pending:{ident}",
                quantity=Decimal(quantity),
                available_at=eta,
            )
            assert child.allocated and child.allocation is not None
            assert DemandLedgerSql.release(cur, writer, original, allocation).applied

            def insert():
                cur.execute(
                    "INSERT INTO inventory_pending_reallocations(id,tenant_id,store_id,"
                    "source_allocation_id,source_demand_id,demand_id,allocation_id,canonical_quantity,"
                    "source_received_before,source_released_before,source_unallocated_before,"
                    "expected_arrival,source_ref,idempotency_key,content_hash,created_by) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,2,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        ident,
                        DB_TENANT_A,
                        DB_STORE_A,
                        allocation,
                        original,
                        target,
                        child.allocation.allocation_id,
                        quantity,
                        prior_release,
                        outside_seat,
                        eta,
                        "synthetic:cancelled-sql",
                        "cancelled-sql",
                        "a" * 64,
                        "f07-owner-a",
                    ),
                )

            if valid:
                insert()
                cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
            else:
                with pytest.raises(CheckViolation, match="complete balance"):
                    with conn.transaction():
                        insert()
