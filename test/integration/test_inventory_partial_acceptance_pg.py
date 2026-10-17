"""Partial ACK leaves the unconfirmed order balance occupying its original demand."""

import pytest

from test.conftest import DB_STORE_A
from test.integration.test_inventory_demands_pg import (
    AUTH,
    arrival_body,
    native_demand_reader,
    prepared_order,
    supplier_event,
)
from test.integration.test_inventory_demands_pg import (
    _seed as _seed,
)
from test.integration.test_inventory_demands_pg import (
    client as client,
)

pytestmark = pytest.mark.integration


def test_partial_ack_and_actual_receipt_preserve_the_unknown_balance(client, app_conn_factory):
    demand_id, proposal_id = prepared_order(client)
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    allocation_id = item["allocations"][0]["allocation_id"]
    url = f"/v1/inventory/allocations/{allocation_id}/supplier-events"
    body = supplier_event("accepted", "partial-ack", quantity="3", unit="kg")
    accepted = client.post(url, headers=AUTH, json=body)
    assert accepted.status_code == 201, accepted.text
    item = accepted.json()["demand"]
    assert item["confirmed_pending_quantity"] == "3"
    assert item["potential_pending_quantity"] == "4"
    assert item["occupied_quantity"] == "7" and item["effective_room_quantity"] == "0"
    assert not item["fulfilled"]
    replay = client.post(url, headers=AUTH, json=body)
    assert replay.status_code == 201 and replay.json() == accepted.json()
    received = client.post(
        f"/v1/order-proposals/{proposal_id}/arrival-events",
        headers=AUTH,
        json=arrival_body("partial-ack-receipt"),
    )
    assert received.status_code == 201, received.text
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert item["received_quantity"] == "2" and item["confirmed_pending_quantity"] == "1"
    assert item["potential_pending_quantity"] == "4" and item["occupied_quantity"] == "7"
    assert item["effective_room_quantity"] == "0"
    observed = native_demand_reader(app_conn_factory, demand_id=demand_id)
    [native] = observed["items"]
    assert native["confirmed_pending_quantity"] == "1"
    assert native["potential_pending_quantity"] == "4"
    assert native["allocations"][0]["confirmed_pending_quantity"] == "1"
    assert native["allocations"][0]["potential_pending_quantity"] == "4"
    assert native["allocations"][0]["supply_state"] == "partially_confirmed_pending"
    cancelled = client.post(
        url, headers=AUTH, json=supplier_event("cancelled", "one-cancel", quantity="1", unit="kg")
    )
    assert cancelled.status_code == 201, cancelled.text
    result = cancelled.json()["demand"]
    assert result["received_quantity"] == "2" and result["confirmed_pending_quantity"] == "0"
    assert result["potential_pending_quantity"] == "4" and result["occupied_quantity"] == "6"
    [native] = native_demand_reader(app_conn_factory, demand_id=demand_id)["items"]
    assert native["allocations"][0]["historical_confirmation_state"] == "confirmed"
    assert native["allocations"][0]["supply_state"] == "potential_pending"


def test_partial_ack_does_not_shrink_the_source_remaining_or_release_unknown_order(client):
    _, _proposal = prepared_order(client)
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    allocation_id = item["allocations"][0]["allocation_id"]
    url = f"/v1/inventory/allocations/{allocation_id}/supplier-events"
    accepted = client.post(
        url, headers=AUTH, json=supplier_event("accepted", "partial-ack", quantity="3", unit="kg")
    )
    assert accepted.status_code == 201, accepted.text
    cancelled = client.post(url, headers=AUTH, json=supplier_event("cancelled", "whole-cancel"))
    assert cancelled.status_code == 201, cancelled.text
    result = cancelled.json()
    assert result["item"]["cancelled_quantity"] == "7"
    assert result["demand"]["occupied_quantity"] == "0"
    assert result["demand"]["confirmed_pending_quantity"] == "0"
    assert result["demand"]["potential_pending_quantity"] == "0"
    assert result["demand"]["effective_room_quantity"] == "7"


def test_later_full_ack_confirms_only_the_unreceived_balance_and_replay_is_exact(client):
    _, proposal_id = prepared_order(client)
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    url = f"/v1/inventory/allocations/{item['allocations'][0]['allocation_id']}/supplier-events"
    body = supplier_event("accepted", "partial-ack", quantity="3", unit="kg")
    assert client.post(url, headers=AUTH, json=body).status_code == 201
    conflict = client.post(url, headers=AUTH, json={**body, "quantity": "4"})
    assert conflict.status_code == 409, conflict.text
    assert (
        client.post(
            f"/v1/order-proposals/{proposal_id}/arrival-events",
            headers=AUTH,
            json=arrival_body("before-full-ack"),
        ).status_code
        == 201
    )
    full = client.post(url, headers=AUTH, json=supplier_event("accepted", "full-ack"))
    assert full.status_code == 201, full.text
    assert full.json()["item"]["accepted_quantity"] == "7"
    assert full.json()["item"]["accepted_quantity_basis"] == "cumulative_order_including_received"
    result = full.json()["demand"]
    assert result["received_quantity"] == "2" and result["confirmed_pending_quantity"] == "5"
    assert result["potential_pending_quantity"] == "0" and result["occupied_quantity"] == "7"
    assert not result["fulfilled"]


def test_late_partial_ack_keeps_unallocated_risk_without_resurrecting_cancelled_supply(client):
    _, proposal_id = prepared_order(client)
    assert (
        client.post(
            f"/v1/order-proposals/{proposal_id}/arrival-events",
            headers=AUTH,
            json=arrival_body("before-cancel"),
        ).status_code
        == 201
    )
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    url = f"/v1/inventory/allocations/{item['allocations'][0]['allocation_id']}/supplier-events"
    cancelled = client.post(url, headers=AUTH, json=supplier_event("cancelled", "cancel-rest"))
    assert cancelled.status_code == 201, cancelled.text
    late = client.post(
        url, headers=AUTH, json=supplier_event("accepted", "late-partial", quantity="3", unit="kg")
    )
    assert late.status_code == 201, late.text
    result = late.json()["demand"]
    assert result["received_quantity"] == "2" and result["allocations"][0]["released"] == "5"
    assert result["occupied_quantity"] == "2" and result["confirmed_pending_quantity"] == "0"
    assert result["unallocated_supply_quantity"] == "1"
    assert result["effective_room_quantity"] == "4"


@pytest.mark.parametrize("quantity,unit", [("8", "kg"), ("0.0000000001", "kg"), ("3", "g")])
def test_partial_ack_cannot_invent_or_round_source_quantity(client, pg_admin, quantity, unit):
    prepared_order(client)
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    url = f"/v1/inventory/allocations/{item['allocations'][0]['allocation_id']}/supplier-events"
    rejected = client.post(
        url, headers=AUTH, json=supplier_event("accepted", "invalid", quantity=quantity, unit=unit)
    )
    assert 400 <= rejected.status_code < 500, rejected.text
    assert pg_admin.execute("SELECT count(*) n FROM inventory_supplier_events").fetchone()["n"] == 0
    after = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert after["occupied_quantity"] == "7" and after["potential_pending_quantity"] == "7"
    assert after["confirmed_pending_quantity"] == "0"


@pytest.mark.parametrize("quantity", ["8", "0.0000000001"])
def test_sql_partial_ack_cannot_bypass_source_quantity_checks(client, pg_admin, quantity):
    from psycopg.errors import CheckViolation
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    from test.conftest import DB_TENANT_A

    prepared_order(client)
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    url = f"/v1/inventory/allocations/{item['allocations'][0]['allocation_id']}/supplier-events"
    assert (
        client.post(
            url, headers=AUTH, json=supplier_event("accepted", "valid", quantity="3", unit="kg")
        ).status_code
        == 201
    )
    with pytest.raises(CheckViolation, match="accepted supplier quantity"):
        with pg_admin.transaction():
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(pg_admin)
            pg_admin.execute(
                "INSERT INTO inventory_supplier_events SELECT (jsonb_populate_record("
                "NULL::inventory_supplier_events,to_jsonb(e)||jsonb_build_object("
                "'id',gen_random_uuid(),'accepted_quantity',%s::numeric,"
                "'requested_quantity',%s::numeric,"
                "'unallocated_accepted_quantity',greatest(0,%s::numeric-7),"
                "'source_ref','synthetic:forged-source',"
                "'idempotency_key','synthetic:forged-key','occurred_at',clock_timestamp(),"
                "'created_at',clock_timestamp(),'content_hash',repeat('b',64)))).* "
                "FROM inventory_supplier_events e LIMIT 1",
                (quantity, quantity, quantity),
            )
    assert pg_admin.execute("SELECT count(*) n FROM inventory_supplier_events").fetchone()["n"] == 1
