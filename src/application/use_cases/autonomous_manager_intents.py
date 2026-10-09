"""초안과 목표의 private 검토 API. 사람 접수 전에 운영 업무를 만들지 않습니다."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from src.application.use_cases.manager_conversations import _command_key
from src.application.use_cases.product_actions import ProductIdentity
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
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import (
    AutonomousManagerIntentsPort,
    ManagerConversationAccessPort,
    RunContext,
)


class AutonomousManagerIntents:
    def __init__(
        self,
        repository: AutonomousManagerIntentsPort,
        access: ManagerConversationAccessPort,
        *,
        run_access: Callable[[RunContext], ConversationAccess] | None = None,
        assert_current: Callable[[RunContext], None] | None = None,
    ) -> None:
        self._repository, self._access = repository, access
        self._run_access, self._assert_current = run_access, assert_current

    def propose(
        self,
        context: RunContext,
        *,
        declarations: tuple[AutonomousIntentDeclaration, ...],
        goal_title: str | None,
        tool_call_id: str,
    ) -> ManagerGoalProposal:
        if self._run_access is None or self._assert_current is None:
            raise PermissionDenied("autonomous proposals require current run/source authority")
        self._assert_current(context)
        return self._repository.propose(
            context,
            self._run_access(context),
            declarations=declarations,
            goal_title=goal_title,
            tool_call_id=tool_call_id,
        )

    def get(self, identity: ProductIdentity, intent_id: str) -> ManagerIntentDraft:
        value = self._repository.get(
            intent_id, self._access.resolve(identity), now=datetime.now(UTC)
        )
        if value is None:
            raise PermissionDenied("private intent review is unavailable")
        return value

    def review_drafts(
        self, identity: ProductIdentity, message_id: str
    ) -> tuple[ManagerIntentReviewItem, ...]:
        value = self._repository.review_drafts(
            message_id, self._access.resolve(identity), now=datetime.now(UTC)
        )
        if value is None:
            raise PermissionDenied("private intent review is unavailable")
        return value

    def accepted_reviews(
        self, identity: ProductIdentity, items: tuple[ManagerIntentReviewItem, ...]
    ) -> tuple[ManagerIntentAcceptedReview, ...]:
        return self._repository.accepted_reviews(items, self._access.resolve(identity))

    def review_details(
        self, identity: ProductIdentity, drafts: tuple[ManagerIntentDraft, ...]
    ) -> Mapping[str, ManagerIntentPrivateReviewDetails]:
        return self._repository.review_details(
            drafts, self._access.resolve(identity), now=datetime.now(UTC)
        )

    def confirm(
        self,
        identity: ProductIdentity,
        reviews: tuple[ManagerIntentReview, ...],
        *,
        idempotency_key: str,
    ) -> ManagerIntentCommandReceipt:
        _command_key(idempotency_key)
        return self._repository.confirm(
            reviews, self._access.resolve(identity), idempotency_key=idempotency_key
        )

    def dismiss(
        self,
        identity: ProductIdentity,
        request: ManagerIntentDismissRequest,
        *,
        idempotency_key: str,
    ) -> ManagerIntentDismissal:
        _command_key(idempotency_key)
        return self._repository.dismiss(
            request, self._access.resolve(identity), idempotency_key=idempotency_key
        )
