"""Durable run 상태 머신 (SPEC §3.0.2·§3 전이표). PLAN_01 Phase 4 / PLAN_27 Task 1.

전이는 DB CAS로만 수행하되, **허용 전이 규칙 자체는 도메인(순수)에 둔다**.
terminal state는 immutable. write-path 상태머신과 동일한 패턴(IllegalTransition).
"""

from __future__ import annotations

from enum import StrEnum

from ..errors import IllegalTransition


class RunStatus(StrEnum):
    CREATED = "created"
    CONTEXT_LOADING = "context_loading"
    PLANNING = "planning"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    RESUMING = "resuming"
    DISPATCHING = "dispatching"
    CANCELLING = "cancelling"
    # terminal
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    BUDGET_EXHAUSTED = "budget_exhausted"
    CANCELLED = "cancelled"
    APPROVAL_REJECTED = "approval_rejected"
    POLICY_DENIED = "policy_denied"
    MODEL_BLOCKED = "model_blocked"
    # preview↔execution 정책 드리프트로 집행 거부된 terminal (F-D-4 deferrable ①).
    POLICY_DRIFT = "policy_drift"


TERMINAL_STATES: frozenset[RunStatus] = frozenset(
    {
        RunStatus.COMPLETED,
        RunStatus.FAILED,
        RunStatus.TIMED_OUT,
        RunStatus.BUDGET_EXHAUSTED,
        RunStatus.CANCELLED,
        RunStatus.APPROVAL_REJECTED,
        RunStatus.POLICY_DENIED,
        RunStatus.MODEL_BLOCKED,
        RunStatus.POLICY_DRIFT,
    }
)

# SPEC §3 전이표 (created → … → terminal). terminal은 next 없음.
RUN_STATE_TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.CREATED: frozenset({RunStatus.CONTEXT_LOADING, RunStatus.CANCELLED}),
    RunStatus.CONTEXT_LOADING: frozenset(
        {RunStatus.PLANNING, RunStatus.FAILED, RunStatus.TIMED_OUT, RunStatus.CANCELLING}
    ),
    RunStatus.PLANNING: frozenset(
        {RunStatus.RUNNING, RunStatus.FAILED, RunStatus.BUDGET_EXHAUSTED, RunStatus.CANCELLING}
    ),
    RunStatus.RUNNING: frozenset(
        {
            RunStatus.WAITING_APPROVAL,
            RunStatus.DISPATCHING,
            RunStatus.COMPLETED,
            RunStatus.FAILED,
            RunStatus.TIMED_OUT,
            RunStatus.BUDGET_EXHAUSTED,
            RunStatus.POLICY_DENIED,
            RunStatus.MODEL_BLOCKED,
            RunStatus.CANCELLING,
        }
    ),
    RunStatus.WAITING_APPROVAL: frozenset(
        {RunStatus.RESUMING, RunStatus.APPROVAL_REJECTED, RunStatus.CANCELLED, RunStatus.TIMED_OUT}
    ),
    RunStatus.RESUMING: frozenset(
        {
            RunStatus.RUNNING,
            RunStatus.DISPATCHING,
            RunStatus.COMPLETED,
            RunStatus.FAILED,
            RunStatus.CANCELLING,
        }
    ),
    RunStatus.DISPATCHING: frozenset({RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLING}),
    RunStatus.CANCELLING: frozenset({RunStatus.CANCELLED}),
    **{s: frozenset() for s in TERMINAL_STATES},
}


def can_run_transition(current: RunStatus, target: RunStatus) -> bool:
    return target in RUN_STATE_TRANSITIONS[current]


def run_transition(current: RunStatus, target: RunStatus) -> RunStatus:
    """허용 전이면 target 반환, 아니면 IllegalTransition. terminal은 항상 거부."""
    if current in TERMINAL_STATES:
        raise IllegalTransition(f"terminal state {current.value}는 불변(immutable)")
    if not can_run_transition(current, target):
        raise IllegalTransition(f"불법 run 전이: {current.value} -> {target.value}")
    return target
