"""Current owned clarification/unsupported results, distinct from accepted work."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
    from src.domain.entities.manager_message_item_result import ManagerMessageItemResult
    from src.domain.interfaces.ports.sense import RunContext


class ManagerMessageItemResultsPort(Protocol):
    def resolve(
        self,
        source: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
        *,
        item_index: int,
    ) -> ManagerMessageItemResult | None:
        """None is an unassembled owner; never disguise it as a completed answer."""
        ...
