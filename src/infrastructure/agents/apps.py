"""온라인 에이전트 조립 — 미들웨어 순서·가드레일·subagent를 한자리에서 결선한다.

설계서 §7: 미들웨어 순서가 의미를 가진다. 바깥에서 안으로

    TenantScope → ReviewGate → ModelCallBudget → IdentityOutputGuard

- TenantScope가 **가장 바깥**: 매장 스코프를 먼저 고정해야 ReviewGate가 그 매장으로
  판정한다. 뒤집히면 모델이 준 매장으로 판정하는 조용한 오적격이 생긴다.
- ReviewGate: 집행 전 처분.
- Guardrail(모델 경계): 호출 폭주 상한과 산출물 마스킹.

ReAct 루프가 수렴하지 않을 때를 대비해 두 겹으로 막는다 — `ModelCallBudget`(미들웨어
하드 상한)과 LangGraph `recursion_limit`(invoke 설정). 상한에 닿으면 무한루프가 아니라
명시적 종료(GuardrailError / GraphRecursionError)다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from deepagents import SubAgent, create_deep_agent
from langchain.agents.middleware import AgentMiddleware, HumanInTheLoopMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from src.domain.agents.interfaces.executor import ExecutorPort
from src.infrastructure.agents.config.container import Container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.guardrails import (
    IdentityOutputGuard,
    ModelCallBudget,
)
from src.infrastructure.agents.tools.draft import build_draft_tool
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL, build_execute_tool

DEFAULT_MAX_MODEL_CALLS = 400
"""한 실행에서 허용하는 모델 호출 수. ReAct가 이 안에 수렴하지 못하면 끊는다.

사용자 결정 2026-08-19(비용 상한 해제)로 24 → 400. 24는 비용을 아끼려고 고른 값이라
**긴 작업이 정답에 닿기 전에 끊겼고**, 끊긴 실행은 오류가 아니라 *미완성 답*으로 보인다.
🔒 그래도 유한하게 둔다 — 이것과 `max_no_progress_turns`가 예산을 푼 뒤 남은 유일한
   runaway 제동이다."""

DEFAULT_RECURSION_LIMIT = 1_000
"""LangGraph 그래프 스텝 상한(invoke 설정). ModelCallBudget과 겹으로 막는다.

`max_model_calls`보다 커야 한다 — 한 모델 호출이 여러 그래프 스텝을 쓰므로, 이쪽이
작으면 모델 예산이 남았는데 그래프가 먼저 죽는다(그러면 원인이 예산으로 잘못 읽힌다)."""


def online_middleware(
    container: Container, *, max_model_calls: int = DEFAULT_MAX_MODEL_CALLS
) -> list[AgentMiddleware[Any, Any]]:
    """온라인 에이전트 미들웨어. **순서가 의미를 가진다**(바깥→안).

    TenantScope·ReviewGate는 컨테이너에서 이미 순서대로 오고, 그 안쪽에 가드레일을 둔다.
    """
    return [
        *container.online_middleware,
        ModelCallBudget(max_model_calls=max_model_calls),
        IdentityOutputGuard(),
    ]


def build_online_agent(
    container: Container,
    *,
    model: str | BaseChatModel,
    subagents: Sequence[SubAgent] | None = None,
    max_model_calls: int = DEFAULT_MAX_MODEL_CALLS,
) -> CompiledStateGraph[Any, Any, Any]:
    """온라인 에이전트를 조립한다. 매장 스코프는 invoke 시 `StoreOsContext`로 준다.

    recursion_limit은 invoke 설정이므로 `online_run_config`로 함께 준다.
    """
    return create_deep_agent(
        model=model,
        tools=container.online_tools,
        subagents=list(subagents or []),
        middleware=online_middleware(container, max_model_calls=max_model_calls),
        backend=container.backend,
        permissions=container.permissions,
        context_schema=StoreOsContext,
        store=container.store,
    )


def online_run_config(recursion_limit: int = DEFAULT_RECURSION_LIMIT) -> dict[str, Any]:
    """invoke에 넘길 설정. recursion_limit으로 그래프 스텝 폭주를 막는다."""
    return {"recursion_limit": recursion_limit}


# HITL은 집행 툴(execute)에만 건다. emit_signal은 ReviewGate가 이미 게이트하므로
# 여기 넣으면 이중 게이트가 된다(설계서 7B). 그래서 interrupt_on에 execute만 있다.
EXECUTE_INTERRUPT_CONFIG: dict[str, Any] = {
    EXECUTE_TOOL: {"allowed_decisions": ["approve", "edit", "reject"]}
}


def concierge_hitl() -> HumanInTheLoopMiddleware:
    """집행 툴을 사람 승인 경계로 감싸는 HITL 미들웨어(승인/편집/거부)."""
    return HumanInTheLoopMiddleware(interrupt_on=EXECUTE_INTERRUPT_CONFIG)


def patrol_tools(container: Container) -> list[BaseTool]:
    """patrol 툴. 집행(execute)은 없다 — 초안까지만."""
    return [*container.online_tools, build_draft_tool()]


def concierge_tools(container: Container, executor: ExecutorPort) -> list[BaseTool]:
    """concierge 툴. patrol 툴 + 집행(execute, HITL 뒤)."""
    return [*container.online_tools, build_draft_tool(), build_execute_tool(executor)]


def build_patrol_agent(
    container: Container,
    *,
    model: str | BaseChatModel,
    subagents: Sequence[SubAgent] | None = None,
    max_model_calls: int = DEFAULT_MAX_MODEL_CALLS,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> CompiledStateGraph[Any, Any, Any]:
    """무인 배치 에이전트(patrol). **집행 툴이 없고 HITL도 없다.**

    사람이 없는 배치에서 인터럽트는 승인이 아니라 정지일 뿐이다(설계서 7B). 그래서
    patrol은 관측→판정→알림(ReviewGate 게이트)까지만 하고, 바깥으로 나가는 execute는
    아예 갖지 않는다. 초안(draft)은 저위험이라 허용한다.

    **checkpointer는 HITL 때문이 아니라 크로스-tick 내구성 때문에 받는다**(PLAN_45 Phase 3.2).
    도너는 patrol을 단발 배치로 설계해 상태 보존이 필요 없었지만, Store OS `/tick`은 lease
    기반 크로스-tick 런타임이다. 없으면 `get_state`가 `No checkpointer set`으로 깨져
    **아예 구동되지 않고**, 설령 우회해도 재claim된 run이 처음부터 다시 돌며 모델콜과
    외부효과를 중복한다(INV-1 붕괴). 직접 호출·테스트는 여전히 생략할 수 있다.
    """
    return create_deep_agent(
        model=model,
        tools=patrol_tools(container),
        subagents=list(subagents or []),
        middleware=online_middleware(container, max_model_calls=max_model_calls),
        backend=container.backend,
        permissions=container.permissions,
        context_schema=StoreOsContext,
        store=container.store,
        checkpointer=checkpointer,
    )


def build_concierge_agent(
    container: Container,
    *,
    model: str | BaseChatModel,
    executor: ExecutorPort,
    checkpointer: BaseCheckpointSaver[Any],
    subagents: Sequence[SubAgent] | None = None,
    max_model_calls: int = DEFAULT_MAX_MODEL_CALLS,
) -> CompiledStateGraph[Any, Any, Any]:
    """대화형 에이전트(concierge). 집행 툴을 **HITL로 감싼다.**

    execute는 사람 승인(승인/편집/거부)을 거친다. HITL은 상태 보존이 필요하므로
    checkpointer가 필수다. emit_signal은 HITL 대상이 아니다 — ReviewGate가 이미 게이트한다.
    """
    middleware: list[AgentMiddleware[Any, Any]] = [
        *online_middleware(container, max_model_calls=max_model_calls),
        concierge_hitl(),
    ]
    return create_deep_agent(
        model=model,
        tools=concierge_tools(container, executor),
        subagents=list(subagents or []),
        middleware=middleware,
        backend=container.backend,
        permissions=container.permissions,
        context_schema=StoreOsContext,
        store=container.store,
        checkpointer=checkpointer,
    )
