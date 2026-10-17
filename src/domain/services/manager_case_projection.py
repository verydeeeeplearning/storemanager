"""Deterministic feature-event to ManagerCase projection for PLAN_40."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_case import (
    CaseChange,
    CaseFreshness,
    ManagerCase,
    ManagerCaseKind,
    NextUserAction,
    open_manager_case,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.value_objects.approval import ApprovalContract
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


@dataclass(frozen=True)
class FeatureCaseProjection:
    tenant_id: str
    store_id: str
    feature_id: str
    primary_capability_id: str
    source_type: str
    source_ref: str
    goal_ref: str
    title: str
    kind: ManagerCaseKind
    severity: CaseSeverity
    user_attention: UserAttention
    owner_kind: CaseOwnerKind
    owner_ref: str
    observed_at: datetime
    stale_after: datetime
    source_watermark: str
    confidence: float
    confidence_basis: str
    data_source_mode: DataSourceMode
    effect_capability: EffectCapability
    canonical_refs: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    next_check_at: datetime | None = None
    due_at: datetime | None = None
    next_action_kind: NextActionKind | None = None
    next_action_label: str | None = None
    next_action_role: str = "owner"
    next_action_risk: ActionRiskTier = ActionRiskTier.R2
    next_action_approval_contract: ApprovalContract = ApprovalContract.A0
    next_action_preview_hash: str | None = None
    next_action_expires_at: datetime | None = None
    inaction_behavior: str = "remain_open_for_human_review"
    contributing_capability_refs: tuple[str, ...] = ()


def project_feature_case(
    projection: FeatureCaseProjection,
    *,
    actor_type: str,
    actor_ref: str,
) -> CaseChange:
    """Create a replay-stable case change; persistence owns dedupe/reopen policy."""

    identity = "|".join(
        (
            projection.tenant_id,
            projection.store_id,
            projection.feature_id,
            projection.source_type,
            projection.source_ref,
        )
    )
    fingerprint = sha256(identity.encode()).hexdigest()
    case_id = str(uuid5(NAMESPACE_URL, f"store-os:manager-case:{fingerprint}"))
    event_id = str(uuid5(NAMESPACE_URL, f"store-os:manager-case-open:{fingerprint}"))
    next_action = None
    if projection.next_action_kind is not None:
        next_action = NextUserAction(
            kind=projection.next_action_kind,
            label=projection.next_action_label or "검토하기",
            choices=(),
            required_role=projection.next_action_role,
            risk_tier=projection.next_action_risk,
            approval_contract=projection.next_action_approval_contract,
            preview_hash=projection.next_action_preview_hash,
            expires_at=projection.next_action_expires_at,
            inaction_behavior=projection.inaction_behavior,
        )
    return open_manager_case(
        case_id=case_id,
        tenant_id=projection.tenant_id,
        store_id=projection.store_id,
        kind=projection.kind,
        feature_id=projection.feature_id,
        primary_capability_id=projection.primary_capability_id,
        contributing_capability_refs=projection.contributing_capability_refs,
        source_type=projection.source_type,
        source_ref=projection.source_ref,
        source_fingerprint=fingerprint,
        goal_ref=projection.goal_ref,
        title=projection.title,
        severity=projection.severity,
        user_attention=projection.user_attention,
        next_user_action=next_action,
        owner_kind=projection.owner_kind,
        owner_ref=projection.owner_ref,
        due_at=projection.due_at,
        next_check_at=projection.next_check_at,
        confidence=projection.confidence,
        confidence_basis=projection.confidence_basis,
        freshness=CaseFreshness(
            observed_at=projection.observed_at,
            source_watermark=projection.source_watermark,
            stale_after=projection.stale_after,
        ),
        delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        data_source_mode=projection.data_source_mode,
        effect_capability=projection.effect_capability,
        canonical_refs=projection.canonical_refs,
        run_refs=(),
        approval_refs=(),
        outbox_refs=(),
        receipt_refs=(),
        evidence_refs=projection.evidence_refs,
        opened_at=projection.observed_at,
        event_id=event_id,
        idempotency_key=f"manager-case-open:{fingerprint}",
        actor_type=actor_type,
        actor_ref=actor_ref,
    )


def refresh_feature_case(
    case: ManagerCase, projection: FeatureCaseProjection, *, actor_type: str, actor_ref: str
) -> CaseChange | None:
    """Refresh source-derived guidance while preserving human/runtime authority."""
    candidate = project_feature_case(projection, actor_type=actor_type, actor_ref=actor_ref)
    if (
        case.case_id != candidate.case.case_id
        or case.effect_capability is not candidate.case.effect_capability
        or case.primary_capability_id != candidate.case.primary_capability_id
    ):
        raise InvalidValue("feature refresh differs from its original binding")
    if case.lifecycle in {CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED}:
        return None
    if case.freshness.source_watermark == projection.source_watermark:
        return None
    updated = replace(
        case,
        next_user_action=candidate.case.next_user_action,
        freshness=candidate.case.freshness,
        evidence_refs=tuple(dict.fromkeys((*case.evidence_refs, *projection.evidence_refs))),
        updated_at=max(case.updated_at, projection.observed_at),
        version=case.version + 1,
    )
    event_id = str(
        uuid5(
            NAMESPACE_URL, f"store-os:source-refresh:{case.case_id}:{projection.source_watermark}"
        )
    )
    event = replace(
        candidate.event,
        event_id=event_id,
        event_type="case.source_refreshed",
        idempotency_key=f"manager-case-source-refresh:{event_id}",
        payload_ref=f"case-event:{event_id}",
        payload_hash=sha256(projection.source_watermark.encode()).hexdigest(),
        occurred_at=updated.updated_at,
        ingested_at=updated.updated_at,
    )
    return CaseChange(updated, event)


__all__ = ["FeatureCaseProjection", "project_feature_case", "refresh_feature_case"]
