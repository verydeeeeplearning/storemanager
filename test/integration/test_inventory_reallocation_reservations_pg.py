"""Future demand's received allocation must also hold its physical stock."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from psycopg.errors import CheckViolation
from src.infrastructure.persistence import inventory_pending_reallocations as journal

from test.conftest import DB_STORE_A
from test.integration.test_inventory_demands_pg import AUTH, arrival_body, demand_body
from test.integration.test_inventory_reallocations_pg import _seed as _seed
from test.integration.test_inventory_reallocations_pg import client as client
from test.integration.test_inventory_reallocations_pg import prepare, transfer_body, url

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("forgery", ["quantity", "unit", "expiry", "purpose"])
def test_future_receipt_requires_its_own_exact_physical_reservation(client, forgery):
    _, proposal, allocation, target = prepare(client)
    moved = client.post(url(allocation), headers=AUTH, json=transfer_body(target))
    assert moved.status_code == 201, moved.text
    actual_create = journal.create_reservation

    def corrupt(*args, **kwargs):
        if forgery == "quantity":
            kwargs["quantity"] = Decimal(1)
        elif forgery == "unit":
            kwargs["unit"] = "g"
        elif forgery == "expiry":
            kwargs["expires_at"] += timedelta(hours=1)
        else:
            kwargs["source_ref"] = "synthetic:unrelated-physical-hold"
        return actual_create(*args, **kwargs)

    with patch.object(journal, "create_reservation", side_effect=corrupt):
        with pytest.raises(CheckViolation, match="exact live physical reservation"):
            client.post(
                f"/v1/order-proposals/{proposal}/arrival-events",
                headers=AUTH,
                json=arrival_body(f"wrong-reservation-{forgery}"),
            )
    stock = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert stock["known_on_hand_quantity"] == "2" and stock["reserved_quantity"] == "0"


def test_reallocated_receipt_is_reserved_once_until_the_target_deadline(client):
    _, proposal, allocation, target = prepare(client)
    moved = client.post(url(allocation), headers=AUTH, json=transfer_body(target))
    assert moved.status_code == 201, moved.text
    receipt = arrival_body("reserved-future")
    for _ in range(2):
        saved = client.post(
            f"/v1/order-proposals/{proposal}/arrival-events", headers=AUTH, json=receipt
        )
        assert saved.status_code == 201, saved.text
    stock = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert stock["known_on_hand_quantity"] == "4"
    assert stock["reserved_quantity"] == "2"
    assert stock["available_quantity"] == "2"
    assert stock["reservation_count"] == 1


def test_reallocation_cannot_promise_a_physical_hold_beyond_the_existing_fourteen_day_limit(client):
    _, _, allocation, _ = prepare(client)
    future = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={
            **demand_body(),
            "quantity": "7",
            "sourceRef": "synthetic:outside-reservation-window",
            "neededFrom": (datetime.now(UTC) + timedelta(days=20)).isoformat(),
            "neededUntil": (datetime.now(UTC) + timedelta(days=21)).isoformat(),
        },
    )
    assert future.status_code == 201, future.text
    denied = client.post(
        url(allocation), headers=AUTH, json=transfer_body(future.json()["item"]["demand_id"])
    )
    assert denied.status_code == 409, denied.text
