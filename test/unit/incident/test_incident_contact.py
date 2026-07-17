from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.incidents import intake_manual_incident
from src.domain.entities.incident import IncidentType
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.incident_contact import (
    IncidentContactChannel,
    IncidentContactTarget,
    prepare_incident_contact_preview,
)
from src.domain.value_objects.approval import ApprovalContract

NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)


def _incident():
    return intake_manual_incident(
        incident_id="33333333-3333-4333-8333-333333333333",
        tenant_id="11111111-1111-1111-1111-111111111111",
        store_id="22222222-2222-2222-2222-222222222222",
        incident_type=IncidentType.AGENT_CONNECTOR_FAILURE,
        current_danger=False,
        major_operational_impact=True,
        declared_by="staff:reporter",
        source_ref="signal:connector-failure",
        redacted_summary_ref="redacted:incident-summary",
        started_at=NOW,
        next_check_at=NOW + timedelta(minutes=10),
        facts=(),
        reported_event_ref="event:reported",
        runbook=None,
    )


def _target() -> IncidentContactTarget:
    return IncidentContactTarget(
        role="store_manager",
        subject_ref="subject:manager-1",
        consent_or_contract_ref="consent:service-notice-1",
        last_confirmed_at=NOW - timedelta(days=1),
    )


def test_contact_preview_is_exact_a1_and_performs_no_effect() -> None:
    first = prepare_incident_contact_preview(
        _incident(),
        channel=IncidentContactChannel.KAKAO,
        targets=(_target(),),
        immutable_summary_ref="redacted:incident-summary",
        execute_before=NOW + timedelta(minutes=15),
        now=NOW,
    )
    replay = prepare_incident_contact_preview(
        _incident(),
        channel=IncidentContactChannel.KAKAO,
        targets=(_target(),),
        immutable_summary_ref="redacted:incident-summary",
        execute_before=NOW + timedelta(minutes=15),
        now=NOW,
    )

    assert first.payload_hash == replay.payload_hash
    assert first.approval_contract is ApprovalContract.A1
    assert first.risk_tier is ActionRiskTier.R3
    assert first.execution_status == "approval_required"
    assert first.external_effect_performed is False


def test_contact_preview_rejects_raw_summary_and_expired_payload() -> None:
    with pytest.raises(InvalidValue, match="redacted"):
        prepare_incident_contact_preview(
            _incident(),
            channel=IncidentContactChannel.SMS,
            targets=(_target(),),
            immutable_summary_ref="raw phone and incident text",
            execute_before=NOW + timedelta(minutes=5),
            now=NOW,
        )
    with pytest.raises(InvalidValue, match="expire"):
        prepare_incident_contact_preview(
            _incident(),
            channel=IncidentContactChannel.SMS,
            targets=(_target(),),
            immutable_summary_ref="redacted:incident-summary",
            execute_before=NOW,
            now=NOW,
        )
