"""온라인 에이전트 조립 — 미들웨어 순서·가드레일·subagent를 한자리에서 결선한다.

설계서 §7: 미들웨어 순서가 의미를 가진다. 바깥에서 안으로

    TenantScope → RunAuthority → RunawayBrake → ReviewGate → ModelCallBudget → IdentityOutputGuard

- TenantScope가 **가장 바깥**: 매장 스코프를 먼저 고정해야 ReviewGate가 그 매장으로
  판정한다. 뒤집히면 모델이 준 매장으로 판정하는 조용한 오적격이 생긴다.
- RunAuthority(운영 driver 가 run 마다 넣는다): 모델 호출 전과 도구 호출 전에 중지 요청과
  run 버전을 다시 확인한다. 커널 middleware 는 `handler` 를 부르지 않고 직접 답하므로
  가드는 그보다 바깥이어야 한다(PLAN_70 Phase 4 · 4.9).
- RunawayBrake(운영 driver 가 run 마다 넣는다): 같은 도구를 같은 인자로 되풀이하거나 같은 호출과
  같은 결과가 이어지면 정책 값(`max_repeated_tool_calls`, `max_no_progress_turns`)에서 멈춘다.
  중지 요청이 먼저 반영되도록 RunAuthority 바로 뒤에 둔다(PLAN_70 Phase 4 · 4.15).
- ReviewGate: 집행 전 처분.
- Guardrail(모델 경계): 호출 폭주 상한과 산출물 마스킹.

ReAct 루프가 수렴하지 않을 때를 대비한 한도는 서로 다른 질문에 답한다(PLAN_70 Phase 4 · 4.5, 4.10).

- `ModelCallBudget`: 부모 그래프의 run **전체** 모델 호출 상한이다. 체크포인트에 쌓인 메시지를
  세므로 tick 과 승인 재개를 건너 누적된다. 하위 에이전트 안의 호출은 세지 않는다(하위
  에이전트는 자기 그래프의 상한을 따로 가진다). 닿으면 `budget_exhausted`로 끝난다.
- `RunawayBrakeMiddleware`: 정책 값에서 같은 호출의 되풀이를 멈춘다. 닿으면 `failed`로 끝난다.
- LangGraph `recursion_limit`: 한 tick 이 처리하는 **조각**의 크기다
  (`tick_driver.piece_recursion_limit`). 닿으면 실패가 아니라 다음 tick 이 체크포인트에서
  이어 가는 대기다.

세 한도는 같은 단위가 아니다. `recursion_limit` 은 그래프 단계 수이고, 모델 호출 1회가
5~6단계를 쓴다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from deepagents import SubAgent
from langchain.agents.middleware import AgentMiddleware, HumanInTheLoopMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from src.domain.agents.interfaces.executor import ExecutorPort
from src.domain.services.loop_limits import WorkKind, run_limits
from src.infrastructure.agents.config.container import Container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.deep_agent_assembly import (
    PARENT_ONLY_MIDDLEWARE,
    assemble_deep_agent,
)
from src.infrastructure.agents.middleware.guardrails import (
    IdentityOutputGuard,
    ModelCallBudget,
)
from src.infrastructure.agents.tools.draft import build_draft_tool
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL, build_execute_tool

DEFAULT_MAX_MODEL_CALLS = run_limits(WorkKind.ONLINE_AGENT).model_calls
"""한 실행에서 허용하는 모델 호출 수. ReAct가 이 안에 수렴하지 못하면 끊는다.

사용자 결정 2026-08-19(비용 상한 해제)로 24 → 400. 24는 비용을 아끼려고 고른 값이라
**긴 작업이 정답에 닿기 전에 끊겼고**, 끊긴 실행은 오류가 아니라 *미완성 답*으로 보인다.
🔒 그래도 유한하게 둔다 - 이 상한과 폭주 제동(`RunawayBrakeMiddleware`, 정책의
   `max_repeated_tool_calls`, `max_no_progress_turns`)이 예산을 푼 뒤 남은 runaway 제동이다.
   폭주 제동이 연결된 것은 PLAN_70 Phase 4 · 4.15부터다. 그 전에는 이 값들을 읽는 코드가 없었다."""


SUBAGENT_MAX_MODEL_CALLS = run_limits(WorkKind.ONLINE_AGENT).subagent_model_calls
"""하위 에이전트(analyst, searcher) 한 번의 `task` 호출에서 허용하는 모델 호출 수.

사용자 결정 2026-10-08: 100에서 20으로 낮췄다. 하위 에이전트 작업 한 번이 tick 하나 안에 들게
하려는 것이다.

시간 근거: 한 조각은 부모 모델 호출 `tick_driver.AGENT_PIECE_MODEL_CALLS`(4)회이고, `task` 도구 한
단계 안에서 하위 에이전트가 이 상한까지 모델을 더 부른다. 합계 24회가 tick 요청 제한 900초에서 안전
여유 30초를 뺀 870초 안에 들려면 호출당 평균 지연이 약 36초 이하여야 한다. 100회였다면 104회라서
호출당 약 8초 이하여야 했고, 느린 공급자에서는 요청이 먼저 끊겼다.
`test_run_limits.py::test_one_subagent_task_and_a_piece_fit_the_tick_request_window` 가 이 관계를
지킨다. 한계가 둘 있다. 공급자 호출 제한의 최악(호출당 120초)에서는 합계 24회가 요청 제한을
넘는다. 그리고 한 조각 안에서 `task` 를 여러 번 부르면 하위 호출 수가 그 횟수만큼 곱해진다.

부모 상한(400)보다 작게 둔다. 하위 에이전트는 조회 도구로 읽고 구조화 출력으로 끝나는 짧은
작업이라 부모만큼 길 이유가 없다. 하위 에이전트는 자기 그래프와 자기 상태를 가져서 부모의
`ModelCallBudget` 이 세지 못하므로(부모는 자기 `messages` 만 센다), 상한을 따로 두지 않으면
부모 400회 x 하위 400회까지 열린다. 하위 에이전트가 이 상한에 닿으면 `GuardrailError` 가
`task` 도구를 지나 부모 `invoke` 까지 올라오고 run 은 한도 초과로 끝난다. 이 상한이 낮아진 만큼
정상 조사가 끊길 가능성도 커졌다.

토큰과 비용의 합산 상한은 게이트웨이의 durable 예산 원장(4.6)이 맡는다.
"""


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


def inherited_subagent_middleware(
    container: Container, *, max_model_calls: int = SUBAGENT_MAX_MODEL_CALLS
) -> list[AgentMiddleware[Any, Any]]:
    """하위 에이전트 spec 의 `middleware` 에 실을 부모 가드. 부모 목록에서 **파생**한다.

    `deepagents` 는 부모 `middleware=` 를 이름 있는 하위 에이전트에 상속하지 않는다. 그래서
    부모 목록에서 부모 전용(`PARENT_ONLY_MIDDLEWARE`)을 뺀 나머지를 spec 에 싣는다. 손으로
    목록을 두 번 적으면 부모에 새 가드가 생길 때 한쪽만 갱신된다.

    `ModelCallBudget` 만 새로 만든다. 하위 에이전트는 자기 그래프에서 호출 수를 세고 상한도
    따로 가지기 때문이다. 나머지는 상태가 없어 부모와 같은 인스턴스를 공유한다.
    """
    return [
        ModelCallBudget(max_model_calls=min(max_model_calls, parent.max_model_calls))
        if isinstance(parent, ModelCallBudget)
        else parent
        for parent in online_middleware(container)
        if not isinstance(parent, PARENT_ONLY_MIDDLEWARE)
    ]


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
    return assemble_deep_agent(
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
    checkpointer: BaseCheckpointSaver[Any] | None,
    subagents: Sequence[SubAgent] | None = None,
    max_model_calls: int = DEFAULT_MAX_MODEL_CALLS,
) -> CompiledStateGraph[Any, Any, Any]:
    """대화형 에이전트(concierge). 집행 툴을 **HITL로 감싼다.**

    execute는 사람 승인(승인/편집/거부)을 거친다. HITL은 상태 보존이 필요하므로
    checkpointer 인자는 필수다. Agent Server가 실행 시 saver를 주입할 때만 명시적으로
    None을 넘깁니다. 직접 실행은 saver를 제공해야 승인 대기와 재개를 보존합니다.
    emit_signal은 HITL 대상이 아니다 — ReviewGate가 이미 게이트한다.
    """
    middleware: list[AgentMiddleware[Any, Any]] = [
        *online_middleware(container, max_model_calls=max_model_calls),
        concierge_hitl(),
    ]
    return assemble_deep_agent(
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
