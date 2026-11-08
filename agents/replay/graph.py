"""일회용 표·현재 멤버십·원천 검사는 기존 평가 서버 공급자가 계속 담당합니다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, ClassVar

from langchain_core.runnables import RunnableConfig
from langgraph_sdk.runtime import ServerRuntime
from src.infrastructure.evaluation import agent_server

from agents.shared.factory import BaseBindings, GraphRequest, build_registered_graph


@dataclass(frozen=True, kw_only=True)
class ReplayBindings(BaseBindings):
    graph_kind: ClassVar[str] = "replay"
    storage_check: Callable[[], None] | None = None

    def with_storage_check(self, check: Callable[[], None]) -> ReplayBindings:
        return replace(super().with_storage_check(check), storage_check=check)

    async def build(self, config: RunnableConfig, request: GraphRequest) -> Any:
        # Never use a caller-provided grant identity or execution flag.
        trusted_config: RunnableConfig = {
            **config,
            "configurable": {
                **config.get("configurable", {}),
                "langgraph_auth_user": request.user,
                "__is_for_execution__": request.executing,
            },
        }
        return await agent_server.make_graph(trusted_config, authority_check=self.storage_check)


async def make_graph(config: RunnableConfig, runtime: ServerRuntime) -> Any:
    return await build_registered_graph("replay", ReplayBindings, config, runtime)
