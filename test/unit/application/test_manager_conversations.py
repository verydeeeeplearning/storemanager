"""PLAN68 K03 service binds current access, durable receipts and page snapshots."""

from dataclasses import replace
from datetime import timedelta
from uuid import UUID

import pytest
from src.application.use_cases.manager_conversations import ManagerConversations
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import (
    ConversationMessage,
    PreparedConversationContent,
)
from src.domain.errors import AgentRuntimeUnavailable, InvalidValue, PermissionDenied
from src.domain.services.conversation_cursor import ConversationCursorCodec

from test.unit.domain.test_manager_conversation_contracts import (
    CLIENT,
    CONVERSATION,
    NOW,
    OWNER,
    STORE,
    TENANT,
    access,
    conversation,
)

IDENTITY = ProductIdentity(TENANT, OWNER, "owner")


class Access:
    def __init__(self):
        self.current = access()

    def resolve(self, identity):
        assert identity == IDENTITY
        return self.current


class Store:
    def __init__(self):
        self.item = replace(conversation(), last_sequence=3)
        self.calls = []
        self.rows = tuple(
            ConversationMessage(
                TENANT,
                CONVERSATION,
                str(UUID(int=20 + n)),
                str(UUID(int=30 + n)),
                n,
                "user",
                PreparedConversationContent(f"body:{n}", "a" * 64, "retention:test", NOW),
                NOW,
            )
            for n in range(1, 4)
        )
        self.listed = tuple(
            replace(
                conversation(),
                conversation_id=str(UUID(int=40 + n)),
                updated_at=NOW + timedelta(minutes=10 - n),
            )
            for n in range(1, 4)
        )

    def create(self, item, granted, **kwargs):
        self.calls.append((item, granted, kwargs))
        return self.item

    def load(self, conversation_id, granted, **kwargs):
        assert conversation_id == CONVERSATION
        return self.item

    def message_sequence(self, conversation_id, message_id, granted, **kwargs):
        return next((row.sequence for row in self.rows if row.message_id == message_id), None)

    def owned_conversations(self, granted, **kwargs):
        self.calls.append(kwargs)
        return self.listed[: kwargs["limit"]]

    def messages(self, conversation_id, granted, **kwargs):
        self.calls.append(kwargs)
        return tuple(
            row
            for row in self.rows
            if kwargs["after_sequence"] < row.sequence <= kwargs["high_watermark"]
        )[: kwargs["limit"]]

    def read_content(self, ref, granted, **kwargs):
        return f"text for {ref}"

    def processing_receipt(self, message_id, granted, **kwargs):
        return None

    def append_text(self, *args, **kwargs):
        self.calls.append(kwargs)
        raise RuntimeError("synthetic transaction rollback")


def service(*, ready=None, run_read=None):
    store, resolver = Store(), Access()
    value = ManagerConversations(
        store,
        resolver,
        cursor_codec=ConversationCursorCodec(b"test-purpose-signing-key-32-bytes!"),
        retention_policy_ref="retention:test",
        retention_seconds=86400,
        now=lambda: NOW,
        processing_ready=ready,
        run_read=run_read,
    )
    return value, store, resolver


def test_latest_previous_and_exact_anchor_read_bounded_windows():
    value, store, _ = service()
    latest = value.messages(IDENTITY, CONVERSATION, cursor=None, limit=2, latest=True)
    assert [row["sequence"] for row in latest["items"]] == [2, 3] and latest["has_previous"]
    older = value.messages(IDENTITY, CONVERSATION, cursor=None, limit=2, before_sequence=2)
    assert [row["sequence"] for row in older["items"]] == [1] and not older["has_previous"]
    anchored = value.messages(
        IDENTITY, CONVERSATION, cursor=None, limit=1, anchor_message_id=store.rows[1].message_id
    )
    assert [row["sequence"] for row in anchored["items"]] == [2]
    with pytest.raises(PermissionDenied):
        value.messages(
            IDENTITY, CONVERSATION, cursor=None, limit=2, anchor_message_id=str(UUID(int=999))
        )
    with pytest.raises(InvalidValue):
        value.messages(IDENTITY, CONVERSATION, cursor="earlier-cursor", limit=2, latest=True)


def test_messages_include_actual_running_state_without_changing_completed_receipts():
    from types import SimpleNamespace

    from src.domain.entities.manager_conversation import (
        MessageProcessingReceipt,
        MessageProcessingStatus,
    )

    calls = []

    def running(conversation_id, granted, **kwargs):
        calls.append((conversation_id, granted, kwargs))
        return frozenset((str(UUID(int=21)),))

    value, store, _ = service(run_read=SimpleNamespace(running_message_ids=running))
    completed = MessageProcessingReceipt(
        TENANT,
        CONVERSATION,
        str(UUID(int=21)),
        MessageProcessingStatus.COMPLETED,
        NOW,
        result_message_id=str(UUID(int=100)),
    )
    store.processing_receipt = lambda *args, **kwargs: completed
    page = value.messages(IDENTITY, CONVERSATION, cursor=None, limit=20)
    assert [item["agent_running"] for item in page["items"]] == [True, False, False]
    assert all(item["processing"]["status"] == "completed" for item in page["items"])
    assert len(calls) == 1
    assert calls[0][2]["message_ids"] == tuple(row.message_id for row in store.rows)


def test_legacy_message_pages_have_no_bound_agent_work():
    value, _, _ = service()
    page = value.messages(IDENTITY, CONVERSATION, cursor=None, limit=20)
    assert all(item["agent_running"] is False for item in page["items"])


def test_create_binds_current_access_and_stable_request_hash_not_generated_ids():
    value, store, _ = service()
    for _ in range(2):
        assert value.create(IDENTITY, store_ids=(STORE,), idempotency_key="create") == store.item
    first, second = store.calls
    assert first[0].conversation_id != second[0].conversation_id
    assert first[2]["request_hash"] == second[2]["request_hash"]
    assert first[0].expires_at == NOW + timedelta(days=1)
    assert first[0].owner_actor_id == OWNER


def test_create_rejects_a_store_outside_the_current_authority():
    value, store, resolver = service()
    resolver.current = access(authorized_store_ids=frozenset())
    with pytest.raises(PermissionDenied):
        value.create(IDENTITY, store_ids=(STORE,), idempotency_key="create")
    assert store.calls == []


def test_unconfigured_processor_cannot_create_a_permanent_pending_message():
    value, store, _ = service()
    with pytest.raises(AgentRuntimeUnavailable):
        value.append(
            IDENTITY,
            CONVERSATION,
            client_message_id=CLIENT,
            message="hello",
            expected_version=1,
            idempotency_key="send",
        )
    assert store.calls == []


def test_message_privacy_rejection_precedes_persistence():
    value, store, _ = service(ready=lambda: True)
    with pytest.raises(InvalidValue):
        value.append(
            IDENTITY,
            CONVERSATION,
            client_message_id=CLIENT,
            message="contact someone@example.com",
            expected_version=1,
            idempotency_key="send",
        )
    assert store.calls == []


def test_failed_atomic_storage_never_returns_a_synthetic_acceptance():
    value, store, _ = service(ready=lambda: True)
    with pytest.raises(RuntimeError, match="rollback"):
        value.append(
            IDENTITY,
            CONVERSATION,
            client_message_id=CLIENT,
            message="hello",
            expected_version=1,
            idempotency_key="send",
        )
    assert store.calls[0]["client_message_id"] == CLIENT


def test_selected_store_is_preserved_and_bound_to_the_message_request():
    value, store, resolver = service(ready=lambda: True)
    other = str(UUID(int=902))
    store.item = replace(store.item, store_ids=tuple(sorted((STORE, other))))
    resolver.current = access(authorized_store_ids=frozenset((STORE, other)))
    for selected in (STORE, other):
        with pytest.raises(RuntimeError, match="rollback"):
            value.append(
                IDENTITY,
                CONVERSATION,
                client_message_id=CLIENT,
                message="이 매장을 확인해 주세요",
                expected_version=1,
                idempotency_key="same-message",
                selected_store_id=selected,
            )
    assert [call["selected_store_id"] for call in store.calls] == [STORE, other]
    assert store.calls[0]["request_hash"] != store.calls[1]["request_hash"]


def test_selected_store_must_belong_to_the_private_conversation():
    value, store, resolver = service(ready=lambda: True)
    other = str(UUID(int=902))
    resolver.current = access(authorized_store_ids=frozenset((STORE, other)))
    with pytest.raises(PermissionDenied):
        value.append(
            IDENTITY,
            CONVERSATION,
            client_message_id=CLIENT,
            message="매장을 확인해 주세요",
            expected_version=1,
            idempotency_key="selected-store",
            selected_store_id=other,
        )
    assert store.calls == []


def test_revoked_selected_store_is_refused_before_intake():
    value, store, resolver = service(ready=lambda: True)
    resolver.current = access(authorized_store_ids=frozenset())
    with pytest.raises(PermissionDenied):
        value.append(
            IDENTITY,
            CONVERSATION,
            client_message_id=CLIENT,
            message="매장을 확인해 주세요",
            expected_version=1,
            idempotency_key="selected-store",
            selected_store_id=STORE,
        )
    assert store.calls == []


def test_history_uses_a_fixed_watermark_and_resolves_only_authorized_content():
    value, store, _ = service()
    first = value.messages(IDENTITY, CONVERSATION, cursor=None, limit=2)
    assert [item["sequence"] for item in first["items"]] == [1, 2]
    assert "body_ref" not in first["items"][0]
    store.item = replace(store.item, last_sequence=4)
    second = value.messages(IDENTITY, CONVERSATION, cursor=first["next_cursor"], limit=2)
    assert [item["sequence"] for item in second["items"]] == [3]
    assert store.calls[-1]["high_watermark"] == 3
    assert second["next_cursor"] is None


def test_changed_authority_prevents_history_even_when_storage_double_returns_a_row():
    value, _, resolver = service()
    resolver.current = access(authorized_store_ids=frozenset())
    with pytest.raises(PermissionDenied):
        value.messages(IDENTITY, CONVERSATION, cursor=None, limit=2)


# PLAN_68 §15.2 재방문: 앱을 다시 열면 이전 대화를 최신순으로 찾을 수 있어야 한다.
def test_conversation_list_pages_newest_first_with_a_keyset_cursor():
    value, store, _ = service()
    first = value.conversations(IDENTITY, cursor=None, limit=2)
    assert [item.conversation_id for item in first["items"]] == [
        str(UUID(int=41)),
        str(UUID(int=42)),
    ]
    assert first["next_cursor"] is not None
    assert store.calls[-1]["before"] is None

    value.conversations(IDENTITY, cursor=first["next_cursor"], limit=2)
    before = store.calls[-1]["before"]
    assert (before.before_updated_at, before.before_conversation_id) == (
        NOW + timedelta(minutes=8),
        str(UUID(int=42)),
    )


def test_last_conversation_page_has_no_cursor():
    value, _, _ = service()
    assert value.conversations(IDENTITY, cursor=None, limit=10)["next_cursor"] is None


def test_conversation_list_drops_rows_outside_the_current_store_scope():
    value, store, resolver = service()
    resolver.current = access(authorized_store_ids=frozenset())
    page = value.conversations(IDENTITY, cursor=None, limit=10)
    assert page["items"] == []


@pytest.mark.parametrize("limit", [0, 101, True])
def test_conversation_list_rejects_an_unbounded_page(limit):
    value, store, _ = service()
    with pytest.raises(InvalidValue):
        value.conversations(IDENTITY, cursor=None, limit=limit)
    assert store.calls == []
