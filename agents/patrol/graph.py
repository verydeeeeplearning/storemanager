"""기존 patrol의 도구·middleware·권한을 보존합니다."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, ClassVar

from deepagents import SubAgent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph_sdk.runtime import ServerRuntime
from src.infrastructure.agents.apps import DEFAULT_MAX_MODEL_CALLS, build_patrol_agent
from src.infrastructure.agents.config.container import Container

from agents.shared.factory import (
    BaseBindings,
    GraphRequest,
    build_registered_graph,
    guarded_container,
)


@dataclass(frozen=True, kw_only=True)
class PatrolBindings(BaseBindings):
    graph_kind: ClassVar[str] = "patrol"
    container: Container
    model: BaseChatModel
    subagents: Sequence[SubAgent] = ()
    max_model_calls: int = DEFAULT_MAX_MODEL_CALLS

    async def build(self, config: RunnableConfig, request: GraphRequest) -> Any:
        return await asyncio.to_thread(
            build_patrol_agent,
            guarded_container(self.container, self.assert_current),
            model=self.model,
            subagents=self.subagents,
            checkpointer=None,
            max_model_calls=self.max_model_calls,
        )


async def make_graph(config: RunnableConfig, runtime: ServerRuntime) -> Any:
    return await build_registered_graph("patrol", PatrolBindings, config, runtime)
