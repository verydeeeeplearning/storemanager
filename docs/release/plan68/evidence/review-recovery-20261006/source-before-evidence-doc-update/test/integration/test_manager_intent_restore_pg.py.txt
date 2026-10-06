"""Read-only accepted work restoration uses the actual original receipt.

One case uses actual normal intake/tick/confirm. Other cases reuse the signed native
publication fixture; they are contract evidence, not actual model or crash evidence.
"""

from datetime import datetime
from time import sleep

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.manager_intents import ManagerIntents
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess

from test.integration.test_manager_decisions_pg import decision_env as decision_env
from test.integration.test_manager_events_pg import event_env as event_env
from test.integration.test_manager_intent_acceptance_pg import _three_task_reviews
from test.integration.test_manager_intent_acceptance_pg import acceptance as acceptance
from test.integration.test_manager_intent_publication_pg import interpretation as interpretation
from test.integration.test_manager_intents_api_pg import headers, review
from test.integration.test_manager_intents_api_pg import intent_api as intent_api
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recheck_tick_e2e_pg import _api, accepted_case

pytestmark = [pytest.mark.integration, pytest.mark.security]


def oracle(admin):
    tables = (
        "manager_cases",
        "manager_case_events",
        "agent_action_decisions",
        "agent_action_heads",
        "agent_intent_commands",
        "agent_intent_drafts",
        "agent_accepted_intent_links",
        "agent_accepted_intent_snapshots",
        "agent_message_processing",
        "graph_runs",
        "approval_requests",
        "outbox",
        "notification_deliveries",
        "shifts",
        "agent_wakeup_commitments",
    )
    return {
        table: tuple(
            row["hash"]
            for row in admin.execute(
                f"SELECT md5(to_jsonb(r)::text) AS hash FROM {table} r ORDER BY hash"
            ).fetchall()
        )
        for table in tables
    }


def read_reviews(value, client=None, *, token="owner"):
    return (client or value["client"]).get(
        "/v1/manager/intents",
        params={"message_id": value["draft"].source_message_id},
        headers=headers(token=token),
    )


def confirm_one(value, key="synthetic:restore-original"):
    response = value["client"].post(
        "/v1/manager/intents/confirm",
        headers=headers(key=key),
        json={"items": [review(value)]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def fresh_client(value):
    service = ManagerIntents(
        value["intents"], value["accept"], PostgresManagerConversationAccess(value["app"])
    )
    return TestClient(
        create_app(
            product_identity_resolver=value["identities"].get, manager_intents_service=service
        )
    )


def test_normal_intake_fresh_app_restores_original_acceptance_without_a_command(
    env, start_worker, monkeypatch
):
    runner, gateway = start_worker()
    client, case_id = accepted_case(env, runner, monkeypatch)
    before = oracle(env["admin"])
    snapshot = (
        env["admin"]
        .execute(
            "SELECT snapshot_id,command_receipt_id,accepted_at,intent_id,draft_version "
            "FROM agent_accepted_intent_snapshots WHERE case_id=%s",
            (case_id,),
        )
        .fetchone()
    )
    fresh = _api(env, monkeypatch)
    for reader in (client, fresh, fresh):
        response = reader.get(
            "/v1/manager/intents",
            params={"message_id": env["message"].message_id},
            headers={"Authorization": "Bearer owner"},
        )
        assert response.status_code == 200, response.text
        [outcome] = response.json()["accepted_outcomes"]
        assert outcome["intent_state"] == "accepted" and outcome["status"] == "accepted"
        assert outcome["command_receipt_id"] == str(snapshot["command_receipt_id"])
        assert outcome["snapshot_id"] == str(snapshot["snapshot_id"])
        assert outcome["intent_id"] == str(snapshot["intent_id"])
        assert outcome["draft_version"] == snapshot["draft_version"]
        assert outcome["case_ids"] == [case_id] and outcome["responsibility_ids"] == []
        assert (
            datetime.fromisoformat(outcome["accepted_at"].replace("Z", "+00:00"))
            == snapshot["accepted_at"]
        )
        assert oracle(env["admin"]) == before


def test_alias_command_does_not_replace_original_read_receipt(intent_api):
    value = intent_api
    original = confirm_one(value)
    alias = confirm_one(value, key="synthetic:restore-alias")
    assert alias["command_receipt_id"] != original["command_receipt_id"]
    before = oracle(value["admin"])
    response = read_reviews(value, fresh_client(value))
    assert response.status_code == 200, response.text
    assert response.json()["accepted_outcomes"] == original["outcomes"]
    assert oracle(value["admin"]) == before


@pytest.mark.parametrize("change", ["revoked", "staff"])
def test_current_revoked_or_changed_membership_hides_restored_acceptance(intent_api, change):
    value = intent_api
    confirm_one(value)
    if change == "revoked":
        value["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
            (value["access"].tenant_id, value["access"].actor_id),
        )
    else:
        value["admin"].execute(
            "UPDATE tenant_memberships SET role='staff' WHERE tenant_id=%s AND user_id=%s",
            (value["access"].tenant_id, value["access"].actor_id),
        )
    before = oracle(value["admin"])
    response = read_reviews(value, fresh_client(value))
    assert response.status_code == 404, response.text
    assert "accepted_outcomes" not in response.json()
    assert oracle(value["admin"]) == before


def test_other_owner_cannot_read_original_private_acceptance(intent_api):
    value = intent_api
    confirm_one(value)
    before = oracle(value["admin"])
    response = read_reviews(value, fresh_client(value), token="other")
    assert response.status_code == 404, response.text
    assert "accepted_outcomes" not in response.json()
    assert oracle(value["admin"]) == before


def test_expired_operational_snapshot_is_not_restored_from_a_live_private_draft(intent_api):
    value = intent_api
    value["accept"]._retention_seconds = 2
    confirm_one(value)
    sleep(2.2)
    before = oracle(value["admin"])
    response = read_reviews(value, fresh_client(value))
    assert response.status_code == 200, response.text
    assert len(response.json()["items"]) == 1
    assert response.json()["accepted_outcomes"] == []
    assert (
        value["admin"].execute("SELECT count(*) n FROM agent_intent_commands").fetchone()["n"] == 1
    )
    assert oracle(value["admin"]) == before


def test_expired_private_conversation_is_not_reopened_by_accepted_snapshot(intent_api):
    value = intent_api
    confirm_one(value)
    value["admin"].execute(
        "UPDATE agent_conversations SET expires_at=statement_timestamp()-interval '1 millisecond' "
        "WHERE conversation_id=%s",
        (value["draft"].conversation_id,),
    )
    before = oracle(value["admin"])
    response = read_reviews(value, fresh_client(value))
    assert response.status_code == 404, response.text
    assert "accepted_outcomes" not in response.json()
    assert oracle(value["admin"]) == before


def test_mixed_accepted_open_dismissed_reviews_restore_only_the_actual_accepted_item(
    interpretation, monkeypatch
):
    value = interpretation
    reviews = _three_task_reviews(value)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STOREOS_APP_DSN", raising=False)
    monkeypatch.delenv("MANAGER_CONVERSATIONS_ENABLED", raising=False)
    value["identities"] = {
        "owner": ProductIdentity(value["access"].tenant_id, value["access"].actor_id, "owner")
    }
    value["client"] = fresh_client(value)
    original = confirm_one(value)
    third = reviews[2]
    dismissed = value["client"].post(
        "/v1/manager/intents/dismiss",
        headers=headers(key="synthetic:restore-dismiss"),
        json={
            "intent_id": third.intent_id,
            "draft_version": third.draft_version,
            "expected_version": third.expected_version,
            "preview_hash": third.preview_hash,
        },
    )
    assert dismissed.status_code == 200, dismissed.text
    before = oracle(value["admin"])
    response = read_reviews(value, fresh_client(value))
    assert response.status_code == 200, response.text
    assert [x["review_state"] for x in response.json()["items"]] == ["open", "open", "dismissed"]
    assert response.json()["accepted_outcomes"] == original["outcomes"]
    assert oracle(value["admin"]) == before


def test_restore_keeps_original_acceptance_when_the_selected_head_has_advanced(intent_api):
    # Reuse the existing signed native repository setup. Its producer is an explicit
    # synthetic fixture, not normal model/reassessment or external execution proof.
    from test.integration.test_manager_intent_acceptance_pg import (
        test_new_command_after_head_advances_preserves_acceptance_without_head_rollback,
    )

    value = intent_api
    test_new_command_after_head_advances_preserves_acceptance_without_head_rollback(value)
    snapshot = (
        value["admin"]
        .execute(
            "SELECT initial_decision_id,command_receipt_id,case_id "
            "FROM agent_accepted_intent_snapshots "
            "WHERE intent_id=%s AND draft_version=%s",
            (value["draft"].intent_id, value["draft"].version),
        )
        .fetchone()
    )
    head = (
        value["admin"]
        .execute(
            "SELECT decision_id,head_version FROM agent_action_heads WHERE subject_id=%s",
            (snapshot["case_id"],),
        )
        .fetchone()
    )
    assert head["head_version"] == 2
    command = (
        value["admin"]
        .execute(
            "SELECT response FROM agent_intent_commands WHERE command_receipt_id=%s",
            (snapshot["command_receipt_id"],),
        )
        .fetchone()["response"]
    )
    [original] = [
        item for item in command["outcomes"] if item["case_id"] == str(snapshot["case_id"])
    ]
    # initial_decision_id is the private draft producer, not the accepted Case action.
    assert original["decision_id"] != str(snapshot["initial_decision_id"])
    assert str(head["decision_id"]) != original["decision_id"]
    before = oracle(value["admin"])
    response = read_reviews(value, fresh_client(value))
    assert response.status_code == 200, response.text
    [outcome] = response.json()["accepted_outcomes"]
    assert outcome["command_receipt_id"] == str(snapshot["command_receipt_id"])
    assert outcome["acceptance_decision_id"] == original["decision_id"]
    assert outcome["acceptance_decision_id"] != str(head["decision_id"])
    assert oracle(value["admin"]) == before


def test_port_restores_the_original_accepted_case_decision_without_a_write(intent_api):
    value = intent_api
    original = confirm_one(value)
    now = value["admin"].execute("SELECT clock_timestamp() now").fetchone()["now"]
    items = value["intents"].review_drafts(
        value["draft"].source_message_id, value["access"], now=now
    )
    assert items is not None
    before = oracle(value["admin"])
    [restored] = value["accept"].accepted_reviews(items, value["access"])
    [outcome] = original["outcomes"]
    assert restored.command_receipt_id == original["command_receipt_id"]
    assert restored.outcome.decision_id == outcome["acceptance_decision_id"]
    assert restored.outcome.case_id == outcome["case_ids"][0]
    assert restored.outcome.snapshot_id == outcome["snapshot_id"]
    assert oracle(value["admin"]) == before
