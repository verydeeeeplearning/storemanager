"""Legacy F02 author order must survive create -> history -> session pin."""

from __future__ import annotations

from datetime import timedelta

import pytest

from test.conftest import DB_STORE_A
from test.integration.test_operation_session_declaration_pg import NOW, auth
from test.integration.test_operation_session_declaration_pg import hq_sessions as hq_sessions

pytestmark = pytest.mark.integration


def test_legacy_author_order_survives_history_and_session_digest(hq_sessions):
    client, _ = hq_sessions
    items = [
        {
            "itemId": item_id,
            "label": item_id,
            "requiredRole": "staff",
            "dueOffsetMinutes": 0,
            "severityOnMiss": "warning",
            "evidenceRule": {"allowedKinds": ["check"], "minimumCount": 1},
            "privacyClass": "internal",
        }
        for item_id in ("z-start", "a-finish")
    ]
    created = client.post(
        "/v1/operations/templates",
        headers=auth(),
        json={
            "storeId": DB_STORE_A,
            "operationKind": "open",
            "effectiveFrom": NOW.isoformat(),
            "timezone": "Asia/Seoul",
            "calendarRule": "business-day",
            "items": items,
        },
    )
    assert created.status_code == 201, created.text
    expected = created.json()["data"]
    history = client.get(
        "/v1/operations/templates/open/versions", headers=auth(), params={"storeId": DB_STORE_A}
    )
    assert history.status_code == 200, history.text
    saved = history.json()["data"]["versions"][0]
    assert saved["contentSha256"] == expected["contentSha256"]
    assert [i["itemId"] for i in saved["items"]] == ["z-start", "a-finish"]
    session = client.post(
        "/v1/operations/sessions",
        headers=auth(),
        json={
            "storeId": DB_STORE_A,
            "operationKind": "open",
            "businessDate": NOW.date().isoformat(),
            "templateVersion": 1,
            "dueAt": (NOW + timedelta(hours=1)).isoformat(),
            "assignments": [{"itemId": i["itemId"], "assigneeId": "staff-a"} for i in items],
        },
    )
    assert session.status_code == 201, session.text
    data = session.json()["data"]
    assert data["templateSha256"] == expected["contentSha256"]
    assert [i["itemId"] for i in data["declaration"]["items"]] == ["z-start", "a-finish"]
