from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.manager_case_projection import (
    FeatureCaseProjection,
    project_feature_case,
    refresh_feature_case,
)
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    EffectCapability,
    NextActionKind,
    UserAttention,
)

NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)


def test_source_refresh_preserves_authority_history_and_is_idempotent():
    case = project_feature_case(_projection(), actor_type="system", actor_ref="source").case
    case = replace(case, lifecycle=CaseLifecycle.PLANNED, run_refs=("run:original",))
    projection = replace(_projection(), source_watermark="incident-v2", next_action_kind=None)
    change = refresh_feature_case(case, projection, actor_type="system", actor_ref="source")
    assert change is not None
    assert change.case.case_id == case.case_id
    assert change.case.lifecycle == case.lifecycle
    assert change.case.run_refs == case.run_refs
    assert change.case.approval_refs == case.approval_refs
    assert change.case.next_user_action is None
    assert change.case.version == case.version + 1
    assert change.event.event_type == "case.source_refreshed"
    assert (
        refresh_feature_case(change.case, projection, actor_type="system", actor_ref="source")
        is None
    )


def test_source_refresh_cannot_reopen_terminal_case_or_change_source_authority():
    from src.domain.errors import InvalidValue

    case = project_feature_case(_projection(), actor_type="system", actor_ref="source").case
    projection = replace(_projection(), source_watermark="incident-v2")
    cancelled = replace(case, lifecycle=CaseLifecycle.CANCELLED)
    assert (
        refresh_feature_case(cancelled, projection, actor_type="system", actor_ref="source") is None
    )
    with pytest.raises(InvalidValue):
        refresh_feature_case(
            case,
            replace(projection, effect_capability=EffectCapability.PROPOSAL_ONLY),
            actor_type="system",
            actor_ref="source",
        )


def _projection() -> FeatureCaseProjection:
    return FeatureCaseProjection(
        tenant_id="11111111-1111-1111-1111-111111111111",
        store_id="22222222-2222-2222-2222-222222222222",
        feature_id="F09",
        primary_capability_id="inc01",
        source_type="incident",
        source_ref="incident:33333333-3333-4333-8333-333333333333",
        goal_ref="goal:incident-human-control",
        title="매장 운영 사건 확인 필요",
        kind=ManagerCaseKind.EXCEPTION,
        severity=CaseSeverity.URGENT,
        user_attention=UserAttention.IMMEDIATE,
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="role:store-manager",
        observed_at=NOW,
        stale_after=NOW + timedelta(minutes=15),
        source_watermark="incident-v1",
        confidence=0.6,
        confidence_basis="reported_not_verified",
        data_source_mode=DataSourceMode.USER_INPUT,
        effect_capability=EffectCapability.INTERNAL_WRITE,
        canonical_refs=("incident:33333333-3333-4333-8333-333333333333",),
        evidence_refs=("report:mobile-1",),
        next_check_at=NOW + timedelta(minutes=10),
        next_action_kind=NextActionKind.REVIEW,
        next_action_label="사건 확인 및 담당 지정",
        next_action_risk=ActionRiskTier.R2,
    )


def test_feature_projection_is_replay_stable_and_never_invents_external_receipt() -> None:
    first = project_feature_case(_projection(), actor_type="product_user", actor_ref="staff:1")
    replay = project_feature_case(_projection(), actor_type="product_user", actor_ref="staff:1")

    assert first == replay
    assert first.case.case_id == replay.case.case_id
    assert first.case.feature_id == "F09"
    assert first.case.receipt_refs == first.case.approval_refs == first.case.outbox_refs == ()
    assert first.case.effect_capability is EffectCapability.INTERNAL_WRITE
    assert first.case.next_user_action is not None
    assert first.case.next_user_action.kind is NextActionKind.REVIEW
    assert first.case.next_user_action.approval_contract is ApprovalContract.A0
