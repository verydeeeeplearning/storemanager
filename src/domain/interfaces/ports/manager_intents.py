"""Private interpretation publication is separate from accepted-work authority."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess, ConversationMessage
    from src.domain.entities.manager_events import ManagerEvent
    from src.domain.entities.manager_intent import ManagerIntentDraft
    from src.domain.entities.manager_intent_acceptance import ManagerIntentReviewItem
    from src.domain.entities.manager_next_action import ManagerNextAction


class ManagerIntentRepositoryPort(Protocol):
    def publish_text(
        self,
        drafts: tuple[ManagerIntentDraft, ...],
        decisions: tuple[ManagerNextAction, ...],
        events: tuple[ManagerEvent, ...],
        body: str,
        access: ConversationAccess,
        *,
        processor_owner: str,
        expected_generation: int,
        now: datetime,
    ) -> tuple[ManagerIntentDraft, ...]:
        """Prepare private answer content and publish every result in one transaction."""
        ...

    def publish(
        self,
        drafts: tuple[ManagerIntentDraft, ...],
        decisions: tuple[ManagerNextAction, ...],
        events: tuple[ManagerEvent, ...],
        result: ConversationMessage,
        access: ConversationAccess,
        *,
        processor_owner: str,
        expected_generation: int,
        now: datetime,
    ) -> tuple[ManagerIntentDraft, ...]:
        """Atomically publish review drafts/initial decisions/result and finish the live claim.

        No accepted Case/responsibility, effect, due or dispatch is implied. Same
        exact result replays; changed payload, source generation or private scope
        conflicts. All model calls happen before this short transaction.
        """
        ...

    def get(
        self,
        intent_id: str,
        access: ConversationAccess,
        *,
        now: datetime,
    ) -> ManagerIntentDraft | None:
        """Current owner/full conversation scope only, including a tenant-wide reader."""
        ...

    def for_message(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        now: datetime,
    ) -> tuple[ManagerIntentDraft, ...]:
        """Restore the original item IDs after publication/ACK loss."""
        ...

    def review_drafts(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        now: datetime,
    ) -> tuple[ManagerIntentReviewItem, ...] | None:
        """Read-only review restore for one source message, in item order.

        Each item carries its private review state, so a dismissed draft stays
        visible as dismissed instead of disappearing.

        Unlike `for_message`, takes no processing lock. A message hidden by RLS returns
        None; a visible message outside the current owner/store scope raises
        PermissionDenied. An empty tuple means no draft has been published yet.
        """
        ...
