from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_question_reply import ManagerQuestionReply, validate_question_reply
from src.domain.entities.manager_task_feedback import ManagerTaskFeedback
from src.domain.interfaces.ports import ManagerConversationAccessPort, ManagerTaskFeedbackPort


class ManagerTaskFeedbackService:
    def __init__(
        self, store: ManagerTaskFeedbackPort, access: ManagerConversationAccessPort
    ) -> None:
        self._store, self._access = store, access

    def list(
        self, identity: ProductIdentity, *, store_id: str, case_id: str | None = None
    ) -> tuple[ManagerTaskFeedback, ...]:
        return self._store.pending_feedback(
            self._access.resolve(identity), store_id=store_id, case_id=case_id
        )

    def reply(
        self,
        identity: ProductIdentity,
        *,
        note_id: str,
        store_id: str,
        body: str,
        idempotency_key: str,
        artifact_ref: str,
        expected_interaction_version: int,
        conversation_id: str | None = None,
    ) -> ManagerQuestionReply:
        body = validate_question_reply(body, idempotency_key)
        return self._store.reply_feedback(
            note_id,
            self._access.resolve(identity),
            store_id=store_id,
            body=body,
            idempotency_key=idempotency_key,
            artifact_ref=artifact_ref,
            expected_interaction_version=expected_interaction_version,
            conversation_id=conversation_id,
        )
