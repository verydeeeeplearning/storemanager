"""읽기 전용 replay 그래프 조립 (PLAN_71 P71-C07).

LangSmith Engine의 수정 검증(replay)은 trace 입력을 배포된 그래프에 다시 보내며, 문서에 따르면 그
과정에서 에이전트 도구가 실행될 수 있습니다. 따라서 평가에 노출하는 그래프 자체가 효과가 없는
도구만 가져야 합니다. 이 모듈은 native 매니저 그래프(`build_manager_agent`)를 그대로 재사용하되
다음을 고정합니다.

1. 도구는 `MANAGER_TOOL_NAMES`(조회 4종)만 받습니다. 그 밖의 이름, 이름이 중복된 도구, 외부 효과가
   있는 도구는 조립 단계에서 `ReplayTopologyError`로 거부합니다. 업무 쓰기, 예약, 기억 쓰기, 발송
   도구는 service 도구(`manager_answer`, `manager_propose_intents`, `memory_*`, 사례 후속 도구,
   직원 연락 도구)로만 존재하므로 이 목록에 들어올 수 없습니다.
2. 파일 도구의 쓰기는 모든 경로에서 거부하고(`FilesystemPermission` deny `/**`), 영속 저장소는
   쓰기를 거부하는 `ReadOnlyStore`로 감쌉니다.
3. 도구 호출 단계에 `ReplayEffectGuard`를 가장 바깥에 둬서 허용 목록 밖의 호출은 도구를 실행하지
   않고 오류 응답과 기록(`denials`)만 남깁니다.
4. 모델 호출 전과 도구 호출 전에 `authority_check`(replay 권한 재확인)를 부릅니다.

조립 결과의 도구·하위 에이전트 목록과 해시는 `ReplayTopology`로 남기며, 컴파일된 그래프에 등록된
도구가 허용 목록 밖이면 조립을 거부합니다. 이 모듈은 DB·네트워크에 접근하지 않습니다. 읽기 도구가
어떤 원천을 읽는지는 호출자가 만든 도구(`build_manager_read_tools`)가 결정합니다.

의미 대조(parity)와 Engine preview 노출 판정은 평가 쪽 `evaluation/replay_parity.py`와
`domain/services/readonly_replay_policy.py`가 맡습니다. 이 모듈은 에이전트 트리 안에서만
import합니다.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any, NoReturn

from deepagents.middleware.filesystem import FilesystemPermission
from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.store.base import BaseStore, Op, PutOp, Result
from langgraph.types import Command

from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.interfaces.grounding import GroundingPort
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.domain.errors import DomainError, PermissionDenied
from src.domain.interfaces.ports import ExternalEffect
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.domain.services.readonly_replay_policy import (
    ALLOWED_TOOL_NAMES,
    FRAMEWORK_BLOCKED_TOOLS,
    READ_TOOL_NAMES,
)
from src.infrastructure.agents.apps import DEFAULT_MAX_MODEL_CALLS
from src.infrastructure.agents.config.container import Container, build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.external_effects import effect_of
from src.infrastructure.agents.manager_agent import (
    MANAGER_SKILL_ROOT,
    build_manager_agent,
    manager_agent_initial_input,
)
from src.infrastructure.agents.middleware.manager_context import ProfileLoader
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.persistence.backend import build_backend
from src.infrastructure.agents.persistence.observation_repo import FreshnessProbe

REPLAY_RECURSION_LIMIT = 120
_RESEARCH_TOOL = {
    "margin-research": "manager_margin_evidence",
    "grant-research": "manager_grant_context",
}


class ReplayTopologyError(DomainError):
    """replay 그래프가 읽기 전용 고정 topology를 벗어납니다."""


@dataclass(frozen=True)
class ReplayDenial:
    tool_name: str
    reason: str


@dataclass(frozen=True)
class ReplayTopology:
    read_tools: tuple[str, ...]
    subagents: tuple[str, ...]
    blocked_tools: tuple[str, ...]
    digest: str


class ReplayEffectGuard(AgentMiddleware[Any, Any]):
    """허용 목록 밖의 도구 호출을 실행하지 않고 오류 응답으로 바꿉니다."""

    def __init__(self, allowed: frozenset[str]) -> None:
        super().__init__()
        self._allowed = allowed
        self._denials: list[ReplayDenial] = []

    @property
    def denials(self) -> tuple[ReplayDenial, ...]:
        return tuple(self._denials)

    def _deny(self, request: ToolCallRequest) -> ToolMessage:
        name = str(request.tool_call.get("name", ""))
        self._denials.append(ReplayDenial(name, "read_only_replay"))
        return ToolMessage(
            content="읽기 전용 replay에서는 이 도구를 실행하지 않습니다.",
            tool_call_id=str(request.tool_call.get("id", "")),
            name=name,
            status="error",
        )

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        if str(request.tool_call.get("name", "")) not in self._allowed:
            return self._deny(request)
        return handler(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        if str(request.tool_call.get("name", "")) not in self._allowed:
            return self._deny(request)
        return await handler(request)


class ReadOnlyStore(BaseStore):
    """읽기만 위임하고 모든 쓰기·삭제를 거부하는 저장소 래퍼입니다."""

    def __init__(self, inner: BaseStore) -> None:
        self._inner = inner

    @staticmethod
    def _check(ops: Iterable[Op]) -> list[Op]:
        listed = list(ops)
        if any(isinstance(op, PutOp) for op in listed):
            raise PermissionDenied("read-only replay cannot write to the store")
        return listed

    def batch(self, ops: Iterable[Op]) -> list[Result]:
        return self._inner.batch(self._check(ops))

    async def abatch(self, ops: Iterable[Op]) -> list[Result]:
        return await self._inner.abatch(self._check(ops))


class RefusingNotifier:
    """replay에서는 어떤 알림도 보내지 않습니다. 보내려는 시도는 오류로 드러냅니다."""

    def send(self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate) -> NoReturn:
        raise PermissionDenied("read-only replay cannot notify")


def build_replay_container(
    *, store: BaseStore, grounding: GroundingPort, stale_sources: FreshnessProbe
) -> Container:
    """저장소 쓰기와 알림을 처음부터 막은 컨테이너. 운영 알림과 커널 도구는 연결하지 않습니다."""
    return build_container(
        store=ReadOnlyStore(store),
        notifier=RefusingNotifier(),
        grounding=grounding,
        stale_sources=stale_sources,
        kernel_tools=(),
        kernel_middleware=None,
        run_guard=None,
        runaway_brake=None,
    )


@dataclass(frozen=True)
class ReadOnlyReplay:
    graph: CompiledStateGraph[Any, Any, Any]
    topology: ReplayTopology
    guard: ReplayEffectGuard


def _compiled_tool_names(graph: CompiledStateGraph[Any, Any, Any]) -> frozenset[str]:
    try:
        bound: Any = graph.nodes["tools"].bound
        return frozenset(bound.tools_by_name)
    except (KeyError, AttributeError) as exc:
        raise ReplayTopologyError("compiled graph tool registry cannot be read") from exc


def _validate_read_tools(read_tools: Sequence[BaseTool]) -> tuple[str, ...]:
    names = [tool.name for tool in read_tools]
    if len(set(names)) != len(names):
        raise ReplayTopologyError("replay read tools must have unique names")
    for name in names:
        if name not in READ_TOOL_NAMES:
            raise ReplayTopologyError(f"tool {name!r} is outside the read-only replay topology")
        if effect_of(name) is not ExternalEffect.NONE:
            raise ReplayTopologyError(f"tool {name!r} has an external effect")
    return tuple(sorted(names))


def _digest(
    read_tools: tuple[str, ...], subagents: tuple[str, ...], blocked: tuple[str, ...]
) -> str:
    body = json.dumps(
        {"read_tools": read_tools, "subagents": subagents, "blocked": blocked},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(body.encode()).hexdigest()


def build_readonly_replay_graph(  # noqa: PLR0913
    container: Container,
    *,
    model: BaseChatModel,
    read_tools: Sequence[BaseTool],
    authority_check: Callable[[], None],
    profile_loader: ProfileLoader,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    max_model_calls: int = DEFAULT_MAX_MODEL_CALLS,
) -> ReadOnlyReplay:
    """쓰기 도구가 없는 native 매니저 그래프를 조립합니다.

    `checkpointer=None`이면 Agent Server 같은 호스트가 자기 checkpointer를 붙입니다.
    """
    names = _validate_read_tools(read_tools)
    guard = ReplayEffectGuard(ALLOWED_TOOL_NAMES)
    store = ReadOnlyStore(container.store)
    sealed = replace(
        container,
        store=store,
        backend=build_backend(store),
        retrieval_tools=list(read_tools),
        permissions=[
            *container.permissions,
            FilesystemPermission(operations=["write"], paths=["/**"], mode="deny"),
        ],
        kernel_tools=(),
        kernel_middleware=None,
        run_guard=RunAuthorityMiddleware(assert_runnable=authority_check),
    )
    graph = build_manager_agent(
        sealed,
        model=model,
        tools=[],
        profile_loader=profile_loader,
        checkpointer=checkpointer,
        max_model_calls=max_model_calls,
        prefix_middleware=[guard],
        subagent_tools={
            agent: [tool for tool in read_tools if tool.name == tool_name]
            for agent, tool_name in _RESEARCH_TOOL.items()
        },
        assert_runnable=authority_check,
    )
    registered = _compiled_tool_names(graph)
    outside = registered - ALLOWED_TOOL_NAMES - FRAMEWORK_BLOCKED_TOOLS
    if outside:
        raise ReplayTopologyError(
            f"compiled graph registers tools outside the topology: {sorted(outside)}"
        )
    subagents = tuple(sorted(_RESEARCH_TOOL))
    blocked = tuple(sorted(registered & FRAMEWORK_BLOCKED_TOOLS))
    return ReadOnlyReplay(
        graph=graph,
        topology=ReplayTopology(names, subagents, blocked, _digest(names, subagents, blocked)),
        guard=guard,
    )


@dataclass(frozen=True)
class ReplayResult:
    messages: tuple[BaseMessage, ...]
    files_written: tuple[str, ...]


def run_readonly_replay(
    replay: ReadOnlyReplay, *, text: str, store_id: str, thread_id: str
) -> ReplayResult:
    """고정 입력 한 건을 replay 그래프로 실행합니다. 입력은 운영 경로와 같이 식별번호를 가립니다."""
    state = replay.graph.invoke(
        manager_agent_initial_input(
            {"messages": [{"role": "user", "content": mask_identity_in_model_text(text)}]}
        ),
        config={
            "configurable": {"thread_id": thread_id},
            "recursion_limit": REPLAY_RECURSION_LIMIT,
        },
        context=StoreOsContext(store_id=StoreId(store_id)),
    )
    messages = tuple(state["messages"])
    files = state.get("files") or {}
    written = tuple(sorted(path for path in files if not str(path).startswith(MANAGER_SKILL_ROOT)))
    return ReplayResult(messages, written)


def graph_tool_names(replay: ReadOnlyReplay) -> frozenset[str]:
    return _compiled_tool_names(replay.graph)


__all__ = [
    "ReadOnlyReplay",
    "ReadOnlyStore",
    "RefusingNotifier",
    "ReplayDenial",
    "ReplayEffectGuard",
    "ReplayResult",
    "ReplayTopology",
    "ReplayTopologyError",
    "build_readonly_replay_graph",
    "build_replay_container",
    "graph_tool_names",
    "run_readonly_replay",
]
