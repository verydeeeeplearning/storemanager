"""사건 케이스 투영·사람 우선 안내 계약 — 진단 #21 추출분.

`incident_human_first_cta`는 안전 규칙이다: 언제 에이전트를 거치지 말고 사람이 직접
119/112를 부르라고 안내할지 결정한다. api 어댑터 private 함수에 있을 땐 테스트가 없었다.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.incidents import intake_manual_incident
from src.domain.entities.incident import Incident, IncidentSeverity, IncidentType
from src.domain.services.incident_case_projection import (
    CTA_CALL_EMERGENCY,
    CTA_CONTACT_RESPONSIBLE_HUMAN,
    CTA_CONTACT_SECURITY_OWNER,
    incident_human_first_cta,
    incident_user_attention,
    project_incident_case,
)
from src.domain.value_objects.manager import (
    CaseSeverity,
    EffectCapability,
    UserAttention,
)

_STARTED = datetime(2026, 7, 18, 9, 0, tzinfo=UTC)


INCIDENT_ID = "11111111-1111-4111-8111-111111111111"


def _incident(
    *,
    incident_type: IncidentType = IncidentType.PAYMENT_SYSTEM_OUTAGE,
    severity: IncidentSeverity | None = None,
    next_check_at: datetime | None = None,
) -> Incident:
    """실 유스케이스로 사건을 만들고, 심각도만 필요한 경우 치환한다.

    (심각도는 classify_incident_severity가 정하므로 매핑 검증용으로만 replace)
    """
    incident = intake_manual_incident(
        incident_id=INCIDENT_ID,
        tenant_id="11111111-1111-1111-1111-111111111111",
        store_id="22222222-2222-2222-2222-222222222222",
        incident_type=incident_type,
        current_danger=None,
        major_operational_impact=True,
        declared_by="staff:reporter",
        source_ref="report:incident-1",
        redacted_summary_ref="redacted:incident-1",
        started_at=_STARTED,
        next_check_at=next_check_at or (_STARTED + timedelta(minutes=15)),
        facts=(),
        reported_event_ref="event:reported",
        runbook=None,
    )
    changes: dict[str, object] = {}
    if severity is not None:
        changes["severity"] = severity
    if next_check_at is not None:
        changes["next_check_at"] = next_check_at
    return replace(incident, **changes) if changes else incident


class TestHumanFirstCta:
    def test_safety_or_medical_always_routes_to_emergency_services(self) -> None:
        """심각도와 무관하게 유형만으로 즉시 안내한다 — 오판 대가가 비대칭이다."""
        for severity in IncidentSeverity:
            incident = _incident(incident_type=IncidentType.SAFETY_OR_MEDICAL, severity=severity)
            assert incident_human_first_cta(incident) == CTA_CALL_EMERGENCY

    def test_privacy_or_security_routes_to_the_scoped_owner(self) -> None:
        incident = _incident(
            incident_type=IncidentType.PRIVACY_OR_SECURITY, severity=IncidentSeverity.S0
        )
        assert incident_human_first_cta(incident) == CTA_CONTACT_SECURITY_OWNER

    def test_other_types_escalate_to_a_human_only_at_the_top_severity(self) -> None:
        assert (
            incident_human_first_cta(_incident(severity=IncidentSeverity.S3))
            == CTA_CONTACT_RESPONSIBLE_HUMAN
        )

    @pytest.mark.parametrize(
        "severity", [IncidentSeverity.S0, IncidentSeverity.S1, IncidentSeverity.S2]
    )
    def test_ordinary_incidents_do_not_tell_the_user_to_call_anyone(
        self, severity: IncidentSeverity
    ) -> None:
        """과잉 안내도 해롭다 — 매번 부르라고 하면 진짜 위급을 무시하게 된다."""
        assert incident_human_first_cta(_incident(severity=severity)) is None


class TestUserAttention:
    @pytest.mark.parametrize("severity", [IncidentSeverity.S2, IncidentSeverity.S3])
    def test_high_severity_demands_immediate_attention(self, severity: IncidentSeverity) -> None:
        assert incident_user_attention(severity) is UserAttention.IMMEDIATE

    def test_s1_waits_for_a_decision(self) -> None:
        assert incident_user_attention(IncidentSeverity.S1) is UserAttention.DECISION

    def test_s0_is_digest_only(self) -> None:
        assert incident_user_attention(IncidentSeverity.S0) is UserAttention.DIGEST


class TestProjection:
    @pytest.mark.parametrize(
        ("severity", "expected"),
        [
            (IncidentSeverity.S0, CaseSeverity.INFO),
            (IncidentSeverity.S1, CaseSeverity.ATTENTION),
            (IncidentSeverity.S2, CaseSeverity.URGENT),
            (IncidentSeverity.S3, CaseSeverity.CRITICAL),
        ],
    )
    def test_incident_severity_maps_to_case_severity(
        self, severity: IncidentSeverity, expected: CaseSeverity
    ) -> None:
        assert project_incident_case(_incident(severity=severity)).severity is expected

    def test_projection_binds_the_incident_as_its_source(self) -> None:
        projection = project_incident_case(_incident())
        assert projection.feature_id == "F09"
        assert projection.source_type == "incident"
        assert projection.source_ref == "incident:11111111-1111-4111-8111-111111111111"
        assert projection.source_watermark == "incident-v1"

    def test_stale_after_keeps_a_floor_above_the_incident_start(self) -> None:
        """다음 점검이 시작 즉시로 잡혀도 케이스가 생성과 동시에 만료되지 않는다.

        (엔티티가 next_check_at < started_at 자체를 막으므로, 경계는 '같은 시각'이다.)
        """
        stale = project_incident_case(_incident(next_check_at=_STARTED)).stale_after
        assert stale == _STARTED + timedelta(minutes=1)

    def test_stale_after_follows_a_later_next_check(self) -> None:
        later = _STARTED + timedelta(hours=2)
        assert project_incident_case(_incident(next_check_at=later)).stale_after == later

    def test_incident_case_never_claims_external_effect(self) -> None:
        assert project_incident_case(_incident()).effect_capability is (
            EffectCapability.INTERNAL_WRITE
        )
