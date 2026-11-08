from dataclasses import asdict, replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation_draft import PendingConversationSend
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.governance.manager_data import enumerate_refs
from src.infrastructure.persistence.conversation_repository import _hash
from src.infrastructure.persistence.manager_conversation_drafts import (
    PostgresManagerConversationDrafts,
)
from src.infrastructure.persistence.manager_private_retention import PostgresManagerPrivateRetention

from test.integration.test_manager_conversations_pg import (
    append_text,
    create,
)
from test.integration.test_manager_conversations_pg import (
    conversation_env as conversation_env,
)

pytestmark = pytest.mark.integration


def save(source, **changes):
    args = dict(
        text="작성 중인 요청",
        pending=(),
        selected_store_id=None,
        interaction_mode="collaborative",
        expected_version=0,
        idempotency_key="draft-snapshot-one",
    )
    args.update(changes)
    return PostgresManagerConversationDrafts(source["app"]).save_draft(
        source["access"], source["conversation"].conversation_id, **args
    )


def test_legacy_pending_request_keeps_its_hash_when_no_task_target_exists(conversation_env):
    source = conversation_env
    create(source)
    pending = PendingConversationSend(str(uuid4()), "legacy-send", "이전 요청", 1)
    save(source, pending=(pending,))
    legacy_pending = asdict(pending)
    legacy_pending.pop("target_case_id")
    legacy_pending.pop("selected_workflow_id")
    legacy_pending.pop("expected_workflow_revision")
    expected = _hash(
        {
            "conversation_id": source["conversation"].conversation_id,
            "text": "작성 중인 요청",
            "pending": [legacy_pending],
            "selected_store_id": None,
            "interaction_mode": "collaborative",
            "expected_version": 0,
        }
    )
    command = (
        source["admin"]
        .execute(
            "SELECT value FROM agent_store WHERE namespace=%s AND key=%s",
            (
                ["manager_conversation_draft_receipts", source["access"].actor_id],
                "draft-snapshot-one",
            ),
        )
        .fetchone()["value"]
    )
    assert command["request_hash"] == expected


def test_draft_survives_a_new_instance_and_replay_but_different_tab_cannot_overwrite(
    conversation_env,
):
    source = conversation_env
    create(source)
    first = save(source)
    repo = PostgresManagerConversationDrafts(source["app"])
    assert repo.get_draft(source["access"], first.conversation_id) == first
    assert save(source) == first
    assert first.expires_at <= source["conversation"].expires_at
    with pytest.raises(ManagerContractConflict):
        save(source, text="다른 탭 초안", idempotency_key="draft-other-tab")
    with pytest.raises(PermissionDenied):
        repo.get_draft(source["other"], first.conversation_id)
    with pytest.raises(InvalidValue):
        save(source, text="가" * 700, expected_version=1, idempotency_key="draft-too-long")


def test_pending_envelope_restores_exact_identity_and_drops_only_actually_received_ids(
    conversation_env,
):
    source = conversation_env
    create(source)
    pending = PendingConversationSend(
        str(uuid4()), "message-lost-123", "매출을 확인해 줘", 1, interaction_mode="collaborative"
    )
    first = save(source, text="", pending=(pending,))
    repo = PostgresManagerConversationDrafts(source["app"])
    assert repo.get_draft(source["access"], first.conversation_id).pending == (pending,)
    with pytest.raises(ManagerContractConflict):
        save(
            source,
            text="",
            pending=(replace(pending, message="같은 ID의 다른 요청"),),
            expected_version=1,
            idempotency_key="draft-changed-pending",
        )
    append_text(
        source,
        client_message_id=pending.client_message_id,
        body=pending.message,
        idempotency_key=pending.idempotency_key,
        interaction_mode=pending.interaction_mode,
    )
    restored = repo.get_draft(source["access"], first.conversation_id)
    assert restored.pending == () and restored.version == first.version


def test_drafts_enter_store_governance_and_expiry_sweep(conversation_env):
    source = conversation_env
    create(source)
    save(source)
    with source["admin"].cursor() as cur:
        refs = enumerate_refs(
            cur,
            "agent_workspace",
            tenant_id=source["access"].tenant_id,
            store_id=source["conversation"].store_ids[0],
        )
    assert len(refs) == 2 and all("manager_conversation_draft" in value for value in refs)
    source["admin"].execute(
        "UPDATE agent_store SET value=jsonb_set(value,'{expires_at}',to_jsonb(%s::text))",
        (datetime(2020, 1, 1, tzinfo=UTC).isoformat(),),
    )
    purged = PostgresManagerPrivateRetention(source["app"]).purge_interactions(
        source["access"].tenant_id
    )
    assert purged == 2
    assert source["admin"].execute("SELECT count(*) n FROM agent_store").fetchone()["n"] == 0
