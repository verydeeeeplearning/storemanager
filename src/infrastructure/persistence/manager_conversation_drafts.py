"""Private drafts reuse conversation ownership and the tenant store."""

from dataclasses import asdict, replace
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_conversation_draft import (
    ConversationDraft,
    ConversationReplyTarget,
    PendingConversationReply,
    PendingConversationSend,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict, _uuid
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.conversation_repository import (
    PostgresManagerConversationRepository,
    _hash,
    _request,
)
from src.infrastructure.persistence.manager_interaction import _put
from src.infrastructure.persistence.wakeup_claim_repository import db_now

DRAFT_NAMESPACE = "manager_conversation_draft"
DRAFT_RECEIPTS = "manager_conversation_draft_receipts"


def _pending_payload(item: PendingConversationSend) -> dict[str, Any]:
    value = asdict(item)
    if item.selected_workflow_id is None:
        value.pop("selected_workflow_id")
        value.pop("expected_workflow_revision")
    if item.target_case_id is None:
        value.pop("target_case_id")  # Preserve pre-target pending-command hashes.
    return value


def draft_payload(item: ConversationDraft) -> dict[str, Any]:
    value = asdict(item)
    value["pending"] = [_pending_payload(pending) for pending in item.pending]
    if item.selected_workflow_id is None:
        value.pop("selected_workflow_id")
        value.pop("expected_workflow_revision")
    if item.target_case_id is None:
        value.pop("target_case_id")
    value["updated_at"] = item.updated_at.isoformat()
    value["expires_at"] = item.expires_at.isoformat()
    return value


def _draft(value: dict[str, Any]) -> ConversationDraft:
    fields = dict(value)
    fields["updated_at"] = datetime.fromisoformat(fields["updated_at"])
    fields["expires_at"] = datetime.fromisoformat(fields["expires_at"])
    fields["pending"] = tuple(PendingConversationSend(**item) for item in fields["pending"])
    if fields.get("reply_target") is not None:
        fields["reply_target"] = ConversationReplyTarget(**fields["reply_target"])
    if fields.get("pending_reply") is not None:
        pending_reply = dict(fields["pending_reply"])
        pending_reply["target"] = ConversationReplyTarget(**pending_reply["target"])
        fields["pending_reply"] = PendingConversationReply(**pending_reply)
    return ConversationDraft(**fields)


class PostgresManagerConversationDrafts(PostgresManagerConversationRepository):
    @staticmethod
    def _reply_target_expiry(
        cur: Any, access: ConversationAccess, conversation: Any, target: ConversationReplyTarget
    ) -> datetime:
        if target.store_id not in conversation.store_ids:
            raise PermissionDenied("reply draft store is outside this conversation")
        cur.execute(
            "SELECT expires_at,question_purpose FROM agent_manager_case_notes "
            "WHERE tenant_id=%s AND note_id=%s "
            "AND case_id=%s AND store_id=%s AND owner_actor_id=%s AND kind='question' "
            "AND expires_at>clock_timestamp()",
            (access.tenant_id, target.note_id, target.case_id, target.store_id, access.actor_id),
        )
        note = cur.fetchone()
        if note is None:
            raise PermissionDenied("reply draft target is outside retained owner scope")
        from src.infrastructure.persistence.manager_task_feedback import load_feedback_binding

        binding = load_feedback_binding(cur, access.tenant_id, access.actor_id, target.note_id)
        if binding is not None and (
            binding.tenant_id != access.tenant_id
            or binding.owner_actor_id != access.actor_id
            or binding.note_id != target.note_id
            or binding.case_id != target.case_id
            or binding.store_id != target.store_id
        ):
            raise PermissionDenied("reply draft binding differs from its retained owner scope")
        if (
            note["question_purpose"] != target.kind
            or (target.kind == "facts" and binding is not None)
            or (
                target.kind == "feedback"
                and (
                    binding is None
                    or (binding.artifact_ref, binding.interaction_version)
                    != (target.artifact_ref, target.interaction_version)
                )
            )
        ):
            raise ManagerContractConflict("reply draft purpose or artifact binding changed")
        return min(note["expires_at"], binding.expires_at) if binding else note["expires_at"]

    @staticmethod
    def _current_draft(
        cur: Any, access: ConversationAccess, conversation_id: str, now: datetime
    ) -> ConversationDraft | None:
        cur.execute(
            "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
            (access.tenant_id, [DRAFT_NAMESPACE, access.actor_id], conversation_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        value = row["value"]
        if value["owner_actor_id"] != access.actor_id:
            raise PermissionDenied("draft owner differs from private scope")
        item = _draft(value["draft"])
        if item.conversation_id != conversation_id:
            raise PermissionDenied("draft conversation differs from private scope")
        return item if item.expires_at > now else None

    def get_draft(
        self, access: ConversationAccess, conversation_id: str
    ) -> ConversationDraft | None:
        with self._session(access) as cur:
            now = db_now(cur)
            self._load(cur, conversation_id, access, now=now)
            item = self._current_draft(cur, access, conversation_id, now)
            if item is None:
                return item
            cur.execute(
                "SELECT client_message_id::text FROM agent_conversation_messages "
                "WHERE tenant_id=%s AND conversation_id=%s AND client_message_id=ANY(%s::uuid[])",
                (
                    access.tenant_id,
                    conversation_id,
                    [value.client_message_id for value in item.pending],
                ),
            )
            received = {row["client_message_id"] for row in cur.fetchall()}
            item = replace(
                item,
                pending=tuple(
                    value for value in item.pending if value.client_message_id not in received
                ),
            )
            if item.pending_reply is not None:
                pending_reply = item.pending_reply
                cur.execute(
                    "SELECT idempotency_key,content_sha256 FROM agent_manager_question_replies "
                    "WHERE tenant_id=%s AND note_id=%s AND case_id=%s AND store_id=%s "
                    "AND owner_actor_id=%s "
                    "AND expires_at>clock_timestamp()",
                    (
                        access.tenant_id,
                        pending_reply.target.note_id,
                        pending_reply.target.case_id,
                        pending_reply.target.store_id,
                        access.actor_id,
                    ),
                )
                reply = cur.fetchone()
                if (
                    reply
                    and reply["idempotency_key"] == pending_reply.idempotency_key
                    and reply["content_sha256"] == sha256(pending_reply.body.encode()).hexdigest()
                ):
                    item = replace(item, pending_reply=None, reply_target=None)
            return item

    def save_draft(
        self,
        access: ConversationAccess,
        conversation_id: str,
        *,
        text: str,
        pending: tuple[PendingConversationSend, ...],
        selected_store_id: str | None,
        interaction_mode: str | None,
        expected_version: int,
        idempotency_key: str,
        reply_target: ConversationReplyTarget | None = None,
        pending_reply: PendingConversationReply | None = None,
        target_case_id: str | None = None,
        selected_workflow_id: str | None = None,
        expected_workflow_revision: int | None = None,
    ) -> ConversationDraft:
        if type(expected_version) is not int or expected_version < 0:
            raise InvalidValue("expected draft version must be nonnegative")
        digest = _hash(
            {
                "conversation_id": conversation_id,
                "text": text,
                "pending": [_pending_payload(item) for item in pending],
                "selected_store_id": selected_store_id,
                "interaction_mode": interaction_mode,
                "expected_version": expected_version,
                **({"reply_target": asdict(reply_target)} if reply_target is not None else {}),
                **({"pending_reply": asdict(pending_reply)} if pending_reply is not None else {}),
                **({"target_case_id": target_case_id} if target_case_id is not None else {}),
                **(
                    {
                        "selected_workflow_id": selected_workflow_id,
                        "expected_workflow_revision": expected_workflow_revision,
                    }
                    if selected_workflow_id is not None
                    else {}
                ),
            }
        )
        _request(idempotency_key, digest)
        with self._session(access) as cur:
            now = db_now(cur)
            conversation = self._load(cur, conversation_id, access, now=now, lock=True, write=True)
            expiry = min(conversation.expires_at, now + timedelta(days=1))
            if reply_target is not None:
                expiry = min(
                    expiry, self._reply_target_expiry(cur, access, conversation, reply_target)
                )
            for selected in (selected_store_id, *(item.selected_store_id for item in pending)):
                if selected is not None and selected not in conversation.store_ids:
                    raise PermissionDenied("draft selected store is outside the conversation")
            for target in (target_case_id, *(item.target_case_id for item in pending)):
                if target is not None:
                    _uuid(target, "target_case_id")
                    if (
                        cur.execute(
                            "SELECT * FROM app.manager_message_task_target(%s,%s,%s)",
                            (access.tenant_id, conversation_id, target),
                        ).fetchone()
                        is None
                    ):
                        raise PermissionDenied(
                            "draft Task target is outside its private conversation"
                        )
            self._workflow_selection(
                cur,
                access,
                selected_store_id,
                selected_workflow_id,
                expected_workflow_revision,
                for_draft=True,
            )
            for pending_send in pending:
                self._workflow_selection(
                    cur,
                    access,
                    pending_send.selected_store_id,
                    pending_send.selected_workflow_id,
                    pending_send.expected_workflow_revision,
                    for_draft=True,
                )
            namespace = [DRAFT_RECEIPTS, access.actor_id]
            cur.execute(
                "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
                (access.tenant_id, namespace, idempotency_key),
            )
            replay = cur.fetchone()
            if replay is not None:
                value = replay["value"]
                if (
                    value["request_hash"] != digest
                    or datetime.fromisoformat(value["expires_at"]) <= now
                ):
                    raise ManagerContractConflict("draft command changed or expired")
                return ConversationDraft(
                    conversation_id,
                    text,
                    pending,
                    selected_store_id,
                    interaction_mode,
                    value["version"],
                    datetime.fromisoformat(value["updated_at"]),
                    datetime.fromisoformat(value["expires_at"]),
                    reply_target=reply_target,
                    pending_reply=pending_reply,
                    target_case_id=target_case_id,
                    selected_workflow_id=selected_workflow_id,
                    expected_workflow_revision=expected_workflow_revision,
                )
            current = self._current_draft(cur, access, conversation_id, now)
            if expected_version != (current.version if current else 0):
                raise ManagerContractConflict("draft changed in another session")
            previous = (
                {value.client_message_id: value for value in current.pending} if current else {}
            )
            if (
                current
                and current.pending_reply
                and pending_reply
                and current.pending_reply != pending_reply
            ):
                raise ManagerContractConflict(
                    "a pending reply cannot change until its receipt is reconciled"
                )
            if any(
                value.client_message_id in previous and previous[value.client_message_id] != value
                for value in pending
            ):
                raise ManagerContractConflict(
                    "a pending send envelope cannot change under its identity"
                )
            item = ConversationDraft(
                conversation_id,
                text,
                pending,
                selected_store_id,
                interaction_mode,
                expected_version + 1,
                now,
                expiry,
                reply_target=reply_target,
                pending_reply=pending_reply,
                target_case_id=target_case_id,
                selected_workflow_id=selected_workflow_id,
                expected_workflow_revision=expected_workflow_revision,
            )
            payload = draft_payload(item)
            binding = {
                "owner_actor_id": access.actor_id,
                "store_ids": list(conversation.store_ids),
                "expires_at": item.expires_at.isoformat(),
                "retention_policy_ref": conversation.retention_policy_ref,
            }
            _put(
                cur,
                access.tenant_id,
                [DRAFT_NAMESPACE, access.actor_id],
                conversation_id,
                {**binding, "draft": payload},
            )
            _put(
                cur,
                access.tenant_id,
                namespace,
                idempotency_key,
                {
                    **binding,
                    "request_hash": digest,
                    "version": item.version,
                    "updated_at": item.updated_at.isoformat(),
                },
            )
            return item
