from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.incidents import intake_manual_incident
from src.domain.entities.incident import (
    IncidentType,
    ReviewedRunbookBinding,
    RunbookStepAttestation,
    acknowledge_incident,
    attest_runbook_step,
)
from src.domain.errors import IllegalTransition

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "22222222-2222-2222-2222-222222222222"
NOW = datetime(2026, 7, 14, tzinfo=UTC)


def _incident(runbook: ReviewedRunbookBinding | None):
    incident = intake_manual_incident(
        incident_id="33333333-3333-4333-8333-333333333333",
        tenant_id=TENANT,
        store_id=STORE,
        incident_type=IncidentType.AGENT_CONNECTOR_FAILURE,
        current_danger=False,
        major_operational_impact=True,
        declared_by="staff:1",
        source_ref="signal:outbox-dead-letter",
        redacted_summary_ref="redacted:connector-incident",
        started_at=NOW,
        next_check_at=NOW + timedelta(minutes=10),
        facts=(),
        reported_event_ref="event:reported",
        runbook=runbook,
    )
    return acknowledge_incident(
        incident,
        tenant_id=TENANT,
        store_id=STORE,
        actor_ref="owner:1",
        commander_role="owner",
        occurred_at=NOW + timedelta(minutes=1),
        next_check_at=NOW + timedelta(minutes=15),
        event_ref="event:ack",
    )


def test_unreviewed_runbook_is_contract_only_and_step_execution_is_blocked():
    with pytest.raises(IllegalTransition, match="reviewed_runbook_required"):
        attest_runbook_step(
            _incident(None),
            tenant_id=TENANT,
            store_id=STORE,
            attestation=RunbookStepAttestation(
                "execution:manual-check",
                "check_provider_status",
                "owner:1",
                NOW + timedelta(minutes=2),
                ("evidence:provider-status",),
            ),
            event_ref="event:step",
            next_check_at=NOW + timedelta(minutes=20),
        )


def test_only_frozen_reviewed_internal_step_can_be_manually_attested():
    runbook = ReviewedRunbookBinding(
        "44444444-4444-4444-8444-444444444444",
        2,
        "review:signature-v2",
        ("check_provider_status",),
    )
    incident = _incident(runbook)
    completed = attest_runbook_step(
        incident,
        tenant_id=TENANT,
        store_id=STORE,
        attestation=RunbookStepAttestation(
            "execution:manual-check",
            "check_provider_status",
            "owner:1",
            NOW + timedelta(minutes=2),
            ("evidence:provider-status",),
        ),
        event_ref="event:step",
        next_check_at=NOW + timedelta(minutes=20),
    )

    assert completed.runbook == runbook
    assert completed.step_attestations[0].manual is True
    assert not hasattr(completed.step_attestations[0], "receipt_ref")
    with pytest.raises(IllegalTransition, match="not present"):
        attest_runbook_step(
            incident,
            tenant_id=TENANT,
            store_id=STORE,
            attestation=RunbookStepAttestation(
                "execution:forbidden",
                "call_emergency_services",
                "owner:1",
                NOW + timedelta(minutes=2),
                ("evidence:not-applicable",),
            ),
            event_ref="event:forbidden",
            next_check_at=NOW + timedelta(minutes=20),
        )
