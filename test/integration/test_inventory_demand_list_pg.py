"""Public demand previews bound hydration work and retain exact item lookup."""

from unittest.mock import patch

import pytest
from src.infrastructure.persistence import inventory_demands

from test.conftest import DB_STORE_A
from test.integration.test_inventory_demands_pg import AUTH, demand_body
from test.integration.test_inventory_demands_pg import _seed as _seed
from test.integration.test_inventory_demands_pg import client as client

pytestmark = pytest.mark.integration


def test_public_limit_and_exact_sku_filter_apply_before_loading_complete_demand_rows(client):
    ids = []
    for number in range(5):
        response = client.post(
            "/v1/inventory/demands",
            headers=AUTH,
            json={
                **demand_body(),
                "sku": "older-beans" if number < 3 else "newer-milk",
                "sourceRef": f"synthetic:bounded-demand:{number}",
            },
        )
        assert response.status_code == 201, response.text
        ids.append(response.json()["item"]["demand_id"])
    full = client.get("/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}).json()
    with patch.object(inventory_demands, "load", wraps=inventory_demands.load) as hydrate:
        first = client.get(
            "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A, "limit": 2}
        )
        assert first.status_code == 200, first.text
        assert len(first.json()["items"]) == hydrate.call_count == 2
    assert first.json()["truncated"] is True
    assert first.json()["items"] == full["items"][:2]
    with patch.object(inventory_demands, "load", wraps=inventory_demands.load) as hydrate:
        filtered = client.get(
            "/v1/inventory/demands",
            headers=AUTH,
            params={"store_id": DB_STORE_A, "limit": 2, "sku": "older-beans"},
        )
        assert filtered.status_code == 200, filtered.text
        assert len(filtered.json()["items"]) == hydrate.call_count == 2
    assert filtered.json()["truncated"] is True
    assert [i["demand_id"] for i in filtered.json()["items"]] == list(reversed(ids[:3]))[:2]
    complete = client.get(
        "/v1/inventory/demands",
        headers=AUTH,
        params={"store_id": DB_STORE_A, "limit": 20, "sku": "older-beans"},
    ).json()
    assert complete["truncated"] is False and len(complete["items"]) == 3
    assert filtered.json()["items"] == complete["items"][:2]


@pytest.mark.parametrize("query", [{"limit": 0}, {"limit": 101}, {"sku": " "}, {"sku": "a" * 201}])
def test_public_demand_preview_rejects_invalid_bounds_and_item_selectors(client, query):
    response = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A, **query}
    )
    assert response.status_code == 422, response.text
