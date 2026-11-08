from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_conversation_draft import (
        ConversationDraft,
        ConversationReplyTarget,
        PendingConversationReply,
        PendingConversationSend,
    )


class ManagerConversationDraftsPort(Protocol):
    def get_draft(
        self, access: ConversationAccess, conversation_id: str
    ) -> ConversationDraft | None: ...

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
        """Owner/current scope/expiry + CAS and idempotent transaction, before any send."""
        ...
