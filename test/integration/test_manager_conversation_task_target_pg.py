"""An existing Task target is private immutable message metadata, never model authority."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.domain.entities.manager_conversation_draft import PendingConversationSend
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.infrastructure.governance.return_artifact import capture_resource
from src.infrastructure.persistence.manager_conversation_drafts import (
    PostgresManagerConversationDrafts,
)
from src.infrastructure.persistence.manager_interaction import PostgresManagerInteraction

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_interaction_pg import accept_tasks

pytestmark = pytest.mark.integration


def test_targeted_message_freezes_the_exact_private_task_and_observed_versions(proposed_env):
    source = proposed_env[2]
    access, store = source["access"], source["conversation"].store_ids[0]
    first, second = accept_tasks(proposed_env)
    settings = PostgresManagerInteraction(source["app"])
    settings.change(
        access,
        store_id=store,
        case_id=first,
        mode="collaborative",
        expected_version=0,
        idempotency_key="before-targeted-message",
    )
    conversation = source["repo"].load(
        source["conversation"].conversation_id, access, now=datetime.now(UTC)
    )
    args = dict(
        client_message_id=str(uuid4()),
        expected_version=conversation.version,
        idempotency_key="existing-task-message",
        request_hash="d" * 64,
        now=datetime.now(UTC),
        target_case_id=first,
    )
    receipt = source["repo"].append_text(
        conversation.conversation_id, access, "이 업무는 알아서 진행해 주세요.", **args
    )
    row = (
        source["admin"]
        .execute(
            "SELECT target_case_id,target_case_version,target_interaction_version,"
            "selected_store_id "
            "FROM agent_conversation_messages WHERE message_id=%s",
            (receipt.message_id,),
        )
        .fetchone()
    )
    assert str(row["target_case_id"]) == first and str(row["selected_store_id"]) == store
    case = (
        source["admin"]
        .execute("SELECT version FROM manager_cases WHERE case_id=%s", (first,))
        .fetchone()
    )
    assert row["target_case_version"] == case["version"] and row["target_interaction_version"] == 1
    with source["admin"].cursor() as cur:
        returned = capture_resource(
            cur, access.tenant_id, store, datetime.now(UTC), "manager_conversations"
        )
    exported = next(
        item
        for item in returned["rows"]
        if item["sourceTable"] == "agent_conversation_messages"
        and str(item["message_id"]) == receipt.message_id
    )
    assert str(exported["target_case_id"]) == first
    assert exported["target_case_version"] == case["version"]
    assert exported["target_interaction_version"] == 1
    settings.change(
        access,
        store_id=store,
        case_id=first,
        mode="autonomous",
        expected_version=1,
        idempotency_key="after-targeted-message",
    )
    assert (
        source["admin"]
        .execute(
            "SELECT target_interaction_version FROM agent_conversation_messages "
            "WHERE message_id=%s",
            (receipt.message_id,),
        )
        .fetchone()["target_interaction_version"]
        == 1
    )
    assert (
        source["repo"].append_text(
            conversation.conversation_id, access, "이 업무는 알아서 진행해 주세요.", **args
        )
        == receipt
    )
    with pytest.raises(ManagerContractConflict):
        source["repo"].append_text(
            conversation.conversation_id,
            access,
            "이 업무는 알아서 진행해 주세요.",
            **{**args, "target_case_id": second},
        )
    with pytest.raises(InsufficientPrivilege), source["app"]() as conn:
        conn.execute(
            "UPDATE agent_conversation_messages SET target_case_id=%s WHERE message_id=%s",
            (second, receipt.message_id),
        )
    drafts = PostgresManagerConversationDrafts(source["app"])
    pending = PendingConversationSend(
        str(uuid4()),
        "targeted-unsent",
        "이 업무를 이어 주세요.",
        conversation.version + 1,
        target_case_id=first,
    )
    saved = drafts.save_draft(
        access,
        conversation.conversation_id,
        text="작성 중",
        pending=(pending,),
        selected_store_id=None,
        interaction_mode=None,
        expected_version=0,
        idempotency_key="targeted-draft",
        target_case_id=first,
    )
    assert saved.target_case_id == first
    assert drafts.get_draft(access, conversation.conversation_id) == saved


def test_another_private_conversation_cannot_borrow_a_task_target(proposed_env):
    source = proposed_env[2]
    first, _ = accept_tasks(proposed_env)
    other = replace(source["conversation"], conversation_id=str(uuid4()))
    source["repo"].create(
        other,
        source["access"],
        idempotency_key="other-target-conversation",
        request_hash="e" * 64,
        now=datetime.now(UTC),
    )
    before = (
        source["admin"]
        .execute("SELECT count(*) n FROM agent_conversation_messages")
        .fetchone()["n"]
    )
    with pytest.raises(PermissionDenied):
        PostgresManagerConversationDrafts(source["app"]).save_draft(
            source["access"],
            other.conversation_id,
            text="대상 정정",
            pending=(),
            selected_store_id=None,
            interaction_mode=None,
            expected_version=0,
            idempotency_key="foreign-target-draft",
            target_case_id=first,
        )
    with pytest.raises(PermissionDenied):
        source["repo"].append_text(
            other.conversation_id,
            source["access"],
            "이 업무는 알아서 진행해 주세요.",
            client_message_id=str(uuid4()),
            expected_version=1,
            idempotency_key="wrong-conversation-target",
            request_hash="f" * 64,
            now=datetime.now(UTC),
            target_case_id=first,
        )
    assert (
        source["admin"]
        .execute("SELECT count(*) n FROM agent_conversation_messages")
        .fetchone()["n"]
        == before
    )
