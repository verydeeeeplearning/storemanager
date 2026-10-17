"""검토된 운영 목표는 비공개 접수를 다시 열거나 업무를 쓰지 않고 읽습니다."""

from time import sleep

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.autonomous_manager_intents import AutonomousManagerIntents
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = [pytest.mark.integration, pytest.mark.security]

# 목표를 읽는 route가 쓰면 안 되는 표다. 표 이름은 시험이 소유한 상수 식별자다.
_READ_ONLY_TABLES = (
    "manager_cases",
    "manager_case_events",
    "manager_goals",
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


def oracle(admin):
    assert_decision_ledger_absent(admin)
    return {
        table: tuple(
            row["hash"]
            for row in admin.execute(
                f"SELECT md5(to_jsonb(r)::text) AS hash FROM {table} r ORDER BY hash"
            ).fetchall()
        )
        for table in _READ_ONLY_TABLES
    }


def headers(token="owner"):
    return {"Authorization": f"Bearer {token}"}


def client(value):
    repository, _, env, _, _ = value
    tokens = {
        name: ProductIdentity(access.tenant_id, access.actor_id, access.role)
        for name, access in (("owner", env["access"]), ("other", env["other"]))
    }
    return TestClient(
        create_app(
            product_identity_resolver=tokens.get,
            manager_intents_service=AutonomousManagerIntents(
                repository, PostgresManagerConversationAccess(env["app"])
            ),
            manager_service=PostgresManagerService(env["app"]),
        )
    )


def accept(value, key="synthetic:reviewed-goal"):
    repository, _, env, _, _ = value
    proposal = propose(value, title="이번 지원사업 준비")
    receipt = repository.confirm(reviews(proposal), env["access"], idempotency_key=key)
    return proposal.drafts[0], receipt.outcomes[0].case_id


def test_goal_survives_private_expiry_without_reopening_private_review(proposed_env):
    env = proposed_env[2]
    draft, case_id = accept(proposed_env)
    api = client(proposed_env)
    env["admin"].execute(
        "UPDATE agent_conversations SET expires_at=statement_timestamp()-interval '1 millisecond' "
        "WHERE conversation_id=%s",
        (draft.conversation_id,),
    )
    env["admin"].execute(
        "UPDATE agent_conversation_contents SET expires_at=created_at+interval '1 millisecond'"
    )
    before = oracle(env["admin"])
    private = api.get(
        "/v1/manager/intents", params={"message_id": draft.source_message_id}, headers=headers()
    )
    assert private.status_code == 404
    response = api.get(f"/v1/manager/cases/{case_id}", headers=headers())
    assert response.status_code == 200, response.text
    assert response.json()["reviewed_goal"] == draft.payload.work_summary
    assert oracle(env["admin"]) == before


def test_another_authorized_owner_gets_no_private_accepted_goal(proposed_env):
    env = proposed_env[2]
    draft, case_id = accept(proposed_env)
    before = oracle(env["admin"])
    response = client(proposed_env).get(f"/v1/manager/cases/{case_id}", headers=headers("other"))
    assert response.status_code == 200, response.text
    assert response.json()["reviewed_goal"] is None
    assert draft.payload.work_summary not in response.text
    assert oracle(env["admin"]) == before


@pytest.mark.parametrize("change", ["revoked", "staff"])
def test_current_membership_blocks_operational_goal_access(proposed_env, change):
    env = proposed_env[2]
    draft, case_id = accept(proposed_env)
    if change == "revoked":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
            (env["access"].tenant_id, env["access"].actor_id),
        )
    else:
        env["admin"].execute(
            "UPDATE tenant_memberships SET role='staff' WHERE tenant_id=%s AND user_id=%s",
            (env["access"].tenant_id, env["access"].actor_id),
        )
    before = oracle(env["admin"])
    response = client(proposed_env).get(f"/v1/manager/cases/{case_id}", headers=headers())
    assert response.status_code == 403, response.text
    assert draft.payload.work_summary not in response.text
    assert "reviewed_goal" not in response.json()
    assert oracle(env["admin"]) == before


def test_operational_expiry_omits_the_goal_without_refreshing_acceptance(proposed_env):
    repository, _, env, _, _ = proposed_env
    repository._retention_seconds = 2
    draft, case_id = accept(proposed_env)
    sleep(2.2)
    before = oracle(env["admin"])
    response = client(proposed_env).get(f"/v1/manager/cases/{case_id}", headers=headers())
    assert response.status_code == 200, response.text
    assert response.json()["reviewed_goal"] is None
    assert draft.payload.work_summary not in response.text
    assert oracle(env["admin"]) == before
