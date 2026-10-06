"""Human confirm authority stays outside autonomous interpretation and tools."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_intent_acceptance import (
        ManagerAcceptedIntentSnapshot,
        ManagerIntentAcceptedReview,
        ManagerIntentCommandReceipt,
        ManagerIntentDismissal,
        ManagerIntentDismissRequest,
        ManagerIntentReview,
        ManagerIntentReviewItem,
    )
    from src.domain.entities.manager_responsibility import ManagerWorkScope
    from src.domain.interfaces.ports.manager_responsibilities import ManagerRepositoryActor


class ManagerIntentAcceptancePort(Protocol):
    def accepted_reviews(
        self,
        items: tuple[ManagerIntentReviewItem, ...],
        access: ConversationAccess,
    ) -> tuple[ManagerIntentAcceptedReview, ...]:
        """Read original receipts for exact current private reviews under current access.

        Creates no command or work. Rechecks private source ownership/current
        draft version, current store membership and operational retention. Each
        returned outcome belongs to its original receipt, never a replay alias
        or the current selected decision head. Missing/expired acceptance is not
        inferred from message processing or from a prior client response.
        """
        ...

    def confirm(
        self,
        reviews: tuple[ManagerIntentReview, ...],
        access: ConversationAccess,
        *,
        idempotency_key: str,
    ) -> ManagerIntentCommandReceipt:
        """Atomically preserve per-item outcomes and actual work under current human review.

        An accepted item owns immutable operational goal/receipt/Case/Decision
        links. It never proves active monitoring, dispatch, delivery or completion.
        Replay revalidates current authority, but not the expired private draft.
        """
        ...

    def dismiss(
        self,
        request: ManagerIntentDismissRequest,
        access: ConversationAccess,
        *,
        idempotency_key: str,
    ) -> ManagerIntentDismissal:
        """Record explicit non-acceptance of one exact current private review.

        Creates no work, decision, approval or authority. Shares the confirm write
        fence, so a later confirm reports the item as dismissed and an accepted item
        cannot be dismissed. The record expires with the private draft, so a replay
        after the draft TTL is not found.
        """
        ...

    def snapshot(
        self, snapshot_id: str, *, scope: ManagerWorkScope, actor: ManagerRepositoryActor
    ) -> ManagerAcceptedIntentSnapshot | None:
        """Accepting owner/current audited service; no inherited private conversation access."""
        ...
