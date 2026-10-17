"""Only admitted real business selections enter the durable repetition boundary."""

from collections.abc import Mapping
from typing import Any

from src.domain.entities.manager_agent_action_choice import (
    MANAGER_BUSINESS_TOOL_NAMES,
    ManagerAgentActionChoiceOutcome,
    action_choice_token,
)
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ManagerAgentActionChoicesPort, RunContext


class ManagerAgentActionChoices:
    def __init__(self, repository: ManagerAgentActionChoicesPort) -> None:
        self._repository = repository

    def choose(
        self,
        context: RunContext,
        *,
        tool_name: str,
        selection_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
    ) -> ManagerAgentActionChoiceOutcome:
        if (
            tool_name not in MANAGER_BUSINESS_TOOL_NAMES
            or tool_name not in context.policy.allowed_tools
            or tool_name in context.policy.forbidden_actions
        ):
            raise PermissionDenied("business choice is outside the frozen tool policy")
        action_choice_token(selection_id, "selection_id")
        action_choice_token(tool_call_id, "tool_call_id")
        return self._repository.choose(
            context,
            tool_name=tool_name,
            selection_id=selection_id,
            tool_call_id=tool_call_id,
            arguments=arguments,
        )
