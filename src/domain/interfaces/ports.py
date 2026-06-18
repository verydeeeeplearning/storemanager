"""도메인 포트(계약) — PLAN_01 Phase 1 'contract-first' ADR.

capability(PLAN_03~05)·infrastructure가 의존할 **단일 표면**. 구체 구현은 import하지 않는다.
이 파일은 '계약'이므로 RED 단계에서도 존재한다(시그니처는 안정, 구현은 src/infrastructure가 채움).

출처: PLAN_01 §4 Phase1, SPEC §4(tool)·§5(권한)·§7(state)·§6(OKF).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal, Protocol, runtime_checkable

# 도메인 타입 자리표시자 — 실제 엔티티/VO가 생기면 교체(여기선 계약 표면만).
Row = dict[str, Any]
Diff = dict[str, Any]
PendingWrite = Any
PendingWriteId = str
ApprovalRequestId = str
CommitResult = Any
OKFRef = Any
OKFConcept = Any
UserRef = Any
Payload = Any
DeliveryResult = Any
Actor = Any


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
    VERSION_UNAVAILABLE = "version_unavailable"


@dataclass(frozen=True)
class TokenBudget:
    max_input_tokens: int
    max_output_tokens: int
    max_cost_krw: int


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
    prompt_version: str
    agent_version: str
    model_name: str | None
    tool_registry_version: str
    model_policy_version: str
    policy_version: str
    okf_commit_sha: str
    ruleset_version: str


@dataclass(frozen=True)
class RuntimeControlKnobs:
    max_turns: int = 0
    step_budget: int = 0
    token_budget: TokenBudget | None = None
    wall_clock_timeout_ms: int = 0
    per_tool_timeout_ms: int = 0
    retry_policy: str = "none"
    hitl_checkpoint: str | None = None
    max_subagents: int = 0
    max_tool_calls: int = 0
    max_runtime_ms: int = 0
    max_action_risk_tier: ActionRiskTier = ActionRiskTier.R1
    termination_reason: TerminationReason | None = None


@dataclass(frozen=True)
class PolicySnapshot:
    tenant_id: str
    policy_version: str
    tool_registry_version: str
    model_policy_version: str
    tool_policy_version: str
    budget_policy_version: str
    approval_policy_version: str
    data_classification_policy_ref: str
    redaction_policy_ref: str
    trace_policy_ref: str
    allowed_tools: Mapping[str, str] = field(default_factory=dict)
    allowed_models: tuple[str, ...] = ()
    approval_thresholds: Mapping[str, str] = field(default_factory=dict)
    autonomy_limits: Mapping[str, int] = field(default_factory=dict)
    budget_caps: Mapping[str, int] = field(default_factory=dict)
    trace_retention_policy: Mapping[str, str] = field(default_factory=dict)
    provider_allowlist: tuple[str, ...] = ()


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
    reason: str | None = None


@dataclass(frozen=True)
class ModelRequest:
    request_id: str
    identity: RuntimeIdentity
    purpose: Literal[
        "manual_check",
        "grant_match",
        "grant_draft",
        "schedule_explain",
        "support_reply",
        "eval",
    ]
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


class ModelDecision(StrEnum):
    EXECUTE = "EXECUTE"
    REDACT_AND_EXECUTE = "REDACT_AND_EXECUTE"
    BLOCK = "BLOCK"


@dataclass(frozen=True)
class ModelResult:
    request_id: str
    decision: ModelDecision
    output_ref: str | None
    usage: dict[str, Any] = field(default_factory=dict)
    reason: str | None = None


@dataclass(frozen=True)
class ToolCallEnvelope:
    tool_call_id: str
    identity: RuntimeIdentity
    tool_name: str
    category: Literal["context", "driver", "domain", "read", "propose", "commit"]
    action_risk_tier: ActionRiskTier
    args_schema_ref: str
    arguments: Mapping[str, Any]
    idempotency_key: str
    policy_version: str
    input_schema_hash: str | None = None
    input_payload_ref: str | None = None
    requested_at: str | None = None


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
    approval_request_id: str | None = None
    fallback_result: Any | None = None


@dataclass(frozen=True)
class ToolResult:
    tool_call_id: str
    success: bool
    payload_ref: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class SideEffectJob:
    job_id: str
    identity: RuntimeIdentity
    proposer_actor_id: str
    approver_actor_id: str | None
    tool_call_id: str
    approval_request_id: str | None
    action_risk_tier: str
    policy_version: str
    idempotency_key: str
    payload_ref: str
    target: str


@dataclass(frozen=True)
class ReviewJob:
    review_run_id: str
    parent_run_id: str
    identity: RuntimeIdentity
    eval_dataset_ref: str
    trace_refs: tuple[str, ...]
    policy_version: str
    status: Literal["pending", "running", "completed", "failed"]


@dataclass(frozen=True)
class RuntimeState:
    run_id: str
    run_version: int
    status: str
    identity: RuntimeIdentity
    control: RuntimeControlKnobs
    termination_reason: TerminationReason | None = None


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

    def search(self, query: str, type: str | None, tags: list[str] | None,
               scope: TenantScope) -> list[OKFRef]: ...
    def view(self, concept_id: str, scope: TenantScope) -> OKFConcept: ...
    def propose_patch(self, concept_id: str, patch: Diff, rationale: str) -> PendingWriteId: ...


@runtime_checkable
class NotifyPort(Protocol):
    """알림 — PLAN_02가 구현. Phase 1: 모바일웹/대시보드 인앱. [Phase 2: 카카오]."""

    def send(self, target: UserRef, message: Payload, channel: str) -> DeliveryResult: ...


@runtime_checkable
class PolicyProviderPort(Protocol):
    """Phase 1 static registry, Phase 2 control plane backing store."""

    def snapshot_for(self, identity: RuntimeIdentity) -> PolicySnapshot: ...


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


@runtime_checkable
class ToolPolicyGateway(Protocol):
    """모든 R0~R4 tool call의 단일 정책 경계."""

    def authorize(self, call: ToolCallEnvelope, policy: PolicySnapshot) -> ToolDecision: ...
    def record_result(self, call_id: str, result: ToolResult) -> None: ...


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
