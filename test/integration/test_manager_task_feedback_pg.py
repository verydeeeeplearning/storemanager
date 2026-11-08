"""Real native tool and durable Case wait/reply boundaries; no model/provider calls."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.errors import InsufficientPrivilege
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.application.use_cases.manager_conversations import ManagerConversations
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation_draft import (
    ConversationReplyTarget,
    PendingConversationReply,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.services.conversation_cursor import (
    ConversationActivityCursor,
    ConversationCursorCodec,
)
from src.infrastructure.api.manager_conversations import create_manager_conversations_router
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.conversation_repository import (
    PostgresManagerConversationRepository,
)
from src.infrastructure.persistence.manager_agent_case_notes import PostgresManagerAgentCaseNotes
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_conversation_drafts import (
    PostgresManagerConversationDrafts,
)
from src.infrastructure.persistence.manager_interaction import PostgresManagerInteraction
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_followups_pg import native_task_env as native_task_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def request_feedback(value):
    access, store = value["env"]["access"], value["context"].identity.store_id
    settings = PostgresManagerInteraction(value["env"]["app"])
    selected = settings.change(
        access,
        store_id=store,
        case_id=value["case_id"],
        mode="collaborative",
        expected_version=0,
        idempotency_key="select-collab",
    )
    result = value["tools"].record_result(
        value["context"], value["case_id"], "실제 마진을 확인했습니다.", "artifact-one"
    )
    artifact = next(
        ref
        for ref in reversed(result.evidence_refs)
        if ref.startswith("manager-agent-case-result:")
    )
    case = value["tools"].ask_owner(
        value["context"],
        value["case_id"],
        "이 결과에서 더 살펴볼 부분이 있나요?",
        "feedback-one",
        question_purpose="feedback",
        artifact_ref=artifact,
        expected_interaction_version=selected.version,
    )
    value["env"]["admin"].execute(
        "UPDATE graph_runs SET status='cancelled' WHERE run_id=%s",
        (value["context"].identity.run_id,),
    )
    notes = PostgresManagerAgentCaseNotes(value["env"]["app"])
    [request] = notes.pending_feedback(access, store_id=store)
    return settings, notes, case, request


def test_mutable_preference_metadata_cannot_release_a_mandatory_facts_wait(native_task_env):
    value = native_task_env
    access, store = value["env"]["access"], value["context"].identity.store_id
    settings = PostgresManagerInteraction(value["env"]["app"])
    chosen = settings.change(
        access,
        store_id=store,
        case_id=value["case_id"],
        mode="collaborative",
        expected_version=0,
        idempotency_key="facts-mode-before-corruption",
    )
    case = value["tools"].ask_owner(
        value["context"], value["case_id"], "실제 폐기 수량은 얼마인가요?", "mandatory-facts"
    )
    note_ref = next(
        ref
        for ref in reversed(case.evidence_refs)
        if ref.startswith("manager-agent-case-question:")
    )
    value["env"]["admin"].execute(
        "UPDATE agent_store SET value=value||%s WHERE tenant_id=%s AND namespace=%s AND key=%s",
        (
            Jsonb(
                {
                    "feedback_artifact_ref": f"manager-agent-case-result:{uuid4()}",
                    "feedback_note_id": note_ref.split(":", 1)[1],
                    "feedback_case_version": case.version,
                }
            ),
            access.tenant_id,
            ["manager_task_interaction", access.actor_id],
            case.case_id,
        ),
    )
    changed = settings.change(
        access,
        store_id=store,
        case_id=case.case_id,
        mode="autonomous",
        expected_version=chosen.version,
        idempotency_key="corrupt-metadata-is-not-facts",
    )
    command = (
        value["env"]["admin"]
        .execute(
            "SELECT value FROM agent_store WHERE namespace=%s AND key=%s",
            (
                ["manager_task_interaction_receipts", access.actor_id],
                "corrupt-metadata-is-not-facts",
            ),
        )
        .fetchone()["value"]
    )
    # Even bypassing the Python action check cannot turn mutable metadata into optional feedback.
    with (
        pytest.raises(InsufficientPrivilege, match="agent followup requires"),
        value["env"]["app"]() as conn,
        conn.transaction(),
    ):
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            settings._scope(cur, access, store, case.case_id, lock=True)
            PostgresManagerAgentCaseNotes(value["env"]["app"])._resume_in_transaction(
                cur,
                case,
                access,
                ref=command["resume_ref"],
                event_id=command["resume_ref"].split(":", 1)[1],
                now=changed.updated_at,
                due=changed.updated_at + timedelta(minutes=1),
                reason_code="optional_feedback_released",
            )
    current = value["cases"].load(case.case_id, value["scope"], store_id=store)
    assert current.version == case.version and current.next_user_action == case.next_user_action


def test_activity_http_cursor_and_current_private_owner(native_task_env):
    value = native_task_env
    request_feedback(value)
    source = value["env"]
    access = source["access"]
    service = ManagerConversations(
        PostgresManagerConversationRepository(source["app"]),
        PostgresManagerConversationAccess(source["app"]),
        cursor_codec=ConversationCursorCodec(b"activity-test-private-cursor-key-32"),
        retention_policy_ref="test:activity",
        retention_seconds=3600,
    )
    app = FastAPI()

    def identity(token):
        actor = source["other"] if token == "other" else access
        return ProductIdentity(actor.tenant_id, actor.actor_id, actor.role)

    app.include_router(
        create_manager_conversations_router(service=service, identity_resolver=identity)
    )
    client = TestClient(app)
    path = f"/v1/manager/conversations/{source['conversation'].conversation_id}/activity"
    first = client.get(path, params={"limit": 1}, headers={"Authorization": "Bearer owner"})
    assert first.status_code == 200, first.text
    assert first.headers["cache-control"] == "private, no-store"
    assert first.json()["items"][0]["kind"] == "feedback"
    second = client.get(
        path,
        params={"limit": 1, "cursor": first.json()["next_cursor"]},
        headers={"Authorization": "Bearer owner"},
    )
    assert second.status_code == 200, second.text
    assert second.json()["items"][0]["kind"] == "artifact"
    assert (
        client.get(
            path,
            params={"limit": 1, "cursor": first.json()["next_cursor"]},
            headers={"Authorization": "Bearer other"},
        ).status_code
        == 404
    )
    assert (
        client.get(
            path,
            params={"limit": 2, "cursor": first.json()["next_cursor"]},
            headers={"Authorization": "Bearer owner"},
        ).status_code
        == 422
    )


def test_activity_does_not_restore_an_expired_body_while_the_task_remains(native_task_env):
    value = native_task_env
    value["tools"]._retention_seconds = 1
    value["tools"].record_result(
        value["context"], value["case_id"], "보존 기간이 짧은 시험 기록", "short-retention"
    )
    source = value["env"]
    reader = PostgresManagerConversationRepository(source["app"])
    now = datetime.now(UTC)
    assert (
        len(
            reader.activities(
                source["conversation"].conversation_id,
                source["access"],
                as_of=now,
                before=None,
                limit=100,
                now=now,
            )
        )
        == 1
    )
    sleep(1.05)
    now = datetime.now(UTC)
    assert (
        reader.activities(
            source["conversation"].conversation_id,
            source["access"],
            as_of=now,
            before=None,
            limit=100,
            now=now,
        )
        == ()
    )
    assert (
        value["cases"].load(
            value["case_id"], value["scope"], store_id=value["context"].identity.store_id
        )
        is not None
    )


def test_optional_feedback_guard_ignores_own_run_but_blocks_live_or_unresolved_authorities(
    native_task_env,
):
    value = native_task_env
    case = value["tools"].record_result(
        value["context"], value["case_id"], "확인한 산출물", "effects-guard"
    )
    with value["tools"]._command(value["context"], value["case_id"]) as (cur, _, source):
        guard = value["tools"]._feedback_has_pending_effects
        current_run = value["context"].identity.run_id
        assert not guard(cur, source.current_case, current_run)
        assert guard(cur, case, str(uuid4()))
        assert guard(cur, replace(case, approval_refs=(f"approval:{uuid4()}",)), current_run)
        assert guard(cur, replace(case, outbox_refs=(f"outbox:{uuid4()}",)), current_run)
    assert (
        value["env"]["admin"]
        .execute("SELECT count(*) n FROM agent_manager_case_notes WHERE kind='question'")
        .fetchone()["n"]
        == 0
    )


def test_private_activity_survives_new_repository_and_keeps_the_original_records(native_task_env):
    value = native_task_env
    _, notes, case, request = request_feedback(value)
    access = value["env"]["access"]
    conversation = value["env"]["conversation"]
    notes.reply_feedback(
        request.binding.note_id,
        access,
        store_id=case.store_id,
        body="원가도 비교해 주세요.",
        idempotency_key="activity-reply",
        artifact_ref=request.binding.artifact_ref,
        expected_interaction_version=request.binding.interaction_version,
        conversation_id=conversation.conversation_id,
    )
    reader = PostgresManagerConversationRepository(value["env"]["app"])
    now = datetime.now(UTC)
    rows = reader.activities(
        conversation.conversation_id, access, as_of=now, before=None, limit=100, now=now
    )
    assert [row.kind for row in rows] == ["reply", "feedback", "artifact"]
    assert rows[0].body == "원가도 비교해 주세요." and rows[-1].body == request.artifact_body
    assert {row.case_id for row in rows} == {case.case_id}
    assert {row.source_message_id for row in rows} == {value["env"]["message"].message_id}
    next_rows = reader.activities(
        conversation.conversation_id,
        access,
        as_of=now,
        before=ConversationActivityCursor(now, rows[0].created_at, rows[0].activity_id),
        limit=1,
        now=now,
    )
    assert next_rows == (rows[1],)
    unlinked = replace(conversation, conversation_id=str(uuid4()), version=1, last_sequence=0)
    reader.create(
        unlinked,
        access,
        idempotency_key="activity-other-conversation",
        request_hash="f" * 64,
        now=now,
    )
    assert (
        reader.activities(
            unlinked.conversation_id, access, as_of=now, before=None, limit=100, now=now
        )
        == ()
    )
    with pytest.raises(PermissionDenied):
        reader.activities(
            conversation.conversation_id,
            value["env"]["other"],
            as_of=now,
            before=None,
            limit=100,
            now=now,
        )


def test_feedback_is_distinct_from_facts_and_the_reply_reaches_same_native_case(native_task_env):
    value = native_task_env
    settings, notes, case, request = request_feedback(value)
    access, store = value["env"]["access"], case.store_id
    event = (
        value["env"]["admin"]
        .execute(
            "SELECT event_id FROM manager_case_events WHERE case_id=%s "
            "AND event_type='case.feedback_requested'",
            (case.case_id,),
        )
        .fetchone()
    )
    assert event is not None
    with pytest.raises(InsufficientPrivilege):
        value["env"]["admin"].execute(
            "UPDATE manager_case_events SET event_type='case.transitioned' WHERE event_id=%s",
            (event["event_id"],),
        )
    assert notes.pending_questions(access, store_id=store) == ()
    with pytest.raises(IllegalTransition):
        notes.reply(
            request.binding.note_id,
            access,
            store_id=store,
            body="의견입니다.",
            idempotency_key="wrong-facts-route",
        )
    reply = notes.reply_feedback(
        request.binding.note_id,
        access,
        store_id=store,
        body="원가가 오른 메뉴도 같이 비교해 주세요.",
        idempotency_key="artifact-reply-one",
        artifact_ref=request.binding.artifact_ref,
        expected_interaction_version=request.binding.interaction_version,
    )
    assert (
        notes.reply_feedback(
            request.binding.note_id,
            access,
            store_id=store,
            body="원가가 오른 메뉴도 같이 비교해 주세요.",
            idempotency_key="artifact-reply-one",
            artifact_ref=request.binding.artifact_ref,
            expected_interaction_version=request.binding.interaction_version,
        )
        == reply
    )
    assert notes.pending_feedback(access, store_id=store) == ()
    assert settings.get(access, store_id=store, case_id=case.case_id).feedback_artifact_ref is None
    sleep(max(0, (reply.next_check_at - datetime.now(UTC)).total_seconds()) + 0.02)
    [claim] = PostgresManagerWakeupClaims(
        value["env"]["app"], purpose="case_agent_followup"
    ).claim_due(
        access.tenant_id, owner="feedback-worker", lease_seconds=120, limit=1, max_attempts=3
    )
    run = PostgresManagerAgentCaseWakeups(
        value["sources"], value["repository"]._wakeups._runs
    ).ensure_due(claim, owner="feedback-worker", salt_version="manager-routing-v1")
    context = claimed_context(value["env"], run.run_id, value["scope"])
    source = json.loads(value["sources"].load_input(context))
    assert source["owner_response"]["purpose"] == "feedback"
    assert source["owner_response"]["artifact_ref"] == request.binding.artifact_ref
    assert source["owner_response"]["body"] == "원가가 오른 메뉴도 같이 비교해 주세요."
    assert value["env"]["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


def test_switching_to_autonomous_releases_only_optional_feedback_and_old_reply_cannot_reopen(
    native_task_env,
):
    value = native_task_env
    settings, notes, case, request = request_feedback(value)
    access, store = value["env"]["access"], case.store_id
    changed = settings.change(
        access,
        store_id=store,
        case_id=case.case_id,
        mode="autonomous",
        expected_version=request.binding.interaction_version,
        idempotency_key="stop-optional-wait",
    )
    assert changed.mode == "autonomous" and changed.feedback_artifact_ref is None
    current = value["cases"].load(case.case_id, value["scope"], store_id=store)
    assert current.next_user_action is None and current.next_check_at is not None
    assert (
        notes.pending_questions(access, store_id=store)
        == notes.pending_feedback(access, store_id=store)
        == ()
    )
    with pytest.raises((ManagerContractConflict, IllegalTransition)):
        notes.reply_feedback(
            request.binding.note_id,
            access,
            store_id=store,
            body="늦게 도착한 의견",
            idempotency_key="stale-artifact-reply",
            artifact_ref=request.binding.artifact_ref,
            expected_interaction_version=request.binding.interaction_version,
        )
    assert (
        value["env"]["admin"]
        .execute("SELECT count(*) n FROM agent_manager_question_replies")
        .fetchone()["n"]
        == 0
    )


def test_mode_change_does_not_satisfy_missing_facts(native_task_env):
    value = native_task_env
    access, store = value["env"]["access"], value["context"].identity.store_id
    settings = PostgresManagerInteraction(value["env"]["app"])
    selected = settings.change(
        access,
        store_id=store,
        case_id=value["case_id"],
        mode="collaborative",
        expected_version=0,
        idempotency_key="select-facts-task",
    )
    case = value["tools"].ask_owner(
        value["context"], value["case_id"], "어제 폐기 수량은 얼마인가요?", "facts-one"
    )
    settings.change(
        access,
        store_id=store,
        case_id=case.case_id,
        mode="autonomous",
        expected_version=selected.version,
        idempotency_key="change-while-facts-wait",
    )
    current = value["cases"].load(case.case_id, value["scope"], store_id=store)
    assert current.version == case.version and current.next_user_action == case.next_user_action


def test_purged_feedback_metadata_cannot_turn_into_facts_or_trap_the_task(native_task_env):
    value = native_task_env
    settings, notes, case, request = request_feedback(value)
    access, store = value["env"]["access"], case.store_id
    value["env"]["admin"].execute(
        "DELETE FROM agent_store WHERE namespace=%s AND key=%s",
        (["manager_task_feedback", access.actor_id], request.binding.note_id),
    )
    assert notes.pending_questions(access, store_id=store) == ()
    with pytest.raises(IllegalTransition):
        notes.reply(
            request.binding.note_id,
            access,
            store_id=store,
            body="보존된 질문 본문도 사실 질문은 아닙니다.",
            idempotency_key="purged-wrong-route",
        )
    settings.change(
        access,
        store_id=store,
        case_id=case.case_id,
        mode="autonomous",
        expected_version=request.binding.interaction_version,
        idempotency_key="release-after-artifact-expiry",
    )
    current = value["cases"].load(case.case_id, value["scope"], store_id=store)
    assert current.next_user_action is None and current.next_check_at is not None
    assert (
        value["env"]["admin"]
        .execute("SELECT count(*) n FROM agent_store WHERE namespace[1]='manager_task_feedback'")
        .fetchone()["n"]
        == 0
    )


def test_common_composer_restores_target_and_clears_only_a_committed_reply(native_task_env):
    value = native_task_env
    _, notes, case, request = request_feedback(value)
    access = value["env"]["access"]
    conversation_id = value["env"]["conversation"].conversation_id
    target = ConversationReplyTarget(
        "feedback",
        request.binding.note_id,
        case.case_id,
        case.store_id,
        request.binding.artifact_ref,
        request.binding.interaction_version,
    )
    command = PendingConversationReply(
        target, "원가가 오른 메뉴도 같이 비교해 주세요.", "common-composer-reply"
    )
    drafts = PostgresManagerConversationDrafts(value["env"]["app"])
    first = drafts.save_draft(
        access,
        conversation_id,
        text="",
        pending=(),
        selected_store_id=None,
        interaction_mode="collaborative",
        expected_version=0,
        idempotency_key="before-common-reply",
        reply_target=target,
        pending_reply=command,
    )
    assert drafts.get_draft(access, conversation_id).pending_reply == command
    with pytest.raises(ManagerContractConflict):
        drafts.save_draft(
            access,
            conversation_id,
            text="",
            pending=(),
            selected_store_id=None,
            interaction_mode="collaborative",
            expected_version=first.version,
            idempotency_key="cannot-edit-unknown-reply",
            reply_target=target,
            pending_reply=PendingConversationReply(
                target, "같은 키로 바꾼 본문", command.idempotency_key
            ),
        )
    receipt = notes.reply_feedback(
        target.note_id,
        access,
        store_id=target.store_id,
        body=command.body,
        idempotency_key=command.idempotency_key,
        artifact_ref=target.artifact_ref,
        expected_interaction_version=target.interaction_version,
        conversation_id=conversation_id,
    )
    restored = drafts.get_draft(access, conversation_id)
    assert restored.pending_reply is None and restored.reply_target is None
    [link] = (
        value["env"]["admin"]
        .execute(
            "SELECT value FROM agent_store WHERE namespace[1]='manager_conversation_reply_links'"
        )
        .fetchall()
    )
    assert link["value"]["conversation_id"] == conversation_id
    assert link["value"]["response_ref"] == receipt.response_ref
    with pytest.raises(IllegalTransition):
        notes.reply_feedback(
            target.note_id,
            access,
            store_id=target.store_id,
            body=command.body,
            idempotency_key=command.idempotency_key,
            artifact_ref=target.artifact_ref,
            expected_interaction_version=target.interaction_version,
        )


def test_feedback_rejects_invented_artifacts_and_stale_mode_without_leaving_a_wait(native_task_env):
    value = native_task_env
    access, store = value["env"]["access"], value["context"].identity.store_id
    settings = PostgresManagerInteraction(value["env"]["app"])
    settings.change(
        access,
        store_id=store,
        case_id=value["case_id"],
        mode="collaborative",
        expected_version=0,
        idempotency_key="select-before-invalid",
    )
    with pytest.raises(InvalidValue):
        value["tools"].ask_owner(
            value["context"],
            value["case_id"],
            "가짜 산출물 의견 요청",
            "invented-artifact",
            question_purpose="feedback",
            artifact_ref="manager-agent-case-result:00000000-0000-4000-8000-000000000000",
            expected_interaction_version=1,
        )
    artifact_case = value["tools"].record_result(
        value["context"], value["case_id"], "확인한 실제 산출물", "valid-artifact-before-stale"
    )
    artifact = next(
        ref
        for ref in reversed(artifact_case.evidence_refs)
        if ref.startswith("manager-agent-case-result:")
    )
    with pytest.raises(ManagerContractConflict):
        value["tools"].ask_owner(
            value["context"],
            value["case_id"],
            "오래된 설정으로 요청",
            "stale-choice",
            question_purpose="feedback",
            artifact_ref=artifact,
            expected_interaction_version=0,
        )
    assert (
        value["env"]["admin"]
        .execute("SELECT count(*) n FROM agent_manager_case_notes WHERE kind='question'")
        .fetchone()["n"]
        == 0
    )
