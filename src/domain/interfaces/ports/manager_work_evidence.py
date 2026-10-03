"""Private source preparation never substitutes for acceptance, Decision or dispatch."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
    from src.domain.entities.manager_work_evidence import ManagerWorkEvidenceSnapshot
    from src.domain.interfaces.ports.sense import RunContext


class ManagerWorkEvidencePort(Protocol):
    def prepare(
        self,
        source: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
        *,
        item_index: int,
    ) -> ManagerWorkEvidenceSnapshot | None:
        """Read actual sources and commit a versioned observation under the current private claim.

        Return None for unsupported or responsibility/control requests owned elsewhere.
        """
        ...

    def planning_input(
        self,
        evidence: ManagerWorkEvidenceSnapshot,
        source: ManagerIntelligenceInput,
        context: RunContext,
        access: ConversationAccess,
    ) -> ManagerIntelligenceInput:
        """Re-read actual source and reject drift before returning a bounded plan input."""
        ...
