"""Parent-only explicit LangChain END edge after one verified terminal Case receipt."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from src.domain.entities.manager_agent_followup import ManagerAgentCaseToolReceipt
from src.domain.errors import PermissionDenied


class OperationalTerminalMiddleware(AgentMiddleware[Any, Any]):
    """Place before ordinary fresh model guards; research children never inherit it."""

    def __init__(self, probe: Callable[[], ManagerAgentCaseToolReceipt | None]) -> None:
        super().__init__()
        self._probe = probe

    @hook_config(can_jump_to=["end"])
    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        return {"jump_to": "end"} if self._probe() is not None else None

    @hook_config(can_jump_to=["end"])
    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        receipt = await asyncio.to_thread(self._probe)
        return {"jump_to": "end"} if receipt is not None else None

    @staticmethod
    def _not_executed(request: ToolCallRequest) -> ToolMessage:
        return ToolMessage(
            content='{"status":"not_executed","reason":"terminal_case_committed"}',
            tool_call_id=request.tool_call["id"],
            name=request.tool_call["name"],
            status="error",
        )

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        if self._probe() is not None:
            return self._not_executed(request)
        try:
            return handler(request)
        except PermissionDenied:
            # Another call in this batch may have committed the terminal receipt meanwhile.
            if self._probe() is None:
                raise
            return self._not_executed(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        if await asyncio.to_thread(self._probe) is not None:
            return self._not_executed(request)
        try:
            return await handler(request)
        except PermissionDenied:
            if await asyncio.to_thread(self._probe) is None:
                raise
            return self._not_executed(request)


class PublishedAnswerEndMiddleware(AgentMiddleware[Any, Any]):
    """The parent ends only after its persistence owner verifies the stored result."""

    def __init__(self, probe: Callable[[], bool]) -> None:
        super().__init__()
        self._probe = probe

    @hook_config(can_jump_to=["end"])
    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        return {"jump_to": "end"} if self._probe() else None

    @hook_config(can_jump_to=["end"])
    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        return {"jump_to": "end"} if await asyncio.to_thread(self._probe) else None
