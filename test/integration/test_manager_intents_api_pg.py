"""Actual authenticated API -> current private scope -> human confirm -> PostgreSQL Case."""

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.manager_intents import ManagerIntents
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import intent_preview_hash
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess

from test.integration.test_manager_decisions_pg import decision_env as decision_env
from test.integration.test_manager_events_pg import event_env as event_env
from test.integration.test_manager_intent_acceptance_pg import acceptance as acceptance
from test.integration.test_manager_intent_publication_pg import interpretation as interpretation
from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration
BASE = "/v1/manager/intents"


@pytest.fixture
def intent_api(acceptance, monkeypatch):
    value = acceptance
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STOREOS_APP_DSN", raising=False)
    monkeypatch.delenv("MANAGER_CONVERSATIONS_ENABLED", raising=False)
    identities = {
        "owner": ProductIdentity(value["access"].tenant_id, value["access"].actor_id, "owner"),
        "other": ProductIdentity(
            value["access"].tenant_id,
            value["decision_env"]["actors"]["owner"].principal_id,
            "owner",
        ),
    }
    service = ManagerIntents(
        value["intents"], value["accept"], PostgresManagerConversationAccess(value["app"])
    )
    value["client"] = TestClient(
        create_app(product_identity_resolver=identities.get, manager_intents_service=service)
    )
    value["identities"] = identities
    return value


def headers(*, token="owner", key="synthetic:api-confirm"):
    return {"Authorization": f"Bearer {token}", "Idempotency-Key": key}


def review(value):
    draft = value["draft"]
    return dict(
        intent_id=draft.intent_id,
        draft_version=draft.version,
        expected_version=draft.version,
        preview_hash=intent_preview_hash(draft),
        resolved_target_refs=list(draft.payload.target_refs),
    )


def test_api_get_and_confirm_create_original_receipt_and_real_case(intent_api):
    value, client = intent_api, intent_api["client"]
    draft = client.get(f"{BASE}/{value['draft'].intent_id}", headers=headers())
    assert draft.status_code == 200, draft.text
    assert draft.json()["intent_state"] == "draft"
    assert draft.json()["preview_hash"] == intent_preview_hash(value["draft"])
    assert draft.json()["work_summary"] == value["draft"].payload.work_summary
    assert "objective_ref" not in draft.json() and "tool_arguments" not in draft.json()
    body = {"items": [review(value)]}
    first = client.post(f"{BASE}/confirm", headers=headers(), json=body)
    assert first.status_code == 200, first.text
    replay = client.post(f"{BASE}/confirm", headers=headers(), json=body)
    assert replay.json() == first.json()
    item = first.json()["outcomes"][0]
    assert item["status"] == "accepted" and item["intent_state"] == "accepted"
    assert item["command_receipt_id"] == first.json()["command_receipt_id"]
    assert len(item["case_ids"]) == 1 and item["responsibility_ids"] == []
    assert (
        value["admin"]
        .execute("SELECT 1 FROM manager_cases WHERE case_id=%s", (item["case_ids"][0],))
        .fetchone()
    )
    assert (
        value["admin"]
        .execute("SELECT count(*) n FROM agent_accepted_intent_snapshots")
        .fetchone()["n"]
        == 1
    )


def test_single_intent_confirm_uses_same_canonical_command(intent_api):
    value = intent_api
    body = review(value)
    body.pop("intent_id")
    response = value["client"].post(
        f"{BASE}/{value['draft'].intent_id}/confirm", headers=headers(), json=body
    )
    assert response.status_code == 200, response.text
    assert response.json()["outcomes"][0]["intent_state"] == "accepted"


def test_other_owner_cannot_read_or_confirm_private_intent(intent_api):
    value, client = intent_api, intent_api["client"]
    assert (
        client.get(f"{BASE}/{value['draft'].intent_id}", headers=headers(token="other")).status_code
        == 404
    )
    response = client.post(
        f"{BASE}/confirm", headers=headers(token="other"), json={"items": [review(value)]}
    )
    assert response.status_code == 404
    assert (
        value["admin"]
        .execute("SELECT count(*) n FROM agent_accepted_intent_snapshots")
        .fetchone()["n"]
        == 0
    )


def test_stale_review_does_not_claim_accepted_work(intent_api):
    value = intent_api
    body = review(value)
    body["preview_hash"] = "f" * 64
    response = value["client"].post(f"{BASE}/confirm", headers=headers(), json={"items": [body]})
    assert response.status_code == 200, response.text
    item = response.json()["outcomes"][0]
    assert item["status"] == "needs_review" and item["intent_state"] == "draft"
    assert item["case_ids"] == [] and item["command_receipt_id"] is None


def test_request_cannot_supply_actor_or_omit_command_key(intent_api):
    value = intent_api
    body = {"items": [review(value)], "actor_id": str(value["access"].actor_id)}
    assert value["client"].post(f"{BASE}/confirm", headers=headers(), json=body).status_code == 422
    assert (
        value["client"]
        .post(
            f"{BASE}/confirm",
            headers={"Authorization": "Bearer owner"},
            json={"items": [review(value)]},
        )
        .status_code
        == 422
    )
    assert value["client"].get(f"{BASE}/{value['draft'].intent_id}").status_code == 401


def test_unconfigured_app_fails_closed_after_authentication(intent_api):
    value = intent_api
    client = TestClient(create_app(product_identity_resolver=value["identities"].get))
    response = client.get(f"{BASE}/{value['draft'].intent_id}", headers=headers())
    assert response.status_code == 503


def test_review_screen_restores_every_draft_of_a_source_message(intent_api):
    """PLAN_68B U04: 다시 열어도 같은 메시지의 초안 전체를 복원한다."""
    draft = intent_api["draft"]
    client = intent_api["client"]
    response = client.get(BASE, params={"message_id": draft.source_message_id}, headers=headers())
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    items = response.json()["items"]
    assert draft.intent_id in [item["intent_id"] for item in items]
    assert {item["source_message_id"] for item in items} == {draft.source_message_id}

    # Another owner sees neither the drafts nor whether the message exists.
    other = client.get(
        BASE, params={"message_id": draft.source_message_id}, headers=headers(token="other")
    )
    assert other.status_code == 404
    missing = client.get(
        BASE, params={"message_id": "00000000-0000-4000-8000-000000000999"}, headers=headers()
    )
    assert missing.status_code == 404
    assert client.get(BASE, headers=headers()).status_code == 422


def dismissal(value):
    body = review(value)
    body.pop("resolved_target_refs")
    return body


def test_api_dismiss_then_list_restores_the_dismissed_state(intent_api):
    value, client = intent_api, intent_api["client"]
    message = value["draft"].source_message_id
    before = client.get(BASE, params={"message_id": message}, headers=headers())
    assert [i["review_state"] for i in before.json()["items"]] == ["open"]
    key = "synthetic:api-dismiss"
    first = client.post(f"{BASE}/dismiss", headers=headers(key=key), json=dismissal(value))
    assert first.status_code == 200, first.text
    assert first.json()["review_state"] == "dismissed"
    replay = client.post(f"{BASE}/dismiss", headers=headers(key=key), json=dismissal(value))
    assert replay.json() == first.json()
    after = client.get(BASE, params={"message_id": message}, headers=headers()).json()["items"]
    assert [(i["review_state"], i["dismissed_at"]) for i in after] == [
        ("dismissed", first.json()["dismissed_at"])
    ]


def test_api_confirm_after_dismiss_reports_dismissed_without_case(intent_api):
    value, client = intent_api, intent_api["client"]
    dismissed = client.post(
        f"{BASE}/dismiss", headers=headers(key="synthetic:api-dismiss"), json=dismissal(value)
    )
    assert dismissed.status_code == 200, dismissed.text
    confirmed = client.post(f"{BASE}/confirm", headers=headers(), json={"items": [review(value)]})
    assert confirmed.status_code == 200, confirmed.text
    (item,) = confirmed.json()["outcomes"]
    assert (item["status"], item["reason_code"], item["case_ids"]) == (
        "needs_review",
        "intent_dismissed",
        [],
    )


def test_api_other_owner_dismiss_is_not_found_and_changes_nothing(intent_api):
    value, client = intent_api, intent_api["client"]
    response = client.post(
        f"{BASE}/dismiss",
        headers=headers(token="other", key="synthetic:api-dismiss"),
        json=dismissal(value),
    )
    assert (response.status_code, response.json()["detail"]) == (404, "intent_not_found")
    rows = value["admin"].execute("SELECT count(*) n FROM agent_intent_dismissals").fetchone()
    assert rows["n"] == 0


def test_api_dismiss_after_accept_is_a_conflict(intent_api):
    value, client = intent_api, intent_api["client"]
    accepted = client.post(f"{BASE}/confirm", headers=headers(), json={"items": [review(value)]})
    assert accepted.json()["outcomes"][0]["status"] == "accepted"
    response = client.post(
        f"{BASE}/dismiss", headers=headers(key="synthetic:api-dismiss"), json=dismissal(value)
    )
    assert (response.status_code, response.json()["detail"]) == (409, "manager_intent_conflict")
