"""Deterministic F09 correlation for existing internal Store OS signals."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal

from src.domain.entities.incident import IncidentFactStatus, IncidentType
from src.domain.errors import InvalidValue


class IncidentSignalKind(StrEnum):
    ATTENDANCE = "attendance"
    MANUAL_CHECK = "manual_check"
    RUNTIME_CONNECTOR = "runtime_connector"


class IncidentSignalOutcome(StrEnum):
    CREATE_REPORTED_INCIDENT = "create_reported_incident"
    OBSERVE = "observe"
    IGNORE_STALE = "ignore_stale"


@dataclass(frozen=True)
class IncidentSignal:
    kind: IncidentSignalKind
    source_ref: str
    state_code: str
    observed_at: datetime
    stale_after: datetime
    confidence: float
    consecutive_failures: int = 0
    human_confirmed: bool = False
    major_operational_impact: bool = False

    def __post_init__(self) -> None:
        if not self.source_ref or ":" not in self.source_ref or len(self.source_ref) > 500:
            raise InvalidValue("incident signal requires an opaque source reference")
        if not self.state_code or len(self.state_code) > 100:
            raise InvalidValue("incident signal state code is invalid")
        for value, field in (
            (self.observed_at, "observed_at"),
            (self.stale_after, "stale_after"),
        ):
            if value.tzinfo is None or value.utcoffset() is None:
                raise InvalidValue(f"incident signal {field} must be timezone-aware")
        if self.stale_after <= self.observed_at:
            raise InvalidValue("incident signal freshness window is invalid")
        if not 0 <= self.confidence <= 1:
            raise InvalidValue("incident signal confidence must be between zero and one")
        if self.consecutive_failures < 0:
            raise InvalidValue("incident signal failure count cannot be negative")


@dataclass(frozen=True)
class IncidentSignalDecision:
    outcome: IncidentSignalOutcome
    incident_type: IncidentType | None
    fact_status: IncidentFactStatus
    current_danger: Literal[None] = None
    reason_code: str = ""

    @property
    def external_effect_count(self) -> Literal[0]:
        return 0


@dataclass(frozen=True)
class IncidentCorrelationResult:
    """Server-owned result for a debounced, cross-source incident window."""

    decision: IncidentSignalDecision
    contributing_source_refs: tuple[str, ...]
    dedupe_key: str | None
    blocked_by_cooldown: bool = False

    @property
    def external_effect_count(self) -> Literal[0]:
        return 0


def correlate_incident_signal(
    signal: IncidentSignal,
    *,
    now: datetime,
) -> IncidentSignalDecision:
    """Correlate without turning absence, safety, or delivery uncertainty into fact."""

    if now.tzinfo is None or now.utcoffset() is None:
        raise InvalidValue("incident correlation now must be timezone-aware")
    if now > signal.stale_after:
        return IncidentSignalDecision(
            IncidentSignalOutcome.IGNORE_STALE,
            None,
            IncidentFactStatus.UNKNOWN,
            reason_code="source_stale",
        )

    if signal.kind is IncidentSignalKind.ATTENDANCE:
        if signal.state_code == "confirmed_absence" and signal.human_confirmed:
            return IncidentSignalDecision(
                IncidentSignalOutcome.CREATE_REPORTED_INCIDENT,
                IncidentType.CRITICAL_STAFF_ABSENCE,
                IncidentFactStatus.REPORTED,
                reason_code="human_confirmed_absence",
            )
        return IncidentSignalDecision(
            IncidentSignalOutcome.OBSERVE,
            None,
            IncidentFactStatus.UNKNOWN,
            reason_code="attendance_not_human_confirmed",
        )

    if signal.kind is IncidentSignalKind.MANUAL_CHECK:
        if signal.state_code == "critical_exception" and signal.confidence >= 0.8:
            return IncidentSignalDecision(
                IncidentSignalOutcome.CREATE_REPORTED_INCIDENT,
                IncidentType.FACILITY_ISSUE_REPORTED,
                IncidentFactStatus.REPORTED,
                reason_code="critical_manual_check_signal",
            )
        return IncidentSignalDecision(
            IncidentSignalOutcome.OBSERVE,
            None,
            IncidentFactStatus.UNKNOWN,
            reason_code="manual_check_uncertain",
        )

    if signal.kind is IncidentSignalKind.RUNTIME_CONNECTOR:
        if signal.state_code == "failed" and signal.consecutive_failures >= 3:
            return IncidentSignalDecision(
                IncidentSignalOutcome.CREATE_REPORTED_INCIDENT,
                IncidentType.AGENT_CONNECTOR_FAILURE,
                IncidentFactStatus.REPORTED,
                reason_code="connector_failure_threshold",
            )
        return IncidentSignalDecision(
            IncidentSignalOutcome.OBSERVE,
            None,
            IncidentFactStatus.UNKNOWN,
            reason_code="connector_failure_below_threshold",
        )

    raise InvalidValue("unsupported incident signal kind")


def correlate_incident_signals(
    signals: Sequence[IncidentSignal],
    *,
    now: datetime,
    cooldown_until: datetime | None = None,
) -> IncidentCorrelationResult:
    """Debounce retries and require either a hard signal or two independent sources.

    Persistence owns the cooldown timestamp.  This policy only returns a stable
    dedupe key and never creates an incident or crosses an external-effect seam.
    """

    if now.tzinfo is None or now.utcoffset() is None:
        raise InvalidValue("incident correlation now must be timezone-aware")
    if cooldown_until is not None:
        if cooldown_until.tzinfo is None or cooldown_until.utcoffset() is None:
            raise InvalidValue("incident cooldown must be timezone-aware")
        if now < cooldown_until:
            return IncidentCorrelationResult(
                IncidentSignalDecision(
                    IncidentSignalOutcome.OBSERVE,
                    None,
                    IncidentFactStatus.UNKNOWN,
                    reason_code="correlation_cooldown",
                ),
                (),
                None,
                blocked_by_cooldown=True,
            )

    latest_by_source: dict[str, IncidentSignal] = {}
    for signal in signals:
        current = latest_by_source.get(signal.source_ref)
        if current is None or signal.observed_at > current.observed_at:
            latest_by_source[signal.source_ref] = signal
    current_signals = tuple(
        sorted(
            (signal for signal in latest_by_source.values() if now <= signal.stale_after),
            key=lambda item: (item.observed_at, item.source_ref),
        )
    )
    if not current_signals:
        return IncidentCorrelationResult(
            IncidentSignalDecision(
                IncidentSignalOutcome.IGNORE_STALE,
                None,
                IncidentFactStatus.UNKNOWN,
                reason_code="all_sources_stale_or_empty",
            ),
            (),
            None,
        )

    decisions = tuple(
        (signal, correlate_incident_signal(signal, now=now)) for signal in current_signals
    )
    hard = tuple(
        (signal, decision)
        for signal, decision in decisions
        if decision.outcome is IncidentSignalOutcome.CREATE_REPORTED_INCIDENT
        and (
            signal.human_confirmed
            or signal.consecutive_failures >= 3
            or signal.major_operational_impact
        )
    )
    independent_kinds = {signal.kind for signal, _ in hard}
    selected: tuple[tuple[IncidentSignal, IncidentSignalDecision], ...]
    if any(signal.human_confirmed for signal, _ in hard):
        selected = tuple(item for item in hard if item[0].human_confirmed)
    elif len(independent_kinds) >= 2:
        selected = hard
    elif hard and hard[0][0].kind is IncidentSignalKind.RUNTIME_CONNECTOR:
        # consecutive_failures is a persisted debounce counter, not one noisy edge.
        selected = hard
    else:
        refs = tuple(signal.source_ref for signal, _ in hard)
        return IncidentCorrelationResult(
            IncidentSignalDecision(
                IncidentSignalOutcome.OBSERVE,
                None,
                IncidentFactStatus.UNKNOWN,
                reason_code="awaiting_independent_confirmation",
            ),
            refs,
            None,
        )

    incident_type: IncidentType
    if any(
        decision.incident_type is IncidentType.CRITICAL_STAFF_ABSENCE
        for _, decision in selected
    ):
        incident_type = IncidentType.CRITICAL_STAFF_ABSENCE
    elif any(
        decision.incident_type is IncidentType.AGENT_CONNECTOR_FAILURE
        for _, decision in selected
    ):
        incident_type = IncidentType.AGENT_CONNECTOR_FAILURE
    else:
        incident_type = IncidentType.FACILITY_ISSUE_REPORTED
    refs = tuple(sorted(signal.source_ref for signal, _ in selected))
    fingerprint = hashlib.sha256(
        f"{incident_type.value}|{'|'.join(refs)}".encode()
    ).hexdigest()
    return IncidentCorrelationResult(
        IncidentSignalDecision(
            IncidentSignalOutcome.CREATE_REPORTED_INCIDENT,
            incident_type,
            IncidentFactStatus.REPORTED,
            reason_code="hard_or_cross_source_confirmed",
        ),
        refs,
        f"incident-signal:{fingerprint}",
    )


__all__ = [
    "IncidentSignal",
    "IncidentCorrelationResult",
    "IncidentSignalDecision",
    "IncidentSignalKind",
    "IncidentSignalOutcome",
    "correlate_incident_signal",
    "correlate_incident_signals",
]
