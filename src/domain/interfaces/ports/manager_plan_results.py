"""Private bounded plan candidates; never accepted business Decisions or effects."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from datetime import datetime

    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_intelligence import ManagerNextActionCandidate
    from src.domain.entities.manager_plan_preparation import ManagerPlanPreparation
    from src.domain.interfaces.ports.sense import RunContext


class ManagerPlanResultsPort(Protocol):
    def for_publication(
        self, context: RunContext, access: ConversationAccess
    ) -> tuple[ManagerPlanPreparation, ManagerNextActionCandidate, datetime]:
        """Current source, saved immutable candidate and actual checkpoint creation time."""
        ...

    def get(
        self, prepared: ManagerPlanPreparation, context: RunContext, access: ConversationAccess
    ) -> ManagerNextActionCandidate | None: ...
    def save(
        self,
        prepared: ManagerPlanPreparation,
        candidate: ManagerNextActionCandidate,
        context: RunContext,
        access: ConversationAccess,
    ) -> ManagerNextActionCandidate: ...
