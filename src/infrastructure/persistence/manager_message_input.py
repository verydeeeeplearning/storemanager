"""Private current-authority source reads outside any model transaction."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from src.domain.entities.manager_conversation import (
    ConversationAccess,
    ConversationMessage,
    PreparedConversationContent,
    _require_claim,
)
from src.domain.entities.manager_intelligence import ManagerIntelligenceInput, ManagerTargetOption
from src.domain.entities.manager_message_input import ManagerMessageInputSnapshot
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerMessageInputSourcePort
from src.infrastructure.persistence.conversation_repository import _now
from src.infrastructure.persistence.manager_message_processing import (
    PostgresManagerMessageProcessingRepository,
)
from src.infrastructure.persistence.wakeup_claim_repository import db_now


class PostgresManagerMessageInputSource(ManagerMessageInputSourcePort):
    def __init__(
        self, processing: PostgresManagerMessageProcessingRepository, *, input_ttl_seconds: int
    ) -> None:
        if type(input_ttl_seconds) is not int or not 0 < input_ttl_seconds <= 31_536_000:
            raise InvalidValue("manager input requires explicit bounded source lifetime")
        self._processing = processing
        self._input_ttl = timedelta(seconds=input_ttl_seconds)

    def load_claimed(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        processor_owner: str,
        generation: int,
        now: datetime,
    ) -> ManagerMessageInputSnapshot:
        _now(now)
        with self._processing._session(access) as cur:
            return self.load_claimed_in_transaction(
                cur,
                message_id,
                access,
                processor_owner=processor_owner,
                generation=generation,
                now=now,
            )

    def load_claimed_in_transaction(
        self,
        cur: Any,
        message_id: str,
        access: ConversationAccess,
        *,
        processor_owner: str,
        generation: int,
        now: datetime,
    ) -> ManagerMessageInputSnapshot:
        _now(now)
        checked_at = db_now(cur)
        conversation, receipt = self._processing._locked_processing(
            cur, message_id, access, checked_at
        )
        cur.execute(
            "SELECT m.*,c.body,c.content_sha256 AS stored_hash,c.retention_policy_ref,"
            "c.created_at AS prepared_at,c.expires_at FROM agent_conversation_messages m "
            "JOIN agent_conversation_contents c "
            "ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id "
            "WHERE m.tenant_id=%s AND m.message_id=%s AND c.owner_actor_id=%s "
            "AND c.conversation_id=m.conversation_id",
            (access.tenant_id, message_id, access.actor_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("current private source is unavailable")
        if row["stored_hash"] != row["content_sha256"]:
            raise InvalidValue("private message source hash changed")
        cur.execute(
            "SELECT id::text,name FROM stores WHERE tenant_id=%s AND id=ANY(%s::uuid[]) "
            "ORDER BY id FOR SHARE",
            (access.tenant_id, list(conversation.store_ids)),
        )
        targets = tuple(
            ManagerTargetOption(f"target:{i}", f"store:{s['id']}", s["name"])
            for i, s in enumerate(cur.fetchall())
        )
        message = ConversationMessage(
            access.tenant_id,
            conversation.conversation_id,
            message_id,
            str(row["client_message_id"]),
            row["sequence"],
            row["role"],
            PreparedConversationContent(
                f"private-conversation:{row['content_id']}",
                row["content_sha256"],
                row["retention_policy_ref"],
                row["prepared_at"],
            ),
            row["created_at"],
        )
        # A lock wait may outlive the lease or private input. Observe the DB
        # clock after all current source/target reads, before freezing the input.
        loaded_at = db_now(cur)
        _require_claim(receipt, processor_owner, generation, loaded_at)
        expires_at = min(
            conversation.expires_at, row["expires_at"], message.created_at + self._input_ttl
        )
        if expires_at <= loaded_at:
            raise PermissionDenied("current private source is unavailable")
        assert receipt.lease_until is not None
        return ManagerMessageInputSnapshot(
            conversation,
            message,
            receipt,
            targets,
            loaded_at,
            expires_at,
            row["body"],
        )

    def validate_interpretation(
        self,
        value: ManagerIntelligenceInput,
        access: ConversationAccess,
        *,
        processor_owner: str,
        now: datetime,
    ) -> datetime:
        with self._processing._session(access) as cur:
            return self.validate_interpretation_in_transaction(
                cur,
                value,
                access,
                processor_owner=processor_owner,
                now=now,
            )

    def validate_interpretation_in_transaction(
        self,
        cur: Any,
        value: ManagerIntelligenceInput,
        access: ConversationAccess,
        *,
        processor_owner: str,
        now: datetime,
    ) -> datetime:
        current = self.load_claimed_in_transaction(
            cur,
            value.message_id,
            access,
            processor_owner=processor_owner,
            generation=value.claim_generation,
            now=now,
        )
        if (
            value.now > current.loaded_at
            or value.expires_at <= current.loaded_at
            or value.expires_at > current.expires_at
        ):
            raise InvalidValue("interpretation source timing was rebound")
        # Freeze the original preparation time/shorter expiry while comparing
        # every input field to current canonical content, targets and claim.
        expected = replace(current, loaded_at=value.now, expires_at=value.expires_at)
        if value != expected.interpretation_input(scope=value.scope):
            raise PermissionDenied("interpretation input differs from its current source")
        return current.loaded_at
