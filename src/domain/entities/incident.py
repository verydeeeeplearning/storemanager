"""Bounded Store Incident lifecycle for PLAN_40E F09 / PLAN_43."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue
from src.domain.services.capability_catalog import require_capability
from src.domain.value_objects.identifiers import StoreId, TenantId

_REF = re.compile(r"^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]{1,480}$")


class IncidentType(StrEnum):
    PAYMENT_SYSTEM_OUTAGE = "payment_system_outage"
    CRITICAL_STAFF_ABSENCE = "critical_staff_absence"
    AGENT_CONNECTOR_FAILURE = "agent_connector_failure"
    FACILITY_ISSUE_REPORTED = "facility_issue_reported"
    SAFETY_OR_MEDICAL = "safety_or_medical"
    PRIVACY_OR_SECURITY = "privacy_or_security"


class IncidentSeverity(StrEnum):
    S0 = "S0"
    S1 = "S1"
    S2 = "S2"
    S3 = "S3"


class IncidentState(StrEnum):
    REPORTED = "reported"
    ACKNOWLEDGED = "acknowledged"
    ACTIVE = "active"
    NEEDS_TAKEOVER = "needs_takeover"
    RESOLVED = "resolved"
    REOPENED = "reopened"


class IncidentFactStatus(StrEnum):
    KNOWN = "known"
    REPORTED = "reported"
    UNKNOWN = "unknown"
    DISPUTED = "disputed"


class IncidentResolutionCode(StrEnum):
    RESTORED = "restored"
    CONTAINED = "contained"
    FALSE_ALARM = "false_alarm"
    HUMAN_HANDOFF = "human_handoff"


class IncidentEventType(StrEnum):
    REPORTED = "reported"
    FACT_ADDED = "fact_added"
    ACKNOWLEDGED = "acknowledged"
    RUNBOOK_STEP_ATTESTED = "runbook_step_attested"
    TAKEOVER = "takeover"
    RESOLVED = "resolved"
    REOPENED = "reopened"


def _aware(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{label} must be timezone-aware")


def _uuid(value: str, label: str) -> None:
    try:
        UUID(value)
    except (TypeError, ValueError, AttributeError) as exc:
        raise InvalidValue(f"{label} must be a UUID") from exc


def _ref(value: str, label: str) -> None:
    if not _REF.fullmatch(value):
        raise InvalidValue(f"{label} must be an opaque reference, not raw content")


def _refs(values: tuple[str, ...], label: str, *, required: bool = False) -> None:
    if required and not values:
        raise InvalidValue(f"{label} must not be empty")
    if len(values) != len(set(values)):
        raise InvalidValue(f"{label} must be unique")
    for value in values:
        _ref(value, label)


@dataclass(frozen=True)
class IncidentFact:
    fact_ref: str
    fact_code: str
    value_ref: str
    source_ref: str
    observed_at: datetime
    status: IncidentFactStatus
    confidence: float
    verified_by: str | None = None

    def __post_init__(self) -> None:
        _ref(self.fact_ref, "fact_ref")
        _ref(self.value_ref, "value_ref")
        _ref(self.source_ref, "source_ref")
        if not self.fact_code or len(self.fact_code) > 100 or not self.fact_code.isascii():
            raise InvalidValue("fact_code must be a bounded canonical code")
        _aware(self.observed_at, "observed_at")
        if not isinstance(self.status, IncidentFactStatus):
            raise InvalidValue("fact status must use canonical vocabulary")
        if not 0 <= self.confidence <= 1:
            raise InvalidValue("fact confidence must be between 0 and 1")
        if self.status is IncidentFactStatus.KNOWN and not self.verified_by:
            raise InvalidValue("known fact requires a human verifier")
        if self.status is not IncidentFactStatus.KNOWN and self.verified_by is not None:
            raise InvalidValue("reported, unknown, and disputed facts are not verified")


@dataclass(frozen=True)
class ReviewedRunbookBinding:
    runbook_id: str
    version: int
    review_signature_ref: str
    step_codes: tuple[str, ...]

    def __post_init__(self) -> None:
        _uuid(self.runbook_id, "runbook_id")
        if self.version < 1:
            raise InvalidValue("runbook version must be positive")
        _ref(self.review_signature_ref, "review_signature_ref")
        if not self.step_codes or len(self.step_codes) != len(set(self.step_codes)):
            raise InvalidValue("reviewed runbook requires unique step codes")
        if any(not value or len(value) > 100 or not value.isascii() for value in self.step_codes):
            raise InvalidValue("runbook step codes must be bounded canonical codes")


@dataclass(frozen=True)
class RunbookStepAttestation:
    execution_ref: str
    step_code: str
    actor_ref: str
    occurred_at: datetime
    evidence_refs: tuple[str, ...]
    manual: bool = True

    def __post_init__(self) -> None:
        _ref(self.execution_ref, "execution_ref")
        if not self.step_code or len(self.step_code) > 100 or not self.step_code.isascii():
            raise InvalidValue("step_code must be a bounded canonical code")
        if not self.actor_ref:
            raise InvalidValue("actor_ref is required")
        _aware(self.occurred_at, "occurred_at")
        _refs(self.evidence_refs, "evidence_refs", required=True)
        if self.manual is not True:
            raise InvalidValue("local runbook completion is a manual attestation only")


@dataclass(frozen=True)
class IncidentClosureAttestation:
    attestation_ref: str
    resolution_code: IncidentResolutionCode
    actor_ref: str
    occurred_at: datetime
    evidence_refs: tuple[str, ...]
    residual_risk_ref: str

    def __post_init__(self) -> None:
        _ref(self.attestation_ref, "attestation_ref")
        if not isinstance(self.resolution_code, IncidentResolutionCode):
            raise InvalidValue("resolution code must use canonical vocabulary")
        if not self.actor_ref:
            raise InvalidValue("actor_ref is required")
        _aware(self.occurred_at, "occurred_at")
        _refs(self.evidence_refs, "evidence_refs", required=True)
        _ref(self.residual_risk_ref, "residual_risk_ref")


@dataclass(frozen=True)
class IncidentEvent:
    event_ref: str
    event_type: IncidentEventType
    actor_ref: str
    occurred_at: datetime
    evidence_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _ref(self.event_ref, "event_ref")
        if not isinstance(self.event_type, IncidentEventType):
            raise InvalidValue("event_type must use canonical vocabulary")
        if not self.actor_ref:
            raise InvalidValue("actor_ref is required")
        _aware(self.occurred_at, "occurred_at")
        _refs(self.evidence_refs, "evidence_refs")


@dataclass(frozen=True)
class Incident:
    incident_id: str
    tenant_id: str
    store_id: str
    incident_type: IncidentType
    severity: IncidentSeverity
    confidence: float
    state: IncidentState
    declared_by: str
    owner_ref: str | None
    commander_role: str | None
    source_ref: str
    redacted_summary_ref: str
    started_at: datetime
    next_check_at: datetime
    resolved_at: datetime | None
    runbook: ReviewedRunbookBinding | None
    facts: tuple[IncidentFact, ...]
    step_attestations: tuple[RunbookStepAttestation, ...]
    closure_attestations: tuple[IncidentClosureAttestation, ...]
    events: tuple[IncidentEvent, ...]
    feature_id: str
    capability_id: str
    version: int
    updated_at: datetime

    def __post_init__(self) -> None:
        _uuid(self.incident_id, "incident_id")
        TenantId(self.tenant_id)
        StoreId(self.store_id)
        for value, expected, label in (
            (self.incident_type, IncidentType, "incident_type"),
            (self.severity, IncidentSeverity, "severity"),
            (self.state, IncidentState, "state"),
        ):
            if not isinstance(value, expected):
                raise InvalidValue(f"{label} must use canonical vocabulary")
        if not 0 <= self.confidence <= 1:
            raise InvalidValue("incident confidence must be between 0 and 1")
        if not self.declared_by:
            raise InvalidValue("declared_by is required")
        if (self.owner_ref is None) != (self.commander_role is None):
            raise InvalidValue("incident owner and commander role must be set together")
        if self.commander_role is not None and self.commander_role not in {
            "owner",
            "hq_admin",
            "store_manager",
        }:
            raise InvalidValue("incident commander must be an operations manager role")
        _ref(self.source_ref, "source_ref")
        if not self.redacted_summary_ref.startswith("redacted:"):
            raise InvalidValue("incident summary must be a redacted reference")
        _ref(self.redacted_summary_ref, "redacted_summary_ref")
        for timestamp, label in (
            (self.started_at, "started_at"),
            (self.next_check_at, "next_check_at"),
            (self.updated_at, "updated_at"),
        ):
            _aware(timestamp, label)
        if self.next_check_at < self.started_at or self.updated_at < self.started_at:
            raise InvalidValue("incident clocks cannot precede start")
        if self.resolved_at is not None:
            _aware(self.resolved_at, "resolved_at")
        if self.state is IncidentState.RESOLVED:
            if self.resolved_at is None or not self.closure_attestations:
                raise InvalidValue("resolved incident requires human closure evidence")
        elif self.resolved_at is not None:
            raise InvalidValue("only a resolved incident may carry resolved_at")
        if self.feature_id != "F09" or self.capability_id != "inc01":
            raise InvalidValue("incident authority must be inc01/F09")
        if self.feature_id not in require_capability(self.capability_id).feature_ids:
            raise InvalidValue("capability does not own incident feature")
        if self.version < 1:
            raise InvalidValue("incident version must be positive")
        if not self.events or self.events[0].event_type is not IncidentEventType.REPORTED:
            raise InvalidValue("incident timeline must begin with a reported event")
        if len(self.events) != self.version:
            raise InvalidValue("incident version must have exactly one append-only event")

    @property
    def human_first_required(self) -> bool:
        return self.severity is IncidentSeverity.S3 or self.incident_type in {
            IncidentType.SAFETY_OR_MEDICAL,
            IncidentType.PRIVACY_OR_SECURITY,
        }

    @property
    def runbook_status(self) -> Literal["reviewed_frozen", "blocked_unreviewed"]:
        return "reviewed_frozen" if self.runbook is not None else "blocked_unreviewed"


def _scope(incident: Incident, tenant_id: str, store_id: str) -> None:
    if incident.tenant_id != tenant_id or incident.store_id != store_id:
        raise CrossTenantAccess("incident tenant/store scope mismatch")


def _advance(
    incident: Incident,
    *,
    target: IncidentState,
    actor_ref: str,
    occurred_at: datetime,
    event_type: IncidentEventType,
    event_ref: str,
    evidence_refs: tuple[str, ...] = (),
    owner_ref: str | None = None,
    commander_role: str | None = None,
    next_check_at: datetime | None = None,
    facts: tuple[IncidentFact, ...] | None = None,
    steps: tuple[RunbookStepAttestation, ...] | None = None,
    closures: tuple[IncidentClosureAttestation, ...] | None = None,
    resolved_at: datetime | None = None,
) -> Incident:
    _aware(occurred_at, "occurred_at")
    if occurred_at < incident.updated_at:
        raise IllegalTransition("incident audit clock cannot move backwards")
    check_at = next_check_at or incident.next_check_at
    _aware(check_at, "next_check_at")
    if target is not IncidentState.RESOLVED and check_at < occurred_at:
        raise IllegalTransition("next_check_at cannot precede the transition")
    event = IncidentEvent(event_ref, event_type, actor_ref, occurred_at, evidence_refs)
    return replace(
        incident,
        state=target,
        owner_ref=incident.owner_ref if owner_ref is None else owner_ref,
        commander_role=(incident.commander_role if commander_role is None else commander_role),
        next_check_at=check_at,
        resolved_at=resolved_at,
        facts=incident.facts if facts is None else facts,
        step_attestations=incident.step_attestations if steps is None else steps,
        closure_attestations=(incident.closure_attestations if closures is None else closures),
        events=(*incident.events, event),
        version=incident.version + 1,
        updated_at=occurred_at,
    )


def open_incident(
    *,
    incident_id: str,
    tenant_id: str,
    store_id: str,
    incident_type: IncidentType,
    severity: IncidentSeverity,
    confidence: float,
    declared_by: str,
    source_ref: str,
    redacted_summary_ref: str,
    started_at: datetime,
    next_check_at: datetime,
    facts: tuple[IncidentFact, ...],
    reported_event_ref: str,
    runbook: ReviewedRunbookBinding | None = None,
) -> Incident:
    return Incident(
        incident_id=incident_id,
        tenant_id=tenant_id,
        store_id=store_id,
        incident_type=incident_type,
        severity=severity,
        confidence=confidence,
        state=IncidentState.REPORTED,
        declared_by=declared_by,
        owner_ref=None,
        commander_role=None,
        source_ref=source_ref,
        redacted_summary_ref=redacted_summary_ref,
        started_at=started_at,
        next_check_at=next_check_at,
        resolved_at=None,
        runbook=runbook,
        facts=facts,
        step_attestations=(),
        closure_attestations=(),
        events=(
            IncidentEvent(
                reported_event_ref, IncidentEventType.REPORTED, declared_by, started_at
            ),
        ),
        feature_id="F09",
        capability_id="inc01",
        version=1,
        updated_at=started_at,
    )


def add_incident_fact(
    incident: Incident,
    *,
    tenant_id: str,
    store_id: str,
    fact: IncidentFact,
    actor_ref: str,
    event_ref: str,
) -> Incident:
    _scope(incident, tenant_id, store_id)
    if incident.state is IncidentState.RESOLVED:
        raise IllegalTransition("resolved incident must be reopened before facts are added")
    if any(item.fact_ref == fact.fact_ref for item in incident.facts):
        raise IllegalTransition("incident fact ref must be unique")
    return _advance(
        incident,
        target=incident.state,
        actor_ref=actor_ref,
        occurred_at=fact.observed_at,
        event_type=IncidentEventType.FACT_ADDED,
        event_ref=event_ref,
        evidence_refs=(fact.source_ref,),
        facts=(*incident.facts, fact),
    )


def acknowledge_incident(
    incident: Incident,
    *,
    tenant_id: str,
    store_id: str,
    actor_ref: str,
    commander_role: str,
    occurred_at: datetime,
    next_check_at: datetime,
    event_ref: str,
) -> Incident:
    _scope(incident, tenant_id, store_id)
    if incident.state not in {IncidentState.REPORTED, IncidentState.REOPENED}:
        raise IllegalTransition("only reported or reopened incidents can be acknowledged")
    return _advance(
        incident,
        target=IncidentState.ACKNOWLEDGED,
        actor_ref=actor_ref,
        occurred_at=occurred_at,
        event_type=IncidentEventType.ACKNOWLEDGED,
        event_ref=event_ref,
        owner_ref=actor_ref,
        commander_role=commander_role,
        next_check_at=next_check_at,
    )


def attest_runbook_step(
    incident: Incident,
    *,
    tenant_id: str,
    store_id: str,
    attestation: RunbookStepAttestation,
    event_ref: str,
    next_check_at: datetime,
) -> Incident:
    _scope(incident, tenant_id, store_id)
    if incident.state not in {IncidentState.ACKNOWLEDGED, IncidentState.ACTIVE}:
        raise IllegalTransition("runbook steps require an acknowledged incident")
    if incident.runbook is None:
        raise IllegalTransition("reviewed_runbook_required")
    if attestation.step_code not in incident.runbook.step_codes:
        raise IllegalTransition("step is not present in the frozen reviewed runbook")
    if any(item.step_code == attestation.step_code for item in incident.step_attestations):
        raise IllegalTransition("runbook step already attested")
    return _advance(
        incident,
        target=IncidentState.ACTIVE,
        actor_ref=attestation.actor_ref,
        occurred_at=attestation.occurred_at,
        event_type=IncidentEventType.RUNBOOK_STEP_ATTESTED,
        event_ref=event_ref,
        evidence_refs=attestation.evidence_refs,
        next_check_at=next_check_at,
        steps=(*incident.step_attestations, attestation),
    )


def take_over_incident(
    incident: Incident,
    *,
    tenant_id: str,
    store_id: str,
    actor_ref: str,
    commander_role: str,
    reason_ref: str,
    occurred_at: datetime,
    next_check_at: datetime,
    event_ref: str,
) -> Incident:
    _scope(incident, tenant_id, store_id)
    if incident.state is IncidentState.RESOLVED:
        raise IllegalTransition("resolved incident must be reopened before takeover")
    _ref(reason_ref, "reason_ref")
    return _advance(
        incident,
        target=IncidentState.NEEDS_TAKEOVER,
        actor_ref=actor_ref,
        occurred_at=occurred_at,
        event_type=IncidentEventType.TAKEOVER,
        event_ref=event_ref,
        evidence_refs=(reason_ref,),
        owner_ref=actor_ref,
        commander_role=commander_role,
        next_check_at=next_check_at,
    )


def close_incident(
    incident: Incident,
    *,
    tenant_id: str,
    store_id: str,
    attestation: IncidentClosureAttestation,
    event_ref: str,
) -> Incident:
    _scope(incident, tenant_id, store_id)
    if incident.state not in {
        IncidentState.ACKNOWLEDGED,
        IncidentState.ACTIVE,
        IncidentState.NEEDS_TAKEOVER,
        IncidentState.REOPENED,
    }:
        raise IllegalTransition("incident closure requires human-owned active state")
    return _advance(
        incident,
        target=IncidentState.RESOLVED,
        actor_ref=attestation.actor_ref,
        occurred_at=attestation.occurred_at,
        event_type=IncidentEventType.RESOLVED,
        event_ref=event_ref,
        evidence_refs=(*attestation.evidence_refs, attestation.residual_risk_ref),
        closures=(*incident.closure_attestations, attestation),
        resolved_at=attestation.occurred_at,
    )


def reopen_incident(
    incident: Incident,
    *,
    tenant_id: str,
    store_id: str,
    actor_ref: str,
    evidence_ref: str,
    occurred_at: datetime,
    next_check_at: datetime,
    event_ref: str,
) -> Incident:
    _scope(incident, tenant_id, store_id)
    if incident.state is not IncidentState.RESOLVED:
        raise IllegalTransition("only resolved incidents can be reopened")
    _ref(evidence_ref, "evidence_ref")
    return _advance(
        incident,
        target=IncidentState.REOPENED,
        actor_ref=actor_ref,
        occurred_at=occurred_at,
        event_type=IncidentEventType.REOPENED,
        event_ref=event_ref,
        evidence_refs=(evidence_ref,),
        next_check_at=next_check_at,
        resolved_at=None,
    )


__all__ = [
    "Incident",
    "IncidentClosureAttestation",
    "IncidentEvent",
    "IncidentEventType",
    "IncidentFact",
    "IncidentFactStatus",
    "IncidentResolutionCode",
    "IncidentSeverity",
    "IncidentState",
    "IncidentType",
    "ReviewedRunbookBinding",
    "RunbookStepAttestation",
    "acknowledge_incident",
    "add_incident_fact",
    "attest_runbook_step",
    "close_incident",
    "open_incident",
    "reopen_incident",
    "take_over_incident",
]
