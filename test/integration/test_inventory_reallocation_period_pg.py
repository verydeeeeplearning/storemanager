"""Only an explicit later demand can remove inbound from the current period's order hold."""

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.services.korea_time import KST
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.builders import make_identity
from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_inventory_delivery_promises_pg import body as promise_body
from test.integration.test_inventory_demands_pg import AUTH, arrival_body, demand_body
from test.integration.test_inventory_movements_pg import count_body
from test.integration.test_inventory_reallocations_pg import _seed as _seed
from test.integration.test_inventory_reallocations_pg import client as client
from test.integration.test_inventory_reallocations_pg import prepare, transfer_body, url

pytestmark = pytest.mark.integration


def stock(client):
    return client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}).json()[
        "items"
    ][0]


def moved_to_later_period(client):
    _, proposal, allocation, _ = prepare(client)
    now = datetime.now(UTC)
    promised = client.post(
        f"/v1/inventory/allocations/{allocation}/delivery-promises",
        headers=AUTH,
        json=promise_body("outside-current-period", now + timedelta(days=10)),
    )
    assert promised.status_code == 201, promised.text
    # A late ETA alone still occupies the original need.
    assert stock(client)["recommended_quantity"] == 0
    target = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={
            **demand_body(),
            "sourceRef": "synthetic:separate-next-period",
            "quantity": "7",
            "neededFrom": (now + timedelta(days=9)).isoformat(),
            "neededUntil": (now + timedelta(days=11)).isoformat(),
        },
    )
    assert target.status_code == 201, target.text
    moved = client.post(
        url(allocation), headers=AUTH, json=transfer_body(target.json()["item"]["demand_id"])
    )
    assert moved.status_code == 201, moved.text
    return proposal


def test_later_period_assignment_keeps_its_balance_but_frees_the_current_order_calculation(
    client, app_conn_factory
):
    proposal = moved_to_later_period(client)
    current = stock(client)
    assert current["recommended_quantity"] == 5
    assert current["formula_inputs"]["recorded_order_balance_quantity"] == 5
    assert current["formula_inputs"]["other_period_inbound_quantity"] == 5
    assert current["formula_inputs"]["period_occupied_inbound_quantity"] == 0
    reader = PostgresManagerWorkSources(app_conn_factory, expected_grant_sources=("bizinfo",))
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        store_id=DB_STORE_A,
        actor_id="f07-owner-a",
        caller_actor_id="f07-owner-a",
        actor_role="owner",
        auth_type="on_behalf_of",
        authority_context={
            "manager_feature_id": "F07",
            "manager_inventory_view": "stock",
            "manager_inventory_sku": "beans",
        },
    )
    native = reader.read(identity, GucTenantScope(DB_TENANT_A))["data"]["inventory"]["items"][0]
    assert native["recommended_quantity"] == 5
    assert native["order_calculation"]["recorded_order_balance_quantity"] == 5
    assert native["order_calculation"].get("other_period_inbound_quantity") == 5
    assert native["order_calculation"].get("period_confirmed_inbound_quantity") == 0
    assert native["order_calculation"]["confirmed_pending_quantity"] == 1
    # Arrival moves a future pending hold into a future physical hold; current need stays 5.
    received = client.post(
        f"/v1/order-proposals/{proposal}/arrival-events",
        headers=AUTH,
        json=arrival_body("partial-next-period"),
    )
    assert received.status_code == 201, received.text
    current = stock(client)
    assert current["known_on_hand_quantity"] == "4" and current["reserved_quantity"] == "2"
    assert current["available_quantity"] == "2" and current["recommended_quantity"] == 5
    assert current["formula_inputs"]["recorded_order_balance_quantity"] == 3
    assert current["formula_inputs"]["other_period_inbound_quantity"] == 3
    saved = client.post(
        "/v1/ops/order-recommendations",
        headers=AUTH,
        json={
            "storeId": DB_STORE_A,
            "sku": "beans",
            "name": "원두",
            "onHandUnits": 2,
            "dailyUsageUnits": 1,
            "unitCostKrw": 1000,
            "leadTimeDays": 0,
            "targetCoverDays": 7,
            "asOf": datetime.now(KST).date().isoformat(),
            "idempotencyKey": "current-period-after-move",
        },
    )
    assert saved.status_code == 201, saved.text
    assert saved.json()["item"]["quantity"] == 5
    detail = client.get(
        f"/v1/order-proposals/{saved.json()['item']['proposal_id']}", headers=AUTH
    ).json()["item"]
    formula = detail["versions"][0]["item_lines"][0]["formula_inputs"]
    assert formula["other_period_inbound_quantity"] == 3
    assert formula["period_occupied_inbound_quantity"] == 0


def test_later_period_assignment_is_converted_with_the_current_policy_unit(client):
    moved_to_later_period(client)
    status = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()
    policy = client.put(
        "/v1/inventory/policies/beans",
        headers=AUTH,
        json={
            "storeId": DB_STORE_A,
            "expectedVersion": 1,
            "unit": "g",
            "targetCoverDays": 7,
            "safetyStockUnits": 0,
            "leadTimeDays": 0,
            "packSize": 1000,
            "minOrderQty": 1000,
            "supplierId": "supplier-receipt",
            "idempotencyKey": "policy:period-grams",
        },
    )
    assert policy.status_code == 200, policy.text
    body = count_body(
        "period-grams",
        2000,
        observedAt=datetime.now(UTC).isoformat(),
        snapshotBasis="physical_count",
        expectedLedgerRevision=status["ledger_revision"],
    )
    body["lines"][0].update(unit="g", dailyUsageUnits=1000, unitCostKrw=1)
    counted = client.post("/v1/inventory/snapshots", headers=AUTH, json=body)
    assert counted.status_code == 201, counted.text
    current = stock(client)
    assert current["recommended_quantity"] == 5000
    assert current["formula_inputs"]["recorded_order_balance_quantity"] == 5000
    assert current["formula_inputs"]["other_period_inbound_quantity"] == 5000
    assert current["formula_inputs"]["period_occupied_inbound_quantity"] == 0
