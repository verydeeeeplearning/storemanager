"""사건(F09) → 매니저 케이스 투영 및 사람 우선 안내 판정 (진단 #21: api 레이어에서 추출).

두 판정 모두 "제품이 무엇을 옳다고 보는가"를 표현한다:
- 사건 심각도가 점주 주의도로 어떻게 번역되는가(S2/S3는 즉시 개입)
- **언제 에이전트를 거치지 말고 사람이 직접 119/112를 부르라고 안내하는가**

특히 후자는 안전 규칙이라 api 어댑터 private 함수에 묻혀 있으면 안 된다 —
규칙이 보이지 않으면 검토도 테스트도 되지 않는다.
"""

from __future__ import annotations

from datetime import timedelta

from src.domain.entities.incident import Incident, IncidentSeverity, IncidentType
from src.domain.entities.manager_case import ManagerCaseKind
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

_CASE_SEVERITY_BY_INCIDENT_SEVERITY = {
    IncidentSeverity.S0: CaseSeverity.INFO,
    IncidentSeverity.S1: CaseSeverity.ATTENTION,
    IncidentSeverity.S2: CaseSeverity.URGENT,
    IncidentSeverity.S3: CaseSeverity.CRITICAL,
}

# 사람이 에이전트를 우회해 직접 행동해야 하는 상황 — 지연이 곧 피해인 유형.
CTA_CALL_EMERGENCY = "call_112_or_119_directly"
CTA_CONTACT_SECURITY_OWNER = "contact_scoped_security_or_privacy_owner_now"
CTA_CONTACT_RESPONSIBLE_HUMAN = "contact_responsible_human_now"


def incident_human_first_cta(incident: Incident) -> str | None:
    """사람이 지금 직접 해야 할 일이 있으면 그 안내를, 없으면 None.

    안전·의료 사건은 유형만으로 즉시 응급 연락을 안내한다(심각도 판정을 기다리지
    않는다 — 오판의 대가가 비대칭이다). 개인정보·보안은 담당자 즉시 연락,
    그 외에는 최고 심각도(S3)에서만 사람 연락을 안내한다.
    """
    if incident.incident_type is IncidentType.SAFETY_OR_MEDICAL:
        return CTA_CALL_EMERGENCY
    if incident.incident_type is IncidentType.PRIVACY_OR_SECURITY:
        return CTA_CONTACT_SECURITY_OWNER
    if incident.severity is IncidentSeverity.S3:
        return CTA_CONTACT_RESPONSIBLE_HUMAN
    return None


def incident_user_attention(severity: IncidentSeverity) -> UserAttention:
    """사건 심각도 → 점주 주의 등급. S2 이상은 즉시, S1은 결정 대기, 그 아래는 다이제스트."""
    if severity in {IncidentSeverity.S2, IncidentSeverity.S3}:
        return UserAttention.IMMEDIATE
    if severity is IncidentSeverity.S1:
        return UserAttention.DECISION
    return UserAttention.DIGEST


def project_incident_case(incident: Incident) -> FeatureCaseProjection:
    """사건 엔티티를 매니저 케이스 투영으로 변환한다(순수 — 영속·DTO 관심사 없음)."""
    return FeatureCaseProjection(
        tenant_id=incident.tenant_id,
        store_id=incident.store_id,
        feature_id="F09",
        primary_capability_id="inc01",
        source_type="incident",
        source_ref=f"incident:{incident.incident_id}",
        goal_ref="goal:incident-human-control",
        title="매장 운영 사건 확인 필요",
        kind=ManagerCaseKind.EXCEPTION,
        severity=_CASE_SEVERITY_BY_INCIDENT_SEVERITY[incident.severity],
        user_attention=incident_user_attention(incident.severity),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref=UNASSIGNED_STORE_MANAGER_REF,
        observed_at=incident.started_at,
        stale_after=max(
            incident.next_check_at,
            incident.started_at + timedelta(minutes=1),
        ),
        source_watermark=f"incident-v{incident.version}",
        confidence=incident.confidence,
        confidence_basis="reported_not_verified",
        data_source_mode=DataSourceMode.USER_INPUT,
        effect_capability=EffectCapability.INTERNAL_WRITE,
        canonical_refs=(f"incident:{incident.incident_id}",),
        evidence_refs=tuple(
            dict.fromkeys((incident.source_ref, *(fact.source_ref for fact in incident.facts)))
        ),
        next_check_at=incident.next_check_at,
        next_action_kind=NextActionKind.REVIEW,
        next_action_label="사건 확인 및 담당 지정",
    )
