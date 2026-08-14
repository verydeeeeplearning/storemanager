"""Agent 턴 루프 + gate 분기 계약 — 순수 application 레이어 (PLAN_01 Phase 4 · SPEC §3.2).

Clean Architecture: budget 강제 턴 루프와 gate 분기 상수는 application에 있고 **port에만**
의존한다. 실 실행 경로는 `CapabilityTickService`와 infra 어댑터
`src/infrastructure/runtime/graph_driver.py`(StateGraph 구동)·`checkpointer.py`
(PostgresSaver durable)가 소유하며, `/tick`의 factual sensor→typed decision→tool gate→
HITL/outbox를 구동한다.

포함:
  - `run_agent_loop`: max_turns/step_budget/token/wall-clock budget을 강제하는 턴 루프(P4 budgets).
  - `_INTERRUPT_KINDS`·`_SYNC_KINDS`: gate decision 분기 상수.
  - `SideEffectExecutor`: 외부 side-effect 실행 thunk 계약.

레거시 `KernelOrchestrator`(미배선 OODA 파이프라인)는 PLAN_44 Phase 0에서 제거됐다.
동일 불변식은 살아있는 경로가 강제한다 — reject→부작용 없음은
`test/security/test_capability_graph_no_auto_submit.py`, resume nonce 단회성은
`test/integration/test_resume_exactly_once.py`·`test_runtime_state_machine.py`.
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
from src.domain.services.progress import ProgressSignal, detect_no_progress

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
    progress_fingerprint: str | None = None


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
    progress_history: tuple[ProgressSignal, ...] = ()
    turn = 0
    for _ in range(max_iterations):
        reason = evaluate_budget(knobs, usage)
        if reason is not None:
            return LoopResult(termination_reason=reason, usage=usage, turns=turn)
        reason = _detect_progress_stop(knobs, progress_history)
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
        fingerprint = _step_fingerprint(step)
        if fingerprint is not None:
            progress_history = progress_history + (
                ProgressSignal(state_fingerprint=fingerprint, step_index=turn),
            )
    raise RuntimeError("run_agent_loop이 종료 없이 max_iterations 초과 — budget 미설정 의심")


def _detect_progress_stop(
    knobs: RuntimeControlKnobs, history: tuple[ProgressSignal, ...]
) -> TerminationReason | None:
    no_progress_limit = knobs.max_no_progress_turns
    stalled_limit = knobs.max_repeated_tool_calls
    if no_progress_limit <= 0 and stalled_limit <= 0:
        return None
    return detect_no_progress(
        history,
        max_repeats=no_progress_limit if no_progress_limit > 0 else _MAX_ITERATIONS,
        oscillation_window=stalled_limit if stalled_limit > 0 else _MAX_ITERATIONS,
    )


def _step_fingerprint(step: PlannedStep) -> str | None:
    """Return a compact state/decision fingerprint for no-progress detection."""
    if step.progress_fingerprint is None:
        return None
    return step.progress_fingerprint


# ── gate 분기 계약 (CapabilityTickService·graph_driver 소비) ──

# gate decision → 분기. interrupt 계열은 side-effect 전 중단(승인 대기).
_INTERRUPT_KINDS = frozenset({"STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL"})
_SYNC_KINDS = frozenset({"EXECUTE_SYNC", "DEGRADE"})

# 외부 side-effect 실행 thunk — 결과 ref 반환. kernel은 tool 내부를 모른다(경계 분리).
SideEffectExecutor = Callable[[], str]
