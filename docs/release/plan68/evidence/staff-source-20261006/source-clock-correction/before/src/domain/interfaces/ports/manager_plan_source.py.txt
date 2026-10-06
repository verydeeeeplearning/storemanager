"""Recreate private planning material from an actual frozen request, never from client previews."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_plan_preparation import ManagerPlanPreparation
    from src.domain.interfaces.ports.sense import RunContext


class ManagerPlanSourcePort(Protocol):
    def restore(self, context: RunContext, access: ConversationAccess) -> ManagerPlanPreparation:
        """Recheck producer/private source/evidence/current policy and exact frozen preview."""
        ...

    def for_publication(
        self, context: RunContext, access: ConversationAccess
    ) -> ManagerPlanPreparation:
        """Allow current live or successful completed provenance, without reopening execution."""
        ...
