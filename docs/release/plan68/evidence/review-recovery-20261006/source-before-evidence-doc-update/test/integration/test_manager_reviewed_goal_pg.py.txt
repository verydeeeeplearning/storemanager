"""Reviewed operational goals are read without reopening private intake or writing work."""

from time import sleep

import pytest
from fastapi.testclient import TestClient
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService

from test.integration.test_manager_decisions_pg import decision_env as decision_env
from test.integration.test_manager_events_pg import event_env as event_env
from test.integration.test_manager_intent_acceptance_pg import acceptance as acceptance
from test.integration.test_manager_intent_publication_pg import interpretation as interpretation
from test.integration.test_manager_intent_restore_pg import confirm_one, oracle
from test.integration.test_manager_intents_api_pg import headers
from test.integration.test_manager_intents_api_pg import intent_api as intent_api
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recheck_tick_e2e_pg import accepted_case

pytestmark = [pytest.mark.integration, pytest.mark.security]


def case_client(value):
    return TestClient(
        create_app(
            product_identity_resolver=value["identities"].get,
            manager_service=PostgresManagerService(value["app"]),
        )
    )


def test_normal_intake_accepted_case_reads_the_reviewed_goal_without_writes(
    env, start_worker, monkeypatch
):
    runner, gateway = start_worker()
    client, case_id = accepted_case(env, runner, monkeypatch)
    snapshot = (
        env["admin"]
        .execute("SELECT payload FROM agent_accepted_intent_snapshots WHERE case_id=%s", (case_id,))
        .fetchone()["payload"]
    )
    before = oracle(env["admin"])
    stages = list(gateway.stages)
    for _ in range(2):
        response = client.get(f"/v1/manager/cases/{case_id}", headers=headers())
        assert response.status_code == 200, response.text
        assert response.json()["reviewed_goal"] == snapshot["reviewed_payload"]["work_summary"]
        assert response.json()["goal"] == f"accepted-intent:{snapshot['snapshot_id']}"
    assert gateway.stages == stages
    assert oracle(env["admin"]) == before


def test_goal_survives_private_expiry_without_reopening_private_review(intent_api):
    value = intent_api
    accepted = confirm_one(value)["outcomes"][0]
    value["admin"].execute(
        "UPDATE agent_conversations SET expires_at=statement_timestamp()-interval '1 millisecond' "
        "WHERE conversation_id=%s",
        (value["draft"].conversation_id,),
    )
    before = oracle(value["admin"])
    assert (
        value["client"]
        .get(
            "/v1/manager/intents",
            params={"message_id": value["draft"].source_message_id},
            headers=headers(),
        )
        .status_code
        == 404
    )
    response = case_client(value).get(
        f"/v1/manager/cases/{accepted['case_ids'][0]}", headers=headers()
    )
    assert response.status_code == 200, response.text
    assert response.json()["reviewed_goal"] == value["draft"].payload.work_summary
    assert oracle(value["admin"]) == before


def test_another_authorized_owner_gets_no_private_accepted_goal(intent_api):
    value = intent_api
    accepted = confirm_one(value)["outcomes"][0]
    before = oracle(value["admin"])
    response = case_client(value).get(
        f"/v1/manager/cases/{accepted['case_ids'][0]}", headers=headers(token="other")
    )
    assert response.status_code == 200, response.text
    assert response.json()["reviewed_goal"] is None
    assert value["draft"].payload.work_summary not in response.text
    assert oracle(value["admin"]) == before


@pytest.mark.parametrize("change", ["revoked", "staff"])
def test_current_membership_blocks_operational_goal_access(intent_api, change):
    value = intent_api
    accepted = confirm_one(value)["outcomes"][0]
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
    response = case_client(value).get(
        f"/v1/manager/cases/{accepted['case_ids'][0]}", headers=headers()
    )
    assert response.status_code == 403, response.text
    assert value["draft"].payload.work_summary not in response.text
    assert "reviewed_goal" not in response.json()
    assert oracle(value["admin"]) == before


def test_operational_expiry_omits_the_goal_without_refreshing_acceptance(intent_api):
    value = intent_api
    value["accept"]._retention_seconds = 2
    accepted = confirm_one(value)["outcomes"][0]
    sleep(2.2)
    before = oracle(value["admin"])
    response = case_client(value).get(
        f"/v1/manager/cases/{accepted['case_ids'][0]}", headers=headers()
    )
    assert response.status_code == 200, response.text
    assert response.json()["reviewed_goal"] is None
    assert value["draft"].payload.work_summary not in response.text
    assert oracle(value["admin"]) == before
