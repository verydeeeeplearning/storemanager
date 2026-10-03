"""Interpretation candidates never substitute for canonical human acceptance."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_intelligence import (
        ManagerIntelligenceInput,
        ManagerInterpretationItem,
        ManagerNextActionCandidate,
    )


class ManagerIntelligencePort(Protocol):
    def interpret(
        self, value: ManagerIntelligenceInput
    ) -> tuple[ManagerInterpretationItem, ...]: ...

    def plan(self, value: ManagerIntelligenceInput) -> ManagerNextActionCandidate: ...
