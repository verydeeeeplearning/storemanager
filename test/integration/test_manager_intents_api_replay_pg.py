"""PLAN68 Q02: confirm replay, revocation and key rebinding through the real intent API.

Kept apart from `test_manager_intents_api_pg.py` so that file can change independently;
the `intent_api` fixture and request helpers are reused from it.
"""

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.manager_intents import ManagerIntents
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_intent_repository import PostgresManagerIntentRepository

from test.integration.test_manager_decisions_pg import decision_env as decision_env
from test.integration.test_manager_events_pg import event_env as event_env
from test.integration.test_manager_intent_acceptance_pg import acceptance as acceptance
from test.integration.test_manager_intent_acceptance_pg import acceptance_repository
from test.integration.test_manager_intent_publication_pg import interpretation as interpretation
from test.integration.test_manager_intents_api_pg import BASE, headers, review
from test.integration.test_manager_intents_api_pg import intent_api as intent_api
from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration


def _count(value, table):
    """Superuser row-count oracle; the API under test runs on the app role."""
    return value["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"]


def _confirm(client, value, *, items=None, key="synthetic:api-confirm"):
    return client.post(
        f"{BASE}/confirm", headers=headers(key=key), json={"items": items or [review(value)]}
    )


def test_revocation_after_review_blocks_api_confirm(intent_api):
    value, client = intent_api, intent_api["client"]
    assert client.get(f"{BASE}/{value['draft'].intent_id}", headers=headers()).status_code == 200
    value["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (value["access"].tenant_id, value["access"].actor_id),
    )
    response = _confirm(client, value)
    assert response.status_code == 404
    assert response.json()["detail"] == "intent_not_found"
    assert _count(value, "agent_accepted_intent_snapshots") == 0
    assert _count(value, "agent_intent_commands") == 0


def test_confirm_replay_from_a_recreated_app_returns_original_case(intent_api):
    value = intent_api
    before = _count(value, "manager_cases")
    first = _confirm(value["client"], value)
    assert first.status_code == 200, first.text
    # A new process: fresh repositories, service and app over the same database.
    intents = PostgresManagerIntentRepository(value["processing"], value["intents"]._decisions)
    value["intents"] = intents
    acceptance_repository(value)
    service = ManagerIntents(
        intents, value["accept"], PostgresManagerConversationAccess(value["app"])
    )
    recreated = TestClient(
        create_app(
            product_identity_resolver=value["identities"].get, manager_intents_service=service
        )
    )
    replay = _confirm(recreated, value)
    assert replay.status_code == 200, replay.text
    assert replay.json() == first.json()
    assert replay.json()["outcomes"][0]["case_ids"] == first.json()["outcomes"][0]["case_ids"]
    assert _count(value, "manager_cases") == before + 1
    assert _count(value, "agent_accepted_intent_snapshots") == 1


def test_confirm_key_reused_with_different_items_is_conflict(intent_api):
    value, client = intent_api, intent_api["client"]
    first = _confirm(client, value)
    assert first.status_code == 200, first.text
    for change in ({"preview_hash": "f" * 64}, {"resolved_target_refs": []}):
        rebound = _confirm(client, value, items=[{**review(value), **change}])
        assert rebound.status_code == 409, (change, rebound.text)
        assert rebound.json()["detail"] == "manager_intent_conflict"
    assert _count(value, "agent_accepted_intent_snapshots") == 1
    assert _count(value, "agent_intent_commands") == 1
