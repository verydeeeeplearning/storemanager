"""Durable conversation use cases; no model or business execution authority."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import (
    ManagerConversation,
    MessageAcceptedReceipt,
    require_conversation_access,
)
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import AgentRuntimeUnavailable, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerConversationAccessPort,
    ManagerConversationStorePort,
    ManagerMessageRunReadPort,
)
from src.domain.services.conversation_cursor import (
    ConversationCursorCodec,
    ConversationListCursor,
    MessagePageCursor,
)


def _request_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def _page_limit(limit: int, name: str) -> None:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise InvalidValue(f"{name} page limit must be between 1 and 100")


def _command_key(key: str) -> None:
    if not key.strip() or len(key) > 200 or any(ord(char) < 32 or ord(char) == 127 for char in key):
        raise InvalidValue("idempotency key must be bounded printable text")


class ManagerConversations:
    def __init__(
        self,
        store: ManagerConversationStorePort,
        access: ManagerConversationAccessPort,
        *,
        cursor_codec: ConversationCursorCodec,
        retention_policy_ref: str,
        retention_seconds: int,
        now: Callable[[], datetime] | None = None,
        processing_ready: Callable[[], bool] | None = None,
        run_read: ManagerMessageRunReadPort | None = None,
    ) -> None:
        if not retention_policy_ref.strip() or len(retention_policy_ref) > 512:
            raise InvalidValue("an explicit retention policy reference is required")
        if type(retention_seconds) is not int or not 0 < retention_seconds <= 31_536_000:
            raise InvalidValue("explicit retention duration must be within one year")
        self._store = store
        self._access = access
        self._cursor = cursor_codec
        self._policy = retention_policy_ref
        self._duration = retention_seconds
        self._now = now or (lambda: datetime.now(UTC))
        self._processing = processing_ready
        self._run_read = run_read

    def processing_ready(self) -> bool:
        return self._processing is not None and self._processing() is True

    def create(
        self, identity: ProductIdentity, *, store_ids: tuple[str, ...], idempotency_key: str
    ) -> ManagerConversation:
        _command_key(idempotency_key)
        if len(store_ids) > 100:
            raise InvalidValue("conversation scope cannot exceed 100 stores")
        access, now = self._access.resolve(identity), self._now()
        item = ManagerConversation(
            conversation_id=str(uuid4()),
            tenant_id=identity.tenant_id,
            owner_actor_id=identity.actor_id,
            store_ids=tuple(sorted(store_ids)),
            version=1,
            last_sequence=0,
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(seconds=self._duration),
            retention_policy_ref=self._policy,
        )
        require_conversation_access(item, access, now=now, for_write=True)
        # Generated UUID/timestamps must not turn a network retry into a new command.
        digest = _request_hash(
            {
                "operation": "create",
                "store_ids": item.store_ids,
                "retention_policy_ref": self._policy,
                "retention_seconds": self._duration,
            }
        )
        return self._store.create(
            item, access, idempotency_key=idempotency_key, request_hash=digest, now=now
        )

    def get(self, identity: ProductIdentity, conversation_id: str) -> ManagerConversation:
        access, now = self._access.resolve(identity), self._now()
        item = self._store.load(conversation_id, access, now=now)
        require_conversation_access(item, access, now=now)
        return item

    def conversations(
        self, identity: ProductIdentity, *, cursor: str | None, limit: int
    ) -> dict[str, Any]:
        """Newest-first list of the actor's own conversations for a revisit."""
        _page_limit(limit, "conversation")
        access, now = self._access.resolve(identity), self._now()
        before = None
        if cursor is not None:
            before = self._cursor.decode_list(cursor, access, now=now, limit=limit)
        rows = self._store.owned_conversations(access, before=before, limit=limit, now=now)
        items: list[ManagerConversation] = []
        for row in rows:
            try:
                require_conversation_access(row, access, now=now)
            except PermissionDenied:
                # A store-narrowed session must not see a conversation spanning other stores.
                continue
            items.append(row)
        next_cursor = None
        if len(rows) == limit:
            last = rows[-1]
            next_cursor = self._cursor.encode_list(
                access,
                before=ConversationListCursor(last.updated_at, last.conversation_id),
                now=now,
                limit=limit,
            )
        return {"items": items, "next_cursor": next_cursor}

    def append(
        self,
        identity: ProductIdentity,
        conversation_id: str,
        *,
        client_message_id: str,
        message: str,
        expected_version: int,
        idempotency_key: str,
        selected_store_id: str | None = None,
    ) -> MessageAcceptedReceipt:
        if not self.processing_ready():
            raise AgentRuntimeUnavailable("manager message processor is not configured")
        _command_key(idempotency_key)
        try:
            client_message_id = str(UUID(client_message_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("client_message_id must be a UUID") from exc
        if type(expected_version) is not int or expected_version < 1:
            raise InvalidValue("expected_version must be a positive integer")
        body = normalize_summary_body(message)
        access, now = self._access.resolve(identity), self._now()
        if selected_store_id is not None:
            try:
                selected_store_id = str(UUID(selected_store_id))
            except (ValueError, TypeError, AttributeError) as exc:
                raise InvalidValue("selected_store_id must be a UUID") from exc
            item = self._store.load(conversation_id, access, now=now)
            require_conversation_access(item, access, now=now, for_write=True)
            if selected_store_id not in item.store_ids:
                raise PermissionDenied("selected store is outside the private conversation")
        digest = _request_hash(
            {
                "operation": "append",
                "conversation_id": conversation_id,
                "client_message_id": client_message_id,
                "body_sha256": hashlib.sha256(body.encode()).hexdigest(),
                "expected_version": expected_version,
                **({"selected_store_id": selected_store_id} if selected_store_id else {}),
            }
        )
        return self._store.append_text(
            conversation_id,
            access,
            body,
            client_message_id=client_message_id,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            request_hash=digest,
            now=now,
            selected_store_id=selected_store_id,
        )

    def messages(
        self, identity: ProductIdentity, conversation_id: str, *, cursor: str | None, limit: int
    ) -> dict[str, Any]:
        _page_limit(limit, "message")
        access, now = self._access.resolve(identity), self._now()
        conversation = self._store.load(conversation_id, access, now=now)
        require_conversation_access(conversation, access, now=now)
        page = (
            self._cursor.decode(cursor, conversation, access, now=now, limit=limit)
            if cursor is not None
            else MessagePageCursor(0, conversation.last_sequence)
        )
        rows = self._store.messages(
            conversation_id,
            access,
            after_sequence=page.after_sequence,
            high_watermark=page.high_watermark,
            limit=limit,
            now=now,
        )
        running = (
            self._run_read.running_message_ids(
                conversation_id,
                access,
                message_ids=tuple(row.message_id for row in rows if row.role == "user"),
                now=now,
            )
            if self._run_read is not None
            else frozenset()
        )
        items: list[dict[str, Any]] = []
        for row in rows:
            receipt = self._store.processing_receipt(row.message_id, access, now=now)
            items.append(
                {
                    "message_id": row.message_id,
                    "sequence": row.sequence,
                    "role": row.role,
                    "text": self._store.read_content(row.content.body_ref, access, now=now),
                    "created_at": row.created_at,
                    "agent_running": row.message_id in running,
                    "processing": None
                    if receipt is None
                    else {
                        "status": receipt.status.value,
                        "result_message_id": receipt.result_message_id,
                        "error_code": receipt.error_code,
                    },
                }
            )
        next_cursor = None
        if len(rows) == limit and rows[-1].sequence < page.high_watermark:
            next_cursor = self._cursor.encode(
                conversation,
                access,
                after_sequence=rows[-1].sequence,
                high_watermark=page.high_watermark,
                now=now,
                limit=limit,
            )
        return {"items": items, "next_cursor": next_cursor}
