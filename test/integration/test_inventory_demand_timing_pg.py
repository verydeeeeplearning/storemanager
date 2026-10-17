"""Owner and native reads use each demand's exact deadline and latest delivery fact."""

import time
from datetime import UTC, datetime, timedelta

import pytest
from psycopg.rows import dict_row
from src.infrastructure.persistence.demand_ledger import LedgerWriter
from src.infrastructure.persistence.inventory_demand_projection import read_demand_ledger
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_f07_inventory_proposal_api_pg import _seed as _seed
from test.integration.test_f07_inventory_proposal_api_pg import client as client
from test.integration.test_inventory_delivery_promises_pg import body as promise_body
from test.integration.test_inventory_demands_pg import (
    AUTH,
    demand_body,
    prepared_order,
    supplier_event,
)
from test.integration.test_inventory_reallocations_pg import prepare, transfer_body, url

pytestmark = pytest.mark.integration


def current(client, demand_id):
    response = client.get("/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A})
    assert response.status_code == 200, response.text
    return next(item for item in response.json()["items"] if item["demand_id"] == demand_id)


def native(pg_admin, demand_id, **kwargs):
    with pg_admin.transaction():
        GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(pg_admin)
        with pg_admin.cursor(row_factory=dict_row) as cur:
            return read_demand_ledger(
                cur,
                LedgerWriter(DB_TENANT_A, DB_STORE_A, "f07-owner-a"),
                demand_id=demand_id,
                **kwargs,
            )


def test_supplier_accepted_inside_seven_days_can_still_miss_the_specific_demand(client, pg_admin):
    demand_id, _ = prepared_order(client, arrival_delay_days=2)
    item = current(client, demand_id)
    allocation = item["allocations"][0]["allocation_id"]
    accepted = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("accepted", "demand-timing:accepted"),
    )
    assert accepted.status_code == 201, accepted.text
    item = current(client, demand_id)
    timing = item["demand_timing"]
    assert timing["confirmed_by_deadline_quantity"] == "0"
    assert timing["after_deadline_quantity"] == "7"
    assert timing["uncovered_by_confirmed_deadline_quantity"] == "7"
    assert item["occupied_quantity"] == "7" and item["effective_room_quantity"] == "0"
    assert not item["fulfilled"]
    view = native(pg_admin, demand_id)
    assert view["items"][0]["demand_timing"] == timing
    stock = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert stock["supply_timing"]["confirmed_in_period_quantity"] == "7"


def test_latest_unknown_promise_never_falls_back_to_original_timely_order_date(client, pg_admin):
    demand_id, _ = prepared_order(client)
    item = current(client, demand_id)
    original = native(pg_admin, demand_id)
    allocation = item["allocations"][0]["allocation_id"]
    result = client.post(
        f"/v1/inventory/allocations/{allocation}/delivery-promises",
        headers=AUTH,
        json=promise_body("demand-timing:unknown", None),
    )
    assert result.status_code == 201, result.text
    after = current(client, demand_id)
    assert after["demand_timing"]["arrival_unknown_quantity"] == "7"
    assert after["demand_timing"]["potential_by_deadline_quantity"] == "0"
    assert after["potential_pending_quantity"] == "7" and after["effective_room_quantity"] == "0"
    changed = native(pg_admin, demand_id, expected_state_ref=original["state_ref"])
    assert changed["request_status"] == "source_changed"


def test_due_delivery_crossing_invalidates_native_page_without_any_new_fact(client, pg_admin):
    demand_id, _ = prepared_order(client)
    item = current(client, demand_id)
    allocation = item["allocations"][0]["allocation_id"]
    due = datetime.now(UTC) + timedelta(seconds=4)
    saved = client.post(
        f"/v1/inventory/allocations/{allocation}/delivery-promises",
        headers=AUTH,
        json=promise_body("demand-timing:clock", due),
    )
    assert saved.status_code == 201, saved.text
    before = native(pg_admin, demand_id)
    assert before["items"][0]["demand_timing"]["potential_by_deadline_quantity"] == "7"
    time.sleep(max(0, (due - datetime.now(UTC)).total_seconds()) + 0.05)
    changed = native(pg_admin, demand_id, expected_state_ref=before["state_ref"])
    assert changed["request_status"] == "source_changed"
    after = native(pg_admin, demand_id)
    assert after["items"][0]["demand_timing"]["overdue_quantity"] == "7"
    assert current(client, demand_id)["occupied_quantity"] == "7"


def test_later_demand_inside_same_policy_week_keeps_its_own_supply(client, pg_admin):
    original_id, _, allocation, _ = prepare(client)
    eta = datetime.now(UTC) + timedelta(days=3)
    saved = client.post(
        f"/v1/inventory/allocations/{allocation}/delivery-promises",
        headers=AUTH,
        json=promise_body("demand-timing:later-period", eta),
    )
    assert saved.status_code == 201, saved.text
    target = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={
            **demand_body(),
            "quantity": "7",
            "sourceRef": "synthetic:inside-same-week",
            "neededFrom": (eta - timedelta(hours=1)).isoformat(),
            "neededUntil": (eta + timedelta(hours=6)).isoformat(),
        },
    )
    assert target.status_code == 201, target.text
    target_id = target.json()["item"]["demand_id"]
    moved = client.post(url(allocation), headers=AUTH, json=transfer_body(target_id))
    assert moved.status_code == 201, moved.text
    original = current(client, original_id)
    future = current(client, target_id)
    assert original["demand_timing"]["pending_quantity"] == "0"
    assert original["demand_timing"]["uncovered_by_confirmed_deadline_quantity"] == "5"
    assert future["demand_timing"]["confirmed_by_deadline_quantity"] == "1"
    assert future["demand_timing"]["potential_by_deadline_quantity"] == "4"
    assert future["demand_timing"]["missing_received_quantity"] == "7"
    assert native(pg_admin, original_id)["items"][0]["demand_timing"] == original["demand_timing"]
    native_original = native(pg_admin, original_id)["items"][0]
    assert native_original.get("received_and_pending_quantity") == "2"
    assert native_original.get("pending_quantity") == "0"
    assert "occupied_quantity" not in native_original
