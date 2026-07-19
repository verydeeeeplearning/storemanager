"""운영 세션(F02) → 매니저 케이스 투영 (진단 #21: api 레이어에서 추출).

판정의 본체는 "누락된 점검 항목이 점주에게 얼마나 급한가"다 — 템플릿이 각 항목에
매긴 `severity_on_miss` 중 가장 무거운 것이 케이스 심각도를 결정한다(critical > warning > 그 외).
예외가 없으면 완료 케이스로 남되 종류는 EXCEPTION을 유지한다 — 리플레이 동안 source
바인딩이 불변이어야 하기 때문이다.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import timedelta

from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.entities.operation_session import OperationSession
from src.domain.services.case_ownership import UNASSIGNED_STORE_MANAGER_REF
from src.domain.services.manager_case_projection import FeatureCaseProjection
from src.domain.value_objects.manager import (
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    EffectCapability,
    NextActionKind,
    UserAttention,
)

_STALE_AFTER = timedelta(hours=24)


def operation_exception_case_severity(exception_severities: Collection[str]) -> CaseSeverity:
    """누락 항목들의 severity_on_miss 중 가장 무거운 것이 케이스 심각도가 된다."""
    if "critical" in exception_severities:
        return CaseSeverity.CRITICAL
    if "warning" in exception_severities:
        return CaseSeverity.URGENT
    return CaseSeverity.INFO


def project_operation_session_case(session: OperationSession) -> FeatureCaseProjection:
    """운영 세션 엔티티를 매니저 케이스 투영으로 변환한다(순수)."""
    definitions = {item.item_id: item for item in session.template_items}
    exception_ids = set(session.exception_item_ids)
    exception_severities = {
        definitions[item_id].severity_on_miss for item_id in exception_ids if item_id in definitions
    }
    severity = operation_exception_case_severity(exception_severities)
    evidence_refs = tuple(
        dict.fromkeys(
            reference
            for item in session.item_results
            if item.item_id in exception_ids
            for reference in (
                *(evidence.evidence_ref for evidence in item.evidence),
                *item.deterministic_check_refs,
                *((item.override_ref,) if item.override_ref is not None else ()),
            )
        )
    )
    return FeatureCaseProjection(
        tenant_id=session.tenant_id,
        store_id=session.store_id,
        feature_id="F02",
        primary_capability_id="exe01",
        source_type="operation_session",
        source_ref=f"operation-session:{session.session_id}",
        goal_ref=f"goal:operation-session:{session.operation_kind.value}",
        title=(
            f"{session.operation_kind.value} 운영 예외 검토"
            if exception_ids
            else f"{session.operation_kind.value} 운영 완료"
        ),
        # A source binding must remain immutable across replay.  This projector is
        # only created for exception sessions; once the item is corrected the
        # exception list can be empty, but the existing case is still an
        # exception case being completed.
        kind=ManagerCaseKind.EXCEPTION,
        severity=severity,
        user_attention=(UserAttention.DECISION if exception_ids else UserAttention.NONE),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref=UNASSIGNED_STORE_MANAGER_REF,
        observed_at=session.created_at,
        stale_after=max(session.due_at + _STALE_AFTER, session.updated_at + _STALE_AFTER),
        source_watermark=f"operation-session-v{session.version}:{session.lifecycle.value}",
        confidence=1.0,
        confidence_basis="frozen_template_and_durable_item_results",
        data_source_mode=DataSourceMode.USER_INPUT,
        effect_capability=EffectCapability.INTERNAL_WRITE,
        canonical_refs=(
            f"operation-session:{session.session_id}",
            f"operation-template:{session.template_id}:v{session.template_version}",
        ),
        evidence_refs=evidence_refs,
        due_at=session.due_at,
        next_check_at=session.due_at,
        next_action_kind=(NextActionKind.REVIEW if exception_ids else None),
        next_action_label=("운영 예외 검토" if exception_ids else None),
    )
