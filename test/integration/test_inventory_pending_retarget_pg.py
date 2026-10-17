"""A second delay moves only assigned pending stock and preserves the physical root."""

from datetime import datetime, timedelta

import pytest
from src.infrastructure.persistence.wakeup_claim_repository import db_now

from test.integration.test_inventory_demands_pg import AUTH, demand_body
from test.integration.test_inventory_reallocations_pg import _seed as _seed
from test.integration.test_inventory_reallocations_pg import client as client
from test.integration.test_inventory_reallocations_pg import demand, prepare, transfer_body, url

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("quantity", [None, "2"])
def test_a_new_delay_can_move_an_assigned_pending_share_without_reopening_it(
    client, pg_admin, quantity
):
    original, proposal, physical, first = prepare(client)
    first_move = client.post(url(physical), headers=AUTH, json=transfer_body(first, "5"))
    assert first_move.status_code == 201, first_move.text
    child = first_move.json()["item"]["allocation_id"]
    first_before = demand(client, first)
    eta = datetime.fromisoformat(first_before["needed_until"]) + timedelta(days=1)
    with pg_admin.cursor() as cur:
        observed = db_now(cur)
    delayed = client.post(
        f"/v1/inventory/allocations/{physical}/delivery-promises",
        headers=AUTH,
        json={
            "expectedArrival": eta.isoformat(),
            "occurredAt": observed.isoformat(),
            "sourceRef": "synthetic:retarget-further-delay",
            "idempotencyKey": "retarget-further-delay",
        },
    )
    assert delayed.status_code == 201, delayed.text
    target = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={
            **demand_body(),
            "quantity": "5",
            "neededFrom": (eta - timedelta(hours=1)).isoformat(),
            "neededUntil": (eta + timedelta(hours=6)).isoformat(),
            "sourceRef": "synthetic:retarget-later-need",
        },
    )
    assert target.status_code == 201, target.text
    target_id = target.json()["item"]["demand_id"]
    payload = {**transfer_body(target_id, "5"), "idempotencyKey": "retarget-child-share"}
    if quantity is not None:
        payload["transferQuantity"] = quantity
    moved = client.post(url(child), headers=AUTH, json=payload)
    assert moved.status_code == 201, moved.text
    amount = int(quantity or "5")
    assert demand(client, original)["received_quantity"] == "2"
    assert demand(client, original)["allocations"][0]["released"] == "5"
    assert demand(client, first)["received_quantity"] == "0"
    assert demand(client, first)["allocations"][0]["pending_quantity"] == str(5 - amount)
    assert demand(client, target_id)["received_quantity"] == "0"
    assert demand(client, target_id)["confirmed_pending_quantity"] in ("0", "1")
    assert (
        sum(int(demand(client, d)["confirmed_pending_quantity"]) for d in (first, target_id)) == 1
    )
    assert moved.json()["item"]["source_allocation_id"] == physical
    assert (
        client.post(url(child), headers=AUTH, json=payload).json()["item"]["id"]
        == moved.json()["item"]["id"]
    )
