"""New stock evidence leaves through the same sealed, scoped return as its count."""

import json
from datetime import UTC, datetime

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.governance.store import PostgresGovernanceService

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_f07_inventory_proposal_api_pg import _seed as _seed
from test.integration.test_f07_inventory_proposal_api_pg import client as client
from test.integration.test_inventory_demands_pg import (
    arrival_body,
    prepared_order,
    supplier_event,
    surplus_receipt,
)
from test.integration.test_stock_reservations_pg import AUTH, event_body, hold_body, prepare_stock

pytestmark = pytest.mark.integration


def test_surplus_assignments_are_returned_and_offboarding_fences_a_remaining_source(
    client,
    app_conn_factory,
    admin_conn_factory,
    pg_admin,
):
    demand_id, _, receipt_id = surplus_receipt(client)
    url = f"/v1/inventory/demands/{demand_id}/received-stock"
    body = {
        "sourceReceiptId": receipt_id,
        "quantity": "1",
        "unit": "kg",
        "idempotencyKey": "return-stock-assignment",
    }
    assigned = client.post(url, headers=AUTH, json=body)
    assert assigned.status_code == 201, assigned.text
    service = PostgresGovernanceService(app_conn_factory, admin_conn_factory)
    identity = ProductIdentity(DB_TENANT_A, "f07-owner-a", "owner", DB_STORE_A)
    cutoff = datetime.now(UTC)
    requested = service.request_store_offboarding(
        identity,
        store_id=DB_STORE_A,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=["inventory"],
        authority_ref="synthetic://surplus-assignment-return",
    )
    service.approve_store_offboarding(identity, requested["requestId"])
    service.activate_store_offboarding(identity, requested["requestId"])
    artifact = service.prepare_return_artifact(
        identity, requested["requestId"], idempotency_key="surplus-return"
    )
    content = service.download_return_artifact(
        identity, requested["requestId"], artifact["artifactId"]
    )
    rows = json.loads(content)["resources"]["inventory"]["rows"]
    exported = [row for row in rows if row["sourceTable"] == "inventory_supply_apportionments"]
    assert len(exported) == 1 and exported[0]["id"] == assigned.json()["item"]["id"]
    denied = client.post(
        url, headers=AUTH, json={**body, "idempotencyKey": "surplus-after-offboarding"}
    )
    assert denied.status_code != 201, denied.text
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_supply_apportionments").fetchone()["count"]
        == 1
    )


def test_stock_return_contains_movements_and_hold_events_and_fences_writes(
    client,
    app_conn_factory,
    admin_conn_factory,
):
    prepare_stock(client)
    hold = client.post("/v1/inventory/reservations", headers=AUTH, json=hold_body()).json()["item"]
    event = client.post(
        f"/v1/inventory/reservations/{hold['id']}/events",
        headers=AUTH,
        json=event_body("return-consumption"),
    )
    assert event.status_code == 201, event.text
    service = PostgresGovernanceService(app_conn_factory, admin_conn_factory)
    identity = ProductIdentity(DB_TENANT_A, "f07-owner-a", "owner", DB_STORE_A)
    cutoff = datetime.now(UTC)
    requested = service.request_store_offboarding(
        identity,
        store_id=DB_STORE_A,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=["inventory"],
        authority_ref="synthetic://inventory-return",
    )
    service.approve_store_offboarding(identity, requested["requestId"])
    service.activate_store_offboarding(identity, requested["requestId"])
    artifact = service.prepare_return_artifact(
        identity, requested["requestId"], idempotency_key="stock-return"
    )
    content = service.download_return_artifact(
        identity, requested["requestId"], artifact["artifactId"]
    )
    rows = json.loads(content)["resources"]["inventory"]["rows"]
    tables = {row["sourceTable"] for row in rows}
    assert {
        "inventory_snapshots",
        "inventory_snapshot_coverage",
        "inventory_movements",
        "inventory_reservations",
        "inventory_reservation_events",
        "inventory_stock_heads",
    } <= tables
    assert (
        next(row for row in rows if row["sourceTable"] == "inventory_reservations")["id"]
        == hold["id"]
    )
    assert b"content_hash" not in content and b"request_hash" not in content
    denied = client.post(
        f"/v1/inventory/reservations/{hold['id']}/events",
        headers=AUTH,
        json=event_body("after-offboarding", "release"),
    )
    assert denied.status_code != 201, denied.text


def test_inventory_return_includes_demand_supplier_and_order_source_proof(
    client,
    app_conn_factory,
    admin_conn_factory,
):
    demand_id, proposal_id = prepared_order(client)
    allocation = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]["allocations"][0]
    accepted = client.post(
        f"/v1/inventory/allocations/{allocation['allocation_id']}/supplier-events",
        headers=AUTH,
        json=supplier_event("accepted", "return-supplier"),
    )
    assert accepted.status_code == 201, accepted.text
    received = client.post(
        f"/v1/order-proposals/{proposal_id}/arrival-events",
        headers=AUTH,
        json=arrival_body("return-demand"),
    )
    assert received.status_code == 201, received.text
    service = PostgresGovernanceService(app_conn_factory, admin_conn_factory)
    identity = ProductIdentity(DB_TENANT_A, "f07-owner-a", "owner", DB_STORE_A)
    cutoff = datetime.now(UTC)
    requested = service.request_store_offboarding(
        identity,
        store_id=DB_STORE_A,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=["inventory", "orders"],
        authority_ref="synthetic://inventory-demand-return",
    )
    service.approve_store_offboarding(identity, requested["requestId"])
    service.activate_store_offboarding(identity, requested["requestId"])
    artifact = service.prepare_return_artifact(
        identity,
        requested["requestId"],
        idempotency_key="demand-return",
    )
    content = service.download_return_artifact(
        identity,
        requested["requestId"],
        artifact["artifactId"],
    )
    resources = json.loads(content)["resources"]
    inventory = resources["inventory"]["rows"]
    assert {
        "manager_demands",
        "manager_demand_allocations",
        "inventory_demand_specs",
        "inventory_order_allocations",
        "inventory_supply_receipts",
        "inventory_supplier_events",
        "inventory_order_reconciliations",
    } <= {row["sourceTable"] for row in inventory}
    assert (
        next(row for row in inventory if row["sourceTable"] == "manager_demands")["demand_id"]
        == demand_id
    )
    assert {
        "order_proposal_versions",
        "manual_order_attestations",
        "order_arrival_events",
    } <= {row["sourceTable"] for row in resources["orders"]["rows"]}
    assert b"content_hash" not in content and b"idempotency_key" not in content
    denied = client.post(
        f"/v1/inventory/allocations/{allocation['allocation_id']}/supplier-events",
        headers=AUTH,
        json=supplier_event("cancelled", "after-offboarding-supplier"),
    )
    assert denied.status_code != 201, denied.text
