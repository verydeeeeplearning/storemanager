"""Current private questions are actual operational notes, never synthetic user messages."""

from __future__ import annotations

from src.domain.entities.manager_agent_followup import ManagerAgentCaseNote
from src.domain.entities.manager_memory import memory_uuid
from src.domain.entities.manager_question_reply import ManagerQuestionReply, validate_question_reply
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ManagerAgentCaseNotesPort, ManagerConversationAccessPort
from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class ManagerAgentQuestions:
    def __init__(
        self, notes: ManagerAgentCaseNotesPort, access: ManagerConversationAccessPort
    ) -> None:
        self._notes, self._access = notes, access

    def reply(
        self,
        identity: AuthoringIdentity,
        *,
        note_id: str,
        store_id: str,
        body: str,
        idempotency_key: str,
        conversation_id: str | None = None,
    ) -> ManagerQuestionReply:
        memory_uuid(note_id, "note_id")
        memory_uuid(store_id, "store_id")
        if conversation_id is not None:
            memory_uuid(conversation_id, "conversation_id")
        text = validate_question_reply(body, idempotency_key)
        access = self._access.resolve(identity)
        if (
            access.role not in {"owner", "hq_admin", "store_manager"}
            or store_id not in access.authorized_store_ids
        ):
            raise PermissionDenied("question reply requires the current private store scope")
        if conversation_id is not None:
            return self._notes.reply(
                note_id,
                access,
                store_id=store_id,
                body=text,
                idempotency_key=idempotency_key,
                conversation_id=conversation_id,
            )
        return self._notes.reply(
            note_id, access, store_id=store_id, body=text, idempotency_key=idempotency_key
        )

    def list(
        self, identity: AuthoringIdentity, *, store_id: str, case_id: str | None = None
    ) -> tuple[ManagerAgentCaseNote, ...]:
        memory_uuid(store_id, "store_id")
        if case_id is not None:
            memory_uuid(case_id, "case_id")
        access = self._access.resolve(identity)
        if (
            access.role not in {"owner", "hq_admin", "store_manager"}
            or store_id not in access.authorized_store_ids
        ):
            raise PermissionDenied("questions require the current private acceptor store scope")
        if case_id is not None:
            return self._notes.pending_questions(
                access, store_id=store_id, case_id=case_id, limit=50
            )
        return self._notes.pending_questions(access, store_id=store_id, limit=50)
