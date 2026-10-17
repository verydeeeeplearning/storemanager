"""정산 마감 설정은 매장 범위·권한을 지키며 과거 원장의 영업일을 바꾸지 않습니다."""

import pytest

from test.conftest import DB_STORE_A
from test.integration.test_settlement_ledger_pg import _expected, _headers, _post, _report
from test.integration.test_settlement_ledger_pg import ledger as ledger

pytestmark = pytest.mark.integration
PATH = "/v1/finance/settlement-settings"


def test_a_saved_cutoff_is_read_back_but_does_not_rewrite_existing_entries(ledger):
    client, _, _ = ledger
    _post(client, _expected())
    response = client.patch(
        PATH,
        headers=_headers(),
        json={"store_id": DB_STORE_A, "business_day_cutoff_hour": 5, "expected_cutoff_hour": 0},
    )
    assert response.status_code == 200, response.text
    assert (
        client.get(PATH, headers=_headers(), params={"store_id": DB_STORE_A}).json()[
            "business_day_cutoff_hour"
        ]
        == 5
    )
    assert _report(client).json()["lines"][0]["business_day_cutoff_hour"] == 0
    stale = client.patch(
        PATH,
        headers=_headers(),
        json={"store_id": DB_STORE_A, "business_day_cutoff_hour": 3, "expected_cutoff_hour": 0},
    )
    assert stale.status_code == 409


def test_an_omitted_cutoff_uses_the_store_setting_and_replays_its_original_snapshot(ledger):
    client, _, _ = ledger
    changed = client.patch(
        PATH,
        headers=_headers(),
        json={"store_id": DB_STORE_A, "business_day_cutoff_hour": 5, "expected_cutoff_hour": 0},
    )
    assert changed.status_code == 200
    body = _expected()
    first = _post(client, body)
    assert first.status_code == 201, first.text
    assert _report(client).json()["lines"][0]["business_day_cutoff_hour"] == 5
    changed = client.patch(
        PATH,
        headers=_headers(),
        json={"store_id": DB_STORE_A, "business_day_cutoff_hour": 3, "expected_cutoff_hour": 5},
    )
    assert changed.status_code == 200
    replay = _post(client, body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["entry_id"] == first.json()["entry_id"]
    assert _report(client).json()["lines"][0]["business_day_cutoff_hour"] == 5


@pytest.mark.parametrize("token", ["staff", "other", "auditor"])
def test_an_unauthorized_actor_cannot_change_cutoff(ledger, token):
    client, _, _ = ledger
    response = client.patch(
        PATH,
        headers=_headers(token),
        json={"store_id": DB_STORE_A, "business_day_cutoff_hour": 5, "expected_cutoff_hour": 0},
    )
    assert response.status_code == 403


@pytest.mark.parametrize("value", [-1, 12, True, "5"])
def test_cutoff_validation_rejects_non_hours(ledger, value):
    client, _, _ = ledger
    response = client.patch(
        PATH,
        headers=_headers(),
        json={"store_id": DB_STORE_A, "business_day_cutoff_hour": value, "expected_cutoff_hour": 0},
    )
    assert response.status_code == 422
