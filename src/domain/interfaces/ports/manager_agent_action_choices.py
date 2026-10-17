"""Durable server-only choice witness, after frozen tool policy admission."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    # ports must not import entities at runtime (entities -> ports is the allowed direction).
    from src.domain.entities.manager_agent_action_choice import ManagerAgentActionChoiceOutcome
    from src.domain.interfaces.ports.sense import RunContext


class ManagerAgentActionChoicesPort(Protocol):
    def choose(
        self,
        context: RunContext,
        *,
        tool_name: str,
        selection_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
    ) -> ManagerAgentActionChoiceOutcome:
        """Validate current source/lease and semantic preflight before any witness.

        The third equal consecutive signature hands over on the same transaction;
        no original business handler may run after a handed_over result.
        """
        ...
