"""Stock/order calculations separate supplier-confirmed and unknown recorded balances."""

import pytest

from test.conftest import DB_STORE_A
from test.integration.test_inventory_demands_pg import (
    AUTH,
    arrival_body,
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


def test_partial_ack_changes_certainty_without_freeing_order_capacity(client):
    _, proposal_id = prepared_order(client)
    assert (
        client.post(
            f"/v1/order-proposals/{proposal_id}/arrival-events",
            headers=AUTH,
            json=arrival_body("certainty-before-ack"),
        ).status_code
        == 201
    )
    before = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()
    [stock] = before["items"]
    assert stock["formula_inputs"]["confirmed_inbound"] == 5
    assert stock["formula_inputs"]["supplier_confirmed_inbound"] == 0
    assert stock["formula_inputs"]["potential_inbound"] == 5
    assert stock["formula_inputs"]["recorded_order_balance_quantity"] == 5
    assert stock["formula_inputs"]["uncovered_without_potential_inbound"] == 5
    assert stock["recommended_quantity"] == 0
    assert "supplier_confirmation_pending" in stock["warnings"]
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    ack = client.post(
        f"/v1/inventory/allocations/{item['allocations'][0]['allocation_id']}/supplier-events",
        headers=AUTH,
        json=supplier_event("accepted", "certainty-partial", quantity="3", unit="kg"),
    )
    assert ack.status_code == 201, ack.text
    after = client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}).json()
    [stock] = after["items"]
    assert stock["formula_inputs"]["supplier_confirmed_inbound"] == 1
    assert stock["formula_inputs"]["potential_inbound"] == 4
    assert stock["formula_inputs"]["recorded_order_balance_quantity"] == 5
    assert stock["formula_inputs"]["uncovered_without_potential_inbound"] == 4
    assert stock["recommended_quantity"] == 0
    assert before["state_ref"] != after["state_ref"]


def test_late_ack_is_confirmed_source_risk_without_restoring_its_cancelled_allocation(client):
    _, proposal_id = prepared_order(client)
    assert (
        client.post(
            f"/v1/order-proposals/{proposal_id}/arrival-events",
            headers=AUTH,
            json=arrival_body("late-ack-receipt"),
        ).status_code
        == 201
    )
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    url = f"/v1/inventory/allocations/{item['allocations'][0]['allocation_id']}/supplier-events"
    assert (
        client.post(url, headers=AUTH, json=supplier_event("cancelled", "all-rest")).status_code
        == 201
    )
    late = client.post(
        url, headers=AUTH, json=supplier_event("accepted", "late", quantity="3", unit="kg")
    )
    assert late.status_code == 201, late.text
    assert late.json()["demand"]["confirmed_pending_quantity"] == "0"
    assert late.json()["demand"]["unallocated_supply_quantity"] == "1"
    [stock] = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"]
    assert stock["formula_inputs"]["supplier_confirmed_inbound"] == 1
    assert stock["formula_inputs"]["potential_inbound"] == 0
    assert stock["recommended_quantity"] == 4


def test_delivery_discrepancy_does_not_free_the_remaining_unknown_order(client):
    _, proposal_id = prepared_order(client)
    body = {**arrival_body("delivery-discrepancy"), "eventType": "discrepancy"}
    response = client.post(
        f"/v1/order-proposals/{proposal_id}/arrival-events", headers=AUTH, json=body
    )
    assert response.status_code == 201, response.text
    [stock] = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"]
    assert stock["known_on_hand_quantity"] == "2"
    assert stock["formula_inputs"]["recorded_order_balance_quantity"] == 5
    assert stock["formula_inputs"]["supplier_confirmed_inbound"] == 0
    assert stock["formula_inputs"]["potential_inbound"] == 5
    assert stock["recommended_quantity"] == 0
    assert stock["supply_reconciliation_required"]
    assert "supplier_delivery_discrepancy" in stock["warnings"]
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    cancelled = client.post(
        f"/v1/inventory/allocations/{item['allocations'][0]['allocation_id']}/supplier-events",
        headers=AUTH,
        json=supplier_event("cancelled", "resolved-discrepancy"),
    )
    assert cancelled.status_code == 201, cancelled.text
    [resolved] = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"]
    assert resolved["formula_inputs"]["recorded_order_balance_quantity"] == 0
    assert resolved["recommended_quantity"] == 5
    assert not resolved["supply_reconciliation_required"]


@pytest.mark.parametrize("unit,usage", [("g", 1000), ("crate", 1)])
def test_unit_policy_transition_preserves_old_orders_or_blocks_only_its_item(client, unit, usage):
    from test.integration.test_inventory_movements_pg import count_body

    prepared_order(client)
    updated = client.put(
        "/v1/inventory/policies/beans",
        headers=AUTH,
        json={
            "storeId": DB_STORE_A,
            "expectedVersion": 1,
            "unit": unit,
            "targetCoverDays": 7,
            "safetyStockUnits": 0,
            "leadTimeDays": 0,
            "packSize": 1,
            "minOrderQty": 1,
            "supplierId": "synthetic:unit-transition",
            "idempotencyKey": "unit:policy-transition",
        },
    )
    assert updated.status_code == 200, updated.text
    other_policy = client.put(
        "/v1/inventory/policies/milk",
        headers=AUTH,
        json={
            "storeId": DB_STORE_A,
            "expectedVersion": 0,
            "unit": "ea",
            "targetCoverDays": 2,
            "safetyStockUnits": 0,
            "leadTimeDays": 0,
            "packSize": 1,
            "minOrderQty": 1,
            "supplierId": "synthetic:other-item",
            "idempotencyKey": "unit:other-item",
        },
    )
    assert other_policy.status_code == 200, other_policy.text
    body = count_body(
        "source-unit-transition", 0, snapshotBasis="physical_count", expectedLedgerRevision=0
    )
    body["lines"][0].update(
        unit=unit, dailyUsageUnits=usage, unitCostKrw=1 if unit == "g" else 1000
    )
    body["lines"].append({**body["lines"][0], "sku": "milk", "unit": "ea", "dailyUsageUnits": 1})
    counted = client.post("/v1/inventory/snapshots", headers=AUTH, json=body)
    assert counted.status_code == 201, counted.text
    result = client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A})
    assert result.status_code == 200, result.text
    stock = next(row for row in result.json()["items"] if row["sku"] == "beans")
    other = next(row for row in result.json()["items"] if row["sku"] == "milk")
    assert other["status"] == "proposal_ready" and other["recommended_quantity"] == 2
    if unit == "g":
        assert stock["formula_inputs"]["potential_inbound"] == 7000
        assert stock["supply_timing"]["recorded_pending_quantity"] == "7000"
        assert stock["formula_inputs"]["recorded_order_balance_quantity"] == 7000
        assert stock["formula_inputs"]["supplier_confirmed_inbound"] == 0
        assert stock["recommended_quantity"] == 0
    else:
        assert stock["status"] == "blocked" and stock["recommended_quantity"] is None
        assert stock["warnings"] == ["supply_unit_conversion_unavailable"]
