"""PLAN76 P1: 사용자 설정이 아니라 서버 조립이 graph의 권한·의존성을 정합니다.

P2/P3/P4 전까지 합성 자료용 공급자만 설치합니다. 여기서는 인증, 업무 원장, 모델 선택,
도구 정책, checkpoint 또는 Agent 루프를 새로 구현하지 않습니다.
"""

from __future__ import annotations

import asyncio
import os
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, ClassVar, Self

from langchain_core.runnables import RunnableConfig
from langgraph_sdk.runtime import ServerRuntime
from src.domain.errors import DomainError, PermissionDenied
from src.infrastructure.agents.config.container import Container
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware


class GraphServerNotConfigured(DomainError):
    """기존 운영 조립으로 자동 낙하하지 않고 실행을 닫습니다."""


@dataclass(frozen=True, slots=True)
class AgentScope:
    tenant_id: str
    store_id: str
    actor_id: str


@dataclass(frozen=True, slots=True)
class GraphRequest:
    graph_kind: str
    scope: AgentScope
    access_context: str
    thread_id: str | None
    user: Any

    @property
    def executing(self) -> bool:
        return self.access_context == "threads.create_run"


@dataclass(frozen=True, kw_only=True)
class BaseBindings(ABC):
    scope: AgentScope
    assert_current: Callable[[], None]
    graph_kind: ClassVar[str]
    callbacks: tuple[Any, ...] = ()

    def with_storage_check(self, check: Callable[[], None]) -> Self:
        original = self.assert_current

        def combined() -> None:
            check()
            original()

        updates: dict[str, Any] = {"assert_current": combined}
        container = getattr(self, "container", None)
        if container is not None:
            guarded_container(container, original)
            updates["container"] = replace(
                container, run_guard=RunAuthorityMiddleware(assert_runnable=combined)
            )
        return replace(self, **updates)

    @abstractmethod
    async def build(self, config: RunnableConfig, request: GraphRequest) -> Any:
        """선택한 기존 builder로 동일한 graph를 만듭니다."""


GraphProvider = Callable[[GraphRequest], BaseBindings]
_provider: GraphProvider | None = None


def configure_graph_provider(provider: GraphProvider | None) -> None:
    """프로세스의 신뢰된 composition root에서만 호출합니다. 요청에는 이 설정이 없습니다."""
    if provider is not None and any(
        os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}
        for name in (
            "LANGSMITH_TRACING",
            "LANGSMITH_TRACING_V2",
            "LANGCHAIN_TRACING",
            "LANGCHAIN_TRACING_V2",
        )
    ):
        raise GraphServerNotConfigured("automatic tracing bypasses the projection boundary")
    global _provider
    _provider = provider


def require_graph_provider() -> GraphProvider:
    if _provider is None:
        raise GraphServerNotConfigured("no trusted graph provider is installed")
    return _provider


def _field(value: Any, name: str) -> Any:
    return value.get(name) if isinstance(value, Mapping) else getattr(value, name, None)


def _scope(user: Any) -> AgentScope:
    values = {name: _field(user, name) for name in ("tenant_id", "store_id", "actor_id")}
    if any(not isinstance(value, str) or not value.strip() for value in values.values()):
        raise PermissionDenied("authenticated tenant/store/actor scope is required")
    return AgentScope(**values)


def guarded_container(container: Container, check: Callable[[], None]) -> Container:
    """기존 순서의 RunAuthority 자리에 같은 확인 함수를 둡니다. 다른 가드를 덮어쓰지 않습니다."""
    guard = container.run_guard
    if guard is None:
        return replace(container, run_guard=RunAuthorityMiddleware(assert_runnable=check))
    if not isinstance(guard, RunAuthorityMiddleware) or guard._assert_runnable is not check:
        raise GraphServerNotConfigured("container has a different run authority binding")
    return container


async def build_registered_graph(
    kind: str, expected: type[BaseBindings], config: RunnableConfig, runtime: ServerRuntime
) -> Any:
    provider = require_graph_provider()
    try:
        user = runtime.ensure_user()
    except PermissionError:
        raise PermissionDenied("authenticated server identity is required") from None
    scope = _scope(user)
    execution = runtime.execution_runtime
    if execution is not None:
        context = execution.context
        store_id = _field(context, "store_id")
        if getattr(store_id, "value", store_id) != scope.store_id:
            raise PermissionDenied("run context disagrees with authenticated store scope")
        for name in ("tenant_id", "actor_id"):
            value = _field(context, name)
            if value is not None and value != getattr(scope, name):
                raise PermissionDenied("run context disagrees with authenticated scope")
    settings = config.get("configurable", {})
    request = GraphRequest(
        graph_kind=kind,
        scope=scope,
        access_context=runtime.access_context,
        thread_id=settings.get("thread_id"),
        user=user,
    )
    if request.executing and (execution is None or not request.thread_id):
        raise PermissionDenied("execution requires a thread and its server runtime")
    binding = await asyncio.to_thread(provider, request)
    if not isinstance(binding, expected) or binding.graph_kind != kind:
        raise GraphServerNotConfigured("provider returned the wrong graph binding")
    if binding.scope != scope:
        raise PermissionDenied("provider scope disagrees with authenticated scope")
    from agents.shared.storage import storage_check_for_user

    storage_check = await asyncio.to_thread(
        storage_check_for_user, user, thread_id=request.thread_id
    )
    if storage_check is not None:
        container = getattr(binding, "container", None)
        if container is not None:
            from agents.shared.seoul_store import validate_seoul_container

            validate_seoul_container(container, scope.store_id)
        binding = binding.with_storage_check(storage_check)
    await asyncio.to_thread(binding.assert_current)
    graph = await binding.build(config, request)
    return graph.with_config(callbacks=list(binding.callbacks)) if binding.callbacks else graph
