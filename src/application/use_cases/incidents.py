"""Deterministic, external-effect-free F09 incident intake helpers."""

from __future__ import annotations

from datetime import datetime

from src.domain.entities.incident import (
    Incident,
    IncidentFact,
    IncidentSeverity,
    IncidentType,
    ReviewedRunbookBinding,
    open_incident,
)


def classify_incident_severity(
    incident_type: IncidentType,
    *,
    current_danger: bool | None,
    major_operational_impact: bool,
) -> tuple[IncidentSeverity, float]:
    """Server-owned policy; uncertainty never becomes a claim that conditions are safe."""

    if incident_type in {IncidentType.SAFETY_OR_MEDICAL, IncidentType.PRIVACY_OR_SECURITY}:
        return IncidentSeverity.S3, 0.7 if current_danger is not None else 0.4
    if current_danger is True:
        return IncidentSeverity.S3, 0.7
    if major_operational_impact:
        return IncidentSeverity.S2, 0.7 if current_danger is False else 0.4
    if current_danger is None:
        return IncidentSeverity.S1, 0.4
    return IncidentSeverity.S1, 0.7


def intake_manual_incident(
    *,
    incident_id: str,
    tenant_id: str,
    store_id: str,
    incident_type: IncidentType,
    current_danger: bool | None,
    major_operational_impact: bool,
    declared_by: str,
    source_ref: str,
    redacted_summary_ref: str,
    started_at: datetime,
    next_check_at: datetime,
    facts: tuple[IncidentFact, ...],
    reported_event_ref: str,
    runbook: ReviewedRunbookBinding | None,
) -> Incident:
    severity, confidence = classify_incident_severity(
        incident_type,
        current_danger=current_danger,
        major_operational_impact=major_operational_impact,
    )
    return open_incident(
        incident_id=incident_id,
        tenant_id=tenant_id,
        store_id=store_id,
        incident_type=incident_type,
        severity=severity,
        confidence=confidence,
        declared_by=declared_by,
        source_ref=source_ref,
        redacted_summary_ref=redacted_summary_ref,
        started_at=started_at,
        next_check_at=next_check_at,
        facts=facts,
        reported_event_ref=reported_event_ref,
        runbook=runbook,
    )


__all__ = ["classify_incident_severity", "intake_manual_incident"]
