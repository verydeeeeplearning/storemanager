"""Agent Kernel 오케스트레이터 — 순수 application 레이어 (PLAN_01 Phase 4 · SPEC §3.2).

Clean Architecture: 오케스트레이션 로직(노드 파이프라인·gate 분기·budget 강제·HITL
interrupt/resume)은 application에 있고 **port에만** 의존한다. LangGraph는 설치·사용 중이며
infra 어댑터는 `src/infrastructure/runtime/graph_driver.py`(StateGraph 구동)·`checkpointer.py`
(PostgresSaver durable)에 있다. `run_agent_loop`의 budget 계약은 active CapabilityTickService가
사용하며, 동등 정책 경로가 `/tick`의 factual sensor→typed decision→tool gate→HITL/outbox를
구동한다. MON-03 Deep Agent는 이 outer runtime이 승인한 durable child-job으로만 실행된다.

포함:
  - `run_agent_loop`: max_turns/step_budget/token/wall-clock budget을 강제하는 턴 루프(P4 budgets).
  - `KernelOrchestrator`: ingress→context_load→plan→agent_loop→gate→act→persist 파이프라인 +
    write tool gate 분기 + HITL interrupt/durable resume (Postgres run-state store backing).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from src.domain.errors import ExecutorRequired, IllegalTransition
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
from src.domain.services.progress import ProgressSignal, detect_no_progress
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

    def create(
        self,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        scope: Any,
        *,
        capability: str | None = None,
    ) -> RuntimeState: ...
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
    # tool 정책 게이트(ModelGateway와 구분 — F-D-1 네이밍 충돌 해소).
    tool_policy: ToolPolicyGateway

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
        state = self.store.create(identity, policy, scope)
        self.store.checkpoint(run_id, "ingress", None, scope)
        state = self._advance(state, RunStatus.CONTEXT_LOADING, "context_loaded", scope)
        state = self._advance(state, RunStatus.PLANNING, "planned", scope)
        state = self._advance(state, RunStatus.RUNNING, "agent_loop", scope)

        # gate가 없으면(순수 read/no-op) 바로 finalize.
        if tool_call is None:
            return self._finalize(state, run_id, scope, side_effects=())

        prepared = self.tool_policy.prepare(tool_call, policy)
        tool_call = prepared.call
        decision = prepared.decision
        if decision.kind == "DENY":
            self._advance(state, RunStatus.POLICY_DENIED, "policy_denied", scope)
            return KernelOutcome(
                run_id=run_id,
                status=RunStatus.POLICY_DENIED.value,
                checkpoints=tuple(self.store.checkpoints(run_id, scope)),
            )
        if decision.kind in _INTERRUPT_KINDS:
            return self._interrupt(
                state, run_id, scope, decision, approval_request_id, resume_nonce
            )
        # sync 계열 — 승인 불요, 즉시 실행.
        return self._act_and_finalize(state, run_id, scope, tool_call, executor, decision)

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
        if state.status != RunStatus.WAITING_APPROVAL.value:
            raise IllegalTransition(f"resume requires waiting_approval, got {state.status}")
        # 승인됐어도 executor 없이는 side-effect를 위조하지 않는다(fail-closed, 감사 app-3).
        if approved and executor is None:
            raise ExecutorRequired("승인 resume은 side-effect executor가 필수 (가짜 완료 금지)")
        # 멱등 가드: 동일 nonce 재소비는 거부(ResumeAlreadyConsumed).
        self.store.consume_resume_nonce(run_id, approval_request_id, resume_nonce, scope)
        if not approved:
            self._advance(state, RunStatus.APPROVAL_REJECTED, "approval_rejected", scope)
            return KernelOutcome(
                run_id=run_id,
                status=RunStatus.APPROVAL_REJECTED.value,
                checkpoints=tuple(self.store.checkpoints(run_id, scope)),
            )
        assert executor is not None
        state = self._advance(state, RunStatus.RESUMING, "resuming", scope)
        side_effect = executor()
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
            run_id=run_id,
            status=RunStatus.WAITING_APPROVAL.value,
            interrupt=interrupt,
            checkpoints=tuple(self.store.checkpoints(run_id, scope)),
            side_effects=(),
        )

    def _act_and_finalize(
        self,
        state: RuntimeState,
        run_id: str,
        scope: Any,
        tool_call: ToolCallEnvelope,
        executor: SideEffectExecutor | None,
        decision: ToolDecision,
    ) -> KernelOutcome:
        if decision.kind == "DEGRADE":
            # 의도적 degrade(외부효과 스킵) — executor 불요, 명시 'degraded' 마커(가짜 금지).
            self.store.checkpoint(run_id, "degraded", None, scope)
            return self._finalize(state, run_id, scope, side_effects=())
        # EXECUTE_SYNC은 실제 executor 필수 — 없으면 위조하지 않고 fail-closed(감사 app-3).
        if executor is None:
            raise ExecutorRequired("EXECUTE_SYNC은 side-effect executor가 필수 (가짜 완료 금지)")
        try:
            side_effect = executor()
        except Exception as exc:
            try:
                self.tool_policy.record_result(
                    tool_call,
                    decision,
                    ToolResult(
                        tool_call_id=tool_call.tool_call_id,
                        success=False,
                        error=f"{type(exc).__name__}: {exc}"[:500],
                    ),
                )
            except Exception as audit_exc:
                exc.add_note(f"tool result audit failed: {type(audit_exc).__name__}")
            raise
        self.tool_policy.record_result(
            tool_call,
            decision,
            ToolResult(
                tool_call_id=tool_call.tool_call_id,
                success=True,
                payload_ref=side_effect,
            ),
        )
        self.store.checkpoint(run_id, "tool_result", side_effect, scope)
        return self._finalize(state, run_id, scope, side_effects=(side_effect,))

    def _finalize(
        self, state: RuntimeState, run_id: str, scope: Any, *, side_effects: tuple[str, ...]
    ) -> KernelOutcome:
        self._advance(state, RunStatus.COMPLETED, "finalize_projection", scope)
        return KernelOutcome(
            run_id=run_id,
            status=RunStatus.COMPLETED.value,
            checkpoints=tuple(self.store.checkpoints(run_id, scope)),
            side_effects=side_effects,
        )
