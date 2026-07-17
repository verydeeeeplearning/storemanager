from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.incidents import (
    classify_incident_severity,
    intake_manual_incident,
)
from src.domain.entities.incident import (
    IncidentClosureAttestation,
    IncidentFact,
    IncidentFactStatus,
    IncidentResolutionCode,
    IncidentSeverity,
    IncidentState,
    IncidentType,
    acknowledge_incident,
    close_incident,
    reopen_incident,
    take_over_incident,
)
from src.domain.errors import CrossTenantAccess, IllegalTransition

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "22222222-2222-2222-2222-222222222222"
INCIDENT = "33333333-3333-4333-8333-333333333333"
NOW = datetime(2026, 7, 14, tzinfo=UTC)


def _incident(incident_type: IncidentType = IncidentType.PAYMENT_SYSTEM_OUTAGE):
    return intake_manual_incident(
        incident_id=INCIDENT,
        tenant_id=TENANT,
        store_id=STORE,
        incident_type=incident_type,
        current_danger=None,
        major_operational_impact=True,
        declared_by="staff:reporter",
        source_ref="report:incident-1",
        redacted_summary_ref="redacted:incident-1",
        started_at=NOW,
        next_check_at=NOW + timedelta(minutes=15),
        facts=(
            IncidentFact(
                fact_ref="fact:payment-state",
                fact_code="payment_state",
                value_ref="observation:unavailable",
                source_ref="source:staff-report",
                observed_at=NOW,
                status=IncidentFactStatus.REPORTED,
                confidence=0.5,
            ),
            IncidentFact(
                fact_ref="fact:root-cause",
                fact_code="root_cause",
                value_ref="observation:unknown",
                source_ref="source:staff-report",
                observed_at=NOW,
                status=IncidentFactStatus.UNKNOWN,
                confidence=0,
            ),
        ),
        reported_event_ref="event:reported",
        runbook=None,
    )


def test_manual_incident_keeps_reported_and_unknown_facts_distinct():
    incident = _incident()

    assert incident.state is IncidentState.REPORTED
    assert incident.severity is IncidentSeverity.S2
    assert [fact.status for fact in incident.facts] == [
        IncidentFactStatus.REPORTED,
        IncidentFactStatus.UNKNOWN,
    ]
    assert incident.runbook_status == "blocked_unreviewed"
    assert incident.version == len(incident.events) == 1


def test_server_owned_severity_never_treats_unknown_safety_as_safe():
    severity, confidence = classify_incident_severity(
        IncidentType.SAFETY_OR_MEDICAL,
        current_danger=None,
        major_operational_impact=False,
    )

    assert severity is IncidentSeverity.S3
    assert confidence < 0.5
    assert _incident(IncidentType.SAFETY_OR_MEDICAL).human_first_required is True


def test_human_acknowledge_takeover_close_and_reopen_preserve_timeline():
    reported = _incident()
    acknowledged = acknowledge_incident(
        reported,
        tenant_id=TENANT,
        store_id=STORE,
        actor_ref="owner:1",
        commander_role="owner",
        occurred_at=NOW + timedelta(minutes=1),
        next_check_at=NOW + timedelta(minutes=20),
        event_ref="event:ack",
    )
    takeover = take_over_incident(
        acknowledged,
        tenant_id=TENANT,
        store_id=STORE,
        actor_ref="owner:1",
        commander_role="owner",
        reason_ref="reason:human-control",
        occurred_at=NOW + timedelta(minutes=2),
        next_check_at=NOW + timedelta(minutes=25),
        event_ref="event:takeover",
    )
    resolved = close_incident(
        takeover,
        tenant_id=TENANT,
        store_id=STORE,
        attestation=IncidentClosureAttestation(
            attestation_ref="attestation:closure-1",
            resolution_code=IncidentResolutionCode.HUMAN_HANDOFF,
            actor_ref="owner:1",
            occurred_at=NOW + timedelta(minutes=3),
            evidence_refs=("evidence:owner-handoff",),
            residual_risk_ref="risk:follow-up-required",
        ),
        event_ref="event:resolved",
    )
    reopened = reopen_incident(
        resolved,
        tenant_id=TENANT,
        store_id=STORE,
        actor_ref="owner:1",
        evidence_ref="evidence:signal-recurred",
        occurred_at=NOW + timedelta(minutes=4),
        next_check_at=NOW + timedelta(minutes=30),
        event_ref="event:reopened",
    )

    assert takeover.state is IncidentState.NEEDS_TAKEOVER
    assert resolved.state is IncidentState.RESOLVED
    assert reopened.state is IncidentState.REOPENED
    assert reopened.resolved_at is None
    assert reopened.closure_attestations == resolved.closure_attestations
    assert reopened.version == len(reopened.events) == 5


def test_resolve_requires_human_owned_active_state_and_scope():
    with pytest.raises(IllegalTransition):
        close_incident(
            _incident(),
            tenant_id=TENANT,
            store_id=STORE,
            attestation=IncidentClosureAttestation(
                "attestation:closure-1",
                IncidentResolutionCode.CONTAINED,
                "owner:1",
                NOW + timedelta(minutes=1),
                ("evidence:contained",),
                "risk:remaining",
            ),
            event_ref="event:resolved",
        )
    with pytest.raises(CrossTenantAccess):
        acknowledge_incident(
            _incident(),
            tenant_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            store_id=STORE,
            actor_ref="owner:1",
            commander_role="owner",
            occurred_at=NOW + timedelta(minutes=1),
            next_check_at=NOW + timedelta(minutes=20),
            event_ref="event:ack",
        )
