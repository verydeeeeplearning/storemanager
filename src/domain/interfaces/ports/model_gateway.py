"""모델 게이트웨이·예산 계약 — context projection·ModelRequest/Result·budget ledger·audit seam
(PLAN_27 Task 4 · PLAN_31 T9-F5 · PLAN_38 audit-persist)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal, Protocol, TypedDict, runtime_checkable

from src.domain.interfaces.ports.policy import PolicySnapshot, PrivacyDecision
from src.domain.interfaces.ports.runtime_control import RuntimeIdentity, TokenBudget
from src.domain.value_objects.model import ModelPurpose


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
    # model; "embedding" is PolicySnapshot.embedding_{provider,model}; "review" is
    # PolicySnapshot.review_{provider,model} — the grounding slot that must differ
    # from the identity model so a judgment is never reviewed by its own author
    # (PLAN_46 Phase 3; donor design §7.1).
    # "decision" is the Decisions API slot (D2-2, dm1): evaluation, scoring, classification and
    # routing questions answered by the one model PolicyAllowlist admits. It is only served by
    # DecisionModelPort; the text gateway rejects it as a route mismatch.
    model_route: Literal["identity", "embedding", "review", "decision"] = "identity"
    # Tool schemas this call may invoke, in provider-neutral OpenAI tool form.
    # These are NOT messages: they are the authority axis of the call, and the
    # gateway merges them into the provider payload after redaction (so they are
    # never mangled) and before admission (so the budget counts them).
    # Passing tool *names* instead of schemas leaves the model unable to emit a
    # tool call at all, which stalls the ReAct loop (PLAN_46 F-11, measured).
    # 🔒 Invariant: these carry code-derived values only. Runtime data placed here
    # would bypass the PII scanner, which only inspects `raw_payload["messages"]`.
    tool_schemas: tuple[Mapping[str, Any], ...] = ()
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
class ModelToolCall:
    """모델이 **요청한** 도구 호출 — 아직 인가되지 않은 모델 산출물이다 (PLAN_45 Phase 3.1).

    ReAct 루프(도너 deepagents)는 모델이 도구 호출을 돌려줘야 성립한다. 그 경로가
    게이트웨이를 우회하면 privacy·예산·감사가 전부 빠지므로, 도구 호출도 텍스트와
    **같은 경계**를 지나 여기로 나온다.

    🔒 이것은 요청이지 허가가 아니다. 실행 전 `ToolPolicyGateway.authorize`를 반드시
    지나야 한다 — 모델이 이름을 지어냈든 프롬프트 주입으로 유도됐든, 인가는 코드가 한다.
    """

    name: str
    arguments: Mapping[str, Any]
    call_id: str


@dataclass(frozen=True)
class ModelResult:
    request_id: str
    decision: ModelDecision
    output_ref: str | None
    structured_output: AgentDecision | None = None
    model_request_ids: tuple[str, ...] = ()
    usage: ModelUsage = field(default_factory=_empty_model_usage)
    reason: str | None = None
    tool_calls: tuple[ModelToolCall, ...] = ()
    """모델이 요청한 도구 호출. **BLOCK이면 언제나 비어 있다** — 차단된 호출이
    도구 호출을 흘리면 차단이 무의미해진다(fail-closed)."""


@dataclass(frozen=True)
class EmbeddingResult:
    request_id: str
    decision: ModelDecision
    vector: tuple[float, ...] | None
    usage: ModelUsage = field(default_factory=_empty_model_usage)
    reason: str | None = None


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
