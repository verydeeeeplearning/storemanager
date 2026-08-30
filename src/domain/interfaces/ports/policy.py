"""정책 freeze 계약 — PolicySnapshot/Ref·PrivacyDecision·delegation freeze 검증.

PLAN_27 §4.5 · PLAN_31 T0-2.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal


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
    # PLAN_54 C3 Phase 2 — the compiled delegation decision the owner actually typed.
    #
    # These were computed (deny-wins, scope precedence) and then dropped: the provider held
    # the compiled policy and copied only the ref/version/hash/digest onto the snapshot. The
    # execution gateway therefore never saw the owner's "절대 금지" list, and the only reader
    # of either field in the whole tree was the hq_admin self-activation guard in manager.py.
    #
    # forbidden_actions is authority: it denies before anything runs. allowed_a0_actions is
    # carried but deliberately does NOT loosen the gate yet -- letting a policy line skip the
    # approval queue is a decision that belongs with the queue's producer (Phase 3/4), and
    # test_the_a0_allowlist_is_carried_but_does_not_loosen_the_gate pins that it stays shut.
    forbidden_actions: tuple[str, ...] = ()
    allowed_a0_actions: tuple[str, ...] = ()
    allowed_tools: Mapping[str, str] = field(default_factory=dict)
    allowed_models: tuple[str, ...] = ()
    approval_thresholds: Mapping[str, str] = field(default_factory=dict)
    autonomy_limits: Mapping[str, int] = field(default_factory=dict)
    budget_caps: Mapping[str, int] = field(default_factory=dict)
    trace_retention_policy: Mapping[str, str] = field(default_factory=dict)
    provider_allowlist: tuple[str, ...] = ()
    # Text generation remains pinned by RuntimeIdentity.model_name. Retrieval
    # embeddings use this separately frozen route so one run can use DeepSeek text
    # generation and a policy-approved embedding provider without changing identity.
    embedding_provider: str | None = None
    embedding_model: str | None = None
    # Grounding (claim-vs-quote) runs on its own frozen slot and MUST differ from the
    # identity model — a judgment reviewed by its own author only raises the pass rate
    # (PLAN_46 Phase 3; donor design §7.1). Unset means grounding is unavailable, and
    # the gateway blocks review-route calls rather than falling back to identity.
    review_provider: str | None = None
    review_model: str | None = None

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
