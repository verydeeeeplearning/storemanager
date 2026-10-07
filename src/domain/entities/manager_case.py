"""ManagerCase lifecycle and append-only audit transitions (PLAN_40 WP3)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from hashlib import sha256
from math import isfinite
from typing import Any, Literal
from uuid import UUID

from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.capability_catalog import require_capability
from src.domain.services.korea_time import KST
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.identifiers import StoreId, TenantId
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    NextActionKind,
    UserAttention,
)


class ManagerCaseKind(StrEnum):
    TASK = "task"
    DECISION = "decision"
    APPROVAL = "approval"
    EXCEPTION = "exception"


@dataclass(frozen=True)
class NextUserAction:
    kind: NextActionKind
    label: str
    choices: tuple[str, ...]
    required_role: str
    risk_tier: ActionRiskTier
    approval_contract: ApprovalContract
    preview_hash: str | None
    expires_at: datetime | None
    inaction_behavior: str

    def __post_init__(self) -> None:
        for enum_value, expected, label in (
            (self.kind, NextActionKind, "kind"),
            (self.risk_tier, ActionRiskTier, "risk_tier"),
            (self.approval_contract, ApprovalContract, "approval_contract"),
        ):
            if not isinstance(enum_value, expected):
                raise InvalidValue(f"{label} must use canonical vocabulary")
        for text_value, label in (
            (self.label, "label"),
            (self.required_role, "required_role"),
            (self.inaction_behavior, "inaction_behavior"),
        ):
            _required(text_value, label)
        if self.kind is NextActionKind.NONE:
            raise InvalidValue("use next_user_action=None instead of a NONE action")
        _refs(self.choices, "choices")
        if self.kind is NextActionKind.CHOOSE and len(self.choices) < 2:
            raise InvalidValue("CHOOSE choices must contain at least two options")
        if self.kind is not NextActionKind.CHOOSE and self.choices:
            raise InvalidValue("choices are only valid for CHOOSE")
        if self.preview_hash is not None and not _SHA256_RE.fullmatch(self.preview_hash):
            raise InvalidValue("preview_hash must be a lowercase sha256")
        if self.kind is NextActionKind.APPROVE:
            if self.approval_contract is ApprovalContract.A0 or self.preview_hash is None:
                raise InvalidValue("APPROVE requires A1/A2 and an immutable preview_hash")
        _aware(self.expires_at, "expires_at")


@dataclass(frozen=True)
class CaseFreshness:
    observed_at: datetime
    source_watermark: str
    stale_after: datetime
    stale_reason: str | None = None

    def __post_init__(self) -> None:
        _aware(self.observed_at, "freshness.observed_at")
        _aware(self.stale_after, "freshness.stale_after")
        _required(self.source_watermark, "freshness.source_watermark")
        if self.stale_after <= self.observed_at:
            raise InvalidValue("freshness.stale_after must follow observed_at")
        if self.stale_reason is not None:
            _required(self.stale_reason, "freshness.stale_reason")


_FEATURE_RE = re.compile(r"F(?:0[1-9]|10)\Z")
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


def _required(value: str, label: str) -> None:
    if not value or not value.strip():
        raise InvalidValue(f"{label} is required")


def _aware(value: datetime | None, label: str) -> None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise InvalidValue(f"{label} must be timezone-aware")


def _uuid(value: str, label: str) -> None:
    try:
        UUID(value)
    except (TypeError, ValueError, AttributeError) as exc:
        raise InvalidValue(f"{label} must be a UUID") from exc


def _refs(values: tuple[str, ...], label: str) -> None:
    if any(not value or not value.strip() for value in values):
        raise InvalidValue(f"{label} must contain opaque non-empty refs")
    if len(values) != len(set(values)):
        raise InvalidValue(f"{label} must be unique")


@dataclass(frozen=True)
class CompletionEvidence:
    facts: frozenset[str] = frozenset()
    internal_writes: frozenset[str] = frozenset()
    approvals: frozenset[str] = frozenset()
    external_receipts: frozenset[str] = frozenset()
    human_attestation_ref: str | None = None


@dataclass(frozen=True)
class CompletionContract:
    required_facts: frozenset[str] = frozenset()
    required_internal_writes: frozenset[str] = frozenset()
    required_approvals: frozenset[str] = frozenset()
    required_external_receipts: frozenset[str] = frozenset()
    allowed_terminal_states: frozenset[CaseLifecycle] = frozenset({CaseLifecycle.RESOLVED})
    stale_policy: str = "block"
    reopen_signals: frozenset[str] = frozenset()
    human_attestation_required: bool = False
    forbidden_claims: tuple[str, ...] = ()

    def unmet(self, evidence: CompletionEvidence) -> tuple[str, ...]:
        missing: list[str] = []
        for label, required, actual in (
            ("fact", self.required_facts, evidence.facts),
            ("internal_write", self.required_internal_writes, evidence.internal_writes),
            ("approval", self.required_approvals, evidence.approvals),
            (
                "external_receipt",
                self.required_external_receipts,
                evidence.external_receipts,
            ),
        ):
            missing.extend(f"{label}:{value}" for value in sorted(required - actual))
        if self.human_attestation_required and not evidence.human_attestation_ref:
            missing.append("human_attestation")
        return tuple(missing)


@dataclass(frozen=True)
class ManagerCase:
    case_id: str
    tenant_id: str
    store_id: str | None
    kind: ManagerCaseKind
    feature_id: str
    primary_capability_id: str
    contributing_capability_refs: tuple[str, ...]
    source_type: str
    source_ref: str
    source_fingerprint: str
    goal_ref: str
    title: str
    severity: CaseSeverity
    user_attention: UserAttention
    next_user_action: NextUserAction | None
    owner_kind: CaseOwnerKind
    owner_ref: str
    due_at: datetime | None
    next_check_at: datetime | None
    confidence: float
    confidence_basis: str
    freshness: CaseFreshness
    delivery_evidence_level: DeliveryEvidenceLevel
    data_source_mode: DataSourceMode
    effect_capability: EffectCapability
    canonical_refs: tuple[str, ...]
    run_refs: tuple[str, ...]
    approval_refs: tuple[str, ...]
    outbox_refs: tuple[str, ...]
    receipt_refs: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    lifecycle: CaseLifecycle
    version: int
    opened_at: datetime
    updated_at: datetime
    resolved_at: datetime | None = None

    def __post_init__(self) -> None:
        for enum_value, expected, label in (
            (self.kind, ManagerCaseKind, "kind"),
            (self.severity, CaseSeverity, "severity"),
            (self.lifecycle, CaseLifecycle, "lifecycle"),
            (self.user_attention, UserAttention, "user_attention"),
            (self.owner_kind, CaseOwnerKind, "owner_kind"),
            (
                self.delivery_evidence_level,
                DeliveryEvidenceLevel,
                "delivery_evidence_level",
            ),
            (self.data_source_mode, DataSourceMode, "data_source_mode"),
            (self.effect_capability, EffectCapability, "effect_capability"),
            (self.freshness, CaseFreshness, "freshness"),
        ):
            if not isinstance(enum_value, expected):
                raise InvalidValue(f"{label} must use canonical vocabulary")
        if self.next_user_action is not None and not isinstance(
            self.next_user_action, NextUserAction
        ):
            raise InvalidValue("next_user_action must be one NextUserAction or None")
        _uuid(self.case_id, "case_id")
        TenantId(self.tenant_id)
        if self.store_id is not None:
            StoreId(self.store_id)
        for text_value, label in (
            (self.source_type, "source_type"),
            (self.source_ref, "source_ref"),
            (self.goal_ref, "goal_ref"),
            (self.title, "title"),
            (self.owner_ref, "owner_ref"),
            (self.confidence_basis, "confidence_basis"),
        ):
            _required(text_value, label)
        if not _FEATURE_RE.fullmatch(self.feature_id):
            raise InvalidValue("feature_id must be F01..F10")
        primary = require_capability(self.primary_capability_id)
        if self.feature_id not in primary.feature_ids:
            raise InvalidValue("primary capability does not own feature_id")
        _refs(self.contributing_capability_refs, "contributing_capability_refs")
        for capability_ref in self.contributing_capability_refs:
            capability_id, separator, opaque_ref = capability_ref.partition(":")
            if not separator or not opaque_ref:
                raise InvalidValue(
                    "contributing_capability_refs must bind capability_id to an opaque ref"
                )
            require_capability(capability_id)
        for values, label in (
            (self.canonical_refs, "canonical_refs"),
            (self.run_refs, "run_refs"),
            (self.approval_refs, "approval_refs"),
            (self.outbox_refs, "outbox_refs"),
            (self.receipt_refs, "receipt_refs"),
            (self.evidence_refs, "evidence_refs"),
        ):
            _refs(values, label)
        if not _SHA256_RE.fullmatch(self.source_fingerprint):
            raise InvalidValue("source_fingerprint must be a lowercase sha256")
        if self.kind is ManagerCaseKind.APPROVAL and not self.approval_refs:
            raise InvalidValue("approval case requires approval_refs")
        if self.lifecycle is CaseLifecycle.AWAITING_APPROVAL and not self.approval_refs:
            raise InvalidValue("awaiting_approval requires approval_refs")
        if (
            self.next_user_action is not None
            and self.next_user_action.kind is NextActionKind.APPROVE
            and not self.approval_refs
        ):
            raise InvalidValue("APPROVE next_user_action requires approval_refs")
        if not isfinite(self.confidence) or not 0 <= self.confidence <= 1:
            raise InvalidValue("confidence must be a finite value between 0 and 1")
        if self.version < 1:
            raise InvalidValue("case version must be positive")
        for timestamp, label in (
            (self.opened_at, "opened_at"),
            (self.updated_at, "updated_at"),
            (self.due_at, "due_at"),
            (self.next_check_at, "next_check_at"),
            (self.resolved_at, "resolved_at"),
        ):
            _aware(timestamp, label)
        if self.updated_at < self.opened_at:
            raise InvalidValue("updated_at cannot precede opened_at")
        if (self.lifecycle is CaseLifecycle.RESOLVED) != (self.resolved_at is not None):
            raise InvalidValue("resolved lifecycle and resolved_at must agree")
        if (
            self.lifecycle is CaseLifecycle.RESOLVED
            and self.effect_capability is EffectCapability.EXTERNAL_EFFECT
            and not self.receipt_refs
        ):
            raise InvalidValue("resolved external effect requires a normalized receipt ref")


@dataclass(frozen=True)
class CaseEvent:
    event_id: str
    case_id: str
    tenant_id: str
    store_id: str | None
    event_type: str
    actor_type: str
    actor_ref: str
    source_type: str
    source_ref: str
    occurred_at: datetime
    ingested_at: datetime
    idempotency_key: str
    payload_ref: str
    payload_hash: str
    evidence_refs: tuple[str, ...]
    runtime_identity_ref: str | None = None
    policy_snapshot_ref: str | None = None
    redaction_profile: str = "audit_safe_v1"

    def __post_init__(self) -> None:
        for value, label in ((self.event_id, "event_id"), (self.case_id, "case_id")):
            _uuid(value, label)
        TenantId(self.tenant_id)
        if self.store_id is not None:
            StoreId(self.store_id)
        for value, label in (
            (self.event_type, "event_type"),
            (self.actor_type, "actor_type"),
            (self.actor_ref, "actor_ref"),
            (self.source_type, "source_type"),
            (self.source_ref, "source_ref"),
            (self.idempotency_key, "idempotency_key"),
            (self.payload_ref, "payload_ref"),
            (self.redaction_profile, "redaction_profile"),
        ):
            _required(value, label)
        _aware(self.occurred_at, "occurred_at")
        _aware(self.ingested_at, "ingested_at")
        if not _SHA256_RE.fullmatch(self.payload_hash):
            raise InvalidValue("payload_hash must be a lowercase sha256")
        _refs(self.evidence_refs, "evidence_refs")


@dataclass(frozen=True)
class CaseChange:
    case: ManagerCase
    event: CaseEvent

    def __post_init__(self) -> None:
        if (
            self.event.case_id != self.case.case_id
            or self.event.tenant_id != self.case.tenant_id
            or self.event.store_id != self.case.store_id
        ):
            raise CrossTenantAccess("case event scope does not match case")


_ALLOWED_TRANSITIONS: dict[CaseLifecycle, frozenset[CaseLifecycle]] = {
    CaseLifecycle.DETECTED: frozenset({CaseLifecycle.ASSESSING, CaseLifecycle.CANCELLED}),
    CaseLifecycle.ASSESSING: frozenset(
        {
            CaseLifecycle.PLANNED,
            CaseLifecycle.CANCELLED,
            CaseLifecycle.FAILED,
            CaseLifecycle.NEEDS_TAKEOVER,
        }
    ),
    CaseLifecycle.PLANNED: frozenset(
        {
            CaseLifecycle.AWAITING_APPROVAL,
            CaseLifecycle.EXECUTING,
            CaseLifecycle.MONITORING,
            CaseLifecycle.CANCELLED,
            CaseLifecycle.FAILED,
            CaseLifecycle.NEEDS_TAKEOVER,
        }
    ),
    CaseLifecycle.AWAITING_APPROVAL: frozenset(
        {
            CaseLifecycle.EXECUTING,
            CaseLifecycle.CANCELLED,
            CaseLifecycle.FAILED,
            CaseLifecycle.NEEDS_TAKEOVER,
        }
    ),
    CaseLifecycle.EXECUTING: frozenset(
        {
            CaseLifecycle.MONITORING,
            CaseLifecycle.RESOLVED,
            CaseLifecycle.FAILED,
            CaseLifecycle.NEEDS_TAKEOVER,
        }
    ),
    CaseLifecycle.MONITORING: frozenset(
        {
            CaseLifecycle.EXECUTING,
            CaseLifecycle.RESOLVED,
            CaseLifecycle.FAILED,
            CaseLifecycle.NEEDS_TAKEOVER,
        }
    ),
    CaseLifecycle.NEEDS_TAKEOVER: frozenset({CaseLifecycle.ASSESSING, CaseLifecycle.CANCELLED}),
    CaseLifecycle.FAILED: frozenset({CaseLifecycle.NEEDS_TAKEOVER}),
    CaseLifecycle.RESOLVED: frozenset({CaseLifecycle.ASSESSING}),
    CaseLifecycle.CANCELLED: frozenset(),
}


def _payload_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return sha256(canonical).hexdigest()


def _event(
    case: ManagerCase,
    *,
    event_id: str,
    event_type: str,
    idempotency_key: str,
    actor_type: str,
    actor_ref: str,
    occurred_at: datetime,
    payload: dict[str, Any],
    evidence_refs: tuple[str, ...],
    source_type: str,
    source_ref: str,
) -> CaseEvent:
    return CaseEvent(
        event_id=event_id,
        case_id=case.case_id,
        tenant_id=case.tenant_id,
        store_id=case.store_id,
        event_type=event_type,
        actor_type=actor_type,
        actor_ref=actor_ref,
        source_type=source_type,
        source_ref=source_ref,
        occurred_at=occurred_at,
        ingested_at=occurred_at,
        idempotency_key=idempotency_key,
        payload_ref=f"case-event:{event_id}",
        payload_hash=_payload_hash(payload),
        evidence_refs=evidence_refs,
    )


def open_manager_case(
    *,
    case_id: str,
    tenant_id: str,
    store_id: str | None,
    kind: ManagerCaseKind,
    feature_id: str,
    primary_capability_id: str,
    contributing_capability_refs: tuple[str, ...],
    source_type: str,
    source_ref: str,
    source_fingerprint: str,
    goal_ref: str,
    title: str,
    severity: CaseSeverity,
    user_attention: UserAttention,
    next_user_action: NextUserAction | None,
    owner_kind: CaseOwnerKind,
    owner_ref: str,
    due_at: datetime | None,
    next_check_at: datetime | None,
    confidence: float,
    confidence_basis: str,
    freshness: CaseFreshness,
    delivery_evidence_level: DeliveryEvidenceLevel,
    data_source_mode: DataSourceMode,
    effect_capability: EffectCapability,
    canonical_refs: tuple[str, ...],
    run_refs: tuple[str, ...],
    approval_refs: tuple[str, ...],
    outbox_refs: tuple[str, ...],
    receipt_refs: tuple[str, ...],
    evidence_refs: tuple[str, ...],
    opened_at: datetime,
    event_id: str,
    idempotency_key: str,
    actor_type: str,
    actor_ref: str,
) -> CaseChange:
    case = ManagerCase(
        case_id=case_id,
        tenant_id=tenant_id,
        store_id=store_id,
        kind=kind,
        feature_id=feature_id,
        primary_capability_id=primary_capability_id,
        contributing_capability_refs=contributing_capability_refs,
        source_type=source_type,
        source_ref=source_ref,
        source_fingerprint=source_fingerprint,
        goal_ref=goal_ref,
        title=title,
        severity=severity,
        user_attention=user_attention,
        next_user_action=next_user_action,
        owner_kind=owner_kind,
        owner_ref=owner_ref,
        due_at=due_at,
        next_check_at=next_check_at,
        confidence=confidence,
        confidence_basis=confidence_basis,
        freshness=freshness,
        delivery_evidence_level=delivery_evidence_level,
        data_source_mode=data_source_mode,
        effect_capability=effect_capability,
        canonical_refs=canonical_refs,
        run_refs=run_refs,
        approval_refs=approval_refs,
        outbox_refs=outbox_refs,
        receipt_refs=receipt_refs,
        evidence_refs=evidence_refs,
        lifecycle=CaseLifecycle.DETECTED,
        version=1,
        opened_at=opened_at,
        updated_at=opened_at,
    )
    event = _event(
        case,
        event_id=event_id,
        event_type="case.opened",
        idempotency_key=idempotency_key,
        actor_type=actor_type,
        actor_ref=actor_ref,
        occurred_at=opened_at,
        payload={
            "feature_id": feature_id,
            "kind": kind.value,
            "lifecycle": CaseLifecycle.DETECTED.value,
            "primary_capability_id": primary_capability_id,
            "source_fingerprint": source_fingerprint,
            "effect_capability": effect_capability.value,
            "version": 1,
        },
        evidence_refs=evidence_refs,
        source_type=source_type,
        source_ref=source_ref,
    )
    return CaseChange(case=case, event=event)


def transition_manager_case(
    *,
    case: ManagerCase,
    expected_tenant_id: str,
    expected_store_id: str | None,
    target: CaseLifecycle,
    event_id: str,
    idempotency_key: str,
    actor_type: str,
    actor_ref: str,
    occurred_at: datetime,
    approval_ref: str | None = None,
    canonical_refs: tuple[str, ...] = (),
    run_refs: tuple[str, ...] = (),
    outbox_refs: tuple[str, ...] = (),
    receipt_refs: tuple[str, ...] = (),
    evidence_refs: tuple[str, ...] = (),
    completion_contract: CompletionContract | None = None,
    completion_evidence: CompletionEvidence | None = None,
    reopen_signal: str | None = None,
) -> CaseChange:
    if case.tenant_id != expected_tenant_id or case.store_id != expected_store_id:
        raise CrossTenantAccess("manager case tenant/store scope mismatch")
    _aware(occurred_at, "occurred_at")
    if occurred_at < case.updated_at:
        raise IllegalTransition("case events cannot move the audit clock backwards")
    if target not in _ALLOWED_TRANSITIONS[case.lifecycle]:
        raise IllegalTransition(f"{case.lifecycle.value} -> {target.value} is not allowed")
    for values, label in (
        (canonical_refs, "canonical_refs"),
        (run_refs, "run_refs"),
        (outbox_refs, "outbox_refs"),
        (receipt_refs, "receipt_refs"),
        (evidence_refs, "evidence_refs"),
    ):
        _refs(values, label)

    linked_approvals = case.approval_refs
    if approval_ref is not None:
        _required(approval_ref, "approval_ref")
        linked_approvals = tuple(dict.fromkeys((*linked_approvals, approval_ref)))
    if target is CaseLifecycle.AWAITING_APPROVAL and not linked_approvals:
        raise IllegalTransition("awaiting_approval requires approval_ref")

    all_canonical = tuple(dict.fromkeys((*case.canonical_refs, *canonical_refs)))
    all_runs = tuple(dict.fromkeys((*case.run_refs, *run_refs)))
    all_outbox = tuple(dict.fromkeys((*case.outbox_refs, *outbox_refs)))
    all_receipts = tuple(dict.fromkeys((*case.receipt_refs, *receipt_refs)))

    if target is CaseLifecycle.RESOLVED:
        if completion_contract is None or completion_evidence is None:
            raise IllegalTransition("resolution requires completion contract and evidence")
        if target not in completion_contract.allowed_terminal_states:
            raise IllegalTransition("resolved is not an allowed completion state")
        missing = completion_contract.unmet(completion_evidence)
        if missing:
            raise IllegalTransition(f"completion evidence missing: {', '.join(missing)}")
        if completion_contract.required_approvals and not linked_approvals:
            raise IllegalTransition("completion approval evidence requires approval_ref")
        if case.effect_capability is EffectCapability.EXTERNAL_EFFECT and (
            not completion_contract.required_external_receipts or not all_receipts
        ):
            raise IllegalTransition("external effect completion requires a normalized receipt link")

    reopening = case.lifecycle is CaseLifecycle.RESOLVED
    if reopening:
        if (
            completion_contract is None
            or reopen_signal is None
            or reopen_signal not in completion_contract.reopen_signals
        ):
            raise IllegalTransition("reopen signal is not registered by the completion contract")

    all_evidence = tuple(dict.fromkeys((*case.evidence_refs, *evidence_refs)))
    updated = replace(
        case,
        canonical_refs=all_canonical,
        run_refs=all_runs,
        approval_refs=linked_approvals,
        outbox_refs=all_outbox,
        receipt_refs=all_receipts,
        evidence_refs=all_evidence,
        next_user_action=(
            None
            if target
            in {
                CaseLifecycle.CANCELLED,
                CaseLifecycle.FAILED,
                CaseLifecycle.NEEDS_TAKEOVER,
                CaseLifecycle.RESOLVED,
            }
            else case.next_user_action
        ),
        lifecycle=target,
        version=case.version + 1,
        updated_at=occurred_at,
        resolved_at=occurred_at if target is CaseLifecycle.RESOLVED else None,
    )
    event_type = "case.reopened" if reopening else "case.lifecycle_transitioned"
    event = _event(
        updated,
        event_id=event_id,
        event_type=event_type,
        idempotency_key=idempotency_key,
        actor_type=actor_type,
        actor_ref=actor_ref,
        occurred_at=occurred_at,
        payload={
            "approval_refs": linked_approvals,
            "canonical_refs": canonical_refs,
            "from": case.lifecycle.value,
            "outbox_refs": outbox_refs,
            "receipt_refs": receipt_refs,
            "reopen_signal": reopen_signal,
            "run_refs": run_refs,
            "to": target.value,
            "version": updated.version,
        },
        evidence_refs=evidence_refs,
        source_type="manager_case_command",
        source_ref=actor_ref,
    )
    return CaseChange(case=updated, event=event)


def acknowledge_manager_case(
    *,
    case: ManagerCase,
    expected_tenant_id: str,
    expected_store_id: str | None,
    event_id: str,
    idempotency_key: str,
    actor_ref: str,
    occurred_at: datetime,
    evidence_refs: tuple[str, ...] = (),
) -> CaseChange:
    """Acknowledge a newly detected case without claiming work or completion."""

    base = transition_manager_case(
        case=case,
        expected_tenant_id=expected_tenant_id,
        expected_store_id=expected_store_id,
        target=CaseLifecycle.ASSESSING,
        event_id=event_id,
        idempotency_key=idempotency_key,
        actor_type="product_user",
        actor_ref=actor_ref,
        occurred_at=occurred_at,
        evidence_refs=evidence_refs,
    )
    return CaseChange(
        case=base.case,
        event=_event(
            base.case,
            event_id=event_id,
            event_type="case.acknowledged",
            idempotency_key=idempotency_key,
            actor_type="product_user",
            actor_ref=actor_ref,
            occurred_at=occurred_at,
            payload={"from": case.lifecycle.value, "to": base.case.lifecycle.value},
            evidence_refs=evidence_refs,
            source_type="manager_case_command",
            source_ref=actor_ref,
        ),
    )


def assign_manager_case(
    *,
    case: ManagerCase,
    expected_tenant_id: str,
    expected_store_id: str | None,
    owner_kind: CaseOwnerKind,
    owner_ref: str,
    event_id: str,
    idempotency_key: str,
    actor_ref: str,
    occurred_at: datetime,
    evidence_refs: tuple[str, ...] = (),
) -> CaseChange:
    """Assign an internal manager while following the existing case state machine."""

    target = {
        CaseLifecycle.DETECTED: CaseLifecycle.ASSESSING,
        CaseLifecycle.ASSESSING: CaseLifecycle.PLANNED,
        CaseLifecycle.NEEDS_TAKEOVER: CaseLifecycle.ASSESSING,
    }.get(case.lifecycle)
    if target is None:
        raise IllegalTransition("case assignment is only valid before execution or after takeover")
    _required(owner_ref, "owner_ref")
    base = transition_manager_case(
        case=case,
        expected_tenant_id=expected_tenant_id,
        expected_store_id=expected_store_id,
        target=target,
        event_id=event_id,
        idempotency_key=idempotency_key,
        actor_type="product_user",
        actor_ref=actor_ref,
        occurred_at=occurred_at,
        evidence_refs=evidence_refs,
    )
    assigned = replace(base.case, owner_kind=owner_kind, owner_ref=owner_ref)
    return CaseChange(
        case=assigned,
        event=_event(
            assigned,
            event_id=event_id,
            event_type="case.assigned",
            idempotency_key=idempotency_key,
            actor_type="product_user",
            actor_ref=actor_ref,
            occurred_at=occurred_at,
            payload={
                "from": case.lifecycle.value,
                "owner_kind": owner_kind.value,
                "owner_ref": owner_ref,
                "to": assigned.lifecycle.value,
            },
            evidence_refs=evidence_refs,
            source_type="manager_case_command",
            source_ref=actor_ref,
        ),
    )


def record_manual_case_result(
    *,
    case: ManagerCase,
    expected_tenant_id: str,
    expected_store_id: str | None,
    result: Literal["performed", "not_performed", "unknown"],
    human_attestation_ref: str,
    event_id: str,
    idempotency_key: str,
    actor_ref: str,
    occurred_at: datetime,
    evidence_refs: tuple[str, ...] = (),
) -> CaseChange:
    """Record a human claim, never a provider receipt or completion claim."""

    if case.effect_capability not in {
        EffectCapability.PROPOSAL_ONLY,
        EffectCapability.EXTERNAL_EFFECT,
    }:
        raise IllegalTransition("manual external result is not valid for this case")
    if case.lifecycle not in {CaseLifecycle.PLANNED, CaseLifecycle.EXECUTING}:
        raise IllegalTransition("manual result requires a planned or executing case")
    if result not in {"performed", "not_performed", "unknown"}:
        raise InvalidValue("manual result uses an unknown result code")
    _required(human_attestation_ref, "human_attestation_ref")
    linked_evidence = tuple(dict.fromkeys((*evidence_refs, human_attestation_ref)))
    base = transition_manager_case(
        case=case,
        expected_tenant_id=expected_tenant_id,
        expected_store_id=expected_store_id,
        target=CaseLifecycle.MONITORING,
        event_id=event_id,
        idempotency_key=idempotency_key,
        actor_type="product_user",
        actor_ref=actor_ref,
        occurred_at=occurred_at,
        evidence_refs=linked_evidence,
    )
    recorded = replace(base.case, next_user_action=None)
    return CaseChange(
        case=recorded,
        event=_event(
            recorded,
            event_id=event_id,
            event_type="case.manual_result_attested",
            idempotency_key=idempotency_key,
            actor_type="product_user",
            actor_ref=actor_ref,
            occurred_at=occurred_at,
            payload={
                "human_attestation_ref": human_attestation_ref,
                "provider_receipt_linked": False,
                "result": result,
            },
            evidence_refs=linked_evidence,
            source_type="manager_case_command",
            source_ref=actor_ref,
        ),
    )


def revise_manager_case_plan(
    *,
    case: ManagerCase,
    expected_tenant_id: str,
    expected_store_id: str | None,
    superseded_plan_ref: str,
    replacement_plan_ref: str,
    event_id: str,
    idempotency_key: str,
    actor_ref: str,
    occurred_at: datetime,
    evidence_refs: tuple[str, ...] = (),
) -> CaseChange:
    """Supersede coordination intent while retaining all executed authority links."""

    if case.tenant_id != expected_tenant_id or case.store_id != expected_store_id:
        raise CrossTenantAccess("manager case tenant/store scope mismatch")
    _aware(occurred_at, "occurred_at")
    if occurred_at < case.updated_at:
        raise IllegalTransition("case events cannot move the audit clock backwards")
    if case.lifecycle not in {
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.NEEDS_TAKEOVER,
    }:
        raise IllegalTransition("plan revision requires assessment, planning, or takeover")
    _required(superseded_plan_ref, "superseded_plan_ref")
    _required(replacement_plan_ref, "replacement_plan_ref")
    if superseded_plan_ref not in case.canonical_refs:
        raise InvalidValue("superseded plan must be a current canonical ref")
    if superseded_plan_ref == replacement_plan_ref:
        raise InvalidValue("replacement plan must differ from the superseded plan")
    if replacement_plan_ref in case.canonical_refs:
        raise InvalidValue("replacement plan must be a new canonical ref")
    _refs(evidence_refs, "evidence_refs")
    linked_evidence = tuple(
        dict.fromkeys((*case.evidence_refs, *evidence_refs, superseded_plan_ref))
    )
    linked_canonical = tuple(
        replacement_plan_ref if ref == superseded_plan_ref else ref for ref in case.canonical_refs
    )
    updated = replace(
        case,
        lifecycle=CaseLifecycle.PLANNED,
        canonical_refs=linked_canonical,
        evidence_refs=linked_evidence,
        next_user_action=None,
        version=case.version + 1,
        updated_at=occurred_at,
    )
    return CaseChange(
        case=updated,
        event=_event(
            updated,
            event_id=event_id,
            event_type="case.plan_revised",
            idempotency_key=idempotency_key,
            actor_type="product_user",
            actor_ref=actor_ref,
            occurred_at=occurred_at,
            payload={
                "from": case.lifecycle.value,
                "preserved_approval_refs": case.approval_refs,
                "preserved_outbox_refs": case.outbox_refs,
                "preserved_receipt_refs": case.receipt_refs,
                "preserved_run_refs": case.run_refs,
                "replacement_plan_ref": replacement_plan_ref,
                "superseded_plan_ref": superseded_plan_ref,
                "to": updated.lifecycle.value,
            },
            evidence_refs=tuple(dict.fromkeys((*evidence_refs, superseded_plan_ref))),
            source_type="manager_case_command",
            source_ref=actor_ref,
        ),
    )


def resume_manager_case_monitoring(
    *,
    case: ManagerCase,
    expected_tenant_id: str,
    expected_store_id: str | None,
    monitoring_ref: str,
    next_check_at: datetime,
    event_id: str,
    idempotency_key: str,
    actor_ref: str,
    occurred_at: datetime,
    evidence_refs: tuple[str, ...] = (),
) -> CaseChange:
    """Resume read-only monitoring after authority-first takeover stopped automation."""

    if case.tenant_id != expected_tenant_id or case.store_id != expected_store_id:
        raise CrossTenantAccess("manager case tenant/store scope mismatch")
    _aware(occurred_at, "occurred_at")
    _aware(next_check_at, "next_check_at")
    if occurred_at < case.updated_at:
        raise IllegalTransition("case events cannot move the audit clock backwards")
    if case.lifecycle is not CaseLifecycle.NEEDS_TAKEOVER:
        raise IllegalTransition("monitoring can resume only after takeover stopped automation")
    if next_check_at <= occurred_at:
        raise InvalidValue("monitoring next check must be in the future")
    _required(monitoring_ref, "monitoring_ref")
    _refs(evidence_refs, "evidence_refs")
    linked_evidence = tuple(dict.fromkeys((*case.evidence_refs, *evidence_refs, monitoring_ref)))
    updated = replace(
        case,
        lifecycle=CaseLifecycle.MONITORING,
        evidence_refs=linked_evidence,
        next_check_at=next_check_at,
        next_user_action=None,
        version=case.version + 1,
        updated_at=occurred_at,
    )
    return CaseChange(
        case=updated,
        event=_event(
            updated,
            event_id=event_id,
            event_type="case.monitoring_resumed",
            idempotency_key=idempotency_key,
            actor_type="product_user",
            actor_ref=actor_ref,
            occurred_at=occurred_at,
            payload={
                "external_effect_performed": False,
                "from": case.lifecycle.value,
                "monitoring_ref": monitoring_ref,
                "next_check_at": next_check_at.isoformat(),
                "to": updated.lifecycle.value,
            },
            evidence_refs=tuple(dict.fromkeys((*evidence_refs, monitoring_ref))),
            source_type="manager_case_command",
            source_ref=actor_ref,
        ),
    )


def reschedule_manager_case_recheck(
    *,
    case: ManagerCase,
    expected_tenant_id: str,
    expected_store_id: str | None,
    next_check_at: datetime,
    run_ref: str,
    evidence_ref: str,
    event_id: str,
    idempotency_key: str,
    occurred_at: datetime,
) -> CaseChange:
    """PLAN68 K06: a recheck keeps monitoring and moves only the next round.

    🔒 This is the only monitoring self-update. The 0147 guard accepts exactly this shape and
       its deferred trigger requires the ledger's active commitment to match by commit time.
    """

    if case.tenant_id != expected_tenant_id or case.store_id != expected_store_id:
        raise CrossTenantAccess("manager case tenant/store scope mismatch")
    _aware(occurred_at, "occurred_at")
    _aware(next_check_at, "next_check_at")
    if occurred_at < case.updated_at:
        raise IllegalTransition("case events cannot move the audit clock backwards")
    if case.lifecycle is not CaseLifecycle.MONITORING:
        raise IllegalTransition("only a monitoring case schedules its next recheck")
    if next_check_at <= occurred_at or next_check_at == case.next_check_at:
        raise InvalidValue("the next recheck must be a new future time")
    _required(run_ref, "run_ref")
    _required(evidence_ref, "evidence_ref")
    updated = replace(
        case,
        next_check_at=next_check_at,
        run_refs=tuple(dict.fromkeys((*case.run_refs, run_ref))),
        evidence_refs=tuple(dict.fromkeys((*case.evidence_refs, evidence_ref))),
        version=case.version + 1,
        updated_at=occurred_at,
    )
    return CaseChange(
        case=updated,
        event=_event(
            updated,
            event_id=event_id,
            event_type="case.recheck_scheduled",
            idempotency_key=idempotency_key,
            actor_type="manager_agent",
            actor_ref="manager-recheck",
            occurred_at=occurred_at,
            payload={
                "external_effect_performed": False,
                "next_check_at": next_check_at.isoformat(),
                "previous_next_check_at": (
                    case.next_check_at.isoformat() if case.next_check_at else None
                ),
                "run_ref": run_ref,
            },
            evidence_refs=(evidence_ref,),
            source_type="manager_recheck",
            source_ref=run_ref,
        ),
    )


AWAITS_SOURCE_DATA = frozenset(
    {CaseLifecycle.DETECTED, CaseLifecycle.ASSESSING, CaseLifecycle.PLANNED}
)


def _check_source_data_change(
    case: ManagerCase,
    *,
    expected_tenant_id: str,
    expected_store_id: str | None,
    next_check_at: datetime,
    evidence_ref: str,
    occurred_at: datetime,
) -> None:
    if case.tenant_id != expected_tenant_id or case.store_id != expected_store_id:
        raise CrossTenantAccess("manager case tenant/store scope mismatch")
    _aware(occurred_at, "occurred_at")
    _aware(next_check_at, "next_check_at")
    if occurred_at < case.updated_at:
        raise IllegalTransition("case events cannot move the audit clock backwards")
    if next_check_at <= occurred_at:
        raise InvalidValue("the next recheck must be in the future")
    _required(evidence_ref, "evidence_ref")


def _apply_source_data_change(
    case: ManagerCase,
    *,
    lifecycle: CaseLifecycle,
    next_check_at: datetime,
    evidence_ref: str,
    event_type: str,
    event_id: str,
    idempotency_key: str,
    occurred_at: datetime,
    actor_ref: str = "manager-source-events",
    source_type: str = "manager_source_event",
) -> CaseChange:
    updated = replace(
        case,
        lifecycle=lifecycle,
        next_check_at=next_check_at,
        evidence_refs=tuple(dict.fromkeys((*case.evidence_refs, evidence_ref))),
        version=case.version + 1,
        updated_at=occurred_at,
    )
    return CaseChange(
        case=updated,
        event=_event(
            updated,
            event_id=event_id,
            event_type=event_type,
            idempotency_key=idempotency_key,
            actor_type="manager_agent",
            actor_ref=actor_ref,
            occurred_at=occurred_at,
            payload={
                "external_effect_performed": False,
                "from": case.lifecycle.value,
                "next_check_at": next_check_at.isoformat(),
                "previous_next_check_at": (
                    case.next_check_at.isoformat() if case.next_check_at else None
                ),
                "to": lifecycle.value,
            },
            evidence_refs=(evidence_ref,),
            source_type=source_type,
            source_ref=evidence_ref,
        ),
    )


def start_round_case_monitoring(
    *,
    case: ManagerCase,
    expected_tenant_id: str,
    expected_store_id: str | None,
    next_check_at: datetime,
    evidence_ref: str,
    event_id: str,
    idempotency_key: str,
    occurred_at: datetime,
    actor_ref: str,
) -> CaseChange:
    """PLAN68 rounds: the round moves the child it just opened to monitoring.

    🔒 0151 의 K07 자료 대기 전환과 같은 모양이다. detected 이고 agent 가 맡은 업무만 옮기고,
       lifecycle, next_check_at, evidence_refs 만 바뀐다. 같은 트랜잭션에서 원장에 재확인 약속을
       등록해야 하며, 0151 의 지연 트리거가 commit 때 그 약속을 확인한다.
    """

    _check_source_data_change(
        case,
        expected_tenant_id=expected_tenant_id,
        expected_store_id=expected_store_id,
        next_check_at=next_check_at,
        evidence_ref=evidence_ref,
        occurred_at=occurred_at,
    )
    if case.lifecycle is not CaseLifecycle.DETECTED or case.owner_kind is not CaseOwnerKind.AGENT:
        raise IllegalTransition("only a detected agent child of a round starts monitoring")
    return _apply_source_data_change(
        case,
        lifecycle=CaseLifecycle.MONITORING,
        next_check_at=next_check_at,
        evidence_ref=evidence_ref,
        event_type="case.round_monitoring_started",
        event_id=event_id,
        idempotency_key=idempotency_key,
        occurred_at=occurred_at,
        actor_ref=actor_ref,
        source_type=case.source_type,
    )


def advance_manager_case_recheck(
    *,
    case: ManagerCase,
    expected_tenant_id: str,
    expected_store_id: str | None,
    next_check_at: datetime,
    evidence_ref: str,
    event_id: str,
    idempotency_key: str,
    occurred_at: datetime,
) -> CaseChange:
    """PLAN68 K07: 새 원천 자료가 monitoring 업무의 다음 재확인을 앞당긴다.

    🔒 0147 의 monitoring 자기 갱신과 같은 모양이다. next_check_at 만 더 이른 시각으로 바뀌고
       evidence_refs 만 늘어난다. 같은 트랜잭션에서 원장의 약속도 supersede 해야 한다.
    """

    _check_source_data_change(
        case,
        expected_tenant_id=expected_tenant_id,
        expected_store_id=expected_store_id,
        next_check_at=next_check_at,
        evidence_ref=evidence_ref,
        occurred_at=occurred_at,
    )
    if case.lifecycle is not CaseLifecycle.MONITORING:
        raise IllegalTransition("only a monitoring case advances its next recheck")
    if case.next_check_at is not None and case.next_check_at <= next_check_at:
        raise IllegalTransition("the next recheck is already at or before this time")
    return _apply_source_data_change(
        case,
        lifecycle=CaseLifecycle.MONITORING,
        next_check_at=next_check_at,
        evidence_ref=evidence_ref,
        event_type="case.recheck_advanced",
        event_id=event_id,
        idempotency_key=idempotency_key,
        occurred_at=occurred_at,
    )


def await_manager_case_source_data(
    *,
    case: ManagerCase,
    expected_tenant_id: str,
    expected_store_id: str | None,
    next_check_at: datetime,
    evidence_ref: str,
    event_id: str,
    idempotency_key: str,
    occurred_at: datetime,
) -> CaseChange:
    """PLAN68 K07: 자료가 도착한 agent 업무를 '자료 대기 monitoring'으로 전환한다.

    사용자 결정(2026-10-05)이다. detected, assessing, planned 상태이고 agent 가 맡은 업무만
    전환한다. 🔒 사람이 맡은 업무, 사람에게 넘어간 업무, 승인·실행 중인 업무, 종료된 업무는
    바꾸지 않는다. 바뀌는 열은 lifecycle, next_check_at, evidence_refs 뿐이며 0151 가드가 같은
    모양만 허용한다. 같은 트랜잭션에서 원장에 재개 약속을 추가해야 한다.
    """

    _check_source_data_change(
        case,
        expected_tenant_id=expected_tenant_id,
        expected_store_id=expected_store_id,
        next_check_at=next_check_at,
        evidence_ref=evidence_ref,
        occurred_at=occurred_at,
    )
    if case.lifecycle not in AWAITS_SOURCE_DATA:
        raise IllegalTransition("only a detected, assessing or planned case awaits source data")
    if case.owner_kind is not CaseOwnerKind.AGENT:
        raise IllegalTransition("a case a person owns does not switch to monitoring by itself")
    return _apply_source_data_change(
        case,
        lifecycle=CaseLifecycle.MONITORING,
        next_check_at=next_check_at,
        evidence_ref=evidence_ref,
        event_type="case.source_data_awaited",
        event_id=event_id,
        idempotency_key=idempotency_key,
        occurred_at=occurred_at,
    )


def kst_day_bounds(moment: datetime) -> tuple[datetime, datetime]:
    """`moment` 가 속한 **KST 달력 하루**의 반열린 구간 `[시작, 끝)`.

    "오늘의 자동 종결" 이 세는 범위다(결정 2026-08-20). 반열린이라 자정에 종결된 건이
    두 날에 중복으로 세어지지 않는다.

    🔒 **서버가 UTC 로 돈다는 점이 여기서 문다.** KST 00:00~09:00 사이에는 UTC 날짜가
       하루 뒤처져 있어서, UTC 로 자르면 그 9시간 동안 점주는 **어제 숫자**를 본다.
       `grace_period` 가 같은 이유로 같은 방어를 한다 — 그래서 `KST` 를 거기서 가져온다.

    🔒 **tz 없는 시각은 거부한다.** UTC 로 가정하든 로컬로 가정하든 절반은 틀린다.
    """
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise InvalidValue("auto-closed window needs a timezone-aware moment")
    local = moment.astimezone(KST)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def is_auto_closed(case: ManagerCase) -> bool:
    """*"사람 판단 없이 시스템이 끝낸 일"* 인가 (PLAN_53 Phase 2 · 결정 2026-08-20).

    `/today` 하단 "자동 종결" 구획이 세는 대상의 정의다. 사양이 요구하는 것은
    **L4 제한적 자동의 투명 노출**이다(`41_기능별_화면_매핑_F01-F10.md:86`) — 점주가
    모르는 사이에 시스템이 끝낸 일을 숨기지 않는 것.

    판정은 두 가지만 본다:

    1. **끝났는가** — `resolved` 만. `cancelled` 는 제외한다(결정 2026-08-20).
       화면 문구가 *"시스템이 **끝낸** 일"* 이라 취소를 섞으면 점주가 *"뭔가 처리됐구나"*
       로 읽는데, 취소는 처리한 것이 아니다.
    2. **사람에게 물었는가** — 승인 요청(`approval_refs`)·주목 요구(`user_attention`)·
       행동 요구(`next_user_action`) 가 **모두 없어야** 자동이다. 하나라도 있었다면
       사람이 개입할 기회가 있었으므로 "사람 판단 없이" 가 아니다.

    🔒 **심각도는 보지 않는다.** 심각한 사건이 조용히 자동 종결됐다면 그것이야말로 가장
       드러나야 할 일이다 — 심각도로 거르면 정확히 그 경우가 숫자에서 사라진다.

    ⚠️ 이 함수는 **정의의 단일 지점**이다. SQL 쪽에 같은 조건을 또 적으면 둘이 갈라질 때
       어느 쪽이 정본인지 알 수 없다. 저장소 카운트 쿼리는 이 정의를 그대로 옮긴 것이며,
       `test/integration/test_briefing_auto_closed_pg.py` 가 둘의 일치를 실 DB 로 고정한다.
    """
    return (
        case.lifecycle is CaseLifecycle.RESOLVED
        and not case.approval_refs
        and case.user_attention is UserAttention.NONE
        and case.next_user_action is None
    )


__all__ = [
    "CaseChange",
    "CaseEvent",
    "CaseFreshness",
    "CaseLifecycle",
    "CaseSeverity",
    "CompletionContract",
    "CompletionEvidence",
    "ManagerCase",
    "ManagerCaseKind",
    "NextUserAction",
    "acknowledge_manager_case",
    "is_auto_closed",
    "kst_day_bounds",
    "assign_manager_case",
    "open_manager_case",
    "record_manual_case_result",
    "resume_manager_case_monitoring",
    "revise_manager_case_plan",
    "transition_manager_case",
]
