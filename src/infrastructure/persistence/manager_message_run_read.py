"""Read the actual bound run without copying private source text into a read model."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from src.domain.entities.manager_agent_wakeup import select_manager_wakeup_store
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.manager_message_run_read import ManagerMessageRunReadPort
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.persistence.conversation_repository import (
    PostgresManagerConversationRepository,
    _now,
)
from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)


class PostgresManagerMessageRunRead(ManagerMessageRunReadPort):
    def __init__(
        self,
        conversations: PostgresManagerConversationRepository,
        *,
        input_ttl_seconds: int,
    ) -> None:
        if type(input_ttl_seconds) is not int or not 0 < input_ttl_seconds <= 31_536_000:
            raise InvalidValue("manager run read requires a bounded source lifetime")
        self._conversations = conversations
        self._input_ttl = timedelta(seconds=input_ttl_seconds)

    def running_message_ids(
        self,
        conversation_id: str,
        access: ConversationAccess,
        *,
        message_ids: tuple[str, ...],
        now: datetime,
    ) -> frozenset[str]:
        _now(now)
        if not isinstance(message_ids, tuple) or len(message_ids) > 100:
            raise InvalidValue("manager run read requires a bounded message page")
        try:
            UUID(conversation_id)
            for message_id in message_ids:
                UUID(message_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("manager run read identifiers must be UUIDs") from exc
        with self._conversations._session(access) as cur:
            conversation = self._conversations._load(cur, conversation_id, access, now=db_now(cur))
            if not message_ids or conversation.status != "active":
                return frozenset()
            # Every selected field is metadata. Source content remains in the
            # private content owner; this path never selects its plaintext body.
            cur.execute(
                "SELECT w.*,r.status AS run_status,r.capability,r.execution_mode,"
                "r.runtime_identity,"
                "m.content_sha256 AS message_hash,m.selected_store_id,"
                "m.created_at AS source_created_at,c.content_sha256 AS source_hash,"
                "c.expires_at AS source_expires_at,p.status AS receipt_status "
                "FROM agent_manager_wakeups w JOIN graph_runs r "
                "ON r.tenant_id=w.tenant_id AND r.run_id=w.run_id "
                "JOIN agent_conversation_messages m ON m.tenant_id=w.tenant_id "
                "AND m.message_id=w.message_id AND m.conversation_id=w.conversation_id "
                "JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id "
                "AND c.content_id=m.content_id AND c.conversation_id=m.conversation_id "
                "JOIN agent_message_processing p ON p.tenant_id=m.tenant_id "
                "AND p.message_id=m.message_id AND p.conversation_id=m.conversation_id "
                "WHERE w.tenant_id=%s AND w.conversation_id=%s AND w.kind='message' "
                "AND w.message_id=ANY(%s::uuid[]) AND w.acting_for_actor_id=%s "
                "AND c.owner_actor_id=w.acting_for_actor_id AND m.role='user'",
                (access.tenant_id, conversation_id, list(message_ids), access.actor_id),
            )
            rows = cur.fetchall()
            running: set[str] = set()
            principal: Any = None
            checked_at = db_now(cur)
            for row in rows:
                if row["run_status"] in TERMINAL_STATES:
                    continue
                value = PostgresManagerAgentWakeups._wakeup(row)
                source_expiry = min(
                    conversation.expires_at,
                    row["source_expires_at"],
                    row["source_created_at"] + self._input_ttl,
                )
                if not value.prepared_at <= checked_at < min(value.expires_at, source_expiry):
                    continue
                selected = str(row["selected_store_id"]) if row["selected_store_id"] else None
                if (
                    value.tenant_id != access.tenant_id
                    or value.acting_for_actor_id != access.actor_id
                    or value.acting_for_role != access.role
                    or value.conversation_id != conversation_id
                    or value.source_id != str(row["message_id"])
                    or value.source_id not in message_ids
                    or value.run_id != str(row["run_id"])
                    or value.store_id
                    != select_manager_wakeup_store(
                        conversation.store_ids, access, selected_store_id=selected
                    )
                    or row["capability"] != "mgr01"
                    or row["execution_mode"] != "live"
                    or row["receipt_status"] == "failed"
                    or row["message_hash"] != value.source_sha256
                    or row["source_hash"] != value.source_sha256
                    or value.expires_at > source_expiry
                ):
                    raise PermissionDenied(
                        "manager runtime metadata has no current private binding"
                    )
                if principal is None:
                    principal = resolve_platform_service_principal_from_cursor(
                        cur, access.tenant_id
                    )
                PostgresManagerAgentWakeups._require_identity(row, value, principal)
                # The credential lookup may wait for its shared lock. Reobserve
                # retention before returning the metadata collected earlier.
                if db_now(cur) < min(value.expires_at, source_expiry):
                    running.add(value.source_id)
            if running:
                self._conversations._load(cur, conversation_id, access, now=db_now(cur))
            return frozenset(running)
