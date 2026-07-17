"""Phase 2 foundation contracts with no vendor or persistence dependency.

These values keep tenant identity, consent, idempotency, eval evidence, and
known-good versions explicit. Infrastructure owns storage and network calls.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from math import sqrt
from typing import Any, Literal

from src.domain.errors import CrossTenantAccess, InvalidValue
from src.domain.interfaces.ports import PolicySnapshotRef, RuntimeIdentity
from src.domain.value_objects.enums import AutonomyLevel, MutabilityTier, Role, coerce_role
from src.domain.value_objects.executable_digest import require_executable_digest


def _required(value: str, name: str) -> None:
    if not value or not value.strip():
        raise InvalidValue(f"{name} is required")


def _aware(value: datetime, name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{name} must be timezone-aware")


def _credential_ref(value: str) -> None:
    if not value.startswith("cred://") or len(value) <= len("cred://"):
        raise InvalidValue("credential_ref must use cred:// and never contain a raw secret")


def _payload_ref(value: str, name: str) -> None:
    if ":" not in value or any(ch.isspace() for ch in value):
        raise InvalidValue(f"{name} must be an opaque reference, not inline payload")


def assert_tenant(expected: str, *actual: str) -> None:
    _required(expected, "tenant_id")
    if any(value != expected for value in actual):
        raise CrossTenantAccess(f"tenant scope mismatch: expected {expected!r}, got {actual!r}")


_SECRET_KEY_PARTS = ("password", "secret", "token", "authorization", "api_key", "apikey")


def _is_secret_key(key: object) -> bool:
    normalized = str(key).lower().replace("-", "_")
    tokens = set(normalized.split("_"))
    return normalized in _SECRET_KEY_PARTS or bool(tokens & set(_SECRET_KEY_PARTS))


def assert_no_raw_secrets(value: Any) -> None:
    """Reject raw secret-shaped fields recursively; ``cred://`` refs are allowed."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            if _is_secret_key(key) and item not in (None, ""):
                if not isinstance(item, str) or not item.startswith("cred://"):
                    raise InvalidValue(f"raw secret in field {key!r} is forbidden")
            assert_no_raw_secrets(item)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for item in value:
            assert_no_raw_secrets(item)


@dataclass(frozen=True)
class Phase2Actor:
    actor_id: str
    role: Role
    tenant_id: str | None

    def __post_init__(self) -> None:
        _required(self.actor_id, "actor_id")
        object.__setattr__(self, "role", coerce_role(self.role))
        if self.role is not Role.PLATFORM and not self.tenant_id:
            raise InvalidValue("non-platform actor requires tenant_id")


@dataclass(frozen=True)
class TenantOnboarding:
    tenant_id: str
    name: str
    plan: str
    admin_actor_id: str
    status: Literal["active", "suspended"] = "active"

    def __post_init__(self) -> None:
        for name in ("tenant_id", "name", "plan", "admin_actor_id"):
            _required(getattr(self, name), name)


@dataclass(frozen=True)
class Membership:
    tenant_id: str
    actor_id: str
    role: Role
    store_ids: tuple[str, ...] = ()
    active: bool = True

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.actor_id, "actor_id")
        object.__setattr__(self, "role", coerce_role(self.role))
        if self.role is Role.PLATFORM:
            raise InvalidValue("platform membership is global, not tenant-owned")
        if len(set(self.store_ids)) != len(self.store_ids):
            raise InvalidValue("membership store_ids must be unique")


@dataclass(frozen=True)
class StorePlacement:
    tenant_id: str
    store_id: str
    brand_id: str

    def __post_init__(self) -> None:
        for name in ("tenant_id", "store_id", "brand_id"):
            _required(getattr(self, name), name)


@dataclass(frozen=True)
class BreakGlassGrant:
    grant_id: str
    tenant_id: str
    subject_actor_id: str
    approved_by: str
    allowed_actions: tuple[str, ...]
    reason: str
    expires_at: datetime
    audit_ref: str

    def __post_init__(self) -> None:
        for name in ("grant_id", "tenant_id", "subject_actor_id", "approved_by", "reason"):
            _required(getattr(self, name), name)
        if not self.allowed_actions or any(not action for action in self.allowed_actions):
            raise InvalidValue("break-glass allowed_actions are required")
        if len(set(self.allowed_actions)) != len(self.allowed_actions):
            raise InvalidValue("break-glass allowed_actions must be unique")
        _aware(self.expires_at, "expires_at")
        _payload_ref(self.audit_ref, "audit_ref")


@dataclass(frozen=True)
class TenantQuota:
    max_llm_tokens: int
    max_driver_calls: int
    max_queue_depth: int
    max_storage_bytes: int
    max_trace_retention_days: int

    def __post_init__(self) -> None:
        if any(value < 0 for value in self.__dict__.values()):
            raise InvalidValue("tenant quota values must be non-negative")

    def cap_for(self, resource: QuotaResource) -> int:
        return {
            "llm_tokens": self.max_llm_tokens,
            "driver_calls": self.max_driver_calls,
            "queue_depth": self.max_queue_depth,
            "storage_bytes": self.max_storage_bytes,
            "trace_retention_days": self.max_trace_retention_days,
        }[resource]


@dataclass(frozen=True)
class TenantUsage:
    tenant_id: str
    llm_tokens: int
    driver_calls: int
    queue_depth: int
    storage_bytes: int
    trace_retention_days: int

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        if any(value < 0 for key, value in self.__dict__.items() if key != "tenant_id"):
            raise InvalidValue("tenant usage values must be non-negative")

    def value_for(self, resource: QuotaResource) -> int:
        return {
            "llm_tokens": self.llm_tokens,
            "driver_calls": self.driver_calls,
            "queue_depth": self.queue_depth,
            "storage_bytes": self.storage_bytes,
            "trace_retention_days": self.trace_retention_days,
        }[resource]


QuotaResource = Literal[
    "llm_tokens", "driver_calls", "queue_depth", "storage_bytes", "trace_retention_days"
]


@dataclass(frozen=True)
class QuotaDecision:
    resource: QuotaResource
    decision: Literal["allow", "degrade", "deny"]
    projected: int
    cap: int


@dataclass(frozen=True)
class TenantPolicy:
    tenant_id: str
    allowed_tools: frozenset[str]
    allowed_models: frozenset[str]
    connector_credential_refs: tuple[tuple[str, str], ...]
    quota: TenantQuota
    audit_retention_days: int

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        if not self.allowed_models:
            raise InvalidValue("allowed_models must not be empty")
        if self.audit_retention_days <= 0:
            raise InvalidValue("audit_retention_days must be positive")
        names: set[str] = set()
        for name, ref in self.connector_credential_refs:
            _required(name, "connector name")
            if name in names:
                raise InvalidValue("connector names must be unique")
            names.add(name)
            _credential_ref(ref)

    def allows_tool(self, tool_name: str) -> bool:
        return tool_name in self.allowed_tools

    def allows_model(self, model_name: str) -> bool:
        return model_name in self.allowed_models

    def credential_for(self, connector: str) -> str | None:
        return dict(self.connector_credential_refs).get(connector)


KakaoKind = Literal["informational", "marketing"]


@dataclass(frozen=True)
class KakaoConsent:
    tenant_id: str
    recipient_id: str
    informational: bool
    marketing: bool
    media_storage: bool
    revoked: bool = False

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.recipient_id, "recipient_id")

    def allows(self, kind: KakaoKind) -> bool:
        allowed = self.informational if kind == "informational" else self.marketing
        return not self.revoked and allowed


@dataclass(frozen=True)
class KakaoTemplate:
    tenant_id: str
    template_id: str
    kind: KakaoKind
    approved: bool
    parameter_names: tuple[str, ...]

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.template_id, "template_id")
        if self.kind not in ("informational", "marketing"):
            raise InvalidValue("unknown Kakao template kind")
        if len(set(self.parameter_names)) != len(self.parameter_names):
            raise InvalidValue("template parameter names must be unique")


_KAKAO_INJECTION = ("#{", "}", "\n", "\r")


@dataclass(frozen=True)
class KakaoMessage:
    tenant_id: str
    recipient_id: str
    template_id: str
    kind: KakaoKind
    parameters: tuple[tuple[str, str], ...]
    credential_ref: str
    idempotency_key: str
    fallback_channel: str = "magiclink"

    def __post_init__(self) -> None:
        for name in ("tenant_id", "recipient_id", "template_id", "idempotency_key"):
            _required(getattr(self, name), name)
        if self.kind not in ("informational", "marketing"):
            raise InvalidValue("unknown Kakao message kind")
        _credential_ref(self.credential_ref)
        keys: set[str] = set()
        for key, value in self.parameters:
            _required(key, "template parameter name")
            if key in keys:
                raise InvalidValue("template parameter names must be unique")
            keys.add(key)
            if any(token in value for token in _KAKAO_INJECTION):
                raise InvalidValue("template parameter contains injection syntax")

    @property
    def channel(self) -> Literal["alimtalk", "friendtalk"]:
        return "alimtalk" if self.kind == "informational" else "friendtalk"


@dataclass(frozen=True)
class KakaoDispatchResult:
    status: Literal["delivered", "fallback", "duplicate", "skipped"]
    idempotency_key: str
    provider_ref: str | None = None


PosProvider = Literal["tossplace", "codef", "pos_partner"]


@dataclass(frozen=True)
class PosConnection:
    tenant_id: str
    store_id: str
    provider: PosProvider
    credential_ref: str
    webhook_secret_ref: str
    consent_granted: bool

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.store_id, "store_id")
        if self.provider not in ("tossplace", "codef", "pos_partner"):
            raise InvalidValue("unknown POS provider")
        _credential_ref(self.credential_ref)
        _credential_ref(self.webhook_secret_ref)


@dataclass(frozen=True)
class PosWebhookEvent:
    tenant_id: str
    store_id: str
    provider: PosProvider
    event_id: str
    occurred_at: datetime
    signature: str
    raw_payload_ref: str

    def __post_init__(self) -> None:
        for name in ("tenant_id", "store_id", "event_id", "signature"):
            _required(getattr(self, name), name)
        if self.provider not in ("tossplace", "codef", "pos_partner"):
            raise InvalidValue("unknown POS provider")
        _aware(self.occurred_at, "occurred_at")
        _payload_ref(self.raw_payload_ref, "raw_payload_ref")


@dataclass(frozen=True)
class NormalizedSale:
    tenant_id: str
    store_id: str
    provider: PosProvider
    source_row_id: str
    business_date: str
    menu_id: str | None
    quantity: int | None
    amount_krw: int | None
    raw_payload_ref: str
    idempotency_key: str

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.store_id, "store_id")
        _required(self.idempotency_key, "idempotency_key")
        if self.provider not in ("tossplace", "codef", "pos_partner"):
            raise InvalidValue("unknown POS provider")
        _payload_ref(self.raw_payload_ref, "raw_payload_ref")


@dataclass(frozen=True)
class SaleQuality:
    score: float
    threshold: float
    row_count: int
    downstream_enabled: bool
    reasons: tuple[str, ...]


def score_sales(sales: Sequence[NormalizedSale], *, threshold: float) -> SaleQuality:
    if not 0 <= threshold <= 1:
        raise InvalidValue("quality threshold must be in [0, 1]")
    if not sales:
        return SaleQuality(0.0, threshold, 0, False, ("empty_batch",))
    checks = {
        "source_row_id": lambda sale: bool(sale.source_row_id),
        "business_date": lambda sale: bool(sale.business_date),
        "menu_id": lambda sale: bool(sale.menu_id),
        "quantity": lambda sale: sale.quantity is not None and sale.quantity >= 0,
        "amount_krw": lambda sale: sale.amount_krw is not None and sale.amount_krw >= 0,
    }
    passed = sum(check(sale) for sale in sales for check in checks.values())
    total = len(sales) * len(checks)
    score = round(passed / total, 4)
    reasons = tuple(name for name, check in checks.items() if not all(check(s) for s in sales))
    return SaleQuality(score, threshold, len(sales), score >= threshold, reasons)


@dataclass(frozen=True)
class SaleBatch:
    tenant_id: str
    store_id: str
    provider: PosProvider
    event_id: str
    raw_payload_ref: str
    sales: tuple[NormalizedSale, ...]
    quality: SaleQuality

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.store_id, "store_id")
        _required(self.event_id, "event_id")
        _payload_ref(self.raw_payload_ref, "raw_payload_ref")
        if self.quality.row_count != len(self.sales):
            raise InvalidValue("sale quality row_count must match batch")
        for sale in self.sales:
            assert_tenant(self.tenant_id, sale.tenant_id)
            if sale.store_id != self.store_id or sale.provider != self.provider:
                raise CrossTenantAccess("sale batch row escaped store/provider scope")


@dataclass(frozen=True)
class WebhookIngestResult:
    status: Literal["accepted", "duplicate"]
    batch: SaleBatch | None


@dataclass(frozen=True)
class EvalCandidate:
    tenant_id: str
    capability: str
    trace_id: str
    inputs_ref: str
    expected_ref: str
    sme_approved: bool
    redaction_applied: bool
    assertion_eval_passed: bool

    def __post_init__(self) -> None:
        for name in ("tenant_id", "capability", "trace_id"):
            _required(getattr(self, name), name)
        _payload_ref(self.inputs_ref, "inputs_ref")
        _payload_ref(self.expected_ref, "expected_ref")

    @property
    def promotable(self) -> bool:
        return self.sme_approved and self.redaction_applied and self.assertion_eval_passed


@dataclass(frozen=True)
class EvalDataset:
    tenant_id: str
    capability: str
    tag: str
    as_of: datetime
    external_sha256: str
    candidates: tuple[EvalCandidate, ...]

    def __post_init__(self) -> None:
        for name in ("tenant_id", "capability", "tag"):
            _required(getattr(self, name), name)
        _aware(self.as_of, "as_of")
        if len(self.external_sha256) != 64:
            raise InvalidValue("eval dataset external_sha256 must be SHA-256 hex")
        if not self.candidates:
            raise InvalidValue("eval dataset requires candidates")
        for candidate in self.candidates:
            assert_tenant(self.tenant_id, candidate.tenant_id)
            if candidate.capability != self.capability or not candidate.promotable:
                raise InvalidValue("eval dataset candidate failed capability/three-gate invariant")


@dataclass(frozen=True)
class VersionBundle:
    graph_version: str
    executable_digest: str
    prompt_version: str
    agent_version: str
    tool_registry_version: str
    model_policy_version: str
    policy_version: str
    okf_commit_sha: str
    ruleset_version: str

    def __post_init__(self) -> None:
        for name, value in self.__dict__.items():
            _required(value, name)
        require_executable_digest(self.executable_digest)


@dataclass(frozen=True)
class PromotionMetrics:
    adoption_successes: int
    adoption_total: int
    approval_successes: int
    approval_total: int
    unchanged_successes: int
    unchanged_total: int
    rollback_count: int
    silent_wrong_count: int
    citation_failure_count: int
    user_correction_count: int
    baseline_user_correction_rate: float

    def __post_init__(self) -> None:
        values = tuple(
            value
            for name, value in self.__dict__.items()
            if name != "baseline_user_correction_rate"
        )
        if any(value < 0 for value in values):
            raise InvalidValue("promotion metrics must be non-negative")
        if self.adoption_successes > self.adoption_total:
            raise InvalidValue("adoption successes exceed total")
        if self.approval_successes > self.approval_total:
            raise InvalidValue("approval successes exceed total")
        if self.unchanged_successes > self.unchanged_total:
            raise InvalidValue("unchanged successes exceed total")
        if not 0 <= self.baseline_user_correction_rate <= 1:
            raise InvalidValue("baseline user correction rate must be in [0, 1]")

    @property
    def approval_rate(self) -> float:
        return self.approval_successes / self.approval_total if self.approval_total else 0.0

    @property
    def unchanged_rate(self) -> float:
        return self.unchanged_successes / self.unchanged_total if self.unchanged_total else 0.0

    @property
    def citation_failure_rate(self) -> float:
        total = max(self.adoption_total, self.approval_total, 1)
        return self.citation_failure_count / total

    @property
    def user_correction_rate(self) -> float:
        total = max(self.adoption_total, self.approval_total, 1)
        return self.user_correction_count / total


def wilson_lower_bound(successes: int, total: int, z: float = 1.959963984540054) -> float:
    if total <= 0 or successes < 0 or successes > total:
        return 0.0
    p = successes / total
    z2 = z * z
    return (p + z2 / (2 * total) - z * sqrt((p * (1 - p) + z2 / (4 * total)) / total)) / (
        1 + z2 / total
    )


@dataclass(frozen=True)
class PromotionProposal:
    proposal_id: str
    tenant_id: str
    capability: str
    from_level: AutonomyLevel
    to_level: AutonomyLevel
    mutability_tier: MutabilityTier
    dataset_ref: str
    evaluator_version: str
    candidate_versions: VersionBundle
    known_good_versions: VersionBundle
    identity: RuntimeIdentity
    policy_snapshot_ref: PolicySnapshotRef
    status: Literal["pending", "approved", "rejected"] = "pending"
    audit_ref: str | None = None

    def __post_init__(self) -> None:
        for name in ("proposal_id", "tenant_id", "capability", "dataset_ref", "evaluator_version"):
            _required(getattr(self, name), name)
        if self.status not in ("pending", "approved", "rejected"):
            raise InvalidValue("unknown promotion status")
        assert_tenant(self.tenant_id, self.identity.tenant_id, self.policy_snapshot_ref.tenant_id)
        if self.status == "approved" and not self.audit_ref:
            raise InvalidValue("approved promotion requires audit_ref")


@dataclass(frozen=True)
class PromotionDecision:
    eligible: bool
    reason: str
    wilson_lower_bound: float
    proposal: PromotionProposal | None = None


@dataclass(frozen=True)
class AutonomyChange:
    tenant_id: str
    capability: str
    from_level: AutonomyLevel
    to_level: AutonomyLevel
    candidate_versions: VersionBundle
    dataset_ref: str
    evaluator_version: str
    identity: RuntimeIdentity
    policy_snapshot_ref: PolicySnapshotRef


@dataclass(frozen=True)
class PromotionApprovalResult:
    applied: bool
    proposal: PromotionProposal
    failure_class: Literal["version_unavailable"] | None = None


@dataclass(frozen=True)
class CanaryDeployment:
    tenant_id: str
    capability: str
    candidate_versions: VersionBundle
    known_good_versions: VersionBundle
    rollout_percent: int

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.capability, "capability")
        if not 0 <= self.rollout_percent <= 100:
            raise InvalidValue("rollout_percent must be in [0, 100]")


@dataclass(frozen=True)
class CanaryPolicy:
    min_samples: int
    min_success_rate: float
    max_error_rate: float
    max_average_cost_krw: int
    rollout_step_percent: int

    def __post_init__(self) -> None:
        if self.min_samples <= 0 or self.max_average_cost_krw < 0:
            raise InvalidValue("invalid canary count/cost policy")
        if not 0 <= self.min_success_rate <= 1 or not 0 <= self.max_error_rate <= 1:
            raise InvalidValue("canary rates must be in [0, 1]")
        if not 1 <= self.rollout_step_percent <= 100:
            raise InvalidValue("rollout step must be in [1, 100]")


@dataclass(frozen=True)
class CanaryMetrics:
    samples: int
    successes: int
    errors: int
    average_cost_krw: int

    def __post_init__(self) -> None:
        if min(self.samples, self.successes, self.errors, self.average_cost_krw) < 0:
            raise InvalidValue("canary metrics must be non-negative")
        if self.successes > self.samples or self.errors > self.samples:
            raise InvalidValue("canary counts exceed samples")


@dataclass(frozen=True)
class CanaryDecision:
    action: Literal["hold", "promote", "rollback", "version_unavailable"]
    rollout_percent: int
    version: VersionBundle
    audit_ref: str | None = None


@dataclass(frozen=True)
class AutomationRunRequest:
    tenant_id: str
    automation_id: str
    run_id: str
    idempotency_key: str


TriageRoute = Literal["auto_execute", "await_approval", "human_review"]


@dataclass(frozen=True)
class AutomationInboxItem:
    tenant_id: str
    automation_id: str
    run_id: str
    route: TriageRoute
    summary_ref: str

    def __post_init__(self) -> None:
        for name in ("tenant_id", "automation_id", "run_id"):
            _required(getattr(self, name), name)
        if self.route not in ("auto_execute", "await_approval", "human_review"):
            raise InvalidValue("unknown automation inbox route")
        _payload_ref(self.summary_ref, "summary_ref")


@dataclass(frozen=True)
class AutomationRouteResult:
    route: TriageRoute
    item: AutomationInboxItem | None
    duplicate: bool = False
