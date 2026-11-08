"""기존 manager builder를 서버의 신뢰된 실행 의존성과 연결합니다."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, ClassVar

from langchain.agents.middleware import AgentMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph_sdk.runtime import ServerRuntime
from src.infrastructure.agents.apps import DEFAULT_MAX_MODEL_CALLS
from src.infrastructure.agents.config.container import Container
from src.infrastructure.agents.manager_agent import build_manager_agent
from src.infrastructure.agents.middleware.manager_context import ProfileLoader

from agents.shared.factory import (
    BaseBindings,
    GraphRequest,
    build_registered_graph,
    guarded_container,
)


@dataclass(frozen=True, kw_only=True)
class ManagerBindings(BaseBindings):
    graph_kind: ClassVar[str] = "manager"
    container: Container
    model: BaseChatModel
    tools: Sequence[BaseTool]
    profile_loader: ProfileLoader
    extra_middleware: Sequence[AgentMiddleware[Any, Any]] = ()
    prefix_middleware: Sequence[AgentMiddleware[Any, Any]] = ()
    subagent_tools: Mapping[str, Sequence[BaseTool]] | None = None
    max_model_calls: int = DEFAULT_MAX_MODEL_CALLS

    async def build(self, config: RunnableConfig, request: GraphRequest) -> Any:
        return await asyncio.to_thread(
            build_manager_agent,
            guarded_container(self.container, self.assert_current),
            model=self.model,
            tools=self.tools,
            profile_loader=self.profile_loader,
            checkpointer=None,
            extra_middleware=self.extra_middleware,
            prefix_middleware=self.prefix_middleware,
            subagent_tools=self.subagent_tools,
            assert_runnable=self.assert_current,
            max_model_calls=self.max_model_calls,
        )


async def make_graph(config: RunnableConfig, runtime: ServerRuntime) -> Any:
    return await build_registered_graph("manager", ManagerBindings, config, runtime)
