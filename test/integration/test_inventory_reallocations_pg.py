"""A delayed order's whole pending balance moves once; its physical source stays unique."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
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
from test.integration.test_inventory_demands_pg import _seed as _seed
from test.integration.test_inventory_demands_pg import client as client

pytestmark = pytest.mark.integration


def demand(client, demand_id):
    return next(
        item
        for item in client.get(
            "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
        ).json()["items"]
        if item["demand_id"] == demand_id
    )


def prepare(client, *, key="future", received=True):
    original, proposal = prepared_order(client)
    allocation = demand(client, original)["allocations"][0]["allocation_id"]
    if received:
        result = client.post(
            f"/v1/order-proposals/{proposal}/arrival-events",
            headers=AUTH,
            json=arrival_body("before-transfer"),
        )
        assert result.status_code == 201, result.text
    result = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("accepted", "partial-before-transfer", quantity="3", unit="kg"),
    )
    assert result.status_code == 201, result.text
    expected = datetime.now(UTC) + timedelta(days=3)
    result = client.post(
        f"/v1/inventory/allocations/{allocation}/delivery-promises",
        headers=AUTH,
        json=promise_body("move-to-future", expected),
    )
    assert result.status_code == 201, result.text
    result = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={
            **demand_body(),
            "quantity": "7",
            "sourceRef": f"manual:synthetic-future:{key}",
            "neededFrom": (expected - timedelta(hours=1)).isoformat(),
            "neededUntil": (expected + timedelta(hours=6)).isoformat(),
        },
    )
    assert result.status_code == 201, result.text
    return original, proposal, allocation, result.json()["item"]["demand_id"]


def transfer_body(target, quantity="5"):
    return {
        "targetDemandId": target,
        "expectedPendingQuantity": quantity,
        "unit": "kg",
        "sourceRef": "manual:synthetic-other-period-assignment",
        "idempotencyKey": "reallocate:future",
    }


def url(allocation):
    return f"/v1/inventory/allocations/{allocation}/reallocations"


def test_pending_balance_moves_atomically_without_creating_stock_or_supplier_acceptance(client):
    original, _, allocation, target = prepare(client)
    request = transfer_body(target)
    saved = client.post(url(allocation), headers=AUTH, json=request)
    assert saved.status_code == 201, saved.text
    before = demand(client, original)
    after = demand(client, target)
    assert (before["received_quantity"], before["occupied_quantity"]) == ("2", "2")
    assert before["effective_room_quantity"] == "5"
    assert (after["received_quantity"], after["occupied_quantity"]) == ("0", "5")
    assert (after["confirmed_pending_quantity"], after["potential_pending_quantity"]) == ("1", "4")
    assert not after["fulfilled"]
    stock = client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}).json()
    assert stock["items"][0]["known_on_hand_quantity"] == "2"
    assert stock["items"][0]["formula_inputs"]["recorded_order_balance_quantity"] == 5
    replay = client.post(url(allocation), headers=AUTH, json=request)
    assert replay.status_code == 201 and replay.json()["item"]["id"] == saved.json()["item"]["id"]
    conflict = client.post(url(allocation), headers=AUTH, json={**request, "sourceRef": "changed"})
    assert conflict.status_code == 409, conflict.text


def test_partial_arrivals_follow_the_new_assignment_and_physical_surplus_is_not_assignable_twice(
    client,
):
    original, proposal, allocation, target = prepare(client)
    moved = client.post(url(allocation), headers=AUTH, json=transfer_body(target))
    assert moved.status_code == 201, moved.text
    for key, quantity, expected in (("later-part1", "2", "2"), ("later-part2", "3", "5")):
        received = client.post(
            f"/v1/order-proposals/{proposal}/arrival-events",
            headers=AUTH,
            json={
                **arrival_body(key),
                "receivedLines": [{"sku": "beans", "quantity": quantity, "unit": "kg"}],
            },
        )
        assert received.status_code == 201, received.text
        assert demand(client, target)["received_quantity"] == expected
        assert demand(client, original)["received_quantity"] == "2"
    stock = client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}).json()
    assert stock["items"][0]["known_on_hand_quantity"] == "7"
    free = client.get(
        "/v1/inventory/received-surplus", headers=AUTH, params={"store_id": DB_STORE_A}
    )
    assert free.status_code == 200, free.text
    assert not free.json()["items"]


def test_unknown_delivery_and_stale_quantity_cannot_release_the_original_demand(client):
    original, _, allocation, target = prepare(client)
    stale = client.post(url(allocation), headers=AUTH, json=transfer_body(target, "4"))
    assert stale.status_code == 409, stale.text
    unknown = client.post(
        f"/v1/inventory/allocations/{allocation}/delivery-promises",
        headers=AUTH,
        json=promise_body("now-unknown", None),
    )
    assert unknown.status_code == 201, unknown.text
    denied = client.post(url(allocation), headers=AUTH, json=transfer_body(target))
    assert denied.status_code == 409, denied.text
    assert demand(client, original)["occupied_quantity"] == "7"
    assert demand(client, target)["occupied_quantity"] == "0"


def test_cancellation_and_late_acceptance_stay_with_the_target_without_reopening(client):
    original, _, allocation, target = prepare(client)
    assert client.post(url(allocation), headers=AUTH, json=transfer_body(target)).status_code == 201
    endpoint = f"/v1/inventory/allocations/{allocation}/supplier-events"
    cancelled = client.post(endpoint, headers=AUTH, json=supplier_event("cancelled", "after-move"))
    assert cancelled.status_code == 201, cancelled.text
    assert demand(client, target)["occupied_quantity"] == "0"
    late = client.post(endpoint, headers=AUTH, json=supplier_event("accepted", "late-after-move"))
    assert late.status_code == 201, late.text
    assert late.json()["item"]["unallocated_accepted_quantity"] == "5"
    actual = demand(client, target)
    assert actual["occupied_quantity"] == "0" and actual["confirmed_pending_quantity"] == "0"
    assert actual["unallocated_supply_quantity"] == "5" and actual["effective_room_quantity"] == "2"
    assert demand(client, original)["unallocated_supply_quantity"] == "0"
    assert actual["reallocation_settlements"][0]["released_quantity"] == "5"


def test_two_targets_cannot_claim_the_same_pending_physical_balance(client, pg_admin):
    original, _, allocation, target = prepare(client)
    other = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={
            **demand_body(),
            "sourceRef": "manual:other-future-demand",
            "quantity": "7",
            "neededFrom": (datetime.now(UTC) + timedelta(days=4)).isoformat(),
            "neededUntil": (datetime.now(UTC) + timedelta(days=5)).isoformat(),
        },
    )
    assert other.status_code == 201, other.text
    second = other.json()["item"]["demand_id"]
    requests = [transfer_body(target), {**transfer_body(second), "idempotencyKey": "other-target"}]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(lambda body: client.post(url(allocation), headers=AUTH, json=body), requests)
        )
    assert sorted(r.status_code for r in responses) == [201, 409], [r.text for r in responses]
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_pending_reallocations").fetchone()["count"]
        == 1
    )
    assert demand(client, original)["received_quantity"] == "2"
    assert sum(int(demand(client, d)["occupied_quantity"]) for d in (target, second)) == 5


def test_native_target_keeps_source_facts_and_invalidates_its_basis_on_source_changes(
    client, app_conn_factory
):
    from src.infrastructure.model.gateway import _contains_unredactable_person_identity

    _, proposal, allocation, target = prepare(client)
    assert client.post(url(allocation), headers=AUTH, json=transfer_body(target)).status_code == 201
    ledger = native_demand_reader(app_conn_factory, demand_id=target)
    item = ledger["items"][0]
    assert item["allocations"][0]["order"]["source_allocation_id"] == allocation
    assert item["allocations"][0]["confirmed_pending_quantity"] == "1"
    assert item["pending_reallocations"][0]["quantity"] == "5"
    payload = {
        "messages": [{"role": "tool", "content": json.dumps({"data": {"demand_ledger": ledger}})}]
    }
    assert not _contains_unredactable_person_identity(payload, trusted_candidate_tools=None)
    changed = client.post(
        f"/v1/inventory/allocations/{allocation}/delivery-promises",
        headers=AUTH,
        json=promise_body("unknown-after-move", None),
    )
    assert changed.status_code == 201, changed.text
    stale = native_demand_reader(
        app_conn_factory, demand_id=target, expected_state_ref=ledger["state_ref"]
    )
    assert stale["request_status"] == "source_changed"
    received = client.post(
        f"/v1/order-proposals/{proposal}/arrival-events",
        headers=AUTH,
        json=arrival_body("native-after-move"),
    )
    assert received.status_code == 201, received.text
    updated = native_demand_reader(app_conn_factory, demand_id=target)["items"][0]
    assert updated["reallocation_settlements"][0]["received_quantity"] == "2"
    assert updated["reallocation_settlements"][0]["evidence_basis"] == "linked_actual_receipt"
    event = updated["reallocation_settlements"][0]
    assert event.get("linked_arrival_quantity") == "2"
    assert event.get("linked_arrival_unit") == "kg"
    assert event.get("allocation_additional_stock_quantity") == "0"
    assert event.get("linked_arrival_ref", "").startswith("state:order_arrival_events:")
    assert "stock_movement_created" not in event


def test_direct_sql_cannot_change_target_received_without_source_settlement(client, pg_admin):
    _, _, allocation, target = prepare(client)
    moved = client.post(url(allocation), headers=AUTH, json=transfer_body(target))
    assert moved.status_code == 201, moved.text
    with pytest.raises(CheckViolation, match="source journals"):
        with pg_admin.transaction():
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(pg_admin)
            pg_admin.execute(
                "UPDATE manager_demand_allocations SET received=1 WHERE allocation_id=%s",
                (moved.json()["item"]["allocation_id"],),
            )
    assert demand(client, target)["received_quantity"] == "0"


@pytest.mark.parametrize("forgery", ["overclaim", "overlap", "unknown", "far"])
def test_direct_sql_requires_a_conserved_pending_balance_and_current_distinct_period(
    client, pg_admin, forgery
):
    original, _, allocation, target = prepare(client)
    eta = datetime.fromisoformat(
        demand(client, original)["allocations"][0]["order"]["current_delivery_promise"][
            "expected_arrival"
        ]
    )
    if forgery in {"overlap", "far"}:
        overlap = client.post(
            "/v1/inventory/demands",
            headers=AUTH,
            json={
                **demand_body(),
                "quantity": "7",
                "sourceRef": "manual:overlapping-future",
                "neededFrom": (eta + timedelta(days=20)).isoformat()
                if forgery == "far"
                else demand_body()["neededFrom"],
                "neededUntil": (eta + timedelta(days=21 if forgery == "far" else 1)).isoformat(),
            },
        )
        assert overlap.status_code == 201, overlap.text
        target = overlap.json()["item"]["demand_id"]
    if forgery == "unknown":
        changed = client.post(
            f"/v1/inventory/allocations/{allocation}/delivery-promises",
            headers=AUTH,
            json=promise_body("direct-unknown", None),
        )
        assert changed.status_code == 201, changed.text
    quantity = Decimal(6 if forgery == "overclaim" else 5)
    ident = str(uuid4())
    with pytest.raises(CheckViolation, match="complete balance"):
        with pg_admin.transaction():
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(pg_admin)
            with pg_admin.cursor() as cur:
                cur.execute("SELECT app.lock_inventory_stock(%s,%s)", (DB_TENANT_A, DB_STORE_A))
                writer = LedgerWriter(DB_TENANT_A, DB_STORE_A, "f07-owner-a")
                created = DemandLedgerSql.allocate(
                    cur,
                    writer,
                    target,
                    source_ref=f"inventory-pending:{ident}",
                    quantity=quantity,
                    available_at=eta,
                )
                assert created.allocated and created.allocation is not None
                DemandLedgerSql.release(cur, writer, original, allocation, quantity)
                cur.execute(
                    "INSERT INTO inventory_pending_reallocations(id,tenant_id,store_id,"
                    "source_allocation_id,source_demand_id,demand_id,allocation_id,canonical_quantity,"
                    "source_received_before,expected_arrival,source_ref,idempotency_key,content_hash,"
                    "created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,2,%s,"
                    "'synthetic:sql','sql:move',%s,'f07-owner-a')",
                    (
                        ident,
                        DB_TENANT_A,
                        DB_STORE_A,
                        allocation,
                        original,
                        target,
                        created.allocation.allocation_id,
                        quantity,
                        eta,
                        "a" * 64,
                    ),
                )
    assert demand(client, original)["occupied_quantity"] == "7"
    assert demand(client, target)["occupied_quantity"] == "0"


def test_reallocation_journals_are_returned_and_offboarding_fences_later_source_writes(
    client, app_conn_factory, admin_conn_factory
):
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.governance.store import PostgresGovernanceService

    _, proposal, allocation, target = prepare(client)
    moved = client.post(url(allocation), headers=AUTH, json=transfer_body(target))
    assert moved.status_code == 201, moved.text
    arrived = client.post(
        f"/v1/order-proposals/{proposal}/arrival-events",
        headers=AUTH,
        json=arrival_body("return-reallocated"),
    )
    assert arrived.status_code == 201, arrived.text
    service = PostgresGovernanceService(app_conn_factory, admin_conn_factory)
    owner = ProductIdentity(DB_TENANT_A, "f07-owner-a", "owner", DB_STORE_A)
    now = datetime.now(UTC)
    request = service.request_store_offboarding(
        owner,
        store_id=DB_STORE_A,
        effective_at=now,
        return_cutoff_at=now,
        return_kinds=["inventory"],
        authority_ref="synthetic://return-reallocation",
    )
    service.approve_store_offboarding(owner, request["requestId"])
    service.activate_store_offboarding(owner, request["requestId"])
    artifact = service.prepare_return_artifact(
        owner, request["requestId"], idempotency_key="reallocation-return"
    )
    content = service.download_return_artifact(owner, request["requestId"], artifact["artifactId"])
    rows = json.loads(content)["resources"]["inventory"]["rows"]
    assert sum(r["sourceTable"] == "inventory_pending_reallocations" for r in rows) == 1
    assert sum(r["sourceTable"] == "inventory_reallocation_settlements" for r in rows) == 1
    denied = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("cancelled", "after-offboarding"),
    )
    assert denied.status_code != 201, denied.text


def test_receipt_failure_rolls_back_stock_and_both_demand_journals(client, pg_admin):
    original, proposal, allocation, target = prepare(client)
    assert client.post(url(allocation), headers=AUTH, json=transfer_body(target)).status_code == 201
    with patch(
        "src.infrastructure.persistence.inventory_pending_reallocations._save_settlement",
        side_effect=RuntimeError("synthetic settlement failure"),
    ):
        with pytest.raises(RuntimeError, match="synthetic settlement failure"):
            client.post(
                f"/v1/order-proposals/{proposal}/arrival-events",
                headers=AUTH,
                json=arrival_body("failed-after-transfer"),
            )
    assert demand(client, original)["received_quantity"] == "2"
    assert demand(client, target)["received_quantity"] == "0"
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_supply_receipts").fetchone()["count"] == 1
    )
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_reallocation_settlements").fetchone()[
            "count"
        ]
        == 0
    )
