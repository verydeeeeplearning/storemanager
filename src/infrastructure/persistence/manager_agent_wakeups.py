"""One atomic service-owned run per message; no copied private prompt in the ledger."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import UTC, datetime
from hashlib import sha256
from types import SimpleNamespace
from typing import Any

from src.domain.entities.manager_agent_wakeup import (
    ManagerAgentWakeup,
    ManagerAgentWakeupKind,
    select_manager_wakeup_store,
)
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerAgentWakeupResult,
    ManagerAgentWakeupsPort,
    ManagerConversationAccessPort,
    RunContext,
)
from src.domain.services.capability_catalog import require_runtime_capability
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory


class PostgresManagerAgentWakeups(ManagerAgentWakeupsPort):
    def __init__(
        self,
        inputs: PostgresManagerMessageInputSource,
        runs: PostgresAgentRunFactory,
        *,
        access_resolver: ManagerConversationAccessPort,
    ) -> None:
        self._inputs, self._runs, self._access = inputs, runs, access_resolver

    @staticmethod
    def _wakeup(row: Any) -> ManagerAgentWakeup:
        return ManagerAgentWakeup(
            tenant_id=str(row["tenant_id"]),
            kind=ManagerAgentWakeupKind(row["kind"]),
            source_id=str(row["source_id"]),
            acting_for_actor_id=str(row["acting_for_actor_id"]),
            acting_for_role=row["acting_for_role"],
            store_id=str(row["store_id"]),
            conversation_id=str(row["conversation_id"]) if row["conversation_id"] else None,
            subject_id=str(row["subject_id"]) if row["subject_id"] else None,
            occurrence_key=row["occurrence_key"],
            source_sha256=row["source_sha256"],
            prepared_at=row["prepared_at"],
            expires_at=row["expires_at"],
        )

    @staticmethod
    def _authority(value: ManagerAgentWakeup, principal: Any) -> dict[str, str | int]:
        return {
            "manager_stage": "agent",
            "manager_instruction_ref": "manager.agent.v1",
            "manager_wakeup_kind": value.kind.value,
            "manager_message_id": value.source_id,
            "manager_conversation_id": str(value.conversation_id),
            "manager_input_sha256": value.source_sha256,
            "manager_input_prepared_at": value.prepared_at.isoformat(),
            "manager_input_expires_at": value.expires_at.isoformat(),
            "acting_for_actor_id": value.acting_for_actor_id,
            "acting_for_role": value.acting_for_role,
            "service_credential_version": principal.credential_version,
            "service_revocation_epoch": principal.revocation_epoch,
        }

    def ensure_message(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        generation: int,
        salt_version: str,
        selected_store_id: str | None = None,
    ) -> ManagerAgentWakeupResult:
        if not isinstance(salt_version, str) or not salt_version.strip():
            raise InvalidValue("manager run routing salt is required")
        require_runtime_capability("mgr01", staged_admission=self._runs._staged_admission)
        with self._inputs._processing._session(access) as cur:
            # The loader locks conversation then receipt and checks current membership,
            # private source, current claim and DB time after lock acquisition.
            snapshot = self._inputs.load_claimed_in_transaction(
                cur,
                message_id,
                access,
                processor_owner=owner,
                generation=generation,
                now=datetime.now(UTC),
            )
            cur.execute(
                "SELECT selected_store_id FROM agent_conversation_messages "
                "WHERE tenant_id=%s AND message_id=%s",
                (access.tenant_id, message_id),
            )
            selected = cur.fetchone()["selected_store_id"]
            saved_selection = str(selected) if selected is not None else None
            if selected_store_id is not None and selected_store_id != saved_selection:
                raise PermissionDenied("wakeup store differs from accepted message selection")
            store_id = select_manager_wakeup_store(
                snapshot.conversation.store_ids, access, selected_store_id=saved_selection
            )
            if store_id is None:
                return ManagerAgentWakeupResult("selection_required")
            value = ManagerAgentWakeup(
                tenant_id=access.tenant_id,
                kind=ManagerAgentWakeupKind.MESSAGE,
                source_id=message_id,
                acting_for_actor_id=access.actor_id,
                acting_for_role=access.role,
                store_id=store_id,
                conversation_id=snapshot.conversation.conversation_id,
                source_sha256=snapshot.message.content.content_sha256,
                prepared_at=snapshot.loaded_at,
                expires_at=snapshot.expires_at,
            )
            cur.execute(
                "SELECT * FROM agent_manager_wakeups WHERE tenant_id=%s AND kind='message' "
                "AND source_id=%s",
                (access.tenant_id, message_id),
            )
            existing = cur.fetchone()
            if existing is not None:
                frozen = self._wakeup(existing)
                if (
                    replace(value, prepared_at=frozen.prepared_at, expires_at=frozen.expires_at)
                    != frozen
                    or not frozen.prepared_at <= snapshot.loaded_at < frozen.expires_at
                    or frozen.expires_at > snapshot.expires_at
                    or str(existing["run_id"]) != frozen.run_id
                ):
                    raise PermissionDenied("existing manager run has a different or expired source")
                principal = resolve_platform_service_principal_from_cursor(cur, access.tenant_id)
                cur.execute(
                    "SELECT runtime_identity FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
                    (access.tenant_id, frozen.run_id),
                )
                self._require_identity(cur.fetchone(), frozen, principal)
                return ManagerAgentWakeupResult("existing", frozen.run_id, frozen)
            cur.execute(
                "SELECT r.run_id FROM agent_manager_wakeups w JOIN graph_runs r "
                "ON r.tenant_id=w.tenant_id AND r.run_id=w.run_id "
                "WHERE w.tenant_id=%s AND w.conversation_id=%s "
                "AND NOT (r.status=ANY(%s)) LIMIT 1",
                (access.tenant_id, value.conversation_id, [s.value for s in TERMINAL_STATES]),
            )
            if cur.fetchone() is not None:
                return ManagerAgentWakeupResult("waiting")
            principal = resolve_platform_service_principal_from_cursor(cur, access.tenant_id)
            created = self._runs._create_live_from_cursor(
                cur,
                tenant_id=access.tenant_id,
                run_id=value.run_id,
                store_id=store_id,
                actor_id=principal.principal_id,
                actor_role="platform_service_account",
                session_id=f"manager-agent:{message_id}",
                event_id=f"manager-message:{message_id}",
                capability="mgr01",
                idempotency_key=value.idempotency_key,
                salt_version=salt_version,
                auth_type="platform_service_account",
                caller_actor_id=access.actor_id,
                authority_context=self._authority(value, principal),
            )
            cur.execute(
                "INSERT INTO agent_manager_wakeups(tenant_id,kind,source_id,conversation_id,"
                "message_id,store_id,acting_for_actor_id,acting_for_role,source_sha256,"
                "prepared_at,expires_at,idempotency_key,run_id) "
                "VALUES (%s,'message',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    access.tenant_id,
                    message_id,
                    value.conversation_id,
                    message_id,
                    store_id,
                    access.actor_id,
                    access.role,
                    value.source_sha256,
                    value.prepared_at,
                    value.expires_at,
                    value.idempotency_key,
                    value.run_id,
                ),
            )
            # The transaction must roll back run + binding if authority/retention
            # disappeared while freezing the canonical policy and artifact bundle.
            self._inputs.load_claimed_in_transaction(
                cur,
                message_id,
                access,
                processor_owner=owner,
                generation=generation,
                now=datetime.now(UTC),
            )
            if db_now(cur) >= value.expires_at:
                raise PermissionDenied("manager input expired during run allocation")
            return ManagerAgentWakeupResult(
                "created" if created.created else "existing", value.run_id, value
            )

    @classmethod
    def _require_identity(cls, row: Any, value: ManagerAgentWakeup, principal: Any) -> None:
        identity = row["runtime_identity"] if row is not None else None
        if (
            not isinstance(identity, dict)
            or identity.get("tenant_id") != value.tenant_id
            or identity.get("store_id") != value.store_id
            or identity.get("run_id") != value.run_id
            or identity.get("actor_id") != principal.principal_id
            or identity.get("actor_role") != "platform_service_account"
            or identity.get("auth_type") != "platform_service_account"
            or identity.get("caller_actor_id") != value.acting_for_actor_id
            or identity.get("authority_context") != cls._authority(value, principal)
        ):
            raise PermissionDenied("manager run service or acting_for authority changed")

    def resolve_access(self, context: RunContext) -> ConversationAccess:
        identity, authority = context.identity, context.identity.authority_context
        if (
            context.capability != "mgr01"
            or authority.get("manager_stage") != "agent"
            or identity.store_id is None
            or context.workflow is not None
        ):
            raise PermissionDenied("manager authority requires its autonomous scoped run")
        actor = authority.get("acting_for_actor_id")
        role = authority.get("acting_for_role")
        if not isinstance(actor, str) or not isinstance(role, str):
            raise PermissionDenied("manager acting_for identity is unavailable")
        return self._access.resolve(
            SimpleNamespace(tenant_id=identity.tenant_id, actor_id=actor, role=role, store_id=None)
        )

    def validate_in_transaction(
        self, cur: Any, access: ConversationAccess, context: RunContext, *, lock: bool = False
    ) -> str:
        identity = context.identity
        cur.execute(
            "SELECT * FROM agent_manager_wakeups WHERE tenant_id=%s AND run_id=%s",
            (identity.tenant_id, identity.run_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("manager run has no current source binding")
        value = self._wakeup(row)
        if value.kind is not ManagerAgentWakeupKind.MESSAGE or value.conversation_id is None:
            raise PermissionDenied("message authority cannot restore another wake source")
        principal = resolve_platform_service_principal_from_cursor(cur, identity.tenant_id)
        cur.execute(
            "SELECT runtime_identity FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
            (identity.tenant_id, identity.run_id),
        )
        saved = cur.fetchone()
        self._require_identity(saved, value, principal)
        if saved["runtime_identity"] != asdict(identity):
            raise PermissionDenied("manager execution differs from its durable identity")
        conversation = self._inputs._processing._load(
            cur, value.conversation_id, access, now=db_now(cur), lock=lock
        )
        if conversation.status != "active":
            raise PermissionDenied("archived manager source cannot continue execution")
        cur.execute(
            "SELECT m.content_sha256,m.selected_store_id,m.created_at,c.body,c.expires_at,"
            "p.status FROM agent_conversation_messages m JOIN agent_conversation_contents c "
            "ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id "
            "JOIN agent_message_processing p ON p.tenant_id=m.tenant_id "
            "AND p.message_id=m.message_id "
            "WHERE m.tenant_id=%s AND m.message_id=%s AND m.conversation_id=%s "
            "AND m.role='user' AND c.owner_actor_id=%s",
            (
                value.tenant_id,
                value.source_id,
                value.conversation_id,
                value.acting_for_actor_id,
            ),
        )
        source = cur.fetchone()
        if source is None:
            raise PermissionDenied("manager private input is unavailable")
        saved_selection = str(source["selected_store_id"]) if source["selected_store_id"] else None
        selected = select_manager_wakeup_store(
            conversation.store_ids, access, selected_store_id=saved_selection
        )
        now = db_now(cur)
        if (
            selected != value.store_id
            or source["status"] == "failed"
            or source["content_sha256"] != value.source_sha256
            or sha256(source["body"].encode()).hexdigest() != value.source_sha256
            or not value.prepared_at <= now < value.expires_at
            or value.expires_at
            > min(
                conversation.expires_at,
                source["expires_at"],
                source["created_at"] + self._inputs._input_ttl,
            )
        ):
            raise PermissionDenied("manager authority or input retention changed")
        return str(source["body"])

    def _current_input(self, context: RunContext) -> str:
        access = self.resolve_access(context)
        with self._inputs._processing._session(access) as cur:
            return self.validate_in_transaction(cur, access, context)

    def assert_current(self, context: RunContext) -> None:
        self._current_input(context)

    def load_input(self, context: RunContext) -> str:
        return self._current_input(context)
