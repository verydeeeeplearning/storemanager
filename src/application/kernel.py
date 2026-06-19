"""Agent Kernel 오케스트레이터 — 순수 application 레이어 (PLAN_01 Phase 4 · SPEC §3.2).

Clean Architecture: 오케스트레이션 로직(노드 파이프라인·gate 분기·budget 강제·HITL
interrupt/resume)은 application에 있고 **port에만** 의존한다. LangGraph/deepagents는 이
오케스트레이터를 감싸는 *infrastructure 어댑터*(추후 `src/infrastructure/kernel/graph.py`)일
뿐이다 — 현재 두 라이브러리는 미설치이므로 프레임워크 바인딩은 분리·연기하고, 동일한 실행
계약을 여기서 프레임워크 독립적으로 강제한다.

포함:
  - `run_agent_loop`: max_turns/step_budget/token/wall-clock budget을 강제하는 턴 루프(P4 budgets).
  - `KernelOrchestrator`: ingress→context_load→plan→agent_loop→gate→act→persist 파이프라인 +
    write tool gate 분기 + HITL interrupt/durable resume (Postgres run-state store backing).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from src.domain.interfaces.ports import (
    RuntimeControlKnobs,
    TerminationReason,
    ToolCallEnvelope,
)
from src.domain.services.budget import BudgetUsage, evaluate_budget

# 무제한 budget + 미종료 agent에 대한 fail-safe 상한(설정 오류 방지).
_MAX_ITERATIONS = 100_000


@dataclass(frozen=True)
class PlannedStep:
    """한 턴에서 agent가 계획한 행동 + 그 턴의 증분 사용량."""

    kind: Literal["model_turn", "tool_call", "finish"]
    cost: BudgetUsage = BudgetUsage()
    tool: ToolCallEnvelope | None = None
    degradable: bool = False
    tool_elapsed_ms: int = 0


@dataclass(frozen=True)
class LoopResult:
    termination_reason: TerminationReason
    usage: BudgetUsage
    turns: int


def run_agent_loop(
    knobs: RuntimeControlKnobs,
    agent: Callable[[int], PlannedStep],
    *,
    max_iterations: int = _MAX_ITERATIONS,
) -> LoopResult:
    """budget을 강제하며 agent 턴을 구동한다. 종료 시 `TerminationReason`을 기록한다.

    `agent(turn_index)`는 다음 행동(`PlannedStep`)을 반환한다. 매 턴 시작 시 누적 사용량을
    `evaluate_budget`으로 검사하고, 초과면 즉시 종료 사유와 함께 반환한다(프롬프트 아님).
    """
    usage = BudgetUsage()
    turn = 0
    for _ in range(max_iterations):
        reason = evaluate_budget(knobs, usage)
        if reason is not None:
            return LoopResult(termination_reason=reason, usage=usage, turns=turn)
        step = agent(turn)
        if step.kind == "finish":
            return LoopResult(TerminationReason.COMPLETED, usage, turn)
        delta = step.cost
        if step.kind == "model_turn":
            delta = delta.plus(BudgetUsage(turns=1, steps=1))
        else:  # tool_call
            delta = delta.plus(BudgetUsage(steps=1))
        usage = usage.plus(delta)
        turn += 1
    raise RuntimeError("run_agent_loop이 종료 없이 max_iterations 초과 — budget 미설정 의심")
