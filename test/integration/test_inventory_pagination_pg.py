"""Bounded inventory reads cover the catalog without mixing changed source states."""

from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.internal_operations import (
    InternalOperationsConflict,
    PostgresInternalOperationsService,
)

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_f07_inventory_proposal_api_pg import _seed as _seed
from test.integration.test_f07_inventory_proposal_api_pg import client as client
from test.integration.test_inventory_movements_pg import count_body
from test.integration.test_stock_reservations_pg import hold_body, prepare_stock

pytestmark = pytest.mark.integration
AUTH = {"Authorization": "Bearer owner-a"}


def test_expiry_changes_the_read_basis_without_a_new_ledger_revision(client, app_conn_factory):
    prepare_stock(client)
    assert (
        client.post("/v1/inventory/reservations", headers=AUTH, json=hold_body()).status_code == 201
    )
    first = client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}).json()
    service = PostgresInternalOperationsService(
        app_conn_factory, clock=lambda: datetime.now(UTC) + timedelta(hours=2)
    )
    owner = ProductIdentity(DB_TENANT_A, "f07-owner-a", "owner", DB_STORE_A)
    with pytest.raises(InternalOperationsConflict, match="source changed"):
        service.inventory_status(owner, store_id=DB_STORE_A, expected_state_ref=first["state_ref"])
    expired = service.inventory_status(owner, store_id=DB_STORE_A)
    assert expired["ledger_revision"] == first["ledger_revision"]
    assert expired["state_ref"] != first["state_ref"]
    assert expired["items"][0]["reserved_quantity"] == "0"
    assert expired["items"][0]["available_quantity"] == "10"


def test_inventory_pages_continue_and_reject_a_changed_count(client):
    body = count_body("catalog", snapshotBasis="physical_count", expectedLedgerRevision=0)
    body["lines"] = [{**body["lines"][0], "sku": sku} for sku in ("a", "b", "c")]
    assert client.post("/v1/inventory/snapshots", headers=AUTH, json=body).status_code == 201
    query = {"store_id": DB_STORE_A, "limit": 2}
    first = client.get("/v1/inventory/status", headers=AUTH, params=query)
    assert first.status_code == 200, first.text
    page = first.json()
    assert [item["sku"] for item in page["items"]] == ["a", "b"]
    assert page["recorded_sku_count"] == 3 and page["next_after_sku"] == "b"
    next_query = {**query, "after_sku": "b", "expected_state_ref": page["state_ref"]}
    second = client.get("/v1/inventory/status", headers=AUTH, params=next_query)
    assert second.status_code == 200, second.text
    assert [item["sku"] for item in second.json()["items"]] == ["c"]
    assert second.json()["next_after_sku"] is None
    assert second.json()["state_ref"] == page["state_ref"]
    changed = count_body(
        "new-a",
        9,
        snapshotBasis="physical_count",
        expectedLedgerRevision=0,
        observedAt=datetime.now(UTC).isoformat(),
    )
    changed["lines"][0]["sku"] = "a"
    assert client.post("/v1/inventory/snapshots", headers=AUTH, json=changed).status_code == 201
    stale = client.get("/v1/inventory/status", headers=AUTH, params=next_query)
    assert stale.status_code == 409, stale.text
    assert (
        client.get(
            "/v1/inventory/status", headers=AUTH, params={**query, "after_sku": "b"}
        ).status_code
        == 422
    )
