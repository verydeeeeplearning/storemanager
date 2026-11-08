from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_interaction import MessageTaskInteractionResult
    from src.domain.interfaces.ports import RunContext


class ManagerMessageTaskCommandsPort(Protocol):
    def context(self, context: RunContext) -> str: ...

    def change(
        self, context: RunContext, *, mode: str, source_quote: str, tool_call_id: str
    ) -> MessageTaskInteractionResult: ...
