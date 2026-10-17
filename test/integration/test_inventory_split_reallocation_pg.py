"""Several later needs share one physical source, including its late facts."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from psycopg.rows import dict_row
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_inventory_delivery_promises_pg import body as promise_body
from test.integration.test_inventory_demands_pg import (
    AUTH,
    arrival_body,
    demand_body,
    supplier_event,
)
from test.integration.test_inventory_increased_reallocation_pg import increased_pending
from test.integration.test_inventory_reallocations_pg import _seed as _seed
from test.integration.test_inventory_reallocations_pg import client as client
from test.integration.test_inventory_reallocations_pg import demand, prepare, transfer_body, url

pytestmark = pytest.mark.integration


def second_target(client):
    now = datetime.now(UTC)
    response = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={
            **demand_body(),
            "quantity": "7",
            "sourceRef": "synthetic:split-second",
            "neededFrom": (now + timedelta(days=4)).isoformat(),
            "neededUntil": (now + timedelta(days=5)).isoformat(),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["item"]["demand_id"]


def move(client, allocation, target, expected, quantity, key):
    return client.post(
        url(allocation),
        headers=AUTH,
        json={
            **transfer_body(target, expected),
            "transferQuantity": quantity,
            "idempotencyKey": key,
        },
    )


def split(client):
    original, proposal, allocation, first = prepare(client)
    second = second_target(client)
    response = move(client, allocation, first, "5", "3", "split-first")
    assert response.status_code == 201, response.text
    source = demand(client, original)
    assert source["allocations"][0]["pending_quantity"] == "2"
    assert source["allocations"][0]["order"]["reallocatable_pending_quantity"] == "2"
    # One accepted kg stays with the original pending seat until that seat moves.
    assert demand(client, first)["confirmed_pending_quantity"] == "0"
    response = move(client, allocation, second, "2", "2", "split-second")
    assert response.status_code == 201, response.text
    assert response.json()["item"]["source_released_before"] == "3"
    return original, proposal, allocation, first, second


def test_split_and_repeat_conserve_confirmation_and_current_risk(client):
    original, _, allocation, first, second = split(client)
    source, a, b = [demand(client, ident) for ident in (original, first, second)]
    assert source["received_quantity"] == "2"
    assert source["allocations"][0]["released"] == "5"
    assert source["allocations"][0]["order"]["reallocatable_pending_quantity"] is None
    assert (a["confirmed_pending_quantity"], a["potential_pending_quantity"]) == ("1", "2")
    assert (b["confirmed_pending_quantity"], b["potential_pending_quantity"]) == ("0", "2")
    assert all(item["unallocated_supply_quantity"] == "0" for item in (source, a, b))
    assert move(client, allocation, second, "2", "2", "split-second").status_code == 201
    assert move(client, allocation, first, "5", "1", "stale-after-split").status_code == 409


def test_split_receipts_follow_deadline_once_and_reserve_only_received_stock(client):
    original, proposal, _, first, second = split(client)
    for key, quantity in (("split-arrival-one", "4"), ("split-arrival-two", "1")):
        body = {
            **arrival_body(key),
            "receivedLines": [
                {"sku": "beans", "quantity": quantity, "unit": "kg"},
            ],
        }
        for _ in range(2):
            response = client.post(
                f"/v1/order-proposals/{proposal}/arrival-events", headers=AUTH, json=body
            )
            assert response.status_code == 201, response.text
        if quantity == "4":
            assert demand(client, first)["received_quantity"] == "3"
            assert demand(client, second)["received_quantity"] == "1"
    assert [demand(client, d)["received_quantity"] for d in (original, first, second)] == [
        "2",
        "3",
        "2",
    ]
    stock = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert (
        stock["known_on_hand_quantity"],
        stock["reserved_quantity"],
        stock["available_quantity"],
    ) == ("7", "5", "2")
    assert stock["formula_inputs"]["recorded_order_balance_quantity"] == 0


def test_partial_cancellation_releases_latest_need_without_double_counting(client):
    original, _, allocation, first, second = split(client)
    endpoint = f"/v1/inventory/allocations/{allocation}/supplier-events"
    body = supplier_event("cancelled", "split-cancel", quantity="3", unit="kg")
    for _ in range(2):
        response = client.post(endpoint, headers=AUTH, json=body)
        assert response.status_code == 201, response.text
    a, b = demand(client, first), demand(client, second)
    assert a["allocations"][0]["pending_quantity"] == "2"
    assert b["allocations"][0]["pending_quantity"] == "0"
    assert (
        sum(
            int(demand(client, d)["unallocated_supply_quantity"]) for d in (original, first, second)
        )
        == 0
    )
    late = client.post(endpoint, headers=AUTH, json=supplier_event("accepted", "split-late-ack"))
    assert late.status_code == 201, late.text
    # A new cumulative acceptance does not reopen released seats. Its excess is
    # surfaced once, rather than appearing independently at both future needs.
    items = [demand(client, d) for d in (original, first, second)]
    assert sum(int(item["unallocated_supply_quantity"]) for item in items) == 3
    assert demand(client, second)["occupied_quantity"] == "0"


def test_parallel_partial_claims_serialize_against_the_same_remaining_snapshot(client, pg_admin):
    original, _, allocation, first = prepare(client)
    second = second_target(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda args: move(client, allocation, args[0], "5", "3", args[1]),
                [(first, "race-first"), (second, "race-second")],
            )
        )
    assert sorted(r.status_code for r in responses) == [201, 409], [r.text for r in responses]
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM inventory_pending_reallocations").fetchone()[
            "n"
        ]
        == 1
    )
    assert demand(client, original)["allocations"][0]["pending_quantity"] == "2"


def test_cancellation_after_first_share_consumes_original_pending_only_once(client):
    original, _, allocation, first = prepare(client)
    response = move(client, allocation, first, "5", "3", "one-share")
    assert response.status_code == 201, response.text
    response = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("cancelled", "cancel-root-and-share", quantity="3", unit="kg"),
    )
    assert response.status_code == 201, response.text
    assert demand(client, original)["allocations"][0]["pending_quantity"] == "0"
    assert demand(client, first)["allocations"][0]["pending_quantity"] == "2"
    assert demand(client, first)["reallocation_settlements"][0]["released_quantity"] == "1"


def test_an_early_receipt_after_partial_move_can_still_fill_the_original_seat(client):
    original, proposal, allocation, first = prepare(client)
    response = move(client, allocation, first, "5", "3", "one-share")
    assert response.status_code == 201, response.text
    response = client.post(
        f"/v1/order-proposals/{proposal}/arrival-events",
        headers=AUTH,
        json={
            **arrival_body("earlier-than-promised"),
            "receivedLines": [{"sku": "beans", "quantity": "4", "unit": "kg"}],
        },
    )
    assert response.status_code == 201, response.text
    assert demand(client, original)["received_quantity"] == "4"
    assert demand(client, first)["received_quantity"] == "2"
    assert demand(client, first)["allocations"][0]["pending_quantity"] == "1"


def test_forecast_counts_each_split_once_in_its_own_period(client):
    original, _, allocation, _ = prepare(client)
    now = datetime.now(UTC)
    response = client.post(
        f"/v1/inventory/allocations/{allocation}/delivery-promises",
        headers=AUTH,
        json=promise_body("ten-days", now + timedelta(days=10)),
    )
    assert response.status_code == 201, response.text
    targets = []
    for day in (9, 12):
        response = client.post(
            "/v1/inventory/demands",
            headers=AUTH,
            json={
                **demand_body(),
                "quantity": "7",
                "sourceRef": f"synthetic:period-{day}",
                "neededFrom": (now + timedelta(days=day)).isoformat(),
                "neededUntil": (now + timedelta(days=day + 1, hours=3)).isoformat(),
            },
        )
        assert response.status_code == 201, response.text
        targets.append(response.json()["item"]["demand_id"])
    for target, expected, amount in zip(targets, ("5", "2"), ("3", "2"), strict=True):
        response = move(client, allocation, target, expected, amount, "period:" + target)
        assert response.status_code == 201, response.text
    stock = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert stock["formula_inputs"]["recorded_order_balance_quantity"] == 5
    assert stock["formula_inputs"]["other_period_inbound_quantity"] == 5
    assert stock["formula_inputs"]["period_occupied_inbound_quantity"] == 0
    assert stock["recommended_quantity"] == 5
    assert demand(client, original)["received_quantity"] == "2"


@pytest.mark.parametrize("quantity", [2, 3])
def test_sql_cannot_assign_an_already_used_physical_share(client, app_conn_factory, quantity):
    original, _, allocation, first = prepare(client)
    second = second_target(client)
    moved = move(client, allocation, first, "5", "3", "sql-first")
    assert moved.status_code == 201, moved.text
    eta = datetime.fromisoformat(moved.json()["item"]["expected_arrival"])
    ident = str(uuid4())
    with app_conn_factory() as conn, conn.transaction(force_rollback=True):
        GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            writer = LedgerWriter(DB_TENANT_A, DB_STORE_A, "f07-owner-a")
            child = DemandLedgerSql.allocate(
                cur,
                writer,
                second,
                source_ref=f"inventory-pending:{ident}",
                quantity=Decimal(quantity),
                available_at=eta,
            )
            assert child.allocated and child.allocation is not None
            DemandLedgerSql.release(cur, writer, original, allocation, Decimal(2))

            def insert():
                cur.execute(
                    "INSERT INTO inventory_pending_reallocations(id,tenant_id,store_id,"
                    "source_allocation_id,source_demand_id,demand_id,allocation_id,canonical_quantity,"
                    "source_received_before,source_released_before,source_unallocated_before,"
                    "expected_arrival,source_ref,idempotency_key,content_hash,created_by) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,2,3,%s,%s,'synthetic:sql-split','sql:split',%s,'f07-owner-a')",
                    (
                        ident,
                        DB_TENANT_A,
                        DB_STORE_A,
                        allocation,
                        original,
                        second,
                        child.allocation.allocation_id,
                        quantity,
                        max(0, quantity - 2),
                        eta,
                        "a" * 64,
                    ),
                )

            if quantity == 3:
                with pytest.raises(CheckViolation, match="complete balance"):
                    with conn.transaction():
                        insert()
            else:
                insert()
                cur.execute("SET CONSTRAINTS ALL IMMEDIATE")


def test_a_second_share_can_use_its_own_unallocated_order_in_the_same_target(client):
    original, proposal, allocation, target = increased_pending(client)
    first = move(client, allocation, target, "7", "3", "same-target-first")
    assert first.status_code == 201, first.text
    assert demand(client, target)["unallocated_supply_quantity"] == "2"
    second = move(client, allocation, target, "4", "4", "same-target-second")
    assert second.status_code == 201, second.text
    assert second.json()["item"]["source_unallocated_before"] == "2"
    assert demand(client, target)["unallocated_supply_quantity"] == "0"
    assert demand(client, target)["occupied_quantity"] == "7"
    assert demand(client, original)["received_quantity"] == "2"
    received = client.post(
        f"/v1/order-proposals/{proposal}/arrival-events",
        headers=AUTH,
        json={
            **arrival_body("same-target-final"),
            "receivedLines": [{"sku": "beans", "quantity": "7", "unit": "kg"}],
        },
    )
    assert received.status_code == 201, received.text
    assert demand(client, target)["received_quantity"] == "7"
    stock = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert stock["known_on_hand_quantity"] == "9" and stock["reserved_quantity"] == "7"


def test_late_acceptance_can_be_assigned_again_without_reopening_old_shares(client):
    original, _, allocation, first, second = split(client)
    endpoint = f"/v1/inventory/allocations/{allocation}/supplier-events"
    for kind in ("cancelled", "accepted"):
        response = client.post(
            endpoint, headers=AUTH, json=supplier_event(kind, "reassign:" + kind)
        )
        assert response.status_code == 201, response.text
    assert demand(client, second)["unallocated_supply_quantity"] == "5"
    response = move(client, allocation, second, "5", "5", "late-acceptance-new-share")
    assert response.status_code == 201, response.text
    assert response.json()["item"]["source_unallocated_before"] == "5"
    assert demand(client, original)["received_quantity"] == "2"
    assert demand(client, first)["occupied_quantity"] == "0"
    latest = demand(client, second)
    assert latest["confirmed_pending_quantity"] == "5"
    assert latest["unallocated_supply_quantity"] == "0"
    assert sorted(a["released"] for a in latest["allocations"]) == ["0", "2"]
