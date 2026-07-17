from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from src.infrastructure.api.manager_contracts import (
    BriefingItemDTO,
    CasePlanRevisionMutationDTO,
    CaseResumeMonitoringMutationDTO,
    DataSourceMode,
    FeatureEnvelopeDTO,
    FreshnessDTO,
    NextUserActionDTO,
    SourceEvidenceDTO,
)

NOW = datetime(2026, 7, 14, 8, tzinfo=UTC)


def _freshness(*, source_mode: str = "LIVE") -> FreshnessDTO:
    return FreshnessDTO(
        source_mode=source_mode,
        observed_at=NOW,
        stale_after=NOW + timedelta(hours=1),
        is_stale=False,
        completeness_ratio=1,
    )


def _evidence(*, source_mode: str = "LIVE") -> SourceEvidenceDTO:
    return SourceEvidenceDTO(
        source_ref="store_metric:1",
        source_mode=source_mode,
        observed_at=NOW,
        watermark="42",
        freshness=_freshness(source_mode=source_mode),
    )


def test_feature_envelope_requires_catalog_capability_and_rejects_fixture() -> None:
    envelope = FeatureEnvelopeDTO(
        data={"amount_krw": 1000},
        primary_capability_id="mon02",
        delivery_evidence_level="LOCAL_INTEGRATED",
        data_source_mode="LIVE",
        source_evidence=(_evidence(),),
        effect_capability="READ_ONLY",
        projection_as_of=NOW,
    )

    assert envelope.primary_capability_id == "mon02"
    with pytest.raises(ValidationError, match="unknown capability"):
        FeatureEnvelopeDTO.model_validate(
            {**envelope.model_dump(), "primary_capability_id": "invented"}
        )
    with pytest.raises(ValidationError, match="fixture"):
        FeatureEnvelopeDTO(
            **{
                **envelope.model_dump(),
                "data_source_mode": "MIXED",
                "source_evidence": (_evidence(), _evidence(source_mode="FIXTURE")),
            }
        )


def test_exact_approval_action_requires_hash_and_expiry() -> None:
    with pytest.raises(ValidationError, match="preview_hash"):
        NextUserActionDTO(
            kind="APPROVE",
            label="발주서 내보내기 승인",
            required_role="owner",
            risk_tier="R4",
            approval_contract="A2",
            inaction_behavior="외부 주문 없이 내일 다시 알려드림",
        )

    action = NextUserActionDTO(
        kind="APPROVE",
        label="발주서 내보내기 승인",
        required_role="owner",
        risk_tier="R4",
        approval_contract="A2",
        preview_hash="a" * 64,
        expires_at=NOW + timedelta(hours=1),
        inaction_behavior="외부 주문 없이 내일 다시 알려드림",
    )
    assert action.preview_hash is not None


def test_business_completion_and_manual_attestation_cannot_share_a_basis() -> None:
    common = {
        "id": "item-1",
        "case_id": "case-1",
        "feature_id": "F05",
        "primary_capability_id": "mon02",
        "store": {"id": "store-1", "name": "청춘로 커피"},
        "severity": "normal",
        "user_attention": "none",
        "state": "resolved",
        "title": "마감 검토",
        "one_line_impact": "직접원가 기준 검토 완료",
        "agent_work_summary": "입력 범위를 확인함",
        "confidence": 1,
        "confidence_basis": "필수 자료를 모두 확인함",
        "freshness": _freshness(),
        "delivery_evidence_level": "LOCAL_INTEGRATED",
        "data_source_mode": "USER_INPUT",
        "effect_capability": "READ_ONLY",
        "retry_state": "NONE",
        "evidence_count": 1,
        "case_version": 1,
        "updated_at": NOW,
    }
    with pytest.raises(ValidationError, match="completion predicate"):
        BriefingItemDTO(
            **common,
            execution_status="business_completed",
            status_basis="MANUAL_ATTESTATION",
        )
    manual = BriefingItemDTO(
        **common,
        execution_status="manual_attested",
        status_basis="MANUAL_ATTESTATION",
    )
    assert manual.data_source_mode is DataSourceMode.USER_INPUT


def test_contract_timestamps_must_be_timezone_aware() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        _freshness().model_validate(
            {
                **_freshness().model_dump(),
                "observed_at": datetime(2026, 7, 14, 8),
            }
        )


def test_plan_revision_and_monitoring_resume_contracts_are_strict() -> None:
    common = {
        "expected_case_version": 2,
        "idempotency_key": "manager-command-1",
        "actor_intent": "keep the case bounded",
        "client_observed_at": NOW,
    }
    revision = CasePlanRevisionMutationDTO(
        **common,
        superseded_plan_ref="plan:case:v1",
        replacement_plan_ref="plan:case:v2",
        evidence_refs=("evidence:revision:1",),
    )
    assert revision.replacement_plan_ref == "plan:case:v2"
    with pytest.raises(ValidationError):
        CasePlanRevisionMutationDTO(
            **common,
            superseded_plan_ref="grant:42",
            replacement_plan_ref="plan:case:v2",
        )

    resumed = CaseResumeMonitoringMutationDTO(
        **common,
        monitoring_ref="monitoring:case:follow-up",
        next_check_at=NOW + timedelta(minutes=30),
    )
    assert resumed.next_check_at.tzinfo is not None
    with pytest.raises(ValidationError, match="timezone"):
        CaseResumeMonitoringMutationDTO(
            **common,
            monitoring_ref="monitoring:case:follow-up",
            next_check_at=datetime(2026, 7, 14, 8, 30),
        )
