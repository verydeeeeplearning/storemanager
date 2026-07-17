"""런타임 제어 계약 — risk tier·종료 사유·budget·identity·retry/timeout knob.

PLAN_01 P4 · PLAN_27.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from src.domain.value_objects.executable_digest import require_executable_digest


class ActionRiskTier(StrEnum):
    R0 = "R0"
    R1 = "R1"
    R2 = "R2"
    R3 = "R3"
    R4 = "R4"


class TerminationReason(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    BUDGET_EXHAUSTED = "budget_exhausted"
    CANCELLED = "cancelled"
    APPROVAL_REJECTED = "approval_rejected"
    POLICY_DENIED = "policy_denied"
    MODEL_BLOCKED = "model_blocked"
    # preview/approve 시점과 execution 시점 정책 스냅샷 불일치로 집행 거부(F-D-4 deferrable ①).
    POLICY_DRIFT = "policy_drift"
    VERSION_UNAVAILABLE = "version_unavailable"
    # PLAN_33 (EDD×Loop) L1 정지 3중 중 무진전/오실레이션 축. 값(vocabulary)만 여기 소유 —
    # 감지 임계·배선은 PLAN_27(정지 강제)·budget.py/progress.py가 소유한다.
    NO_PROGRESS = "no_progress"  # checker가 N스텝 연속 진전 없음 판정(maker≠checker)
    STALLED = "stalled"  # 동일 state/action 반복(oscillation) 감지


@dataclass(frozen=True)
class TokenBudget:
    max_input_tokens: int
    max_output_tokens: int
    max_cost_krw: int
    # PLAN_31 §8.2 [T9-F2]: soft-cap alerting 임계(%). None이면 soft-cap 미설정.
    warning_threshold_pct: int | None = None


@dataclass(frozen=True)
class RuntimeIdentity:
    tenant_id: str
    store_id: str | None
    actor_id: str
    actor_role: str
    session_id: str
    thread_id: str
    run_id: str
    trace_id: str
    event_id: str
    idempotency_key: str
    graph_version: str
    executable_digest: str
    prompt_version: str
    agent_version: str
    model_name: str | None
    tool_registry_version: str
    model_policy_version: str
    policy_version: str
    okf_commit_sha: str
    ruleset_version: str
    # PLAN_31 §8.2 [T10-F3·T11-F4], SPEC §5.5.1: agent 인가 유형.
    # on_behalf_of=테넌트 채널 대리(예: 카카오 알림톡), platform_service_account=고정 credential
    # 서비스 계정(예: 기업마당·K-Startup 정부 API). 후자가 R3+ 위험 action 시 HITL 의무.
    auth_type: Literal["on_behalf_of", "platform_service_account"] = "on_behalf_of"
    caller_actor_id: str | None = None
    authority_context: Mapping[str, str | int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        require_executable_digest(self.executable_digest)


@dataclass(frozen=True)
class RetryPolicy:
    """노드 단위 재시도 정책 (PLAN_31 §8.2 [T1-F1], PLAN_01 P4).

    retry_on은 transient `FailureEnvelope.failure_class`만 포함한다. 결정적 실패
    (tool_error=ValueError/ToolDenied)·policy_denied·budget_exhausted·version_unavailable는
    제외 — 버그를 재시도로 은폐하지 않기 위함.
    """

    max_retries: int = 0
    backoff_ms: int = 0
    backoff_multiplier: float = 2.0
    retry_on: tuple[str, ...] = ("provider_error", "timeout")


HITL_APPROVAL_TIMEOUT_KEY = "hitl_approval_timeout_ms"
DEFAULT_HITL_APPROVAL_TIMEOUT_MS = 72 * 60 * 60 * 1000
MIN_HITL_APPROVAL_TIMEOUT_MS = 60_000
MAX_HITL_APPROVAL_TIMEOUT_MS = 365 * 24 * 60 * 60 * 1000


@dataclass(frozen=True)
class TimeoutPolicy:
    """타임아웃 정책 (PLAN_31 §8.2 [T1-F8·T11-F2], PLAN_01 P4/PLAN_27 Task 1).

    wall_clock는 worst-case hard cap, idle는 무진행/스트리밍 hang 감지,
    hitl_approval은 사람 승인 대기 후 worker 슬롯 반납/sweeper 기준.
    """

    wall_clock_timeout_ms: int = 0
    per_tool_timeout_ms: int = 0
    idle_timeout_ms: int = 0
    hitl_approval_timeout_ms: int = 0


@dataclass(frozen=True)
class RuntimeControlKnobs:
    max_turns: int = 0
    step_budget: int = 0
    token_budget: TokenBudget | None = None
    retry_policy: RetryPolicy | None = None
    timeout_policy: TimeoutPolicy | None = None
    # double-texting 정책 (PLAN_31 §8.2 [T11-F7]): running→enqueue(기본),
    # waiting_approval→reject, interrupt=현재 턴 취소·replan(barge-in).
    concurrent_input_policy: Literal["enqueue", "reject", "interrupt"] = "enqueue"
    hitl_checkpoint: str | None = None
    max_subagents: int = 0
    max_tool_calls: int = 0
    max_no_progress_turns: int = 0
    max_repeated_tool_calls: int = 0
    max_runtime_ms: int = 0
    max_action_risk_tier: ActionRiskTier = ActionRiskTier.R1
    termination_reason: TerminationReason | None = None
