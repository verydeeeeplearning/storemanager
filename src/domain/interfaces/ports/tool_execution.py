"""툴 실행·정책 게이트·sandbox 격리 계약 — ToolSpec/Envelope/Decision·outbox·vision·sandbox
(SPEC §4·§5 · PLAN_27 Task 5 · PLAN_38 9A)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal, Protocol, runtime_checkable

from src.domain.interfaces.ports.policy import PolicySnapshot, PolicySnapshotRef
from src.domain.interfaces.ports.runtime_control import ActionRiskTier, RuntimeIdentity
from src.domain.interfaces.ports.state_runtime import TenantScope
from src.domain.value_objects.driver_data import VisionJudgment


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
