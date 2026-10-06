"""Current private review and explicit human acceptance; no execution readiness implied."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.application.use_cases.manager_conversations import _command_key
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import ManagerIntentDraft
from src.domain.entities.manager_intent_acceptance import (
    ManagerIntentAcceptedReview,
    ManagerIntentCommandReceipt,
    ManagerIntentDismissal,
    ManagerIntentDismissRequest,
    ManagerIntentReview,
    ManagerIntentReviewItem,
)
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import (
    ManagerConversationAccessPort,
    ManagerIntentAcceptancePort,
    ManagerIntentRepositoryPort,
)

if TYPE_CHECKING:
    from src.application.use_cases.manager_intent_families import ManagerIntentFamilies


class ManagerIntents:
    def __init__(
        self,
        drafts: ManagerIntentRepositoryPort,
        acceptance: ManagerIntentAcceptancePort,
        access: ManagerConversationAccessPort,
        *,
        now: Callable[[], datetime] | None = None,
        families: ManagerIntentFamilies | None = None,
    ) -> None:
        self._drafts, self._acceptance, self._access = drafts, acceptance, access
        self._now = now or (lambda: datetime.now(UTC))
        self.families = families

    def get(self, identity: ProductIdentity, intent_id: str) -> ManagerIntentDraft:
        access = self._access.resolve(identity)
        draft = self._drafts.get(intent_id, access, now=self._now())
        if draft is None:
            raise PermissionDenied("private intent review is unavailable")
        return draft

    def review_drafts(
        self, identity: ProductIdentity, message_id: str
    ) -> tuple[ManagerIntentReviewItem, ...]:
        access = self._access.resolve(identity)
        drafts = self._drafts.review_drafts(message_id, access, now=self._now())
        if drafts is None:
            raise PermissionDenied("private intent review is unavailable")
        return drafts

    def accepted_reviews(
        self,
        identity: ProductIdentity,
        items: tuple[ManagerIntentReviewItem, ...],
    ) -> tuple[ManagerIntentAcceptedReview, ...]:
        access = self._access.resolve(identity)
        return self._acceptance.accepted_reviews(items, access)

    def confirm(
        self,
        identity: ProductIdentity,
        reviews: tuple[ManagerIntentReview, ...],
        *,
        idempotency_key: str,
    ) -> ManagerIntentCommandReceipt:
        _command_key(idempotency_key)
        # Replay authorizes the operational receipt directly, independent of draft TTL.
        access = self._access.resolve(identity)
        return self._acceptance.confirm(reviews, access, idempotency_key=idempotency_key)

    def dismiss(
        self,
        identity: ProductIdentity,
        request: ManagerIntentDismissRequest,
        *,
        idempotency_key: str,
    ) -> ManagerIntentDismissal:
        _command_key(idempotency_key)
        access = self._access.resolve(identity)
        return self._acceptance.dismiss(request, access, idempotency_key=idempotency_key)
