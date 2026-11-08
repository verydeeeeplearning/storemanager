"""Workflow authoring context is private, durable, current and replay-bound."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation import (
    ConversationMessage,
    MessageProcessingReceipt,
    MessageProcessingStatus,
)
from src.domain.entities.manager_conversation_draft import PendingConversationSend
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_conversation_drafts import (
    PostgresManagerConversationDrafts,
)

from test.integration.test_manager_conversations_pg import append_text, create
from test.integration.test_store_workflow_pg import create_workflow
from test.integration.test_store_workflow_pg import workflow_env as workflow_env
from test.unit.domain.test_store_workflow import margin_definition

pytestmark = pytest.mark.integration


def test_store_workflow_message_roundtrip_and_idempotent_replay_after_draft_edit(workflow_env):
    env, identity, store, service = workflow_env
    workflow = create_workflow(workflow_env)
    create(env)
    options = {
        "selected_store_id": store,
        "selected_workflow_id": workflow["workflow_id"],
        "expected_workflow_revision": 1,
        "client_message_id": str(uuid4()),
    }
    accepted = append_text(env, **options)
    messages = env["repo"].messages(
        env["conversation"].conversation_id,
        env["access"],
        after_sequence=0,
        high_watermark=1,
        limit=10,
        now=datetime.now(UTC),
    )
    assert messages[0].selected_workflow_id == workflow["workflow_id"]
    assert messages[0].expected_workflow_revision == 1
    assert messages[0].workflow_run_id is None
    changed = margin_definition()
    changed["title"] = "새 작성본"
    service.save_draft(
        identity,
        store,
        workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=1,
        definition=changed,
    )
    assert append_text(env, **options) == accepted
    with pytest.raises(ManagerContractConflict):
        append_text(env, **{**options, "expected_workflow_revision": 2})
    with pytest.raises(ManagerContractConflict):
        append_text(
            env,
            **{
                **options,
                "client_message_id": str(uuid4()),
                "idempotency_key": "new-stale-context",
                "expected_version": 2,
            },
        )
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_conversation_messages").fetchone()["n"]
        == 1
    )


def test_store_workflow_message_unknown_and_outside_store_context_are_denied(workflow_env):
    env, _, store, _ = workflow_env
    create(env)
    with pytest.raises(PermissionDenied):
        append_text(
            env,
            selected_store_id=store,
            selected_workflow_id=str(uuid4()),
            expected_workflow_revision=1,
        )
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_conversation_messages").fetchone()["n"]
        == 0
    )


def test_store_workflow_private_draft_retains_selected_and_pending_context(workflow_env):
    env, identity, store, service = workflow_env
    workflow = create_workflow(workflow_env)
    create(env)
    repository = PostgresManagerConversationDrafts(env["app"])
    selected = {"selected_workflow_id": workflow["workflow_id"], "expected_workflow_revision": 1}
    pending = PendingConversationSend(
        str(uuid4()),
        "unknown-send",
        "업무 이름을 바꿔 주세요",
        1,
        selected_store_id=store,
        **selected,
    )
    saved = repository.save_draft(
        env["access"],
        env["conversation"].conversation_id,
        text="업무를 수정",
        pending=(pending,),
        selected_store_id=store,
        interaction_mode=None,
        expected_version=0,
        idempotency_key="workflow-draft",
        **selected,
    )
    assert repository.get_draft(env["access"], env["conversation"].conversation_id) == saved
    assert saved.selected_workflow_id == pending.selected_workflow_id
    assert saved.pending[0].expected_workflow_revision == 1
    definition = margin_definition()
    definition["title"] = "다른 창에서 수정한 업무"
    service.save_draft(
        identity,
        store,
        workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=1,
        definition=definition,
    )
    retained = repository.save_draft(
        env["access"],
        env["conversation"].conversation_id,
        text="보내기 결과를 확인 중",
        pending=(pending,),
        selected_store_id=store,
        interaction_mode=None,
        expected_version=1,
        idempotency_key="retain-unknown-send",
        **selected,
    )
    assert retained.pending == (pending,) and retained.expected_workflow_revision == 1
    with pytest.raises(ManagerContractConflict):
        append_text(env, selected_store_id=store, **selected)


def test_store_workflow_trusted_run_can_pin_old_revision_but_not_another_requester(workflow_env):
    env, identity, store, service = workflow_env
    workflow = create_workflow(workflow_env)
    create(env)
    changed = margin_definition()
    changed["title"] = "수정 후 작성본"
    service.save_draft(
        identity,
        store,
        workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=1,
        definition=changed,
    )
    run_id = str(uuid4())
    env["admin"].execute(
        "INSERT INTO store_workflow_runs(tenant_id,store_id,run_id,workflow_id,revision,"
        "semantic_digest,requested_by,command_id,business_date) "
        "VALUES(%s,%s,%s,%s,1,%s,%s,%s,current_date)",
        (
            identity.tenant_id,
            store,
            run_id,
            workflow["workflow_id"],
            workflow["semantic_digest"],
            identity.actor_id,
            str(uuid4()),
        ),
    )
    now = datetime.now(UTC)
    content = env["repo"].prepare_content(
        env["conversation"].conversation_id, env["access"], "고정한 업무 버전을 실행합니다", now=now
    )
    message = ConversationMessage(
        identity.tenant_id,
        env["conversation"].conversation_id,
        str(uuid4()),
        str(uuid4()),
        1,
        "user",
        content,
        now,
        selected_store_id=store,
        selected_workflow_id=workflow["workflow_id"],
        expected_workflow_revision=1,
        workflow_run_id=run_id,
    )
    processing = MessageProcessingReceipt(
        identity.tenant_id,
        message.conversation_id,
        message.message_id,
        MessageProcessingStatus.PENDING,
        now,
    )
    receipt = env["repo"].append(
        message,
        processing,
        env["access"],
        expected_version=1,
        idempotency_key="trusted-execution",
        request_hash="c" * 64,
        now=now,
    )
    assert receipt.message_id == message.message_id
    # A new queued row belonging to another current owner is not caller authority.
    env["admin"].execute(
        "INSERT INTO store_workflow_runs(tenant_id,store_id,run_id,workflow_id,revision,"
        "semantic_digest,requested_by,command_id,business_date) "
        "VALUES(%s,%s,%s,%s,1,%s,%s,%s,current_date)",
        (
            identity.tenant_id,
            store,
            str(uuid4()),
            workflow["workflow_id"],
            workflow["semantic_digest"],
            env["other"].actor_id,
            str(uuid4()),
        ),
    )
    with env["repo"]._session(env["access"]) as cur:
        foreign_run = (
            env["admin"]
            .execute(
                "SELECT run_id FROM store_workflow_runs WHERE requested_by=%s",
                (env["other"].actor_id,),
            )
            .fetchone()
        )
        with pytest.raises(PermissionDenied):
            env["repo"]._workflow_selection(
                cur,
                env["access"],
                store,
                workflow["workflow_id"],
                1,
                workflow_run_id=str(foreign_run["run_id"]),
            )
