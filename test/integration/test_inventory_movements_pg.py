"""R3-B stock counts reconcile immutable movements without assuming late receipt inclusion."""

from datetime import UTC, datetime, timedelta

import pytest

from test.conftest import DB_STORE_A, DB_STORE_B
from test.integration.test_f07_inventory_proposal_api_pg import _seed as _seed
from test.integration.test_f07_inventory_proposal_api_pg import client as client

pytestmark = pytest.mark.integration
NOW = datetime.now(UTC)
AUTH = {"Authorization": "Bearer owner-a"}


def count_body(key="initial", quantity=10, **changes):
    return {
        "storeId": DB_STORE_A,
        "observedAt": (NOW - timedelta(hours=1)).isoformat(),
        "sourceMode": "USER_INPUT",
        "sourceWatermark": f"count:{key}",
        "idempotencyKey": f"stock:count:{key}",
        "lines": [
            {
                "sku": "beans",
                "unit": "kg",
                "quantity": quantity,
                "dailyUsageUnits": 1,
                "unitCostKrw": 1000,
                "confidence": 0.9,
            }
        ],
    } | changes


def move_body(key, quantity, *, unit="kg", **changes):
    return {
        "storeId": DB_STORE_A,
        "sku": "beans",
        "unit": unit,
        "quantity": quantity,
        "kind": "receipt" if float(quantity) > 0 else "waste",
        "occurredAt": (NOW - timedelta(minutes=10)).isoformat(),
        "sourceRef": f"manual:physical:{key}",
        "idempotencyKey": f"stock:move:{key}",
    } | changes


def stock(client):
    result = client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A})
    assert result.status_code == 200
    return result.json()


def policy(client):
    response = client.put(
        "/v1/inventory/policies/beans",
        headers=AUTH,
        json={
            "storeId": DB_STORE_A,
            "expectedVersion": 0,
            "unit": "kg",
            "targetCoverDays": 3,
            "safetyStockUnits": 1,
            "leadTimeDays": 1,
            "packSize": 1,
            "minOrderQty": 1,
            "supplierId": "supplier-a",
            "idempotencyKey": "stock:policy:beans",
        },
    )
    assert response.status_code == 200


def test_receipts_waste_and_duplicate_delivery_change_available_stock_exactly_once(
    client, pg_admin
):
    policy(client)
    assert (
        client.post("/v1/inventory/snapshots", headers=AUTH, json=count_body()).status_code == 201
    )
    receipt = client.post("/v1/inventory/movements", headers=AUTH, json=move_body("receipt", "2"))
    assert receipt.status_code == 201, receipt.text
    replay = client.post("/v1/inventory/movements", headers=AUTH, json=move_body("receipt", "2"))
    assert replay.json()["item"]["id"] == receipt.json()["item"]["id"]
    assert (
        client.post(
            "/v1/inventory/movements", headers=AUTH, json=move_body("waste", "-500", unit="g")
        ).status_code
        == 201
    )
    data = stock(client)
    assert data["items"][0]["available_quantity"] == "11.5"
    assert data["items"][0]["stock_state"] == "complete"
    assert pg_admin.execute("SELECT count(*) FROM inventory_movements").fetchone()["count"] == 2
    assert (
        client.post(
            "/v1/inventory/movements", headers=AUTH, json=move_body("receipt", "3")
        ).status_code
        == 409
    )
    tiny = move_body("tiny", "0.000000001000", unit="g")
    response = client.post("/v1/inventory/movements", headers=AUTH, json=tiny)
    assert response.status_code == 201, response.text
    # Raw g input has nine meaningful decimals; its kg result needs twelve.
    precise = stock(client)["items"][0]
    assert precise["available_quantity"] == "11.500000000001"
    assert precise["recommended_quantity"] == 0


def test_backdated_receipt_stays_unknown_until_a_new_count_binds_the_current_head(client):
    policy(client)
    assert (
        client.post("/v1/inventory/snapshots", headers=AUTH, json=count_body()).status_code == 201
    )
    late = move_body("late", "4", occurredAt=(NOW - timedelta(hours=2)).isoformat())
    assert client.post("/v1/inventory/movements", headers=AUTH, json=late).status_code == 201
    before = stock(client)
    assert before["items"][0]["available_quantity"] is None
    assert before["items"][0]["stock_state"] == "inclusion_unknown"
    assert before["items"][0]["recommended_quantity"] is None
    fresh = count_body(
        "fresh",
        13,
        observedAt=NOW.isoformat(),
        snapshotBasis="physical_count",
        expectedLedgerRevision=1,
    )
    assert client.post("/v1/inventory/snapshots", headers=AUTH, json=fresh).status_code == 201
    assert stock(client)["items"][0]["available_quantity"] == "13"


def test_count_race_and_movement_scope_do_not_write_partial_rows(client, pg_admin):
    policy(client)
    original = count_body(snapshotBasis="physical_count", expectedLedgerRevision=0)
    first = client.post("/v1/inventory/snapshots", headers=AUTH, json=original)
    assert first.status_code == 201
    assert (
        client.post("/v1/inventory/movements", headers=AUTH, json=move_body("one", "2")).status_code
        == 201
    )
    # A lost response replays the original count, although the current head has advanced.
    replay = client.post("/v1/inventory/snapshots", headers=AUTH, json=original)
    assert replay.json()["item"]["snapshot_id"] == first.json()["item"]["snapshot_id"]
    stale = count_body("stale", 12, snapshotBasis="physical_count", expectedLedgerRevision=0)
    assert client.post("/v1/inventory/snapshots", headers=AUTH, json=stale).status_code == 409
    assert (
        client.post(
            "/v1/inventory/movements",
            headers=AUTH,
            json=move_body("foreign", "1", storeId=DB_STORE_B),
        ).status_code
        == 403
    )
    assert pg_admin.execute("SELECT count(*) FROM inventory_snapshots").fetchone()["count"] == 1


def test_recounting_one_sku_keeps_other_sku_counts_and_their_own_movement_basis(client):
    first = count_body("two-skus", 10, snapshotBasis="physical_count", expectedLedgerRevision=0)
    first["lines"].append({**first["lines"][0], "sku": "milk", "quantity": 20})
    assert client.post("/v1/inventory/snapshots", headers=AUTH, json=first).status_code == 201
    receipt = move_body("milk-receipt", "2", sku="milk")
    assert client.post("/v1/inventory/movements", headers=AUTH, json=receipt).status_code == 201
    recount = count_body(
        "beans-only",
        8,
        observedAt=(NOW - timedelta(minutes=5)).isoformat(),
        snapshotBasis="physical_count",
        expectedLedgerRevision=1,
    )
    assert client.post("/v1/inventory/snapshots", headers=AUTH, json=recount).status_code == 201
    current = {item["sku"]: item for item in stock(client)["items"]}
    assert set(current) == {"beans", "milk"}
    assert current["beans"]["available_quantity"] == "8"
    assert current["milk"]["available_quantity"] == "22"
    filtered = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A, "sku": "milk"}
    ).json()
    assert [item["sku"] for item in filtered["items"]] == ["milk"]
    assert filtered["requested_sku"] == "milk"
    assert filtered["items"][0]["available_quantity"] == "22"
    missing = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A, "sku": "not-recorded"}
    ).json()
    assert missing["requested_sku"] == "not-recorded" and missing["snapshot"] is None
