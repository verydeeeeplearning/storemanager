"""현재 private owner의 초안·목표·명시적 접수 계약. 결정 원장은 생성하지 않습니다."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.autonomous_manager_intents import (
        AutonomousIntentDeclaration,
        ManagerGoalProposal,
        ManagerIntentPrivateReviewDetails,
    )
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_intent import ManagerIntentDraft
    from src.domain.entities.manager_intent_acceptance import (
        ManagerIntentAcceptedReview,
        ManagerIntentCommandReceipt,
        ManagerIntentDismissal,
        ManagerIntentDismissRequest,
        ManagerIntentReview,
        ManagerIntentReviewItem,
    )
    from src.domain.interfaces.ports import RunContext


class AutonomousManagerIntentsPort(Protocol):
    def propose(
        self,
        context: RunContext,
        access: ConversationAccess,
        *,
        declarations: tuple[AutonomousIntentDeclaration, ...],
        goal_title: str | None,
        tool_call_id: str,
    ) -> ManagerGoalProposal: ...
    def get(
        self, intent_id: str, access: ConversationAccess, *, now: datetime
    ) -> ManagerIntentDraft | None: ...
    def review_drafts(
        self, message_id: str, access: ConversationAccess, *, now: datetime
    ) -> tuple[ManagerIntentReviewItem, ...] | None: ...
    def accepted_reviews(
        self, items: tuple[ManagerIntentReviewItem, ...], access: ConversationAccess
    ) -> tuple[ManagerIntentAcceptedReview, ...]: ...
    def review_details(
        self, drafts: tuple[ManagerIntentDraft, ...], access: ConversationAccess, *, now: datetime
    ) -> Mapping[str, ManagerIntentPrivateReviewDetails]: ...
    def confirm(
        self,
        reviews: tuple[ManagerIntentReview, ...],
        access: ConversationAccess,
        *,
        idempotency_key: str,
    ) -> ManagerIntentCommandReceipt: ...
    def dismiss(
        self,
        request: ManagerIntentDismissRequest,
        access: ConversationAccess,
        *,
        idempotency_key: str,
    ) -> ManagerIntentDismissal: ...
