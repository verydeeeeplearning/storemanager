from typing import Any

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation_draft import (
    ConversationDraft,
    ConversationReplyTarget,
    PendingConversationReply,
    PendingConversationSend,
)
from src.domain.entities.store_workflow import validate_workflow_selection
from src.domain.interfaces.ports import ManagerConversationAccessPort, ManagerConversationDraftsPort


class ManagerConversationDrafts:
    def __init__(
        self, store: ManagerConversationDraftsPort, access: ManagerConversationAccessPort
    ) -> None:
        self._store, self._access = store, access

    def get(self, identity: ProductIdentity, conversation_id: str) -> ConversationDraft | None:
        return self._store.get_draft(self._access.resolve(identity), conversation_id)

    def save(
        self,
        identity: ProductIdentity,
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
        validate_workflow_selection(
            selected_workflow_id,
            expected_workflow_revision,
            selected_store_id=selected_store_id,
            target_case_id=target_case_id,
            interaction_mode=interaction_mode,
        )
        options: dict[str, Any] = {}
        if target_case_id is not None:
            options["target_case_id"] = target_case_id
        if selected_workflow_id is not None:
            options["selected_workflow_id"] = selected_workflow_id
            options["expected_workflow_revision"] = expected_workflow_revision
        return self._store.save_draft(
            self._access.resolve(identity),
            conversation_id,
            text=text,
            pending=pending,
            selected_store_id=selected_store_id,
            interaction_mode=interaction_mode,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
            reply_target=reply_target,
            pending_reply=pending_reply,
            **options,
        )
