"""Retargeting keeps receipts, cancellations and one physical source conserved."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from psycopg.rows import dict_row
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter
from src.infrastructure.persistence.inventory_demand_projection import read_demand_ledger
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now

from test.conftest import DB_STORE_A, DB_TENANT_A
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
from test.integration.test_inventory_split_reallocation_pg import second_target

pytestmark = pytest.mark.integration


def assigned(client, quantity="5", *, increased=False):
    original, proposal, physical, first = (
        increased_pending(client) if increased else prepare(client)
    )
    response = client.post(
        url(physical),
        headers=AUTH,
        json={
            **transfer_body(first, "7" if increased else "5"),
            "transferQuantity": quantity,
        },
    )
    assert response.status_code == 201, response.text
    return original, proposal, physical, first, response.json()["item"]["allocation_id"]


def later(client, pg_admin, physical, first, *, delay=True, key="next"):
    eta = datetime.fromisoformat(demand(client, first)["needed_until"]) + timedelta(days=1)
    if delay:
        with pg_admin.cursor() as cur:
            observed = db_now(cur)
        response = client.post(
            f"/v1/inventory/allocations/{physical}/delivery-promises",
            headers=AUTH,
            json={
                "expectedArrival": eta.isoformat(),
                "occurredAt": observed.isoformat(),
                "sourceRef": f"synthetic:retarget-delay:{key}",
                "idempotencyKey": f"retarget-delay:{key}",
            },
        )
        assert response.status_code == 201, response.text
    response = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={
            **demand_body(),
            "quantity": "5",
            "neededFrom": (eta - timedelta(hours=1)).isoformat(),
            "neededUntil": (eta + timedelta(hours=6)).isoformat(),
            "sourceRef": f"synthetic:retarget-target:{key}",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["item"]["demand_id"], eta


def move(client, child, target, expected, quantity, key="move-child"):
    return client.post(
        url(child),
        headers=AUTH,
        json={
            **transfer_body(target, expected),
            "transferQuantity": quantity,
            "idempotencyKey": key,
        },
    )


def arrive(client, proposal, quantity, key):
    body = {
        **arrival_body(key),
        "receivedLines": [{"sku": "beans", "quantity": quantity, "unit": "kg"}],
    }
    for _ in range(2):
        response = client.post(
            f"/v1/order-proposals/{proposal}/arrival-events", headers=AUTH, json=body
        )
        assert response.status_code == 201, response.text
    return response


def fact(client, pg_admin, physical, kind, quantity, key):
    with pg_admin.cursor() as cur:
        observed = db_now(cur)
    response = client.post(
        f"/v1/inventory/allocations/{physical}/supplier-events",
        headers=AUTH,
        json={
            **supplier_event(kind, key, quantity=quantity, unit="kg"),
            "occurredAt": observed.isoformat(),
        },
    )
    assert response.status_code == 201, response.text


@pytest.mark.parametrize("schedule", ["still_on_time", "now_unknown"])
def test_an_assigned_share_needs_a_new_confirmed_delay(client, pg_admin, schedule):
    original, _, physical, first, child = assigned(client)
    target, _ = later(client, pg_admin, physical, first, delay=False)
    if schedule == "now_unknown":
        with pg_admin.cursor() as cur:
            observed = db_now(cur)
        response = client.post(
            f"/v1/inventory/allocations/{physical}/delivery-promises",
            headers=AUTH,
            json={
                "expectedArrival": None,
                "occurredAt": observed.isoformat(),
                "sourceRef": "synthetic:retarget-unknown",
                "idempotencyKey": "retarget-unknown",
            },
        )
        assert response.status_code == 201, response.text
    assert move(client, child, target, "5", "2").status_code == 409
    assert demand(client, first)["allocations"][0]["released"] == "0"
    assert demand(client, target)["occupied_quantity"] == "0"
    assert demand(client, original)["received_quantity"] == "2"


def test_detail_exposes_only_the_assigned_shares_current_delayed_balance(client, pg_admin):
    original, _, physical, first, child = assigned(client)
    assert (
        demand(client, first)["allocations"][0]["order"]["reallocatable_pending_quantity"] is None
    )
    target, _ = later(client, pg_admin, physical, first)
    before = demand(client, first)["allocations"][0]
    assert before["order"]["source_allocation_id"] == physical
    assert before["order"]["quantity"] == "7"
    assert before["order"]["reallocatable_pending_quantity"] == "5"
    assert move(client, child, target, "5", "2").status_code == 201
    assert demand(client, first)["allocations"][0]["order"]["reallocatable_pending_quantity"] == "3"
    assert (
        demand(client, target)["allocations"][0]["order"]["reallocatable_pending_quantity"] is None
    )
    assert (
        demand(client, original)["allocations"][0]["order"]["reallocatable_pending_quantity"]
        is None
    )


def test_retarget_does_not_release_the_physical_roots_other_pending_seat(client, pg_admin):
    original, _, physical, first, child = assigned(client, "3")
    target, _ = later(client, pg_admin, physical, first)
    response = move(client, child, target, "3", "2")
    assert response.status_code == 201, response.text
    root = demand(client, original)["allocations"][0]
    assert (root["received"], root["released"], root["pending_quantity"]) == ("2", "3", "2")
    assert demand(client, first)["allocations"][0]["pending_quantity"] == "1"
    assert demand(client, target)["occupied_quantity"] == "2"
    assert (
        sum(
            int(demand(client, ident)["confirmed_pending_quantity"])
            for ident in (original, first, target)
        )
        == 1
    )


def test_retarget_keeps_received_stock_and_later_arrival_is_counted_once(client, pg_admin):
    original, proposal, physical, first, child = assigned(client)
    arrive(client, proposal, "2", "retarget-early-receipt")
    target, _ = later(client, pg_admin, physical, first)
    response = move(client, child, target, "3", "2")
    assert response.status_code == 201, response.text
    assert response.json()["item"]["previous_received_before"] == "2"
    old = demand(client, first)["allocations"][0]
    assert (old["received"], old["released"], old["pending_quantity"]) == ("2", "2", "1")
    arrive(client, proposal, "3", "retarget-last-receipt")
    assert [demand(client, ident)["received_quantity"] for ident in (original, first, target)] == [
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


def test_stale_parallel_retargets_claim_only_one_current_share(client, pg_admin):
    _, _, physical, first, child = assigned(client)
    a, _ = later(client, pg_admin, physical, first, key="a")
    b, _ = later(client, pg_admin, physical, first, key="b")
    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(
            workers.map(
                lambda args: move(client, child, args[0], "5", "3", args[1]),
                [(a, "race-a"), (b, "race-b")],
            )
        )
    assert sorted(r.status_code for r in responses) == [201, 409]
    assert demand(client, first)["allocations"][0]["pending_quantity"] == "2"
    assert sum(int(demand(client, ident)["occupied_quantity"]) for ident in (a, b)) == 3


def test_cancellation_and_late_acceptance_never_reopen_a_retargeted_share(client, pg_admin):
    original, _, physical, first, child = assigned(client)
    target, _ = later(client, pg_admin, physical, first)
    response = move(client, child, target, "5", "2")
    assert response.status_code == 201, response.text
    new_child = response.json()["item"]["allocation_id"]
    fact(client, pg_admin, physical, "cancelled", "2", "retarget-cancel")
    assert demand(client, first)["allocations"][0]["pending_quantity"] == "3"
    assert demand(client, target)["allocations"][0]["released"] == "2"
    fact(client, pg_admin, physical, "accepted", "7", "retarget-late-acceptance")
    assert move(client, new_child, first, "2", "2", "cannot-reopen").status_code == 409
    assert demand(client, target)["occupied_quantity"] == "0"
    fresh = client.post(
        url(physical),
        headers=AUTH,
        json={**transfer_body(target, "2"), "idempotencyKey": "retarget-fresh-accepted"},
    )
    assert fresh.status_code == 201, fresh.text
    assert fresh.json()["item"]["allocation_id"] != new_child
    assert demand(client, target)["confirmed_pending_quantity"] == "2"
    assert demand(client, original)["received_quantity"] == "2"


@pytest.mark.parametrize("fault", ["old_cancellation", "still_on_time", "wrong_received"])
def test_sql_requires_a_real_delayed_share_release_and_exact_snapshot(
    client, pg_admin, app_conn_factory, fault
):
    original, proposal, physical, first, child = assigned(
        client, "7" if fault == "old_cancellation" else "5", increased=fault == "old_cancellation"
    )
    if fault == "old_cancellation":
        fact(client, pg_admin, physical, "cancelled", "2", "retarget-old-cancel")
        fact(client, pg_admin, physical, "accepted", "9", "retarget-old-cancel-late-ack")
    if fault == "wrong_received":
        arrive(client, proposal, "2", "retarget-previous-received")
    target, eta = later(client, pg_admin, physical, first, delay=fault != "still_on_time")
    if fault == "still_on_time":
        eta = datetime.fromisoformat(
            demand(client, original)["allocations"][0]["order"]["expected_arrival"]
        )
    ident = str(uuid4())
    message = (
        "conserved source journals" if fault == "old_cancellation" else "assigned pending retarget"
    )
    with pytest.raises(CheckViolation, match=message):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                writer = LedgerWriter(DB_TENANT_A, DB_STORE_A, "f07-owner-a")
                allocated = DemandLedgerSql.allocate(
                    cur,
                    writer,
                    target,
                    source_ref=f"inventory-pending:{ident}",
                    quantity=Decimal(2),
                    available_at=eta,
                )
                assert allocated.allocated and allocated.allocation is not None
                if fault != "old_cancellation":
                    assert DemandLedgerSql.release(cur, writer, first, child, Decimal(2)).applied
                cur.execute(
                    "INSERT INTO inventory_pending_reallocations(id,tenant_id,store_id,"
                    "source_allocation_id,source_demand_id,demand_id,allocation_id,canonical_quantity,"
                    "source_received_before,source_released_before,source_unallocated_before,"
                    "expected_arrival,source_ref,idempotency_key,content_hash,created_by,"
                    "previous_allocation_id,previous_received_before,previous_released_before) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s,2,2,5,2,%s,'synthetic:false-prior-release',"
                    "'retarget:false-prior-release',%s,'f07-owner-a',%s,0,0)",
                    (
                        ident,
                        DB_TENANT_A,
                        DB_STORE_A,
                        physical,
                        original,
                        target,
                        allocated.allocation.allocation_id,
                        eta,
                        "a" * 64,
                        child,
                    ),
                )
                cur.execute("SET CONSTRAINTS ALL IMMEDIATE")


def test_one_assigned_share_can_move_in_two_refreshed_parts_to_the_same_need(client, pg_admin):
    original, _, physical, first, child = assigned(client)
    target, _ = later(client, pg_admin, physical, first)
    a = move(client, child, target, "5", "2", "retarget-part-one")
    assert a.status_code == 201, a.text
    assert demand(client, first)["allocations"][0]["order"]["reallocatable_pending_quantity"] == "3"
    b = move(client, child, target, "3", "3", "retarget-part-two")
    assert b.status_code == 201, b.text
    assert b.json()["item"]["previous_released_before"] == "2"
    assert demand(client, first)["allocations"][0]["pending_quantity"] == "0"
    destination = demand(client, target)
    assert (
        destination["confirmed_pending_quantity"],
        destination["potential_pending_quantity"],
    ) == ("1", "4")
    assert len(destination["allocations"]) == 2
    assert demand(client, original)["received_quantity"] == "2"
    outgoing = [
        x
        for x in demand(client, first)["pending_reallocations"]
        if x.get("previous_allocation_id") == child
    ]
    assert len(outgoing) == 2 and sum(Decimal(x["quantity"]) for x in outgoing) == Decimal(5)


def test_a_siblings_move_invalidates_the_confirmation_snapshot(client, pg_admin, app_conn_factory):
    _, _, physical, first, child = assigned(client, "3")
    second = second_target(client)
    response = client.post(
        url(physical),
        headers=AUTH,
        json={**transfer_body(second, "2"), "idempotencyKey": "snapshot-second-share"},
    )
    assert response.status_code == 201, response.text
    first_end = datetime.fromisoformat(demand(client, first)["needed_until"])
    second_end = datetime.fromisoformat(demand(client, second)["needed_until"])
    with pg_admin.cursor() as cur:
        observed = db_now(cur)
    response = client.post(
        f"/v1/inventory/allocations/{physical}/delivery-promises",
        headers=AUTH,
        json={
            "expectedArrival": (first_end + timedelta(hours=12)).isoformat(),
            "occurredAt": observed.isoformat(),
            "sourceRef": "synthetic:sibling-new-delay",
            "idempotencyKey": "sibling-new-delay",
        },
    )
    assert response.status_code == 201, response.text
    response = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={
            **demand_body(),
            "quantity": "3",
            "sourceRef": "synthetic:sibling-new-target",
            "neededFrom": (second_end + timedelta(hours=1)).isoformat(),
            "neededUntil": (second_end + timedelta(hours=12)).isoformat(),
        },
    )
    assert response.status_code == 201, response.text
    third = response.json()["item"]["demand_id"]

    def native(expected=None):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return read_demand_ledger(
                    cur,
                    LedgerWriter(DB_TENANT_A, DB_STORE_A, "f07-owner-a"),
                    demand_id=second,
                    expected_state_ref=expected,
                )

    before = native()
    assert before["items"][0]["confirmed_pending_quantity"] == "0"
    response = move(client, child, third, "3", "3", "sibling-retarget")
    assert response.status_code == 201, response.text
    assert native()["items"][0]["confirmed_pending_quantity"] == "1"
    assert native(before["state_ref"])["request_status"] == "source_changed"
