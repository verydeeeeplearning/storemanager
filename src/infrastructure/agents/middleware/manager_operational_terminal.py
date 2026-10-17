"""Parent-only explicit LangChain END edge after one verified terminal Case receipt."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, hook_config

from src.domain.entities.manager_agent_followup import ManagerAgentCaseToolReceipt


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
