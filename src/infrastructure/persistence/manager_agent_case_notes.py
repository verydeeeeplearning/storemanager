"""The sole private product reader for exact current agent Case notes."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from hashlib import sha256
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg.rows import dict_row

from src.domain.entities.manager_agent_followup import ManagerAgentCaseNote
from src.domain.entities.manager_case import ManagerCase, resume_manager_case_monitoring
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_question_reply import ManagerQuestionReply, validate_question_reply
from src.domain.entities.manager_task_feedback import ManagerTaskFeedback
from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseOwnerKind,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.manager_agent_operational_sources import bind_operational_actor
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger


class PostgresManagerAgentCaseNotes:
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory
        self._cases = PostgresManagerCaseRepository(conn_factory)

    def reply(
        self,
        note_id: str,
        access: ConversationAccess,
        *,
        store_id: str,
        body: str,
        idempotency_key: str,
        conversation_id: str | None = None,
    ) -> ManagerQuestionReply:
        return self._reply(
            note_id,
            access,
            store_id=store_id,
            body=body,
            idempotency_key=idempotency_key,
            conversation_id=conversation_id,
        )

    def reply_feedback(
        self,
        note_id: str,
        access: ConversationAccess,
        *,
        store_id: str,
        body: str,
        idempotency_key: str,
        artifact_ref: str,
        expected_interaction_version: int,
        conversation_id: str | None = None,
    ) -> ManagerQuestionReply:
        return self._reply(
            note_id,
            access,
            store_id=store_id,
            body=body,
            idempotency_key=idempotency_key,
            feedback=(artifact_ref, expected_interaction_version),
            conversation_id=conversation_id,
        )

    def _reply(
        self,
        note_id: str,
        access: ConversationAccess,
        *,
        store_id: str,
        body: str,
        idempotency_key: str,
        feedback: tuple[str, int] | None = None,
        conversation_id: str | None = None,
    ) -> ManagerQuestionReply:
        UUID(note_id), UUID(store_id)
        body = validate_question_reply(body, idempotency_key)
        digest = sha256(body.encode()).hexdigest()
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._note_scope(cur, access, store_id)
                bind_operational_actor(
                    cur, access, store_id, PostgresManagerRepositoryAccess(self._connect)
                )
                cur.execute(
                    "SELECT case_id,receipt_id,retention_policy_ref,question_purpose "
                    "FROM agent_manager_case_notes "
                    "WHERE tenant_id=%s AND note_id=%s AND store_id=%s AND owner_actor_id=%s",
                    (access.tenant_id, note_id, store_id, access.actor_id),
                )
                metadata = cur.fetchone()
                if metadata is None:
                    raise PermissionDenied("question is outside the current private scope")
                scope = GucTenantScope(access.tenant_id)
                case = self._cases.lock_in_transaction(
                    cur, str(metadata["case_id"]), scope, store_id=store_id
                )
                now = db_now(cur)
                from src.infrastructure.persistence.conversation_repository import (
                    PostgresManagerConversationRepository,
                )

                conversation = None
                if conversation_id is not None:
                    UUID(conversation_id)
                    conversation = PostgresManagerConversationRepository(self._connect)._load(
                        cur,
                        conversation_id,
                        access,
                        now=now,
                    )
                    if store_id not in conversation.store_ids:
                        raise PermissionDenied("reply conversation is outside the question's store")
                cur.execute(
                    "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
                    (
                        access.tenant_id,
                        ["manager_conversation_reply_links", access.actor_id],
                        note_id,
                    ),
                )
                link = cur.fetchone()
                if link is not None and link["value"]["conversation_id"] != conversation_id:
                    raise IllegalTransition("reply conversation binding changed")
                from src.infrastructure.persistence.manager_task_feedback import (
                    load_feedback_binding,
                )

                binding = load_feedback_binding(cur, access.tenant_id, access.actor_id, note_id)
                if feedback is None and metadata["question_purpose"] == "feedback":
                    raise IllegalTransition("artifact feedback is not a facts answer")
                if feedback is not None and (
                    metadata["question_purpose"] != "feedback"
                    or binding is None
                    or binding.case_id != case.case_id
                    or binding.store_id != store_id
                    or binding.tenant_id != access.tenant_id
                    or binding.owner_actor_id != access.actor_id
                    or binding.note_id != note_id
                    or binding.expires_at <= now
                    or (binding.artifact_ref, binding.interaction_version) != feedback
                ):
                    raise IllegalTransition("feedback no longer matches the retained request")
                cur.execute(
                    "SELECT * FROM agent_manager_question_replies "
                    "WHERE tenant_id=%s AND note_id=%s",
                    (access.tenant_id, note_id),
                )
                replay = cur.fetchone()
                if replay is not None:
                    if (
                        replay["idempotency_key"] != idempotency_key
                        or replay["content_sha256"] != digest
                        or replay["expires_at"] <= now
                        or (conversation_id is not None and link is None)
                    ):
                        raise IllegalTransition(
                            "question already answered or reply binding expired"
                        )
                    return self._reply_dto(replay)
                if link is not None or (
                    conversation is not None and conversation.status != "active"
                ):
                    raise IllegalTransition("reply conversation is no longer writable")
                if feedback is not None:
                    from src.infrastructure.persistence.manager_interaction import (
                        INTERACTION_NAMESPACE,
                        PostgresManagerInteraction,
                        _put,
                        interaction_payload,
                    )

                    cur.execute(
                        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                        (f"manager-interaction:{access.tenant_id}:{case.case_id}",),
                    )
                    interaction = PostgresManagerInteraction._get(
                        cur, access, store_id, case.case_id
                    )
                    if interaction is None:
                        raise IllegalTransition("feedback Task choice is unavailable")
                    resumed = interaction.answer_feedback(
                        feedback[0], expected_version=feedback[1], now=now
                    )
                    _put(
                        cur,
                        access.tenant_id,
                        [INTERACTION_NAMESPACE, access.actor_id],
                        case.case_id,
                        interaction_payload(resumed),
                    )
                cur.execute(
                    self._note_query() + "AND n.note_id=%s",
                    (access.tenant_id, store_id, access.actor_id, access.role, note_id),
                )
                note = cur.fetchone()
                if (
                    note is None
                    or note["kind"] != "question"
                    or not self._note_is_current(note, case, access, store_id, now)
                ):
                    raise IllegalTransition("question head or retention changed")
                cur.execute(
                    "SELECT r.status FROM graph_runs r JOIN agent_manager_case_tool_receipts t "
                    "ON t.tenant_id=r.tenant_id AND t.run_id=r.run_id "
                    "WHERE t.tenant_id=%s AND t.receipt_id=%s FOR SHARE OF r",
                    (access.tenant_id, metadata["receipt_id"]),
                )
                producer = cur.fetchone()
                if producer is None or producer["status"] not in {
                    "completed",
                    "cancelled",
                    "failed",
                    "policy_denied",
                    "timed_out",
                }:
                    raise IllegalTransition("question producer has not finished")
                due = now + timedelta(minutes=1)
                expires = min(note["note_expires_at"], note["receipt_expires_at"])
                if feedback is not None and binding is not None:
                    expires = min(expires, binding.expires_at)
                if expires <= due:
                    raise IllegalTransition("question has too little retained time to recheck")
                reply_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:question-reply:{access.tenant_id}:{note_id}:"
                        f"{access.actor_id}:{idempotency_key}",
                    )
                )
                ref = f"manager-owner-reply:{reply_id}"
                cur.execute(
                    "INSERT INTO agent_manager_question_replies(tenant_id,reply_id,note_id,"
                    "case_id,store_id,owner_actor_id,owner_role,idempotency_key,body,content_sha256,"
                    "case_version,next_check_at,created_at,expires_at,retention_policy_ref) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                    (
                        access.tenant_id,
                        reply_id,
                        note_id,
                        case.case_id,
                        store_id,
                        access.actor_id,
                        access.role,
                        idempotency_key,
                        body,
                        digest,
                        case.version + 1,
                        due,
                        now,
                        expires,
                        metadata["retention_policy_ref"],
                    ),
                )
                result = cur.fetchone()
                if conversation is not None:
                    from src.infrastructure.persistence.manager_interaction import _put

                    _put(
                        cur,
                        access.tenant_id,
                        ["manager_conversation_reply_links", access.actor_id],
                        note_id,
                        {
                            "tenant_id": access.tenant_id,
                            "owner_actor_id": access.actor_id,
                            "store_id": store_id,
                            "case_id": case.case_id,
                            "note_id": note_id,
                            "conversation_id": conversation_id,
                            "response_ref": ref,
                            "purpose": "feedback" if feedback else "facts",
                            "artifact_ref": feedback[0] if feedback else None,
                            "interaction_version": feedback[1] if feedback else None,
                            "created_at": now.isoformat(),
                            "expires_at": min(expires, conversation.expires_at).isoformat(),
                        },
                    )
                self._resume_in_transaction(
                    cur,
                    case,
                    access,
                    ref=ref,
                    event_id=reply_id,
                    due=due,
                    now=now,
                    reason_code="owner_feedback_answered"
                    if feedback
                    else "owner_question_answered",
                )
                return self._reply_dto(result)

    def _resume_in_transaction(
        self,
        cur: Any,
        case: ManagerCase,
        access: ConversationAccess,
        *,
        ref: str,
        event_id: str,
        due: datetime,
        now: datetime,
        reason_code: str,
    ) -> None:
        change = resume_manager_case_monitoring(
            case=case,
            expected_tenant_id=access.tenant_id,
            expected_store_id=case.store_id,
            monitoring_ref=ref,
            next_check_at=due,
            event_id=event_id,
            idempotency_key=ref,
            actor_ref=access.actor_id,
            occurred_at=now,
        )
        change = replace(change, case=replace(change.case, user_attention=UserAttention.DIGEST))
        updated = self._cases.compare_and_set_in_transaction(
            cur,
            change,
            case.version,
            GucTenantScope(access.tenant_id),
            store_id=case.store_id,
        )
        PostgresWakeupLedger(self._connect)._schedule_case(
            cur,
            updated,
            purpose=CASE_AGENT_FOLLOWUP,
            due_at=due,
            source_ref=ref,
            reason_code=reason_code,
            created_by=access.actor_id,
            now=now,
        )

    @staticmethod
    def _reply_dto(row: Any) -> ManagerQuestionReply:
        return ManagerQuestionReply(
            str(row["note_id"]),
            str(row["case_id"]),
            str(row["store_id"]),
            f"manager-owner-reply:{row['reply_id']}",
            row["case_version"],
            row["next_check_at"],
        )

    @staticmethod
    def _note_is_current(
        row: Any, case: ManagerCase, access: ConversationAccess, store_id: str, now: datetime
    ) -> bool:
        kind = row["kind"]
        if (
            kind not in {"result", "question"}
            or str(row["tenant_id"]) != access.tenant_id
            or str(row["case_id"]) != case.case_id
            or str(row["store_id"]) != store_id
            or case.tenant_id != access.tenant_id
            or case.store_id != store_id
            or case.owner_kind is not CaseOwnerKind.AGENT
            or str(row["owner_actor_id"]) != access.actor_id
            or str(row["acting_for_actor_id"]) != access.actor_id
            or row["acting_for_role"] != access.role
            or row["after_version"] != case.version
            or row["action"] != ("ask_owner" if kind == "question" else "record_result")
            or row["result_ref"] != f"manager-agent-case-{kind}:{row['note_id']}"
            or row["result_ref"] not in case.evidence_refs
            or not row["created_at"] <= now < min(row["note_expires_at"], row["receipt_expires_at"])
        ):
            return False
        return kind != "question" or (
            row["terminal"] is True
            and case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
            and case.user_attention is UserAttention.DECISION
            and case.next_user_action is not None
            and case.next_user_action.kind
            is (
                NextActionKind.PROVIDE_FEEDBACK
                if row["question_purpose"] == "feedback"
                else NextActionKind.PROVIDE_FACTS
            )
        )

    @staticmethod
    def _product_note(row: Any) -> ManagerAgentCaseNote:
        return ManagerAgentCaseNote(
            note_id=str(row["note_id"]),
            case_id=str(row["case_id"]),
            store_id=str(row["store_id"]),
            kind=row["kind"],
            result_ref=row["result_ref"],
            body=row["body"],
            created_at=row["created_at"],
            conflicting_instructions=row["conflicting_instructions"],
        )

    @staticmethod
    def _note_query() -> str:
        return (
            "SELECT n.note_id,n.case_id,n.store_id,n.tenant_id,n.owner_actor_id,n.kind,n.body,"
            "n.conflicting_instructions,n.question_purpose,n.created_at,"
            "n.expires_at AS note_expires_at,"
            "t.expires_at AS receipt_expires_at,"
            "t.acting_for_actor_id,t.acting_for_role,t.after_version,t.action,"
            "t.terminal,t.result_ref "
            "FROM agent_manager_case_notes n JOIN agent_manager_case_tool_receipts t "
            "ON t.tenant_id=n.tenant_id AND t.receipt_id=n.receipt_id AND t.case_id=n.case_id "
            "AND t.store_id=n.store_id AND t.acting_for_actor_id=n.owner_actor_id "
            "JOIN manager_cases c ON c.tenant_id=n.tenant_id AND c.case_id=n.case_id "
            "AND c.store_id=n.store_id AND c.version=t.after_version AND c.owner_kind='agent' "
            "WHERE n.tenant_id=%s AND n.store_id=%s AND n.owner_actor_id=%s "
            "AND t.acting_for_role=%s AND n.expires_at>clock_timestamp() "
            "AND t.expires_at>clock_timestamp() "
            "AND t.result_ref='manager-agent-case-'||n.kind||':'||n.note_id::text "
            "AND c.evidence_refs @> ARRAY[t.result_ref] "
        )

    @staticmethod
    def _note_scope(cur: Any, access: ConversationAccess, store_id: str) -> None:
        if access.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("private agent output requires its current original owner")
        require_store_in_scope(cur, access, store_id)

    def read_note(
        self, note_id: str, access: ConversationAccess, *, store_id: str
    ) -> ManagerAgentCaseNote | None:
        try:
            UUID(note_id), UUID(store_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("private note and store require actual UUIDs") from exc
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._note_scope(cur, access, store_id)
                cur.execute(
                    "SELECT n.note_id,n.case_id FROM agent_manager_case_notes n "
                    "WHERE n.tenant_id=%s AND n.store_id=%s AND n.note_id=%s "
                    "AND n.owner_actor_id=%s",
                    (access.tenant_id, store_id, note_id, access.actor_id),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                case = self._cases.lock_in_transaction(
                    cur, str(row["case_id"]), GucTenantScope(access.tenant_id), store_id=store_id
                )
                cur.execute(
                    self._note_query() + "AND n.note_id=%s",
                    (access.tenant_id, store_id, access.actor_id, access.role, note_id),
                )
                row = cur.fetchone()
                if row is None or not self._note_is_current(
                    row, case, access, store_id, db_now(cur)
                ):
                    return None
                return self._product_note(row)

    def pending_feedback(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        limit: int = 50,
        case_id: str | None = None,
    ) -> tuple[ManagerTaskFeedback, ...]:
        notes = self.pending_questions(
            access, store_id=store_id, limit=limit, case_id=case_id, _feedback=True
        )
        if not notes:
            return ()
        from src.infrastructure.persistence.manager_interaction import interaction_record
        from src.infrastructure.persistence.manager_task_feedback import feedback_binding

        by_id = {note.note_id: note for note in notes}
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._note_scope(cur, access, store_id)
                cur.execute(
                    "SELECT f.key,f.value AS feedback,s.value AS interaction,"
                    "a.body AS artifact_body,a.created_at AS artifact_created_at,"
                    "ar.receipt_id AS artifact_receipt "
                    "FROM agent_store f "
                    "JOIN agent_store s ON s.tenant_id=f.tenant_id "
                    "AND s.namespace=ARRAY['manager_task_interaction',%s] "
                    "AND s.key=f.value->>'case_id' "
                    "JOIN agent_manager_case_notes q ON q.tenant_id=f.tenant_id "
                    "AND q.note_id::text=f.key "
                    "JOIN agent_manager_case_tool_receipts qt ON qt.tenant_id=q.tenant_id "
                    "AND qt.receipt_id=q.receipt_id "
                    "LEFT JOIN agent_manager_case_notes a ON a.tenant_id=q.tenant_id "
                    "AND a.case_id=q.case_id AND a.store_id=q.store_id "
                    "AND a.owner_actor_id=q.owner_actor_id AND a.kind='result' "
                    "AND 'manager-agent-case-result:'||a.note_id::text=f.value->>'artifact_ref' "
                    "AND a.expires_at>clock_timestamp() "
                    "LEFT JOIN agent_manager_case_tool_receipts ar ON ar.tenant_id=a.tenant_id "
                    "AND ar.receipt_id=a.receipt_id AND ar.result_ref=f.value->>'artifact_ref' "
                    "AND ar.after_version=qt.before_version AND ar.expires_at>clock_timestamp() "
                    "WHERE f.tenant_id=%s "
                    "AND f.namespace=ARRAY['manager_task_feedback',%s] AND f.key=ANY(%s)",
                    (access.actor_id, access.tenant_id, access.actor_id, list(by_id)),
                )
                rows = cur.fetchall()
                result = []
                now = db_now(cur)
                for row in rows:
                    binding = feedback_binding(row["feedback"])
                    selected = interaction_record(row["interaction"])
                    note = by_id[row["key"]]
                    if (
                        binding.note_id == note.note_id
                        and binding.case_id == note.case_id
                        and binding.tenant_id == selected.tenant_id == access.tenant_id
                        and binding.owner_actor_id == selected.owner_actor_id == access.actor_id
                        and binding.store_id == selected.store_id == store_id
                        and binding.case_id == selected.case_id
                        and selected.mode == "collaborative"
                        and binding.interaction_version == selected.version
                        and binding.artifact_ref == selected.feedback_artifact_ref
                        and min(binding.expires_at, selected.expires_at) > now
                    ):
                        if row["artifact_receipt"] is None or row["artifact_body"] is None:
                            raise InvalidValue("the feedback artifact is no longer available")
                        result.append(
                            ManagerTaskFeedback(
                                binding,
                                note.body,
                                note.created_at,
                                row["artifact_body"],
                                row["artifact_created_at"],
                            )
                        )
                return tuple(sorted(result, key=lambda item: item.created_at, reverse=True))

    def pending_questions(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        limit: int = 50,
        case_id: str | None = None,
        _feedback: bool = False,
    ) -> tuple[ManagerAgentCaseNote, ...]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("pending private questions require a bounded limit")
        if case_id is not None:
            UUID(case_id)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._note_scope(cur, access, store_id)
                cur.execute(
                    "SELECT n.note_id,n.case_id FROM agent_manager_case_notes n "
                    "JOIN agent_manager_case_tool_receipts t ON t.tenant_id=n.tenant_id "
                    "AND t.receipt_id=n.receipt_id AND t.case_id=n.case_id "
                    "AND t.store_id=n.store_id "
                    "JOIN manager_cases c ON c.tenant_id=n.tenant_id AND c.case_id=n.case_id "
                    "AND c.store_id=n.store_id AND c.version=t.after_version "
                    "WHERE n.tenant_id=%s AND n.store_id=%s AND n.owner_actor_id=%s "
                    "AND t.acting_for_actor_id=%s AND t.acting_for_role=%s "
                    "AND n.kind='question' AND t.action='ask_owner' AND t.terminal "
                    "AND c.owner_kind='agent' AND c.lifecycle='needs_takeover' "
                    "AND c.user_attention='decision' "
                    "AND c.next_user_action->>'kind'=%s "
                    "AND n.expires_at>clock_timestamp() AND t.expires_at>clock_timestamp() "
                    "AND n.question_purpose=%s "
                    "AND (%s::uuid IS NULL OR n.case_id=%s::uuid) "
                    "ORDER BY n.created_at DESC,n.note_id DESC LIMIT %s",
                    (
                        access.tenant_id,
                        store_id,
                        access.actor_id,
                        access.actor_id,
                        access.role,
                        (
                            NextActionKind.PROVIDE_FEEDBACK
                            if _feedback
                            else NextActionKind.PROVIDE_FACTS
                        ).value,
                        "feedback" if _feedback else "facts",
                        case_id,
                        case_id,
                        limit,
                    ),
                )
                candidates = cur.fetchall()
                if not candidates:
                    return ()
                cases = {
                    case_id: self._cases.lock_in_transaction(
                        cur, case_id, GucTenantScope(access.tenant_id), store_id=store_id
                    )
                    for case_id in sorted({str(row["case_id"]) for row in candidates})
                }
                cur.execute(
                    self._note_query() + "AND n.kind='question' AND n.note_id=ANY(%s) "
                    "ORDER BY n.created_at DESC,n.note_id DESC",
                    (
                        access.tenant_id,
                        store_id,
                        access.actor_id,
                        access.role,
                        [row["note_id"] for row in candidates],
                    ),
                )
                rows, now = cur.fetchall(), db_now(cur)
                return tuple(
                    self._product_note(row)
                    for row in rows
                    if str(row["case_id"]) in cases
                    and self._note_is_current(
                        row, cases[str(row["case_id"])], access, store_id, now
                    )
                )


if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerAgentCaseNotesPort

    def _notes_satisfy_the_port(
        adapter: PostgresManagerAgentCaseNotes,
    ) -> ManagerAgentCaseNotesPort:
        return adapter
