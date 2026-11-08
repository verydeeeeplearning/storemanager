"""Private app-role conversation storage with atomic durable message intake (PLAN_68 K02)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
from hashlib import sha256
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID, uuid4

from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.entities.manager_conversation import (
    ConversationAccess,
    ConversationMessage,
    ManagerConversation,
    MessageAcceptedReceipt,
    MessageProcessingReceipt,
    MessageProcessingStatus,
    PreparedConversationContent,
    require_conversation_access,
)
from src.domain.entities.manager_conversation_activity import ConversationActivity
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.entities.store_workflow import validate_workflow_selection
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerConversationStorePort
from src.domain.services.conversation_cursor import ConversationActivityCursor
from src.infrastructure.api.authz import active_membership_store_ids, require_store_in_scope
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_CONTENT_REF = re.compile(r"^private-conversation:([0-9a-f-]{36})$")

if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerConversationRepositoryPort
    from src.domain.services.conversation_cursor import ConversationListCursor

    def _repository_contract(
        adapter: PostgresManagerConversationRepository,
    ) -> ManagerConversationRepositoryPort:
        """Also check the narrower repository contract used without text access."""
        return adapter


def _time(value: datetime | str) -> datetime:
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def _now(value: datetime) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue("now must be timezone-aware")


def _request(key: str, digest: str) -> None:
    if not isinstance(key, str) or not 1 <= len(key) <= 200 or not key.strip():
        raise InvalidValue("idempotency_key must be bounded nonempty text")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise InvalidValue("request_hash must be a sha256 content hash")


def _hash(value: dict[str, Any]) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _json(value: Any) -> Jsonb:
    return Jsonb(value, dumps=lambda item: json.dumps(item, default=lambda x: x.isoformat()))


def _conversation(row: dict[str, Any]) -> ManagerConversation:
    return ManagerConversation(
        conversation_id=str(row["conversation_id"]),
        tenant_id=str(row["tenant_id"]),
        owner_actor_id=str(row["owner_actor_id"]),
        store_ids=tuple(str(value) for value in row["store_ids"]),
        version=int(row["version"]),
        last_sequence=int(row["last_sequence"]),
        created_at=_time(row["created_at"]),
        updated_at=_time(row["updated_at"]),
        expires_at=_time(row["expires_at"]),
        retention_policy_ref=row["retention_policy_ref"],
        status=row["status"],
    )


def _processing(row: dict[str, Any]) -> MessageProcessingReceipt:
    return MessageProcessingReceipt(
        tenant_id=str(row["tenant_id"]),
        conversation_id=str(row["conversation_id"]),
        message_id=str(row["message_id"]),
        status=MessageProcessingStatus(row["status"]),
        available_at=_time(row["available_at"]),
        claim_generation=int(row["claim_generation"]),
        attempts=int(row["attempts"]),
        lease_owner=row.get("lease_owner"),
        lease_until=_time(row["lease_until"]) if row.get("lease_until") else None,
        result_message_id=str(row["result_message_id"]) if row.get("result_message_id") else None,
        error_code=row.get("error_code"),
    )


def _receipt(row: dict[str, Any]) -> MessageAcceptedReceipt:
    return MessageAcceptedReceipt(
        message_id=str(row["message_id"]),
        client_message_id=str(row["client_message_id"]),
        conversation_id=str(row["conversation_id"]),
        sequence=int(row["sequence"]),
        conversation_version=int(row["conversation_version"]),
        accepted_at=_time(row["accepted_at"]),
        processing=_processing(row["processing"]),
    )


class PostgresManagerConversationRepository(ManagerConversationStorePort):
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory
        self._workflow_access = PostgresManagerRepositoryAccess(conn_factory)

    @contextmanager
    def _session(self, access: ConversationAccess) -> Iterator[Any]:
        if access.role not in _ROLES:
            raise PermissionDenied("role cannot access private manager conversations")
        try:
            with self._connect() as conn, conn.transaction():
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
                    )
                    role = cur.fetchone()
                    if role is None or role["rolsuper"] or role["rolbypassrls"]:
                        raise PermissionDenied(
                            "private conversation repository requires an RLS role"
                        )
                    GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
                    active_membership_store_ids(cur, access)
                    yield cur
        except UniqueViolation as exc:
            raise ManagerContractConflict(
                "conversation request conflicts with durable intake"
            ) from exc

    def _load(
        self,
        cur: Any,
        conversation_id: str,
        access: ConversationAccess,
        *,
        now: datetime,
        lock: bool = False,
        write: bool = False,
    ) -> ManagerConversation:
        cur.execute(
            "SELECT * FROM agent_conversations WHERE tenant_id=%s AND conversation_id=%s"
            + (" FOR UPDATE" if lock else ""),
            (access.tenant_id, conversation_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("conversation is not accessible")
        cur.execute(
            "SELECT store_id::text FROM agent_conversation_stores "
            "WHERE tenant_id=%s AND conversation_id=%s ORDER BY store_id",
            (access.tenant_id, conversation_id),
        )
        row["store_ids"] = [item["store_id"] for item in cur.fetchall()]
        conversation = _conversation(row)
        require_conversation_access(conversation, access, now=now, for_write=write)
        for store_id in conversation.store_ids:
            require_store_in_scope(cur, access, store_id)
        return conversation

    @staticmethod
    def _replay(
        cur: Any,
        access: ConversationAccess,
        operation: str,
        key: str,
        request_hash: str,
        binding_hash: str,
    ) -> dict[str, Any] | None:
        cur.execute(
            "SELECT request_hash,binding_hash,response FROM agent_conversation_commands "
            "WHERE tenant_id=%s AND owner_actor_id=%s AND operation=%s AND idempotency_key=%s",
            (access.tenant_id, access.actor_id, operation, key),
        )
        row = cur.fetchone()
        if row is None:
            return None
        if row["request_hash"] != request_hash or row["binding_hash"] != binding_hash:
            raise ManagerContractConflict("idempotency key was reused with different content")
        return row["response"]

    @staticmethod
    def _command(
        cur: Any,
        access: ConversationAccess,
        conversation_id: str,
        operation: str,
        key: str,
        request_hash: str,
        binding_hash: str,
        response: Any,
        now: datetime,
    ) -> None:
        cur.execute(
            "INSERT INTO agent_conversation_commands(tenant_id,owner_actor_id,operation,"
            "idempotency_key,request_hash,binding_hash,conversation_id,response,created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                access.actor_id,
                operation,
                key,
                request_hash,
                binding_hash,
                conversation_id,
                _json(asdict(response)),
                now,
            ),
        )

    def create(
        self,
        conversation: ManagerConversation,
        access: ConversationAccess,
        *,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> ManagerConversation:
        _now(now)
        _request(idempotency_key, request_hash)
        require_conversation_access(conversation, access, now=now, for_write=True)
        if conversation.version != 1 or conversation.last_sequence != 0:
            raise InvalidValue("new conversation must start at version one and sequence zero")
        binding = _hash(
            {
                "tenant": access.tenant_id,
                "owner": access.actor_id,
                "stores": sorted(conversation.store_ids),
                "retention": conversation.retention_policy_ref,
                "retention_seconds": (
                    conversation.expires_at - conversation.created_at
                ).total_seconds(),
            }
        )
        with self._session(access) as cur:
            for store_id in conversation.store_ids:
                require_store_in_scope(cur, access, store_id)
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (f"manager-create:{access.tenant_id}:{access.actor_id}:{idempotency_key}",),
            )
            replay = self._replay(cur, access, "create", idempotency_key, request_hash, binding)
            if replay is not None:
                self._load(cur, replay["conversation_id"], access, now=now)
                return _conversation(replay)
            cur.execute(
                "INSERT INTO agent_conversations(tenant_id,conversation_id,owner_actor_id,"
                "scope_count,version,last_sequence,status,created_at,updated_at,expires_at,"
                "retention_policy_ref) VALUES (%s,%s,%s,%s,1,0,'active',%s,%s,%s,%s)",
                (
                    conversation.tenant_id,
                    conversation.conversation_id,
                    conversation.owner_actor_id,
                    len(conversation.store_ids),
                    conversation.created_at,
                    conversation.updated_at,
                    conversation.expires_at,
                    conversation.retention_policy_ref,
                ),
            )
            for store in conversation.store_ids:
                cur.execute(
                    "INSERT INTO agent_conversation_stores(tenant_id,conversation_id,store_id) "
                    "VALUES (%s,%s,%s)",
                    (access.tenant_id, conversation.conversation_id, store),
                )
            created = self._load(cur, conversation.conversation_id, access, now=now)
            self._command(
                cur,
                access,
                created.conversation_id,
                "create",
                idempotency_key,
                request_hash,
                binding,
                created,
                now,
            )
        return created

    def load(
        self,
        conversation_id: str,
        access: ConversationAccess,
        *,
        now: datetime,
    ) -> ManagerConversation:
        _now(now)
        with self._session(access) as cur:
            return self._load(cur, conversation_id, access, now=now)

    @staticmethod
    def _prepare(
        cur: Any, item: ManagerConversation, body: str, now: datetime
    ) -> PreparedConversationContent:
        if now < item.created_at:
            raise InvalidValue("content cannot precede conversation creation")
        text = normalize_summary_body(body)
        content_id = str(uuid4())
        digest = sha256(text.encode()).hexdigest()
        cur.execute(
            "INSERT INTO agent_conversation_contents(tenant_id,conversation_id,content_id,"
            "owner_actor_id,body,content_sha256,retention_policy_ref,created_at,expires_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                item.tenant_id,
                item.conversation_id,
                content_id,
                item.owner_actor_id,
                text,
                digest,
                item.retention_policy_ref,
                now,
                item.expires_at,
            ),
        )
        return PreparedConversationContent(
            f"private-conversation:{content_id}", digest, item.retention_policy_ref, now
        )

    def prepare_content(
        self,
        conversation_id: str,
        access: ConversationAccess,
        body: str,
        *,
        now: datetime,
    ) -> PreparedConversationContent:
        """Separate preparations expire with the conversation, including unused orphans."""
        _now(now)
        normalize_summary_body(body)
        with self._session(access) as cur:
            item = self._load(cur, conversation_id, access, now=now, write=True)
            return self._prepare(cur, item, body, now)

    @staticmethod
    def _content(
        cur: Any, body_ref: str, access: ConversationAccess, now: datetime
    ) -> dict[str, Any]:
        match = _CONTENT_REF.fullmatch(body_ref)
        if match is None:
            raise PermissionDenied("private content is not accessible")
        try:
            content_id = str(UUID(match.group(1)))
        except ValueError as exc:
            raise PermissionDenied("private content is not accessible") from exc
        cur.execute(
            "SELECT * FROM agent_conversation_contents WHERE tenant_id=%s AND content_id=%s",
            (access.tenant_id, content_id),
        )
        row = cur.fetchone()
        if row is None or str(row["owner_actor_id"]) != access.actor_id or now >= row["expires_at"]:
            raise PermissionDenied("private content is not accessible")
        return row

    def read_content(self, body_ref: str, access: ConversationAccess, *, now: datetime) -> str:
        _now(now)
        with self._session(access) as cur:
            row = self._content(cur, body_ref, access, now)
            self._load(cur, str(row["conversation_id"]), access, now=now)
            return str(row["body"])

    def _workflow_selection(
        self,
        cur: Any,
        access: ConversationAccess,
        selected_store_id: str | None,
        selected_workflow_id: str | None,
        expected_workflow_revision: int | None,
        *,
        workflow_run_id: str | None = None,
        for_draft: bool = False,
    ) -> None:
        validate_workflow_selection(
            selected_workflow_id,
            expected_workflow_revision,
            selected_store_id=selected_store_id,
            target_case_id=None,
            interaction_mode=None,
        )
        if selected_workflow_id is None:
            if workflow_run_id is not None:
                raise InvalidValue("workflow execution requires its exact definition")
            return
        assert selected_store_id is not None
        identity = ProductIdentity(
            access.tenant_id, access.actor_id, cast(ProductRole, access.role), selected_store_id
        )
        scope = ManagerWorkScope(access.tenant_id, selected_store_id)
        actor = self._workflow_access.resolve_human(identity, scope=scope)
        self._workflow_access.bind_in_transaction(cur, scope, actor)
        cur.execute(
            "SELECT draft_revision,state FROM store_workflows "
            "WHERE tenant_id=%s AND store_id=%s AND workflow_id=%s FOR SHARE",
            (access.tenant_id, selected_store_id, selected_workflow_id),
        )
        workflow = cur.fetchone()
        if workflow is None:
            raise PermissionDenied("workflow is outside the current selected store")
        if workflow_run_id is None:
            if workflow["draft_revision"] != expected_workflow_revision:
                if not for_draft:
                    raise ManagerContractConflict("workflow draft revision changed")
                # Unsent/unknown-send envelopes retain their exact revision for reconciliation.
                cur.execute(
                    "SELECT 1 FROM store_workflow_revisions WHERE tenant_id=%s AND store_id=%s "
                    "AND workflow_id=%s AND revision=%s",
                    (
                        access.tenant_id,
                        selected_store_id,
                        selected_workflow_id,
                        expected_workflow_revision,
                    ),
                )
                if cur.fetchone() is None:
                    raise PermissionDenied("draft workflow revision is unavailable")
            return
        if workflow["state"] in {"paused", "stopped"}:
            raise ManagerContractConflict("workflow execution is currently stopped")
        cur.execute(
            "SELECT 1 FROM store_workflow_runs WHERE tenant_id=%s AND store_id=%s "
            "AND run_id=%s AND workflow_id=%s AND revision=%s "
            "AND requested_by=%s AND status='queued'",
            (
                access.tenant_id,
                selected_store_id,
                workflow_run_id,
                selected_workflow_id,
                expected_workflow_revision,
                access.actor_id,
            ),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("workflow execution differs from its immutable queued run")

    @staticmethod
    def _append_binding(
        conversation_id: str,
        client_message_id: str,
        content_hash: str,
        retention_ref: str,
        expected_version: int,
        selected_store_id: str | None = None,
        interaction_mode: str | None = None,
        interaction_choice_required: bool = False,
        target_case_id: str | None = None,
        selected_workflow_id: str | None = None,
        expected_workflow_revision: int | None = None,
        workflow_run_id: str | None = None,
    ) -> str:
        return _hash(
            {
                "conversation": conversation_id,
                "client_message": client_message_id,
                "body": content_hash,
                "retention": retention_ref,
                "expected_version": expected_version,
                "role": "user",
                **({"selected_store_id": selected_store_id} if selected_store_id else {}),
                **({"interaction_mode": interaction_mode} if interaction_mode else {}),
                **({"interaction_choice_required": True} if interaction_choice_required else {}),
                **({"target_case_id": target_case_id} if target_case_id else {}),
                **(
                    {
                        "selected_workflow_id": selected_workflow_id,
                        "expected_workflow_revision": expected_workflow_revision,
                    }
                    if selected_workflow_id
                    else {}
                ),
                **({"workflow_run_id": workflow_run_id} if workflow_run_id else {}),
            }
        )

    def _append(
        self,
        cur: Any,
        item: ManagerConversation,
        message: ConversationMessage,
        processing: MessageProcessingReceipt,
        access: ConversationAccess,
        *,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        binding: str,
        now: datetime,
    ) -> MessageAcceptedReceipt:
        replay = self._replay(cur, access, "append", idempotency_key, request_hash, binding)
        if replay is not None:
            return _receipt(replay)
        if type(expected_version) is not int or item.version != expected_version:
            raise ManagerContractConflict("conversation version changed")
        if (
            message.tenant_id != item.tenant_id
            or message.conversation_id != item.conversation_id
            or message.role != "user"
            or message.sequence != item.last_sequence + 1
            or processing.tenant_id != item.tenant_id
            or processing.conversation_id != item.conversation_id
            or processing.message_id != message.message_id
            or processing.status is not MessageProcessingStatus.PENDING
            or processing.claim_generation != 0
            or processing.attempts != 0
            or processing.error_code is not None
            or processing.available_at != message.created_at
        ):
            raise InvalidValue("message and initial processing receipt do not match intake")
        if now < item.updated_at or message.created_at > now:
            raise InvalidValue("message acceptance time is inconsistent")
        if message.selected_store_id is not None:
            if message.selected_store_id not in item.store_ids:
                raise PermissionDenied("selected store is outside the private conversation")
            require_store_in_scope(cur, access, message.selected_store_id)
        self._workflow_selection(
            cur,
            access,
            message.selected_store_id,
            message.selected_workflow_id,
            message.expected_workflow_revision,
            workflow_run_id=message.workflow_run_id,
        )
        content = self._content(cur, message.content.body_ref, access, now)
        if (
            str(content["conversation_id"]) != item.conversation_id
            or content["content_sha256"] != message.content.content_sha256
            or content["retention_policy_ref"] != message.content.retention_policy_ref
            or content["created_at"] != message.content.prepared_at
        ):
            raise InvalidValue("prepared content binding differs from private stored content")
        if message.target_case_id is not None:
            target = cur.execute(
                "SELECT * FROM app.manager_message_task_target(%s,%s,%s)",
                (access.tenant_id, item.conversation_id, message.target_case_id),
            ).fetchone()
            if target is None or (
                message.selected_store_id is not None
                and str(target["store_id"]) != message.selected_store_id
            ):
                raise PermissionDenied("Task target is outside the retained private conversation")
        cur.execute(
            "INSERT INTO agent_conversation_messages(tenant_id,conversation_id,message_id,"
            "client_message_id,sequence,role,content_id,content_sha256,"
            "created_at,selected_store_id,target_case_id,selected_workflow_id,"
            "expected_workflow_revision,workflow_run_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                item.tenant_id,
                item.conversation_id,
                message.message_id,
                message.client_message_id,
                message.sequence,
                message.role,
                content["content_id"],
                content["content_sha256"],
                message.created_at,
                message.selected_store_id,
                message.target_case_id,
                message.selected_workflow_id,
                message.expected_workflow_revision,
                message.workflow_run_id,
            ),
        )
        if message.interaction_mode is not None or message.interaction_choice_required:
            from src.infrastructure.persistence.manager_interaction import (
                MESSAGE_INTERACTION_NAMESPACE,
                PostgresManagerInteraction,
                _put,
            )

            selected_store = message.selected_store_id or (
                item.store_ids[0] if len(item.store_ids) == 1 else None
            )
            preference = (
                PostgresManagerInteraction._get_default(cur, access, selected_store, now)
                if message.interaction_mode is None and selected_store is not None
                else None
            )
            _put(
                cur,
                access.tenant_id,
                [MESSAGE_INTERACTION_NAMESPACE, access.actor_id],
                message.message_id,
                {
                    "mode": message.interaction_mode or (preference.mode if preference else None),
                    "source": "default" if preference else "task",
                    "default_version": preference.version if preference else None,
                    "choice_required": message.interaction_choice_required,
                    "owner_actor_id": access.actor_id,
                    "conversation_id": item.conversation_id,
                    "store_ids": list(item.store_ids),
                    "expires_at": item.expires_at.isoformat(),
                },
            )
        cur.execute(
            "INSERT INTO agent_message_processing(tenant_id,conversation_id,message_id,"
            "status,available_at) "
            "VALUES (%s,%s,%s,'pending',%s)",
            (item.tenant_id, item.conversation_id, message.message_id, processing.available_at),
        )
        cur.execute(
            "UPDATE agent_conversations SET version=version+1,last_sequence=%s,updated_at=%s "
            "WHERE tenant_id=%s AND conversation_id=%s AND version=%s",
            (message.sequence, now, item.tenant_id, item.conversation_id, expected_version),
        )
        if cur.rowcount != 1:
            raise ManagerContractConflict("conversation version changed")
        receipt = MessageAcceptedReceipt(
            message.message_id,
            message.client_message_id,
            item.conversation_id,
            message.sequence,
            item.version + 1,
            now,
            processing,
        )
        self._command(
            cur,
            access,
            item.conversation_id,
            "append",
            idempotency_key,
            request_hash,
            binding,
            receipt,
            now,
        )
        return receipt

    def append(
        self,
        message: ConversationMessage,
        processing: MessageProcessingReceipt,
        access: ConversationAccess,
        *,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> MessageAcceptedReceipt:
        _now(now)
        _request(idempotency_key, request_hash)
        binding = self._append_binding(
            message.conversation_id,
            message.client_message_id,
            message.content.content_sha256,
            message.content.retention_policy_ref,
            expected_version,
            message.selected_store_id,
            message.interaction_mode,
            message.interaction_choice_required,
            message.target_case_id,
            message.selected_workflow_id,
            message.expected_workflow_revision,
            message.workflow_run_id,
        )
        with self._session(access) as cur:
            item = self._load(cur, message.conversation_id, access, now=now, lock=True, write=True)
            return self._append(
                cur,
                item,
                message,
                processing,
                access,
                expected_version=expected_version,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                binding=binding,
                now=now,
            )

    def append_text(
        self,
        conversation_id: str,
        access: ConversationAccess,
        body: str,
        *,
        client_message_id: str,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
        selected_store_id: str | None = None,
        interaction_mode: str | None = None,
        interaction_choice_required: bool = False,
        target_case_id: str | None = None,
        selected_workflow_id: str | None = None,
        expected_workflow_revision: int | None = None,
    ) -> MessageAcceptedReceipt:
        _now(now)
        _request(idempotency_key, request_hash)
        text = normalize_summary_body(body)
        digest = sha256(text.encode()).hexdigest()
        with self._session(access) as cur:
            item = self._load(cur, conversation_id, access, now=now, lock=True, write=True)
            if selected_store_id is not None:
                if selected_store_id not in item.store_ids:
                    raise PermissionDenied("selected store is outside the private conversation")
                require_store_in_scope(cur, access, selected_store_id)
            binding = self._append_binding(
                conversation_id,
                client_message_id,
                digest,
                item.retention_policy_ref,
                expected_version,
                selected_store_id,
                interaction_mode,
                interaction_choice_required,
                target_case_id,
                selected_workflow_id,
                expected_workflow_revision,
            )
            replay = self._replay(cur, access, "append", idempotency_key, request_hash, binding)
            if replay is not None:
                return _receipt(replay)
            if type(expected_version) is not int or item.version != expected_version:
                raise ManagerContractConflict("conversation version changed")
            content = self._prepare(cur, item, text, now)
            message_id = str(uuid4())
            message = ConversationMessage(
                item.tenant_id,
                conversation_id,
                message_id,
                client_message_id,
                item.last_sequence + 1,
                "user",
                content,
                now,
                selected_store_id=selected_store_id,
                interaction_mode=interaction_mode,
                interaction_choice_required=interaction_choice_required,
                target_case_id=target_case_id,
                selected_workflow_id=selected_workflow_id,
                expected_workflow_revision=expected_workflow_revision,
            )
            processing = MessageProcessingReceipt(
                item.tenant_id, conversation_id, message_id, MessageProcessingStatus.PENDING, now
            )
            return self._append(
                cur,
                item,
                message,
                processing,
                access,
                expected_version=expected_version,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                binding=binding,
                now=now,
            )

    def owned_conversations(
        self,
        access: ConversationAccess,
        *,
        before: ConversationListCursor | None,
        limit: int,
        now: datetime,
    ) -> tuple[ManagerConversation, ...]:
        _now(now)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("invalid conversation list page")
        keyset = ""
        params: list[object] = [access.tenant_id, access.actor_id, now]
        if before is not None:
            keyset = " AND (c.updated_at, c.conversation_id) < (%s, %s::uuid)"
            params += [before.before_updated_at, before.before_conversation_id]
        with self._session(access) as cur:
            # RLS already hides conversations whose stores left the actor's membership.
            cur.execute(
                "SELECT c.*, ARRAY(SELECT s.store_id::text FROM agent_conversation_stores s "
                "WHERE s.tenant_id=c.tenant_id AND s.conversation_id=c.conversation_id "
                "ORDER BY s.store_id) AS store_ids "
                "FROM agent_conversations c "
                "WHERE c.tenant_id=%s AND c.owner_actor_id=%s AND c.expires_at>%s"
                + keyset
                + " ORDER BY c.updated_at DESC, c.conversation_id DESC LIMIT %s",
                (*params, limit),
            )
            return tuple(_conversation(row) for row in cur.fetchall())

    def activities(
        self,
        conversation_id: str,
        access: ConversationAccess,
        *,
        as_of: datetime,
        before: ConversationActivityCursor | None,
        limit: int,
        now: datetime,
    ) -> tuple[ConversationActivity, ...]:
        from src.infrastructure.persistence.manager_agent_operational_sources import (
            bind_operational_actor,
        )
        from src.infrastructure.persistence.manager_conversation_activity import (
            read_conversation_activity,
        )
        from src.infrastructure.persistence.manager_repository_access import (
            PostgresManagerRepositoryAccess,
        )

        with self._session(access) as cur:
            conversation = self._load(cur, conversation_id, access, now=now)
            bind_operational_actor(
                cur,
                access,
                conversation.store_ids[0],
                PostgresManagerRepositoryAccess(self._connect),
            )
            return read_conversation_activity(
                cur, conversation, access, as_of=as_of, before=before, limit=limit, now=now
            )

    def message_sequence(
        self, conversation_id: str, message_id: str, access: ConversationAccess, *, now: datetime
    ) -> int | None:
        with self._session(access) as cur:
            self._load(cur, conversation_id, access, now=now)
            cur.execute(
                "SELECT m.sequence FROM agent_conversation_messages m "
                "JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id "
                "AND c.content_id=m.content_id "
                "WHERE m.tenant_id=%s AND m.conversation_id=%s AND m.message_id=%s "
                "AND c.expires_at>%s",
                (access.tenant_id, conversation_id, message_id, now),
            )
            row = cur.fetchone()
            return row["sequence"] if row else None

    def messages(
        self,
        conversation_id: str,
        access: ConversationAccess,
        *,
        after_sequence: int,
        high_watermark: int,
        limit: int,
        now: datetime,
    ) -> tuple[ConversationMessage, ...]:
        _now(now)
        if (
            type(limit) is not int
            or not 1 <= limit <= 100
            or type(after_sequence) is not int
            or after_sequence < 0
            or type(high_watermark) is not int
            or high_watermark < after_sequence
        ):
            raise InvalidValue("invalid conversation message page")
        with self._session(access) as cur:
            self._load(cur, conversation_id, access, now=now)
            cur.execute(
                "SELECT m.*,c.retention_policy_ref,c.created_at AS prepared_at "
                "FROM agent_conversation_messages m JOIN agent_conversation_contents c "
                "ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id "
                "WHERE m.tenant_id=%s AND m.conversation_id=%s AND m.sequence>%s "
                "AND m.sequence<=%s AND c.expires_at>%s ORDER BY m.sequence LIMIT %s",
                (access.tenant_id, conversation_id, after_sequence, high_watermark, now, limit),
            )
            return tuple(
                ConversationMessage(
                    str(row["tenant_id"]),
                    conversation_id,
                    str(row["message_id"]),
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
                    selected_store_id=(
                        str(row["selected_store_id"]) if row.get("selected_store_id") else None
                    ),
                    target_case_id=(
                        str(row["target_case_id"]) if row.get("target_case_id") else None
                    ),
                    selected_workflow_id=str(row["selected_workflow_id"])
                    if row.get("selected_workflow_id")
                    else None,
                    expected_workflow_revision=row.get("expected_workflow_revision"),
                    workflow_run_id=str(row["workflow_run_id"])
                    if row.get("workflow_run_id")
                    else None,
                )
                for row in cur.fetchall()
            )

    def processing_receipt(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        now: datetime,
    ) -> MessageProcessingReceipt | None:
        _now(now)
        with self._session(access) as cur:
            cur.execute(
                "SELECT conversation_id,role FROM agent_conversation_messages "
                "WHERE tenant_id=%s AND message_id=%s",
                (access.tenant_id, message_id),
            )
            message = cur.fetchone()
            if message is None:
                raise PermissionDenied("message is not accessible")
            self._load(cur, str(message["conversation_id"]), access, now=now)
            if message["role"] == "assistant":
                return None
            cur.execute(
                "SELECT * FROM agent_message_processing WHERE tenant_id=%s AND message_id=%s",
                (access.tenant_id, message_id),
            )
            row = cur.fetchone()
            if row is None:
                raise InvalidValue("accepted user message is missing processing receipt")
            return _processing(row)
