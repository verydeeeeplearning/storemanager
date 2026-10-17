"""R3-B stock promises conserve capacity through the real API and immutable SQL journal."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_f07_inventory_proposal_api_pg import _seed as _seed
from test.integration.test_f07_inventory_proposal_api_pg import client as client
from test.integration.test_inventory_movements_pg import count_body

pytestmark = pytest.mark.integration
AUTH = {"Authorization": "Bearer owner-a"}


def hold_body(key="one", quantity="2"):
    return {
        "storeId": DB_STORE_A,
        "sku": "beans",
        "quantity": quantity,
        "unit": "kg",
        "expiresAt": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        "sourceRef": f"manual:order-line:{key}",
        "idempotencyKey": f"stock-hold:{key}",
    }


def prepare_stock(client):
    body = count_body("hold-count", 10, snapshotBasis="physical_count", expectedLedgerRevision=0)
    assert client.post("/v1/inventory/snapshots", headers=AUTH, json=body).status_code == 201


def available(client):
    response = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A, "sku": "beans"}
    )
    assert response.status_code == 200, response.text
    return response.json()["items"][0]["available_quantity"]


def test_hold_partial_consumption_and_release_are_one_physical_accounting_path(client, pg_admin):
    prepare_stock(client)
    body = hold_body()
    created = client.post("/v1/inventory/reservations", headers=AUTH, json=body)
    assert created.status_code == 201, created.text
    identifier = created.json()["item"]["id"]
    replay = client.post("/v1/inventory/reservations", headers=AUTH, json=body)
    assert replay.json()["item"]["id"] == identifier
    assert available(client) == "8"
    consumed = {
        "kind": "consume",
        "quantity": "1",
        "unit": "kg",
        "occurredAt": datetime.now(UTC).isoformat(),
        "sourceRef": "manual:pickup-line:one",
        "idempotencyKey": "hold-consume:one",
    }
    url = f"/v1/inventory/reservations/{identifier}/events"
    first = client.post(url, headers=AUTH, json=consumed)
    assert first.status_code == 201, first.text
    assert (
        client.post(url, headers=AUTH, json=consumed).json()["item"]["id"]
        == first.json()["item"]["id"]
    )
    assert available(client) == "8"  # 9 physical minus 1 still held.
    released = {
        **consumed,
        "kind": "release",
        "occurredAt": datetime.now(UTC).isoformat(),
        "sourceRef": "manual:cancel-remaining:one",
        "idempotencyKey": "hold-release:one",
    }
    assert client.post(url, headers=AUTH, json=released).status_code == 201
    assert available(client) == "9"
    assert pg_admin.execute("SELECT count(*) FROM inventory_movements").fetchone()["count"] == 1
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_reservation_events").fetchone()["count"]
        == 2
    )


def event_body(key, kind="consume", quantity="1", unit="kg"):
    return {
        "kind": kind,
        "quantity": quantity,
        "unit": unit,
        "occurredAt": datetime.now(UTC).isoformat(),
        "sourceRef": f"manual:{key}",
        "idempotencyKey": f"stock-event:{key}",
    }


def test_concurrent_promises_share_physical_capacity(client, pg_admin):
    prepare_stock(client)
    bodies = [hold_body(key, "7") for key in ("a", "b")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda body: client.post("/v1/inventory/reservations", headers=AUTH, json=body),
                bodies,
            )
        )
    assert sorted(r.status_code for r in responses) == [201, 409], [r.text for r in responses]
    assert available(client) == "3"
    assert pg_admin.execute("SELECT count(*) FROM inventory_reservations").fetchone()["count"] == 1


def test_duplicate_source_and_changed_retry_cannot_hide_extra_hold(client):
    prepare_stock(client)
    body = hold_body()
    assert client.post("/v1/inventory/reservations", headers=AUTH, json=body).status_code == 201
    for altered in ({**body, "quantity": "3"}, {**body, "idempotencyKey": "another-key"}):
        result = client.post("/v1/inventory/reservations", headers=AUTH, json=altered)
        assert result.status_code == 409, result.text
    assert available(client) == "8"


def test_consumption_failure_rolls_back_hold_and_physical_ledger(client, pg_admin):
    from src.infrastructure.api.internal_operations import PostgresInternalOperationsService

    prepare_stock(client)
    identifier = client.post("/v1/inventory/reservations", headers=AUTH, json=hold_body()).json()[
        "item"
    ]["id"]
    with patch.object(
        PostgresInternalOperationsService,
        "_record_stock_movement",
        side_effect=RuntimeError("movement failed"),
    ):
        with pytest.raises(RuntimeError, match="movement failed"):
            client.post(
                f"/v1/inventory/reservations/{identifier}/events",
                headers=AUTH,
                json=event_body("rollback"),
            )
    assert available(client) == "8"
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_reservation_events").fetchone()["count"]
        == 0
    )
    assert pg_admin.execute("SELECT count(*) FROM inventory_movements").fetchone()["count"] == 0


def test_foreign_and_staff_cannot_change_a_hold(client):
    prepare_stock(client)
    identifier = client.post("/v1/inventory/reservations", headers=AUTH, json=hold_body()).json()[
        "item"
    ]["id"]
    for token in ("owner-b", "staff-a"):
        result = client.post(
            f"/v1/inventory/reservations/{identifier}/events",
            headers={"Authorization": f"Bearer {token}"},
            json=event_body("foreign"),
        )
        assert result.status_code == 403, result.text
    assert available(client) == "8"


def test_tiny_converted_consumption_can_release_exact_remainder(client):
    prepare_stock(client)
    body = hold_body(quantity="1")
    identifier = client.post("/v1/inventory/reservations", headers=AUTH, json=body).json()["item"][
        "id"
    ]
    url = f"/v1/inventory/reservations/{identifier}/events"
    consumed = client.post(
        url, headers=AUTH, json=event_body("tiny", quantity="0.000000001", unit="g")
    )
    assert consumed.status_code == 201, consumed.text
    assert available(client) == "9"
    released = client.post(
        url, headers=AUTH, json=event_body("remainder", "release", "0.999999999999")
    )
    assert released.status_code == 201, released.text
    assert released.json()["item"]["quantity"] == "0.999999999999"
    assert available(client) == "9.999999999999"
    late = client.post(url, headers=AUTH, json=event_body("after-release", quantity="1"))
    assert late.status_code == 201, late.text
    assert late.json()["item"]["allocated_quantity"] == "0"
    assert late.json()["item"]["unallocated_quantity"] == "1"
    assert available(client) == "8.999999999999"


def test_database_rejects_overbooking_even_without_the_api_validator(client, app_conn_factory):
    prepare_stock(client)
    with pytest.raises(CheckViolation, match="exceeds available capacity"):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(conn)
            conn.execute(
                "INSERT INTO inventory_reservations(id,tenant_id,store_id,sku,quantity,unit,"
                "expires_at,source_ref,idempotency_key,content_hash,created_by) "
                "VALUES(%s,%s,%s,'beans',11,'kg',clock_timestamp()+interval '1 hour',"
                "'manual:direct','direct-hold',%s,'f07-owner-a')",
                (str(uuid4()), DB_TENANT_A, DB_STORE_A, "a" * 64),
            )
    assert available(client) == "10"


def test_database_consumption_cannot_commit_without_its_physical_movement(
    client,
    app_conn_factory,
    pg_admin,
):
    prepare_stock(client)
    held = client.post("/v1/inventory/reservations", headers=AUTH, json=hold_body()).json()["item"]
    with pytest.raises(CheckViolation, match="commit together"):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(conn)
            conn.execute(
                "INSERT INTO inventory_reservation_events(id,tenant_id,store_id,"
                "reservation_id,kind,input_quantity,input_unit,occurred_at,source_ref,"
                "idempotency_key,content_hash,created_by) "
                "VALUES(%s,%s,%s,%s,'consume',1,'kg',clock_timestamp(),"
                "'manual:direct-consume','direct-consume',%s,'f07-owner-a')",
                (str(uuid4()), DB_TENANT_A, DB_STORE_A, held["id"], "a" * 64),
            )
    assert available(client) == "8"
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_reservation_events").fetchone()["count"]
        == 0
    )
