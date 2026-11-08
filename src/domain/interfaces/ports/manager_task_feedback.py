from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_question_reply import ManagerQuestionReply
    from src.domain.entities.manager_task_feedback import ManagerTaskFeedback


class ManagerTaskFeedbackPort(Protocol):
    def pending_feedback(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        limit: int = 50,
        case_id: str | None = None,
    ) -> tuple[ManagerTaskFeedback, ...]: ...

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
    ) -> ManagerQuestionReply: ...
