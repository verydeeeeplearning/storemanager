"""Native public Case hides private goals while exact reviewed metadata remains acceptor scoped."""

import json
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.autonomous_manager_intents import AutonomousManagerIntents
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.errors import PermissionDenied
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration
PRIVATE_TITLE = "private 목표 제목: 가족 대출 정리"
PRIVATE_SUMMARY = "private 업무 설명: 가족 관계 서류를 확인합니다"
PRIVATE_CONDITIONS = (
    "private 완료 조건: 점주에게 서류 확인",
    "private 완료 조건: 점주가 직접 확인",
)


def _client(value):
    repository, _, env, _, _ = value
    service = AutonomousManagerIntents(repository, PostgresManagerConversationAccess(env["app"]))
    tokens = {
        name: ProductIdentity(access.tenant_id, access.actor_id, access.role)
        for name, access in (("owner", env["access"]), ("other", env["other"]))
    }
    return TestClient(
        create_app(
            product_identity_resolver=tokens.get,
            manager_intents_service=service,
            manager_service=PostgresManagerService(env["app"]),
        )
    )


def _headers(token="owner"):
    return {"Authorization": f"Bearer {token}"}


def _proposal(value):
    return propose(
        value,
        title=PRIVATE_TITLE,
        items=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.TASK,
                "F06",
                PRIVATE_SUMMARY,
                completion_conditions=PRIVATE_CONDITIONS,
            ),
        ),
    )


@pytest.mark.parametrize("legacy_public_title", [False, True])
def test_public_same_store_other_manager_never_receives_private_native_summary(
    proposed_env, monkeypatch, legacy_public_title
):
    repository, _, env, _, _ = proposed_env
    proposal = _proposal(proposed_env)
    if legacy_public_title:
        # Simulate an already-stored native Case from before the privacy repair,
        # using the same canonical writer and DB guards without modifying a row.
        from src.infrastructure.persistence import autonomous_manager_intents as module

        original = module.open_manager_case

        def old_writer(**kwargs):
            return original(**{**kwargs, "title": PRIVATE_SUMMARY})

        monkeypatch.setattr(module, "open_manager_case", old_writer)
    receipt = repository.confirm(reviews(proposal), env["access"], idempotency_key="private-accept")
    case_id = receipt.outcomes[0].case_id
    stored = (
        env["admin"]
        .execute("SELECT title FROM manager_cases WHERE case_id=%s", (case_id,))
        .fetchone()
    )
    assert stored["title"] == (PRIVATE_SUMMARY if legacy_public_title else "맡긴 업무")
    api = _client(proposed_env)
    for path in ("/v1/manager/cases", f"/v1/manager/cases/{case_id}"):
        public = api.get(path, headers=_headers("other"))
        assert public.status_code == 200, public.text
        body = public.json()
        encoded = json.dumps(body, ensure_ascii=False)
        assert "맡긴 업무" in encoded
        assert all(
            secret not in encoded
            for secret in (PRIVATE_TITLE, PRIVATE_SUMMARY, *PRIVATE_CONDITIONS)
        )
    original = api.get(f"/v1/manager/cases/{case_id}", headers=_headers())
    assert original.status_code == 200, original.text
    assert original.json()["reviewed_goal"] == PRIVATE_SUMMARY
    assert original.json()["summary"] == "맡긴 업무"


def test_exact_private_goal_title_and_conditions_are_read_without_rewriting_review_hash(
    proposed_env,
):
    repository, _, env, _, _ = proposed_env
    proposal = _proposal(proposed_env)
    draft = proposal.drafts[0]
    original_hash = intent_preview_hash(draft)
    api = _client(proposed_env)
    for accepted in (False, True):
        if accepted:
            repository.confirm(reviews(proposal), env["access"], idempotency_key="private-accept")
        for path in (
            f"/v1/manager/intents/{draft.intent_id}",
            f"/v1/manager/intents?message_id={env['message'].message_id}",
        ):
            response = api.get(path, headers=_headers())
            assert response.status_code == 200, response.text
            body = response.json()
            item = body["items"][0] if "items" in body else body
            assert item["goal_title"] == PRIVATE_TITLE
            assert item["declared_completion_conditions"] == list(PRIVATE_CONDITIONS)
            assert item["preview_hash"] == original_hash
            assert item["work_summary"] == PRIVATE_SUMMARY
        assert (
            api.get(f"/v1/manager/intents/{draft.intent_id}", headers=_headers("other")).status_code
            == 404
        )
    assert (
        intent_preview_hash(repository.get(draft.intent_id, env["access"], now=datetime.now(UTC)))
        == original_hash
    )


@pytest.mark.security
@pytest.mark.parametrize("change", ["other_owner", "revoked", "expired"])
def test_native_review_metadata_rechecks_private_owner_membership_and_ttl(proposed_env, change):
    repository, _, env, _, _ = proposed_env
    proposal = _proposal(proposed_env)
    access = env["access"]
    if change == "other_owner":
        access = env["other"]
    elif change == "revoked":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (access.actor_id,)
        )
    else:
        env["admin"].execute(
            "UPDATE agent_conversation_contents SET expires_at=created_at+interval '1 millisecond'"
        )
        assert (
            env["admin"]
            .execute(
                "SELECT bool_and(expires_at<=clock_timestamp()) expired "
                "FROM agent_conversation_contents"
            )
            .fetchone()["expired"]
        )
    with pytest.raises(PermissionDenied):
        repository.review_details(proposal.drafts, access, now=datetime.now(UTC))
