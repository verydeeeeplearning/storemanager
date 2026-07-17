"""도메인 포트(계약) — PLAN_01 Phase 1 'contract-first' ADR.

capability(PLAN_03~05)·infrastructure가 의존할 **단일 표면**. 구체 구현은 import하지 않는다.
이 파일은 '계약'이므로 RED 단계에서도 존재한다(시그니처는 안정, 구현은 src/infrastructure가 채움).

출처: PLAN_01 §4 Phase1, SPEC §4(tool)·§5(권한)·§7(state)·§6(OKF).

계약(신규/변경) = 단일 PR 동기화 (HARNESS_PROTOCOL §5):
  1. 이 파일(src/domain/interfaces/ports.py) — 계약 표면
  2. test/unit/domain/test_runtime_contracts.py — exact-field/enum parity sentinel(상시 GREEN)
  3. TESTING.md — RED 인벤토리/마커 정책(해당 시)
포트를 바꾸면 세 곳을 같은 PR에서 갱신한다. PLAN_33(EDD×Loop) 합성 계약도 동일.
동작(threshold·enforcement·sink 호출)은 ports.py가 소유하지 않는다 — PLAN_11/27/29 참조.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import (
    TYPE_CHECKING,
    Any,
    Literal,
    Protocol,
    TypedDict,
    runtime_checkable,
)

from src.domain.services.soft_memory import MemoryProposalCandidate
from src.domain.value_objects.driver_data import (
    DeliveryResult,
    SalesSnapshot,
    VisionJudgment,
)
from src.domain.value_objects.executable_digest import require_executable_digest
from src.domain.value_objects.knowledge import DocumentRef, IngestStatus
from src.domain.value_objects.model import ModelPurpose

if TYPE_CHECKING:
    # 순환 회피(write.py→ports.py): 런타임 미참조라 TYPE_CHECKING import로 mypy만 실타입 해석.
    from src.domain.entities.core import Actor
    from src.domain.entities.write import PendingWrite

# 도메인 타입 자리표시자 — 실제 엔티티/VO가 아직 없는 것만 Any(PLAN_38 F-K로 3종 실타입화).
Row = dict[str, Any]
Diff = dict[str, Any]
PendingWriteId = str
ApprovalRequestId = str
CommitResult = Any
OKFRef = Any
OKFConcept = Any
UserRef = Any
Payload = Any

# PLAN_28 §7: injection policy는 port 경계에서 typed enum이어야 한다.
# "Prompt text cannot change policy; only typed context admission can." (PLAN_31 T0-1)
InjectionPolicy = Literal["allow", "sanitize", "quarantine", "block"]


@dataclass(frozen=True)
class OKFSearchResult:
    concept_id: str
    tenant_id: str | None
    scope: Literal["tenant", "global"]
    title: str
    snippet: str
    citation_ref: str
    source_url: str | None
    source_type: Literal[
        "official_api",
        "manual",
        "user_note",
        "law_ref",
        "driver_normalized",
        "agent_proposal",
    ]
    trust_level: Literal["official", "curated", "tenant_admin", "agent_generated", "user_input"]
    review_status: Literal["approved", "review_required", "stale", "rejected"]
    sensitivity: Literal["public", "internal", "confidential", "restricted"]
    injection_policy: InjectionPolicy
    ttl_days: int | None
    stale: bool
    score: float


@dataclass(frozen=True)
class KnowledgeContext:
    results: tuple[OKFSearchResult, ...]
    prompt_allowed: bool
    citation_required: bool
    max_action_risk_tier: ActionRiskTier
    downgrade_reason: str | None = None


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


def _validate_delegation_freeze(value: Any) -> None:
    version = value.delegation_policy_version
    epoch = value.revocation_epoch
    policy_hash = value.delegation_policy_hash
    digest = value.compiled_authorization_digest
    if not isinstance(value.delegation_policy_ref, str) or not value.delegation_policy_ref:
        raise ValueError("delegation_policy_ref must be non-empty")
    if type(version) is not int or version < 1:
        raise ValueError("delegation_policy_version must be a positive integer")
    if (
        not isinstance(policy_hash, str)
        or len(policy_hash) != 64
        or any(char not in "0123456789abcdef" for char in policy_hash)
    ):
        raise ValueError("delegation_policy_hash must be a lowercase sha256")
    if (
        not isinstance(digest, str)
        or not digest.startswith("sha256:")
        or len(digest) != 71
        or any(char not in "0123456789abcdef" for char in digest[7:])
    ):
        raise ValueError("compiled_authorization_digest must be a prefixed lowercase sha256")
    if type(epoch) is not int or epoch < 0:
        raise ValueError("revocation_epoch must be a non-negative integer")


@dataclass(frozen=True)
class PolicySnapshot:
    tenant_id: str
    snapshot_hash: str
    policy_version: str
    tool_registry_version: str
    model_policy_version: str
    tool_policy_version: str
    budget_policy_version: str
    approval_policy_version: str
    data_classification_policy_ref: str
    redaction_policy_ref: str
    trace_policy_ref: str
    delegation_policy_ref: str
    delegation_policy_version: int
    delegation_policy_hash: str
    compiled_authorization_digest: str
    revocation_epoch: int
    allowed_tools: Mapping[str, str] = field(default_factory=dict)
    allowed_models: tuple[str, ...] = ()
    approval_thresholds: Mapping[str, str] = field(default_factory=dict)
    autonomy_limits: Mapping[str, int] = field(default_factory=dict)
    budget_caps: Mapping[str, int] = field(default_factory=dict)
    trace_retention_policy: Mapping[str, str] = field(default_factory=dict)
    provider_allowlist: tuple[str, ...] = ()
    # Text generation remains pinned by RuntimeIdentity.model_name. Retrieval
    # embeddings use this separately frozen route so one run can use NVIDIA text
    # generation and a policy-approved embedding provider without changing identity.
    embedding_provider: str | None = None
    embedding_model: str | None = None

    def __post_init__(self) -> None:
        _validate_delegation_freeze(self)


@dataclass(frozen=True)
class PolicySnapshotRef:
    """Lightweight cross-boundary freeze ref (PLAN_27 §4.5, PLAN_31 T0-2).

    async/model/tool/eval carrier가 원 run의 frozen policy/version set으로 replay 가능하게
    동행시키는 참조. 무거운 PolicySnapshot 대신 hash + 버전 핀만 운반한다.
    """

    tenant_id: str
    snapshot_hash: str
    policy_version: str
    tool_registry_version: str
    model_policy_version: str
    tool_policy_version: str
    budget_policy_version: str
    approval_policy_version: str
    data_classification_policy_ref: str
    redaction_policy_ref: str
    trace_policy_ref: str
    delegation_policy_ref: str
    delegation_policy_version: int
    delegation_policy_hash: str
    compiled_authorization_digest: str
    revocation_epoch: int

    def __post_init__(self) -> None:
        _validate_delegation_freeze(self)


@dataclass(frozen=True)
class PrivacyDecision:
    decision_id: str
    request_id: str
    purpose: str
    data_class: Literal["public", "internal", "confidential", "restricted"]
    allowed_provider_transfer: bool
    redaction_profile: str
    trace_policy: Literal["metrics_only", "redacted_trace", "debug_trace", "eval_trace"]
    legal_basis: str
    consent_refs: tuple[str, ...]
    policy_version: str
    data_classification_row_id: str
    data_classification_policy_ref: str
    reason: str | None = None


@dataclass(frozen=True)
class AgentDecision:
    """Validated model decision; execution authority remains server-side.

    The model may choose no action or request one named tool with arguments and
    evidence.  Category, risk, schema, approval and quota are intentionally absent:
    ToolPolicyGateway derives those from the canonical server registry.
    """

    action: Literal["NO_ACTION", "USE_TOOL"]
    tool_name: str | None
    arguments: Mapping[str, Any]
    evidence_refs: tuple[str, ...]
    reason: str
    uncertainty: Literal["low", "medium", "high", "unknown"] = "unknown"


@dataclass(frozen=True)
class ContextFact:
    """A sensor fact considered for provider-safe context projection."""

    fact_ref: str
    text: str
    citation_ref: str
    data_class: Literal["public", "internal", "confidential", "restricted"]
    trust_level: Literal["trusted", "reviewed", "untrusted", "blocked"]
    contains_pii: bool = False


@dataclass(frozen=True)
class AgentContextProjection:
    """Deterministic, auditable subset of context admitted to a model call."""

    capability: str
    summary_ref: str
    facts: tuple[ContextFact, ...]
    citation_refs: tuple[str, ...]
    candidate_tools: tuple[Mapping[str, Any], ...]
    selected_refs: tuple[str, ...]
    dropped_refs: tuple[str, ...]
    blocked_count: int
    estimated_input_tokens: int
    estimator_version: str
    soft_memory_refs: tuple[str, ...] = ()
    soft_memory_context: str = ""


@dataclass(frozen=True)
class ModelRequest:
    request_id: str
    identity: RuntimeIdentity
    # PLAN_32A/40: model egress purpose is one shared typed contract.
    purpose: ModelPurpose
    data_class: Literal["public", "internal", "confidential", "restricted"]
    pii_categories: tuple[str, ...]
    consent_refs: tuple[str, ...]
    legal_basis: str
    redaction_profile: str
    trace_policy: Literal["metrics_only", "redacted_trace", "debug_trace", "eval_trace"]
    eval_sampling_policy: str
    retention_class: str
    provider_allowlist: tuple[str, ...]
    model_policy_version: str
    prompt_ref: str
    payload_refs: tuple[str, ...] = ()
    privacy_decision: PrivacyDecision | None = None
    raw_payload: Mapping[str, Any] = field(default_factory=dict)
    output_schema_ref: str | None = None
    context_projection: AgentContextProjection | None = None
    # PLAN_31 §8.2 [T4-F8]: 프롬프트 캐시 프로파일. Phase 2 활용, 기본 none(현행 동작).
    cache_profile: Literal["full", "prefix_only", "none"] = "none"
    temperature: float | None = None
    top_p: float | None = None
    seed: int | None = None
    replay_semantics: Literal["semantic", "byte_deterministic"] = "semantic"
    # Selects which model pin owns this request. "identity" is the frozen text
    # model; "embedding" is PolicySnapshot.embedding_{provider,model}.
    model_route: Literal["identity", "embedding"] = "identity"
    # Ephemeral execution claim. These fields authorize this one model call;
    # they are not part of the frozen login-derived RuntimeIdentity snapshot.
    lease_owner: str | None = None
    run_version: int | None = None


class ModelDecision(StrEnum):
    EXECUTE = "EXECUTE"
    REDACT_AND_EXECUTE = "REDACT_AND_EXECUTE"
    BLOCK = "BLOCK"


class ModelUsage(TypedDict):
    """모델 호출 사용량 — cost/관측 집계의 단일 형상 (PLAN_27 Task 4, PLAN_31 T9-F5).

    기존 ModelResult.usage의 dict[str, Any] placeholder를 대체한다.
    """

    input_tokens: int
    output_tokens: int
    model_name: str
    latency_ms: int
    estimated_cost_krw: int
    usage_provenance: Literal["measured", "estimated"]
    usage_estimator_version: str


def _empty_model_usage() -> ModelUsage:
    return ModelUsage(
        input_tokens=0,
        output_tokens=0,
        model_name="",
        latency_ms=0,
        estimated_cost_krw=0,
        usage_provenance="measured",
        usage_estimator_version="provider-reported",
    )


@dataclass(frozen=True)
class ModelResult:
    request_id: str
    decision: ModelDecision
    output_ref: str | None
    structured_output: AgentDecision | None = None
    memory_candidates: tuple[MemoryProposalCandidate, ...] = ()
    model_request_ids: tuple[str, ...] = ()
    usage: ModelUsage = field(default_factory=_empty_model_usage)
    reason: str | None = None


@dataclass(frozen=True)
class ToolSpec:
    """Canonical server-owned binding for one executable tool."""

    name: str
    category: Literal["context", "driver", "domain", "read", "propose", "commit", "notify"]
    action_risk_tier: ActionRiskTier
    args_schema_ref: str
    input_schema_hash: str
    sanitizer_policy_ref: str
    allowed_capabilities: tuple[str, ...] = ()
    arguments_schema: Mapping[str, Any] = field(default_factory=dict)


@runtime_checkable
class ToolRegistryPort(Protocol):
    """Resolve model-selected names to immutable server authority."""

    def resolve(self, tool_name: str, capability: str) -> ToolSpec | None: ...


@dataclass(frozen=True)
class EmbeddingResult:
    request_id: str
    decision: ModelDecision
    vector: tuple[float, ...] | None
    usage: ModelUsage = field(default_factory=_empty_model_usage)
    reason: str | None = None


@dataclass(frozen=True)
class ToolCallEnvelope:
    tool_call_id: str
    identity: RuntimeIdentity
    tool_name: str
    category: Literal["context", "driver", "domain", "read", "propose", "commit", "notify"]
    action_risk_tier: ActionRiskTier
    args_schema_ref: str
    arguments: Mapping[str, Any]
    idempotency_key: str
    policy_version: str
    input_schema_hash: str | None = None
    input_payload_ref: str | None = None
    requested_at: str | None = None
    evidence_refs: tuple[str, ...] = ()


class ToolDecisionKind(StrEnum):
    DENY = "DENY"
    EXECUTE_SYNC = "EXECUTE_SYNC"
    STAGE_AND_INTERRUPT = "STAGE_AND_INTERRUPT"
    ENQUEUE_OUTBOX_AFTER_APPROVAL = "ENQUEUE_OUTBOX_AFTER_APPROVAL"
    DEGRADE = "DEGRADE"


@dataclass(frozen=True)
class ToolDecision:
    kind: Literal[
        "DENY",
        "EXECUTE_SYNC",
        "STAGE_AND_INTERRUPT",
        "ENQUEUE_OUTBOX_AFTER_APPROVAL",
        "DEGRADE",
    ]
    reason: str
    preview_ref: str | None = None
    required_approval_role: str | None = None
    audit_ref: str | None = None
    rate_limit_key: str | None = None
    sanitizer_policy_ref: str | None = None
    output_schema_hash: str | None = None
    degraded_reason: str | None = None


@dataclass(frozen=True)
class PreparedToolCall:
    """Sanitized, canonical tool authority produced before persistence/execution."""

    call: ToolCallEnvelope
    decision: ToolDecision
    arguments: Mapping[str, Any]
    canonical_bytes: bytes
    payload_hash: str


@dataclass(frozen=True)
class ToolResult:
    tool_call_id: str
    success: bool
    payload_ref: str | None = None
    error: str | None = None
    # Sanitized, schema-pinned data only. Raw remote output stays quarantined by ref.
    trusted_projection: Mapping[str, Any] | None = None
    provenance_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class SideEffectJob:
    job_id: str
    identity: RuntimeIdentity
    proposer_actor_id: str
    approver_actor_id: str | None
    tool_call_id: str
    approval_request_id: str | None
    action_risk_tier: str
    policy_version: str  # denormalized index; canonical freeze는 policy_snapshot_ref (PLAN_27 §4.5)
    policy_snapshot_ref: PolicySnapshotRef
    idempotency_key: str
    payload_ref: str
    target: str
    # PLAN_31 §8.2 / PLAN_01 P6 [T1-F2]: SAGA 역순 보상 경로 참조.
    # worker가 FailureEnvelope.retryable=False 수신 시 별도 멱등 키로 compensation job enqueue.
    compensation_ref: str | None = None


@dataclass(frozen=True)
class ReviewJob:
    review_run_id: str
    parent_run_id: str
    identity: RuntimeIdentity
    eval_dataset_ref: str
    trace_refs: tuple[str, ...]
    policy_version: str  # denormalized index; canonical freeze는 policy_snapshot_ref (PLAN_27 §4.5)
    policy_snapshot_ref: PolicySnapshotRef
    status: Literal["pending", "running", "completed", "failed"]


@dataclass(frozen=True)
class RunTransition:
    """Durable run 상태 전이 명령 (PLAN_27 Task 0 §256, SPEC §3.0.2).

    전이는 DB compare-and-set으로만 수행한다(expected_version/expected_status).
    terminal state는 immutable, worker-owned 전이는 lease_owner를 보유한다.
    """

    run_id: str
    expected_version: int
    expected_status: str
    next_status: str
    lease_owner: str | None
    event_id: str
    transition_reason: str
    termination_reason: TerminationReason | None = None
    failure_class: str | None = None
    checkpoint_ref: str | None = None


@dataclass(frozen=True)
class RuntimeState:
    run_id: str
    run_version: int
    status: str
    identity: RuntimeIdentity
    control: RuntimeControlKnobs
    # Full run-creation snapshot. None is representable only so a legacy state can fail
    # explicitly at the runtime boundary instead of fabricating current policy versions.
    policy: PolicySnapshot | None = None
    termination_reason: TerminationReason | None = None
    # 이 run이 속한 capability(F-D-2) — durable 행에서 적재. default로 기존 생성처 무파손.
    capability: str = ""
    stop_requested_at: datetime | None = None
    stop_reason: str | None = None
    stop_requested_by: str | None = None
    stop_requested_run_version: int | None = None
    stop_consumed_at: datetime | None = None


@dataclass(frozen=True)
class SubagentRuntimeManifest:
    """Subagent 격리 계약 (PLAN_27 §5 Task 7 Step 2, PLAN_31 T0-4).

    leaf subagent는 기본 max R1, write tool은 명시 entry + 부모 승인 정책 필요.
    VFS는 terminal 시 삭제/아카이빙되고, OKF/State 영속은 propose→approval로만.
    """

    subagent_id: str
    parent_run_id: str
    parent_step_id: str
    identity: RuntimeIdentity
    allowed_tools: list[str]
    max_action_risk_tier: str
    vfs_root: str
    memory_write_policy: Literal["never", "propose_only"]
    compaction_redaction_profile: str
    budget_slice_ref: str
    # PLAN_31 §8.1 채택 — PLAN_27 Task 7 T3/T4 proposed extension materialize.
    description: str  # parent→subagent 라우팅 계약(typed 설명) [T3-F4]
    input_schema_ref: str  # 입력 구조 schema hash 고정(자유 dict 금지) [T3-F5]
    output_schema_ref: str  # 반환 구조화 출력 계약 [T3-F5]
    # inline=동기 호출(현재). async=fire-and-steer(Phase 2 후보, 착수 시 fail-closed). [T3-F3]
    execution_mode: Literal["inline", "async"] = "inline"
    # VFS terminal 처리 방침을 manifest 수준에서 강제 [T4-F6]
    retention_policy: Literal["delete_on_terminal", "archive_30d", "archive_policy_ref"] = (
        "delete_on_terminal"
    )


@dataclass(frozen=True)
class BudgetLedger:
    """부모 run의 budget 원장 — frozen(불변). child subagent의 debit는 새 ledger를 반환한다
    (PLAN_27 §5 Task 7 Step 3 · PLAN_38 domain-3: in-place 변형 제거로 동시 lost-update 차단)."""

    run_id: str
    max_turns: int
    step_budget: int
    token_budget: int
    wall_clock_deadline: datetime
    per_tool_timeout_ms: int


@dataclass(frozen=True)
class FailureEnvelope:
    """노드/subagent 실패의 구조화 rollup (PLAN_27 §5 Task 7 Step 3)."""

    failure_class: Literal[
        "provider_error",
        "tool_error",
        "policy_denied",
        "timeout",
        "budget_exhausted",
        "version_unavailable",
    ]
    retryable: bool
    retry_count: int
    degraded_mode: bool
    child_run_id: str | None
    termination_candidate: str | None


@dataclass(frozen=True)
class ObservabilityEnvelope:
    """Sink-facing 관측 봉투 (PLAN_29 §5, PLAN_31 T7-F1).

    `RuntimeIdentity.trace_id`만으로는 부족하다 — 모든 sink-facing event/span은
    이 봉투로 표현 가능해야 한다(LangSmith/OTel span 명명·속성·retention).
    proposed `policy_event_ref`[T9-F7]는 미확정이므로 포함하지 않는다.
    """

    trace_id: str
    span_id: str
    parent_span_id: str | None
    traceparent: str | None
    run_id: str
    session_id: str
    tenant_id: str
    store_id: str | None
    actor_id: str
    actor_role: str
    capability: str
    event_seq: int
    event_name: str
    span_kind: str
    started_at: str
    ended_at: str | None
    service_name: str
    service_version: str
    deployment_env: str
    graph_version: str
    prompt_version: str
    agent_version: str
    model_name: str | None
    tool_registry_version: str
    model_policy_version: str
    policy_snapshot_hash: str
    data_class: str
    redaction_profile: str
    redaction_policy_ref: str
    trace_policy_ref: str
    retention_class: str
    payload_ref: str | None
    payload_ref_acl: str | None
    cost_ref: str | None
    eval_ref: str | None


# ── Eval/Promotion 계약 6종 (PLAN_31 §8.1 + PLAN_11 §8 [T8-F8]) ──
# 필드 SSOT: PLAN_11 §132-136 (PLAN_28 §2·§6 참조). 동작(threshold·승급)은 PLAN_11 소유.
# RollbackTarget은 이 묶음 제외 — runtime replay 계약이라 PLAN_27 Task 6~7과 관리(PLAN_28 §6).
@dataclass(frozen=True)
class EvaluatorVersion:
    """평가자 버전 (PLAN_11 §133)."""

    version_id: str
    rubric_ref: str
    judge_type: str


@dataclass(frozen=True)
class HoldoutDatasetRef:
    """홀드아웃 데이터셋 버전 참조 (PLAN_11 §134·§67, 의미 정정 PLAN_33).

    sha_ref는 LangSmith 데이터셋 버전 핀이다 — content-SHA가 아니라 update_dataset_tag(as_of=,
    tag=)로 만든 tag 또는 as_of timestamp를 담는다(LangSmith는 content-SHA를 노출하지 않음).
    재현 eval: list_examples(dataset_id, as_of=sha_ref) / splits=list_examples(splits=[...]).
    tenant 필터: filter='exists(metadata,"tenant_id")' (v0.1.83+). 호출 배선은 PLAN_29/PLAN_11.
    필드명 sha_ref는 계약 호환성 위해 유지(rename은 별도 동기화 PR).
    """

    sha_ref: str  # LangSmith dataset tag 또는 as_of timestamp (content-SHA 아님)
    capability: str
    tenant_scope: str


@dataclass(frozen=True)
class JudgeCalibrationReport:
    """LLM-judge 캘리브레이션 (PLAN_11 §135·§127). threshold 초과 → annotation queue."""

    calibration_set_ref: str
    judge_disagreement_threshold: float
    annotation_queue_routing: str


@dataclass(frozen=True)
class EvalBacktestRun:
    """배포 전 백테스트 실행 (PLAN_11 §132). evaluator_version은 EvaluatorVersion 참조."""

    run_id: str
    baseline_window: str
    evaluator_version: str


@dataclass(frozen=True)
class PromotionProposal:
    """자율성 승급 제안 (PLAN_11 §136). 원 run의 identity/policy를 freeze로 carry(replay)."""

    identity: RuntimeIdentity
    policy_snapshot_ref: PolicySnapshotRef
    proposed_tier: str


@dataclass(frozen=True)
class EvalRubricRegistry:
    """eval 계약 묶음 레지스트리 (PLAN_28 §2). capability별 4종 참조 바인딩."""

    capability: str
    evaluator_version_ref: str
    holdout_dataset_ref: str
    judge_calibration_ref: str
    promotion_proposal_schema_ref: str


# ── PLAN_33 EDD×Loop 합성 계약 ──
# 평가를 4중 중첩 루프(L0~L3)의 다층 불변식으로 배치한다. 게이트 3종(Code/LLM-Judge/HITL)의
# *형상·배치*만 여기 소유 — 임계값·calibration·promotion 동작은 PLAN_11, 정지 강제 배선은
# PLAN_27, sink 운영(create_feedback/Run Rule)은 PLAN_29가 소유. 상세: PLAN_33 §4 / 반영맵 §4.1.
class GateType(StrEnum):
    """평가 게이트 분류 (PLAN_33). 모든 EDD 게이트가 결정론적이지 않다."""

    CODE = "code"  # 결정론. 스키마/타입/단위테스트. L0/L1 필수.
    LLM_JUDGE = "llm_judge"  # 확률론. 카테고리별 go/no_go + reason. 단독 사용 가능. L1품질/L2/L3.
    HITL = "hitl"  # 인간. 최소화 대상 — 비가역·고위험 side-effect에만.


class EnforcementMode(StrEnum):
    """게이트 강제 모드 (PLAN_33). 자율도∝결정론 — 안쪽일수록 DETERMINISTIC_BLOCK 의무."""

    DETERMINISTIC_BLOCK = "deterministic_block"  # 위반 시 코드가 차단(side-effect 0). L0/L1 필수.
    ADVISORY_ALERT = "advisory_alert"  # judge no_go 누적/online eval alert. L2/L3.
    HITL_APPROVAL = "hitl_approval"  # 사람 승인 게이트. 비가역·고위험만.


@dataclass(frozen=True)
class JudgeVerdict:
    """LLM-as-Judge 단일 카테고리 판정 (PLAN_33 L1/L2/L3).

    rubric 점수+threshold가 아니라 카테고리별 go/no_go(bool) + 사유 누적. choices=list[float]
    제약상 카테고리당 별도 judge이므로 verdict는 단일 카테고리에 대한 bool이다.
    LangSmith 매핑: create_feedback(run_id, key=category, score=1|0, comment=reason),
    feedback_source=typed AutoEval 객체(scalar 아님). 운영 배선은 PLAN_29.
    disagreement_threshold/calibration은 JudgeCalibrationReport+PLAN_11 소유.
    """

    verdict: Literal["go", "no_go"]
    category: str  # feedback_key (카테고리당 1 judge)
    reason: str  # judge 분석 사유 → LangSmith comment 누적
    evaluator_version: str  # EvaluatorVersion.version_id 참조(재현성)
    run_id: str  # ObservabilityEnvelope 결박(sink join, NOT NULL)
    trace_id: str


@dataclass(frozen=True)
class FeedbackFlywheelEntry:
    """실패/교정 trace → holdout 데이터셋 환류 1건 (PLAN_33 L3→L2 inward-promotion).

    'traces are not automatically datasets' — sme_approved·redaction_applied·
    assertion_eval_passed 3단계 모두 통과한 entry만 golden dataset으로 승격된다(코드 강제).
    LangSmith 매핑: 명시적 list_runs(error=False)→create_dataset→create_example(inputs,outputs).
    correction_ref != None이면 golden seed(create_feedback(correction=)·
    Run Rule add_to_dataset_prefer_correction). 승급 임계·동작은 PLAN_11(golden flywheel).
    """

    source_run_id: str
    target_dataset_ref: str  # HoldoutDatasetRef.sha_ref(=as_of/tag) 대상
    inputs_ref: str
    outputs_ref: str
    correction_ref: str | None  # 사람 교정값(golden seed). None이면 라벨 후보만
    sme_approved: bool  # 3단계 게이트 ① SME 승인
    redaction_applied: bool  # 3단계 게이트 ② redaction/anonymization 완료
    assertion_eval_passed: bool  # 3단계 게이트 ③ assertion-based 사전 검증
    promotion_status: Literal["candidate", "promoted", "rejected"]


EvalLoopLevel = Literal["L0_step", "L1_run", "L2_release", "L3_production"]


@dataclass(frozen=True)
class EvalLayerSpec:
    """한 평가 층(L0~L3)의 게이트 배치 (PLAN_33)."""

    level: EvalLoopLevel
    gate_type: GateType
    enforcement: EnforcementMode
    blocking: bool  # CI/런타임 진행 차단 여부 (L2 regression=True)
    judge_categories: tuple[str, ...] = ()  # LLM_JUDGE일 때 카테고리당 feedback_key


@dataclass(frozen=True)
class EvaluationContract:
    """capability×{L0/L1/L2/L3} 평가 선언 — 단일 Eval 배치 SSOT (PLAN_33).

    관통원칙 ②(평가=다층불변식)·③(자율도∝결정론)의 배치 규칙. 불변식: L0/L1 layer는
    gate_type=CODE + enforcement=DETERMINISTIC_BLOCK 1개 이상 의무(안쪽 결정론 필수).
    L2/L3는 LLM_JUDGE/HITL 허용. 필드 정의는 ports.py, 임계·promotion 값은 PLAN_11 §8,
    layer 값·불변식 *검증 센서*는 PLAN_33이 소유. 여기는 *_ref만 보유(필드 복제 금지).
    """

    capability: str
    rubric_registry_ref: str  # EvalRubricRegistry.capability 바인딩
    layers: tuple[EvalLayerSpec, ...]
    holdout_dataset_ref: str  # HoldoutDatasetRef.sha_ref (L2 offline eval data)


class TriggerKind(StrEnum):
    """Automation 트리거 종류 (PLAN_33 갭 ④). MVP=schedule/event, goal=Phase 2 fail-closed."""

    SCHEDULE = "schedule"  # cron/interval
    EVENT = "event"  # 도메인 이벤트(예: 마감 임박·신규 지원금)
    GOAL = "goal"  # 사장 선언 목표 기반 재평가


@dataclass(frozen=True)
class TriggerSpec:
    """Automation 발동 조건 (PLAN_33). policy_snapshot_ref로 frozen replay 일관."""

    trigger_id: str
    kind: TriggerKind
    capability: str
    cron_expr: str | None  # SCHEDULE 전용
    event_name: str | None  # EVENT 전용(ObservabilityEnvelope.event_name vocabulary)
    goal_ref: str | None  # GOAL 전용
    policy_snapshot_ref: PolicySnapshotRef  # 발동 시 frozen policy로 run 시작(replay 일관)


@dataclass(frozen=True)
class Automation:
    """트리거→capability run 바인딩 + 자율도 (PLAN_33 갭 ④)."""

    automation_id: str
    identity: RuntimeIdentity
    trigger: TriggerSpec
    max_action_risk_tier: ActionRiskTier  # 자동 발동 run의 위험 상한(R3+는 HITL 의무)
    enabled: bool = True


@runtime_checkable
class AutomationInbox(Protocol):
    """트리아지 인박스 — 자동 발동 결과를 사장 검토 큐로 (PLAN_33 갭 ④).

    자동 제출 금지 불변식(T3): agent는 staging/인박스까지만, commit은 사람.
    run_id + tenant scope로 격리. 구현은 infrastructure(StateRepository backing)/PLAN_07.
    """

    def enqueue(
        self, *, automation_id: str, run_id: str, scope: TenantScope, summary_ref: str
    ) -> None: ...
    def list_pending(self, scope: TenantScope) -> list[Row]: ...


@runtime_checkable
class TenantScope(Protocol):
    """C5 추상화 — GUC/JWT/RPC 교체점. 트랜잭션에 테넌트를 강제한다(PLAN_01 §1.2)."""

    tenant_id: str

    def apply(self, conn: Any) -> None: ...


@runtime_checkable
class StateRepository(Protocol):
    """State Plane 접근 — 항상 TenantScope로 RLS 강제 (SPEC §7.2)."""

    def query(self, entity: str, filter: Row, scope: TenantScope) -> list[Row]: ...
    def insert(self, entity: str, row: Row, scope: TenantScope) -> Row: ...


@runtime_checkable
class RunStateStore(Protocol):
    """Durable runtime state transitions use CAS and preserve terminal immutability."""

    def create(
        self,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        scope: TenantScope,
        *,
        capability: str | None = None,
    ) -> RuntimeState: ...
    def load(self, run_id: str, scope: TenantScope) -> RuntimeState: ...
    def compare_and_set(
        self,
        current: RuntimeState,
        next_status: str,
        scope: TenantScope,
    ) -> RuntimeState: ...


@runtime_checkable
class Checkpointer(Protocol):
    """LangGraph checkpoint boundary, abstracted as a domain port for Phase 1."""

    def checkpoint(self, state: RuntimeState, event_name: str, payload_ref: str | None) -> None: ...


@runtime_checkable
class ApprovalGate(Protocol):
    """write-path: propose(staging) → admin approve/reject (SPEC §5.5)."""

    def stage(self, pw: PendingWrite) -> ApprovalRequestId: ...
    def approve(self, req_id: str, approver: Actor) -> CommitResult: ...  # role 재검증 필수
    def reject(self, req_id: str, approver: Actor, reason: str) -> None: ...


@runtime_checkable
class OKFPort(Protocol):
    """Knowledge Plane thin adapter — deep lock-in 금지 (SPEC §6, 진단 §B)."""

    def search(
        self, query: str, type: str | None, tags: list[str] | None, scope: TenantScope
    ) -> list[OKFSearchResult]: ...
    def view(self, concept_id: str, scope: TenantScope) -> OKFConcept: ...
    def propose_patch(self, concept_id: str, patch: Diff, rationale: str) -> PendingWriteId: ...


@runtime_checkable
class KnowledgeIngestionPort(Protocol):
    """OKF 문서 인입 lifecycle — enqueue/status/delete/reindex (PLAN_32 §2.1 · SPEC §6).

    enqueue는 인입 잡을 적재하고 track_id를 반환한다(실제 파싱·LightRAG ainsert는 비동기 워커 —
    RAG-Anything는 infrastructure 한정). 테넌트 격리는 DocumentRef.tenant_id/scope + TenantScope로
    강제(workspace fail-closed, D3). delete=GDPR/파기, reindex=개정/재색인(#7).
    """

    def enqueue(self, ref: DocumentRef, *, idempotency_key: str) -> str: ...
    def status(self, track_id: str, scope: TenantScope) -> IngestStatus: ...
    def delete(self, doc_id: str, scope: TenantScope) -> None: ...
    def reindex(self, doc_id: str, scope: TenantScope) -> str: ...


@runtime_checkable
class NotifyPort(Protocol):
    """알림 — PLAN_02가 구현. Phase 1: 모바일웹/대시보드 인앱. [Phase 2: 카카오]."""

    def send(self, target: UserRef, message: Payload, channel: str) -> DeliveryResult: ...


@runtime_checkable
class SalesSourcePort(Protocol):
    """[Phase2 실POS] 매출 수집 — POS/카드사 raw를 SalesSnapshot으로 정규화 (§5.3 · PLAN_02).

    토스플레이스 Open API·per-POS 제휴·쿠콘 CODEF 3경로 공통 표면. tenant 스코프 매출을
    period로 조회한다. credential_ref(`cred://…`)만 받고(raw secret 금지), egress는 policy
    allowlist로 fail-closed. 실 파트너십/엔드포인트 확정 전에는 fake 위장 금지(DriverError).
    """

    def fetch(
        self,
        *,
        tenant_id: str,
        period_start: str,
        period_end: str,
        credential_ref: str,
        policy: PolicySnapshot | None = None,
    ) -> SalesSnapshot: ...


@runtime_checkable
class StoragePort(Protocol):
    """오브젝트 스토리지 — tenant prefix 키, append-only, signed URL (PLAN_02 Phase 2)."""

    def put(self, key: str, data: bytes, *, content_type: str) -> str: ...
    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str: ...
    def exists(self, key: str) -> bool: ...


@runtime_checkable
class RenderedResultStore(Protocol):
    """렌더된 판정결과 공유상태 — 사장 후속질문 시 agent 재조회 (PLAN_03 · PLAN_31 T12-F5).

    run_id + tenant scope로 격리. state_query(entity='rendered_result', run_id=...)의 backing.
    """

    def put(self, *, run_id: str, scope: TenantScope, result: Any) -> None: ...
    def get(self, *, run_id: str, scope: TenantScope) -> Any | None: ...


@runtime_checkable
class PolicyProviderPort(Protocol):
    """Phase 1 static registry, Phase 2 control plane backing store."""

    def snapshot_for(self, identity: RuntimeIdentity) -> PolicySnapshot: ...


@runtime_checkable
class ApprovalDecisionReader(Protocol):
    """HITL resume 신호 공급 — run의 최신 승인 결정을 tri-state로 환원(F-D-3 6.1, INV-3).

    'yes'(승인)/'no'(거부)/None(미결). drive()가 거부 시 Command(resume='no')로 재개해
    거부 run을 terminal(APPROVAL_REJECTED)로 흘려보내 영구 park starvation을 막는다.
    """

    def decision_for_run(self, run_id: str, scope: TenantScope) -> str | None: ...


@dataclass(frozen=True)
class Observation:
    """SensorPort.observe 산출 — capability 운영 루프 sense 단계 입력(framework 독립 DTO, F-D-2)."""

    capability: str
    summary_ref: str
    signals: Mapping[str, str] = field(default_factory=dict)
    facts: tuple[ContextFact, ...] = ()


@runtime_checkable
class SensorPort(Protocol):
    """capability별 sense — 외부 상태를 관측해 Observation으로 환원(드라이버/리포 뒤, F-D-2)."""

    def observe(self, identity: RuntimeIdentity, scope: TenantScope) -> Observation: ...


@dataclass(frozen=True)
class RunContext:
    """ClaimedRun을 구동 가능한 형태로 하이드레이션한 값객체 (F-D-2).

    identity·policy(정책 게이트)·control(budget)·capability(sensor 선택)를 한 번에 운반한다.
    생성 경계가 PolicyProviderPort로 snapshot을 고정하고, RunContextResolver는 RunStateStore에서
    그 identity/policy를 그대로 복원한다.
    """

    identity: RuntimeIdentity
    policy: PolicySnapshot
    control: RuntimeControlKnobs
    capability: str
    # Active queue claim and durable graph-step identity. They must never be
    # checkpointed as authority or used to mutate the frozen identity/policy.
    lease_owner: str | None = None
    run_version: int | None = None
    model_call_id: str | None = None


@runtime_checkable
class InnerAgentPort(Protocol):
    """Bounded, read-only LangChain loop nested inside the outer LangGraph runtime."""

    def supports(self, ctx: RunContext, projection: AgentContextProjection) -> bool: ...

    def complete(
        self,
        ctx: RunContext,
        request: ModelRequest,
        *,
        task_ref: str,
    ) -> ModelResult: ...


@runtime_checkable
class SoftMemoryContextPort(Protocol):
    """Read-only projection of approved preferences for one frozen run identity."""

    def project(self, ctx: RunContext) -> tuple[tuple[str, ...], str]: ...


@runtime_checkable
class SoftMemoryProposalPort(Protocol):
    """Proposal-only memory hook bound to the frozen authenticated human run."""

    def eligible(self, ctx: RunContext) -> bool: ...

    def propose(
        self,
        ctx: RunContext,
        candidates: tuple[MemoryProposalCandidate, ...],
    ) -> tuple[str, ...]: ...


@dataclass(frozen=True)
class ModelBudgetReservation:
    """One atomic pre-provider reservation against a run's frozen model budget."""

    allowed: bool
    reason: str | None = None


@runtime_checkable
class ModelBudgetLedger(Protocol):
    """Reserve worst-case usage before egress and settle provider-measured usage."""

    def reserve(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
        *,
        estimator_version: str,
        estimated_input_tokens: int,
        reserved_output_tokens: int,
        reserved_cost_krw: int,
    ) -> ModelBudgetReservation: ...

    def settle(self, request: ModelRequest, usage: ModelUsage) -> None: ...


@runtime_checkable
class ModelGatewayPort(Protocol):
    """모든 LLM/Vision 호출의 단일 경계: privacy, routing, budget, trace/eval."""

    def complete(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
    ) -> ModelResult: ...
    def classify(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
    ) -> ModelResult: ...
    def embed(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
    ) -> EmbeddingResult: ...


@runtime_checkable
class AuditSink(Protocol):
    """ModelGateway privacy/routing 결정의 durable audit seam (PLAN_38 audit-persist).

    각 결정(block/redact/execute)을 sink로 흘려 프로세스-로컬 list 휘발을 보완한다. 실 구현
    (Postgres audit 테이블 등)은 infrastructure가 채우며, 게이트웨이는 이 추상에만 의존한다.
    """

    def record(self, entry: Mapping[str, str]) -> None: ...


@runtime_checkable
class ToolPolicyGateway(Protocol):
    """모든 R0~R4 tool call의 단일 정책 경계."""

    def prepare(self, call: ToolCallEnvelope, policy: PolicySnapshot) -> PreparedToolCall: ...
    def authorize(self, call: ToolCallEnvelope, policy: PolicySnapshot) -> ToolDecision: ...
    def record_result(
        self, call: ToolCallEnvelope, decision: ToolDecision, result: ToolResult
    ) -> None: ...


@runtime_checkable
class VisionEvaluator(Protocol):
    """Vision 판정 경계 — application use case가 의존할 추상화 (PLAN_03 Phase 3).

    구현(infra VisionDriver)은 ModelGatewayPort 경유로 provider 직접 호출을 막는다.
    """

    def evaluate(
        self, *, identity: RuntimeIdentity, checklist: list[str], photo_ref: str
    ) -> VisionJudgment: ...


@dataclass(frozen=True)
class SanitizedImage:
    """ImageSanitizerPort.sanitize 산출 — 메타 제거·재인코딩된 안전 이미지 (PLAN_38 9A).

    data=정제 바이트(EXIF/GPS 등 메타 제거), format='JPEG'|'PNG'|'WEBP', width/height=픽셀 치수.
    """

    data: bytes
    format: str
    width: int
    height: int


@runtime_checkable
class ImageSanitizerPort(Protocol):
    """provider egress 전 이미지 정화 경계 (PLAN_38 9A sec-vision).

    untrusted 이미지 바이트를 decode-bomb 가드·포맷 화이트리스트(JPEG/PNG/WEBP)·EXIF/GPS 제거
    재인코딩·byte cap으로 정화한다. 위장(SVG/ELF 등)·oversize·decode-bomb는 거부(raise). 구현
    (Pillow)은 infrastructure가 채우고, vision egress 노드는 이 추상에만 의존한다(provider 직접 X).
    """

    def sanitize(self, data: bytes) -> SanitizedImage: ...


@runtime_checkable
class Outbox(Protocol):
    """side-effect는 승인 후 job에서만 + 멱등 (진단 S2)."""

    def enqueue(self, job: SideEffectJob, idempotency_key: str) -> None: ...


@runtime_checkable
class Clock(Protocol):
    def now(self) -> Any: ...


@runtime_checkable
class IdGen(Protocol):
    def new(self) -> str: ...


# LAB-01(노무) 자격 필요 행위 위임 경계 (PLAN_36 §7.4). 도메인 타입 placeholder.
LaborerHandoff = Any
HandoffResult = Any


@runtime_checkable
class LaborerOutsourcingPort(Protocol):
    """노무사 아웃소싱 핸드오프 — 자격·법적책임 필요 행위(신고 제출·분쟁·근로자성 판단)의
    단일 위임 경계. AI는 계산/초안만 수행하고, 제출/판단은 이 포트로 위임한다.
    R4 자동제출 금지: LaborFilingDraft는 직접 제출되지 않고 반드시 handoff를 거친다."""

    def handoff(self, request: LaborerHandoff) -> HandoffResult: ...


# 문의하기(역할 escalation) 경계 (PLAN_37 §2). 도메인 타입 placeholder — web 표면 구현 시 구체화.
InquiryThread = Any
InquiryResult = Any


@runtime_checkable
class InquiryPort(Protocol):
    """역할 계층 문의 라인 — 👍👎 위젯 대체(PLAN_37 §2). 라우팅은 조직 계층 위에서 결정된다:
    본사 운영총괄 → 개발자 / 점주 → 본사 / 직원 → 점주. 격리(RLS): from/to 당사자만 열람,
    본사는 산하 매장 문의 수신. 자유 입력은 InquiryThread DTO로 경계를 넘는다."""

    def open(self, thread: InquiryThread) -> InquiryResult: ...
    def reply(self, thread_id: str, message: str, from_role: str) -> InquiryResult: ...


@dataclass(frozen=True)
class SandboxLimits:
    """Hard resource ceilings for one isolated execution."""

    cpu_millis: int
    memory_mb: int
    max_processes: int
    timeout_ms: int
    max_output_bytes: int
    max_artifact_bytes: int


@dataclass(frozen=True)
class SandboxRequest:
    """Authority-bound request for a remote, per-run ephemeral workspace.

    Inputs and credentials are opaque references. Raw bytes, environment values,
    host paths, and mounts deliberately have no field in this contract.
    """

    request_id: str
    identity: RuntimeIdentity
    policy_snapshot_ref: PolicySnapshotRef
    authorization_ref: str
    image_ref: str
    argv: tuple[str, ...]
    input_refs: tuple[str, ...]
    network_allowlist: tuple[str, ...]
    credential_refs: tuple[str, ...]
    limits: SandboxLimits


@dataclass(frozen=True)
class SandboxResult:
    """Sandbox result surface: references only, never inline process output."""

    request_id: str
    success: bool
    exit_code: int | None
    stdout_ref: str | None
    stderr_ref: str | None
    artifact_refs: tuple[str, ...]
    teardown_ref: str
    timed_out: bool = False
    error_code: str | None = None


@runtime_checkable
class SandboxPort(Protocol):
    """Remote/container isolation boundary used by production agent execution."""

    def execute(
        self,
        request: SandboxRequest,
        policy: PolicySnapshot,
        scope: TenantScope,
    ) -> SandboxResult: ...
