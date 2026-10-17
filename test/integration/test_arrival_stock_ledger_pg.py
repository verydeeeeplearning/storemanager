"""R3-B: one receipt advances order, stock and Case in the same transaction."""

from datetime import UTC, datetime, timedelta

import pytest

from test.conftest import DB_STORE_A
from test.integration.test_f07_order_record_integrity_pg import _attest, _prepare_proposal
from test.integration.test_f07_order_record_integrity_pg import _seed as _seed
from test.integration.test_f07_order_record_integrity_pg import client as client
from test.integration.test_inventory_movements_pg import count_body

pytestmark = pytest.mark.integration
AUTH = {"Authorization": "Bearer owner-a"}


def test_fractional_arrival_is_stock_once_and_removed_from_inbound(client, pg_admin):
    proposal = _prepare_proposal(client, tag="fraction-arrival", quantity=12)
    assert _attest(client, proposal, key="fraction-order").status_code == 201
    now = datetime.now(UTC)
    count = count_body(
        "before-arrival",
        4,
        observedAt=(now - timedelta(minutes=10)).isoformat(),
        snapshotBasis="physical_count",
        expectedLedgerRevision=0,
    )
    assert client.post("/v1/inventory/snapshots", headers=AUTH, json=count).status_code == 201
    body = {
        "proposalVersion": 2,
        "arrivedAt": (now - timedelta(minutes=5)).isoformat(),
        "eventType": "partial",
        "evidenceRef": "manual:fraction-receipt",
        "receivedLines": [{"sku": "beans", "unit": "kg", "quantity": "1.000000001"}],
        "idempotencyKey": "fraction-receipt:1",
    }
    first = client.post(f"/v1/order-proposals/{proposal}/arrival-events", headers=AUTH, json=body)
    assert first.status_code == 201, first.text
    replay = client.post(f"/v1/order-proposals/{proposal}/arrival-events", headers=AUTH, json=body)
    assert replay.json() == first.json()
    current = client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A})
    assert current.status_code == 200, current.text
    item = current.json()["items"][0]
    assert item["available_quantity"] == "5.000000001"
    assert item["formula_inputs"]["confirmed_inbound"] == "10.999999999"
    assert current.json()["ledger_revision"] == 1
    movement = pg_admin.execute("SELECT * FROM inventory_movements").fetchall()
    assert len(movement) == 1
    assert (
        movement[0]["source_ref"]
        == f"state:order_arrival_events:{first.json()['item']['event_id']}"
    )


def test_arrival_stock_rolls_back_when_case_projection_fails(client, pg_admin, monkeypatch):
    proposal = _prepare_proposal(client, tag="atomic-stock", quantity=12)
    assert _attest(client, proposal, key="atomic-stock-order").status_code == 201
    from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic projection failure")

    monkeypatch.setattr(PostgresFeatureCaseProjector, "transition_in_transaction", fail)
    body = {
        "proposalVersion": 2,
        "arrivedAt": datetime.now(UTC).isoformat(),
        "eventType": "partial",
        "evidenceRef": "manual:atomic-receipt",
        "receivedLines": [{"sku": "beans", "unit": "kg", "quantity": 1}],
        "idempotencyKey": "atomic-receipt:1",
    }
    with pytest.raises(RuntimeError, match="synthetic projection"):
        client.post(f"/v1/order-proposals/{proposal}/arrival-events", headers=AUTH, json=body)
    assert pg_admin.execute("SELECT count(*) FROM order_arrival_events").fetchone()["count"] == 0
    assert pg_admin.execute("SELECT count(*) FROM inventory_movements").fetchone()["count"] == 0
    assert pg_admin.execute("SELECT count(*) FROM inventory_stock_heads").fetchone()["count"] == 0
