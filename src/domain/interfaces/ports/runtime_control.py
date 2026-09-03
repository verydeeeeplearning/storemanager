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
    # PLAN_61 Phase 9.5: 업무 엔진이 완주했는데 **판정을 단정하지 못했다**(M0·M1).
    #
    # 🔴 *"할 일이 없었다"* 와 **같은 값으로 적지 않는다.** 둘 다 집행이 없다는 점에서는
    #    같지만 뜻이 정반대다 — 하나는 정상, 하나는 사람이 기준을 확인해 줘야 움직인다.
    #    같은 `completed` 로 접으면 멈춰 있는 매장이 잘 도는 매장과 구별되지 않는다
    #    ([[zero-firings-looks-like-idle]]).
    #
    # ⚠️ **`waiting_approval` 이 아니다.** 그 상태는 `approval_requests` 행을 전제한다 —
    #    만료 sweeper 가 `FROM approval_requests` 로 돌기 때문에 행 없이 주차된 run 은
    #    **영원히 조용하다**(실측: `approval_expiry.py:59`). 사람이 할 일은 승인이 아니라
    #    **기준 확인**이고, 그 대기열(`confirmation_candidates`)은 질의로 파생돼 늘 최신이다.
    #    그래서 run 은 끝나고, 끝난 이유가 남는다.
    NEEDS_CONFIRMATION = "needs_confirmation"


@dataclass(frozen=True)
class TokenBudget:
    max_input_tokens: int
    max_output_tokens: int
    max_cost_krw: int
    # PLAN_31 §8.2 [T9-F2]: soft-cap alerting 임계(%). None이면 soft-cap 미설정.
    warning_threshold_pct: int | None = None


UNPINNED_NO_GRAPH = "unpinned:no-graph-execution"
"""그래프 실행이 아님을 **선언**하는 값 (PLAN_46 Phase 7.1, H-5=D).

인입 워커·배치·직접 도구 호출은 caller와 invocation은 진짜인데 **그래프가 없다**.
그런데 핀 필드가 전부 필수라, 없는 것을 지어내야 통과했다 — 실측으로
`composition._ingest_identity`가 `graph_version="g1"`·`prompt_version="p1"`·
`agent_version="a1"`을 발명하고 있었다(2026-08-15).

그것이 거짓 권위다. 값이 있으니 게이트는 "핀이 있다"고 읽는다. 빈 문자열도 답이
아니다 — "빠뜨렸다"와 구분되지 않는다. 이 상수는 **자기 서술**한다.

🔒 `executable_digest`에는 쓸 수 없다. 그 값은 `current_executable_digest()`로 언제나
얻어지므로 "없을 수 없는 값"이고, 어떤 코드가 돌았는지에 대한 유일한 기계 검증
수단이다. 그래프 버전은 없을 수 있어도 이미지 digest는 아니다.
"""


@dataclass(frozen=True)
class CallerIdentity:
    """**누가** 부르는가 — 권위의 주체."""

    tenant_id: str
    store_id: str | None
    actor_id: str
    actor_role: str
    auth_type: Literal["on_behalf_of", "platform_service_account"]
    caller_actor_id: str | None
    authority_context: Mapping[str, str | int]


@dataclass(frozen=True)
class ExecutionPin:
    """**무엇이** 돌고 있는가 — 드리프트 탐지의 앵커."""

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

    @property
    def is_graph_pinned(self) -> bool:
        """그래프 실행에 결속돼 있는가.

        하나라도 부재를 선언했으면 그래프 핀이 아니다 — 반쪽 핀은 핀이 아니고,
        섞여 있으면 어느 쪽을 믿을지 알 수 없다.
        """
        return UNPINNED_NO_GRAPH not in (
            self.graph_version,
            self.prompt_version,
            self.agent_version,
        )


@dataclass(frozen=True)
class InvocationRef:
    """**이번 한 번**의 호출 — 상관·멱등."""

    session_id: str
    thread_id: str
    run_id: str
    trace_id: str
    event_id: str
    idempotency_key: str


@dataclass(frozen=True)
class RuntimeIdentity:
    """실행 신원. 세 축(`caller`·`pin`·`invocation`)의 **평평한** 저장 형태다.

    축은 **뷰**로 제공한다. 세 조각을 따로 들고 다니게 하면 "어느 조각을 안 넘겼더라"는
    새 실수 모드가 생기고, `run_state_store`가 쓰는 `RuntimeIdentity(**raw)` 복원이
    깨져 저장된 run이 전부 복원 불가가 된다. 저장 형태는 그대로 두고 **읽는 방법**만 준다.
    """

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

    @property
    def caller(self) -> CallerIdentity:
        """**누가** 부르는가."""
        return CallerIdentity(
            tenant_id=self.tenant_id,
            store_id=self.store_id,
            actor_id=self.actor_id,
            actor_role=self.actor_role,
            auth_type=self.auth_type,
            caller_actor_id=self.caller_actor_id,
            authority_context=self.authority_context,
        )

    @property
    def pin(self) -> ExecutionPin:
        """**무엇이** 돌고 있는가."""
        return ExecutionPin(
            graph_version=self.graph_version,
            executable_digest=self.executable_digest,
            prompt_version=self.prompt_version,
            agent_version=self.agent_version,
            model_name=self.model_name,
            tool_registry_version=self.tool_registry_version,
            model_policy_version=self.model_policy_version,
            policy_version=self.policy_version,
            okf_commit_sha=self.okf_commit_sha,
            ruleset_version=self.ruleset_version,
        )

    @property
    def invocation(self) -> InvocationRef:
        """**이번 한 번**의 호출."""
        return InvocationRef(
            session_id=self.session_id,
            thread_id=self.thread_id,
            run_id=self.run_id,
            trace_id=self.trace_id,
            event_id=self.event_id,
            idempotency_key=self.idempotency_key,
        )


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
