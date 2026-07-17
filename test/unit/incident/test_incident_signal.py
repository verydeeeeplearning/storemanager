from datetime import UTC, datetime, timedelta

from src.domain.entities.incident import IncidentFactStatus, IncidentType
from src.domain.services.incident_signal import (
    IncidentSignal,
    IncidentSignalKind,
    IncidentSignalOutcome,
    correlate_incident_signal,
    correlate_incident_signals,
)

NOW = datetime(2026, 7, 14, 8, tzinfo=UTC)


def _signal(kind: IncidentSignalKind, state: str, **overrides) -> IncidentSignal:
    values = {
        "kind": kind,
        "source_ref": f"signal:{kind.value}:1",
        "state_code": state,
        "observed_at": NOW,
        "stale_after": NOW + timedelta(minutes=15),
        "confidence": 0.9,
    }
    values.update(overrides)
    return IncidentSignal(**values)


def test_record_missing_never_becomes_an_absence_incident() -> None:
    decision = correlate_incident_signal(
        _signal(IncidentSignalKind.ATTENDANCE, "record_missing"),
        now=NOW + timedelta(minutes=1),
    )

    assert decision.outcome is IncidentSignalOutcome.OBSERVE
    assert decision.incident_type is None
    assert decision.fact_status is IncidentFactStatus.UNKNOWN
    assert decision.current_danger is None


def test_only_human_confirmed_absence_creates_a_reported_incident() -> None:
    decision = correlate_incident_signal(
        _signal(
            IncidentSignalKind.ATTENDANCE,
            "confirmed_absence",
            human_confirmed=True,
        ),
        now=NOW + timedelta(minutes=1),
    )

    assert decision.outcome is IncidentSignalOutcome.CREATE_REPORTED_INCIDENT
    assert decision.incident_type is IncidentType.CRITICAL_STAFF_ABSENCE
    assert decision.fact_status is IncidentFactStatus.REPORTED
    assert decision.external_effect_count == 0


def test_manual_check_and_connector_thresholds_remain_reported_not_known() -> None:
    manual = correlate_incident_signal(
        _signal(IncidentSignalKind.MANUAL_CHECK, "critical_exception"),
        now=NOW + timedelta(minutes=1),
    )
    connector = correlate_incident_signal(
        _signal(
            IncidentSignalKind.RUNTIME_CONNECTOR,
            "failed",
            consecutive_failures=3,
        ),
        now=NOW + timedelta(minutes=1),
    )

    assert manual.incident_type is IncidentType.FACILITY_ISSUE_REPORTED
    assert connector.incident_type is IncidentType.AGENT_CONNECTOR_FAILURE
    assert manual.fact_status is connector.fact_status is IncidentFactStatus.REPORTED
    assert manual.current_danger is connector.current_danger is None


def test_stale_signal_is_ignored_instead_of_replayed_as_current_danger() -> None:
    decision = correlate_incident_signal(
        _signal(IncidentSignalKind.RUNTIME_CONNECTOR, "failed", consecutive_failures=9),
        now=NOW + timedelta(hours=1),
    )

    assert decision.outcome is IncidentSignalOutcome.IGNORE_STALE
    assert decision.incident_type is None
    assert decision.fact_status is IncidentFactStatus.UNKNOWN


def test_noisy_manual_signal_waits_for_independent_confirmation() -> None:
    result = correlate_incident_signals(
        [_signal(IncidentSignalKind.MANUAL_CHECK, "critical_exception")],
        now=NOW + timedelta(minutes=1),
    )

    assert result.decision.outcome is IncidentSignalOutcome.OBSERVE
    assert result.decision.reason_code == "awaiting_independent_confirmation"
    assert result.dedupe_key is None
    assert result.external_effect_count == 0


def test_cross_source_confirmation_has_stable_dedupe_key() -> None:
    signals = [
        _signal(
            IncidentSignalKind.MANUAL_CHECK,
            "critical_exception",
            major_operational_impact=True,
        ),
        _signal(
            IncidentSignalKind.RUNTIME_CONNECTOR,
            "failed",
            source_ref="signal:runtime:2",
            consecutive_failures=3,
        ),
    ]

    first = correlate_incident_signals(signals, now=NOW + timedelta(minutes=1))
    replay = correlate_incident_signals(reversed(signals), now=NOW + timedelta(minutes=1))

    assert first.decision.outcome is IncidentSignalOutcome.CREATE_REPORTED_INCIDENT
    assert first.decision.fact_status is IncidentFactStatus.REPORTED
    assert first.dedupe_key == replay.dedupe_key
    assert first.contributing_source_refs == replay.contributing_source_refs


def test_cooldown_and_stale_windows_never_open_an_incident() -> None:
    signal = _signal(
        IncidentSignalKind.RUNTIME_CONNECTOR,
        "failed",
        consecutive_failures=9,
    )
    cooled = correlate_incident_signals(
        [signal],
        now=NOW + timedelta(minutes=1),
        cooldown_until=NOW + timedelta(minutes=5),
    )
    stale = correlate_incident_signals([signal], now=NOW + timedelta(hours=1))

    assert cooled.blocked_by_cooldown is True
    assert cooled.decision.outcome is IncidentSignalOutcome.OBSERVE
    assert stale.decision.outcome is IncidentSignalOutcome.IGNORE_STALE
