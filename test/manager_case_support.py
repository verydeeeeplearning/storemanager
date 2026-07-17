from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from src.domain.entities.manager_case import (
    CaseChange,
    CaseFreshness,
    ManagerCaseKind,
    open_manager_case,
)
from src.domain.value_objects.manager import (
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    UserAttention,
)


def make_case_change(
    tenant_id: str,
    store_id: str | None,
    *,
    case_id: str | None = None,
    source_fingerprint: str = "a" * 64,
    source_ref: str = "grant-source:1",
    idempotency_key: str | None = None,
    effect_capability: EffectCapability = EffectCapability.INTERNAL_WRITE,
    opened_at: datetime | None = None,
) -> CaseChange:
    timestamp = opened_at or datetime(2026, 7, 14, 1, 0, tzinfo=UTC)
    resolved_case_id = case_id or str(uuid4())
    return open_manager_case(
        case_id=resolved_case_id,
        tenant_id=tenant_id,
        store_id=store_id,
        kind=ManagerCaseKind.TASK,
        feature_id="F06",
        primary_capability_id="mon03",
        contributing_capability_refs=("exe01:run-1",),
        source_type="grant_event",
        source_ref=source_ref,
        source_fingerprint=source_fingerprint,
        goal_ref="goal:grant-review",
        title="지원사업 검토",
        severity=CaseSeverity.ATTENTION,
        user_attention=UserAttention.DIGEST,
        next_user_action=None,
        owner_kind=CaseOwnerKind.AGENT,
        owner_ref="agent:manager",
        due_at=timestamp + timedelta(days=1),
        next_check_at=timestamp + timedelta(hours=1),
        confidence=0.9,
        confidence_basis="ruleset:test",
        freshness=CaseFreshness(
            observed_at=timestamp,
            source_watermark="grant:42",
            stale_after=timestamp + timedelta(hours=2),
        ),
        delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        data_source_mode=DataSourceMode.LIVE,
        effect_capability=effect_capability,
        canonical_refs=("grant:42",),
        run_refs=("run:1",),
        approval_refs=(),
        outbox_refs=(),
        receipt_refs=(),
        evidence_refs=("evidence:source:42",),
        opened_at=timestamp,
        event_id=str(uuid4()),
        idempotency_key=idempotency_key or f"case-open:{resolved_case_id}",
        actor_type="platform_service_account",
        actor_ref="automation:grant-monitor",
    )
