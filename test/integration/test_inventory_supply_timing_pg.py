"""The same pending order stays occupied while its delivery falls outside this horizon."""

from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from src.domain.services.korea_time import KST

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_f07_inventory_proposal_api_pg import _seed as _seed
from test.integration.test_f07_inventory_proposal_api_pg import client as client
from test.integration.test_inventory_demands_pg import AUTH, prepared_order, supplier_event

pytestmark = pytest.mark.integration


def test_period_transition_keeps_the_order_held_but_exposes_supply_after_the_period(client):
    demand_id, _ = prepared_order(client)
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    ack = client.post(
        f"/v1/inventory/allocations/{demand['allocations'][0]['allocation_id']}/supplier-events",
        headers=AUTH,
        json=supplier_event("accepted", "timing-accepted"),
    )
    assert ack.status_code == 201, ack.text
    for cover, version, category in (
        (7, 1, "confirmed_in_period_quantity"),
        (1, 2, "scheduled_after_period_quantity"),
    ):
        if cover == 1:
            changed = client.put(
                "/v1/inventory/policies/beans",
                headers=AUTH,
                json={
                    "storeId": DB_STORE_A,
                    "expectedVersion": 1,
                    "unit": "kg",
                    "targetCoverDays": 1,
                    "safetyStockUnits": 0,
                    "leadTimeDays": 0,
                    "packSize": 1,
                    "minOrderQty": 1,
                    "supplierId": "supplier-receipt",
                    "idempotencyKey": "policy:shorter-horizon",
                },
            )
            assert changed.status_code == 200, changed.text
        stock = client.get(
            "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
        ).json()["items"][0]
        timing = stock["supply_timing"]
        assert stock["policy_version"] == version
        assert timing[category] == "7"
        assert timing["recorded_pending_quantity"] == "7"
        assert stock["formula_inputs"]["recorded_order_balance_quantity"] == 7
        assert stock["recommended_quantity"] == 0
        assert timing["uncovered_within_period_quantity"] == (
            "0" if category == "confirmed_in_period_quantity" else "1"
        )
        assert ("supplier_delivery_timing_unverified" in stock["warnings"]) == (cover == 1)
    created = client.post(
        "/v1/ops/order-recommendations",
        headers=AUTH,
        json={
            "storeId": DB_STORE_A,
            "sku": "beans",
            "name": "원두",
            "onHandUnits": 0,
            "dailyUsageUnits": 1,
            "unitCostKrw": 1000,
            "leadTimeDays": 0,
            "targetCoverDays": 1,
            "asOf": timing["period_start"],
            "idempotencyKey": "proposal:timing-frozen",
        },
    )
    assert created.status_code == 201, created.text
    proposal_id = created.json()["item"]["proposal_id"]
    detail = client.get(f"/v1/order-proposals/{proposal_id}", headers=AUTH).json()
    assert detail["item"]["versions"][0]["item_lines"][0]["supply_timing"] == timing
    assert demand["demand_id"] == demand_id and not demand["fulfilled"]


@pytest.mark.parametrize(
    "late,arrival_expected,category",
    [
        (True, True, "overdue_quantity"),
        (False, False, "arrival_unknown_quantity"),
    ],
)
def test_missing_or_missed_delivery_date_does_not_assure_period_coverage(
    client, late, arrival_expected, category
):
    prepared_order(client, late=late, arrival_expected=arrival_expected)
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    if not arrival_expected:
        assert demand["allocations"][0]["order"]["expected_arrival"] is None
        assert demand["allocations"][0]["order"]["expected_arrival_basis"] == "unknown"
    ack = client.post(
        f"/v1/inventory/allocations/{demand['allocations'][0]['allocation_id']}/supplier-events",
        headers=AUTH,
        json=supplier_event("accepted", f"timing-{category}"),
    )
    assert ack.status_code == 201, ack.text
    stock = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    timing = stock["supply_timing"]
    assert timing[category] == "7"
    assert timing["confirmed_in_period_quantity"] == "0"
    assert timing["uncovered_within_period_quantity"] == "7"
    assert stock["formula_inputs"]["supplier_confirmed_inbound"] == 7
    assert stock["formula_inputs"]["recorded_order_balance_quantity"] == 7
    assert stock["recommended_quantity"] == 0
    assert "supplier_delivery_timing_unverified" in stock["warnings"]


def test_passing_the_delivery_time_invalidates_an_earlier_observation_on_the_same_day(client):
    prepared_order(client)
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    ack = client.post(
        f"/v1/inventory/allocations/{demand['allocations'][0]['allocation_id']}/supplier-events",
        headers=AUTH,
        json=supplier_event("accepted", "timing-clock-transition"),
    )
    assert ack.status_code == 201, ack.text
    expected = datetime.fromisoformat(demand["allocations"][0]["available_at"])
    observations = []
    for now in (expected - timedelta(seconds=1), expected + timedelta(seconds=1)):
        with patch(
            "src.infrastructure.api.internal_operations.PostgresInternalOperationsService._now",
            return_value=now,
        ):
            observations.append(
                client.get(
                    "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
                ).json()
            )
    before, after = observations
    assert before["projection_business_date"] == after["projection_business_date"]
    assert before["state_ref"] != after["state_ref"]
    assert before["items"][0]["supply_timing"]["confirmed_in_period_quantity"] == "7"
    assert after["items"][0]["supply_timing"]["confirmed_in_period_quantity"] == "0"
    assert after["items"][0]["supply_timing"]["overdue_quantity"] == "7"
    assert after["items"][0]["formula_inputs"]["recorded_order_balance_quantity"] == 7


def test_original_allocation_time_and_recorded_manual_delivery_date_are_distinct(client, pg_admin):
    from psycopg.rows import dict_row
    from src.infrastructure.persistence.demand_ledger import LedgerWriter
    from src.infrastructure.persistence.inventory_demand_projection import read_demand_ledger
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    demand_id, _ = prepared_order(client, arrival_delay_days=10)
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    allocation = demand["allocations"][0]
    original = datetime.fromisoformat(allocation["available_at"])
    actual = datetime.fromisoformat(allocation["order"]["expected_arrival"])
    assert actual == original + timedelta(days=10)
    assert allocation["order"]["expected_arrival_basis"] == "manual_order"
    with pg_admin.transaction():
        GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(pg_admin)
        with pg_admin.cursor(row_factory=dict_row) as cur:
            native = read_demand_ledger(
                cur,
                LedgerWriter(DB_TENANT_A, DB_STORE_A, "f07-owner-a"),
                demand_id=demand_id,
            )["items"][0]["allocations"][0]["order"]
    assert native["expected_arrival"] == actual.astimezone(KST).isoformat()
    assert native["expected_arrival_basis"] == "manual_order"
