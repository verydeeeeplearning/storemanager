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
from typing import Any, Literal, Protocol

from src.domain.interfaces.ports import (
    PolicySnapshot,
    RuntimeControlKnobs,
    RuntimeIdentity,
    RuntimeState,
    TerminationReason,
    ToolCallEnvelope,
    ToolDecision,
    ToolPolicyGateway,
    ToolResult,
)
from src.domain.services.budget import BudgetUsage, evaluate_budget
from src.domain.value_objects.run_state import RunStatus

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


# ── KernelOrchestrator: node pipeline + gate 분기 + HITL durable resume ──

# gate decision → 분기. interrupt 계열은 side-effect 전 중단(승인 대기).
_INTERRUPT_KINDS = frozenset({"STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL"})
_SYNC_KINDS = frozenset({"EXECUTE_SYNC", "DEGRADE"})

# 외부 side-effect 실행 thunk — 결과 ref 반환. kernel은 tool 내부를 모른다(경계 분리).
SideEffectExecutor = Callable[[], str]


class RunStore(Protocol):
    """orchestrator가 의존하는 durable run-state 표면 (Postgres/in-memory 교체점).

    `RunStateStore` 포트(load/compare_and_set)에 checkpoint·resume nonce 소비를 더한
    구조적 계약. 전이 규칙·terminal immutability는 store가 도메인 `run_transition`으로 강제한다.
    """

    def create(self, run_id: str, scope: Any, status: RunStatus = ...) -> RuntimeState: ...
    def load(self, run_id: str, scope: Any) -> RuntimeState: ...
    def compare_and_set(
        self, current: RuntimeState, next_status: str, scope: Any
    ) -> RuntimeState: ...
    def checkpoint(
        self, run_id: str, event_name: str, payload_ref: str | None, scope: Any
    ) -> None: ...
    def checkpoints(self, run_id: str, scope: Any) -> list[str]: ...
    def consume_resume_nonce(
        self, run_id: str, approval_request_id: str, resume_nonce: str, scope: Any
    ) -> None: ...


@dataclass(frozen=True)
class Interrupt:
    """gate에서 write tool 발생 — side-effect 전 중단(HITL 승인 대기)."""

    run_id: str
    approval_request_id: str
    resume_nonce: str
    reason: str


@dataclass(frozen=True)
class KernelOutcome:
    run_id: str
    status: str
    interrupt: Interrupt | None = None
    checkpoints: tuple[str, ...] = ()
    side_effects: tuple[str, ...] = ()


@dataclass
class KernelOrchestrator:
    """프레임워크 독립 커널 — port에만 의존. LangGraph 어댑터가 이를 감싼다(추후).

    노드 순서: ingress→context_load→plan→agent_loop→gate→(act|approval_interrupt)→persist.
    write tool(gate가 interrupt 계열로 판정)은 side-effect 전에 WAITING_APPROVAL로 중단된다
    — 외부효과는 승인 후 resume에서만 실행(진단 S2 'interrupt 전 side-effect 0').
    """

    store: RunStore
    gateway: ToolPolicyGateway

    def run(
        self,
        *,
        identity: RuntimeIdentity,
        scope: Any,
        policy: PolicySnapshot,
        tool_call: ToolCallEnvelope | None = None,
        approval_request_id: str | None = None,
        resume_nonce: str | None = None,
        executor: SideEffectExecutor | None = None,
    ) -> KernelOutcome:
        run_id = identity.run_id
        state = self.store.create(run_id, scope, RunStatus.CREATED)
        self.store.checkpoint(run_id, "ingress", None, scope)
        state = self._advance(state, RunStatus.CONTEXT_LOADING, "context_loaded", scope)
        state = self._advance(state, RunStatus.PLANNING, "planned", scope)
        state = self._advance(state, RunStatus.RUNNING, "agent_loop", scope)

        # gate가 없으면(순수 read/no-op) 바로 finalize.
        if tool_call is None:
            return self._finalize(state, run_id, scope, side_effects=())

        decision = self.gateway.authorize(tool_call, policy)
        if decision.kind == "DENY":
            self._advance(state, RunStatus.FAILED, "policy_denied", scope)
            return KernelOutcome(
                run_id=run_id, status=RunStatus.FAILED.value,
                checkpoints=tuple(self.store.checkpoints(run_id, scope)),
            )
        if decision.kind in _INTERRUPT_KINDS:
            return self._interrupt(
                state, run_id, scope, decision, approval_request_id, resume_nonce
            )
        # sync 계열 — 승인 불요, 즉시 실행.
        return self._act_and_finalize(state, run_id, scope, tool_call, executor)

    def resume(
        self,
        *,
        run_id: str,
        scope: Any,
        approved: bool,
        approval_request_id: str,
        resume_nonce: str,
        executor: SideEffectExecutor | None = None,
    ) -> KernelOutcome:
        """HITL 재개 — 영속 store에서 run을 적재(프로세스 재시작 후에도 thread_id로).

        resume nonce를 정확히 한 번만 소비(중복 재개 차단). 승인 시에만 side-effect 실행.
        """
        state = self.store.load(run_id, scope)
        # 멱등 가드: 동일 nonce 재소비는 거부(ResumeAlreadyConsumed) — 상태 검사보다 먼저.
        self.store.consume_resume_nonce(run_id, approval_request_id, resume_nonce, scope)
        if not approved:
            self._advance(state, RunStatus.APPROVAL_REJECTED, "approval_rejected", scope)
            return KernelOutcome(
                run_id=run_id, status=RunStatus.APPROVAL_REJECTED.value,
                checkpoints=tuple(self.store.checkpoints(run_id, scope)),
            )
        state = self._advance(state, RunStatus.RESUMING, "resuming", scope)
        side_effect = executor() if executor is not None else "side-effect"
        self.store.checkpoint(run_id, "act", side_effect, scope)
        return self._finalize(state, run_id, scope, side_effects=(side_effect,))

    # ── 내부 헬퍼 ──
    def _advance(
        self, state: RuntimeState, target: RunStatus, event: str, scope: Any
    ) -> RuntimeState:
        new_state = self.store.compare_and_set(state, target.value, scope)
        self.store.checkpoint(state.run_id, event, None, scope)
        return new_state

    def _interrupt(
        self,
        state: RuntimeState,
        run_id: str,
        scope: Any,
        decision: ToolDecision,
        approval_request_id: str | None,
        resume_nonce: str | None,
    ) -> KernelOutcome:
        self._advance(state, RunStatus.WAITING_APPROVAL, "approval_interrupt", scope)
        interrupt = Interrupt(
            run_id=run_id,
            approval_request_id=approval_request_id or "",
            resume_nonce=resume_nonce or "",
            reason=decision.reason,
        )
        return KernelOutcome(
            run_id=run_id, status=RunStatus.WAITING_APPROVAL.value, interrupt=interrupt,
            checkpoints=tuple(self.store.checkpoints(run_id, scope)), side_effects=(),
        )

    def _act_and_finalize(
        self,
        state: RuntimeState,
        run_id: str,
        scope: Any,
        tool_call: ToolCallEnvelope,
        executor: SideEffectExecutor | None,
    ) -> KernelOutcome:
        side_effect = executor() if executor is not None else "side-effect"
        self.gateway.record_result(
            tool_call.tool_call_id, ToolResult(tool_call_id=tool_call.tool_call_id, success=True)
        )
        self.store.checkpoint(run_id, "tool_result", side_effect, scope)
        return self._finalize(state, run_id, scope, side_effects=(side_effect,))

    def _finalize(
        self, state: RuntimeState, run_id: str, scope: Any, *, side_effects: tuple[str, ...]
    ) -> KernelOutcome:
        self._advance(state, RunStatus.COMPLETED, "finalize_projection", scope)
        return KernelOutcome(
            run_id=run_id, status=RunStatus.COMPLETED.value,
            checkpoints=tuple(self.store.checkpoints(run_id, scope)), side_effects=side_effects,
        )
