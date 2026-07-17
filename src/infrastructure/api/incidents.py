"""Typed local F09 incident API; every response has zero external effect."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal, NoReturn
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, status
from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.incidents import (
    classify_incident_severity,
    intake_manual_incident,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.incident import (
    Incident,
    IncidentClosureAttestation,
    IncidentFact,
    IncidentFactStatus,
    IncidentResolutionCode,
    IncidentSeverity,
    IncidentState,
    IncidentType,
    RunbookStepAttestation,
    acknowledge_incident,
    add_incident_fact,
    attest_runbook_step,
    close_incident,
    reopen_incident,
    take_over_incident,
)
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.errors import (
    CrossTenantAccess,
    IllegalTransition,
    InvalidValue,
    PermissionDenied,
)
from src.domain.services.incident_contact import (
    IncidentContactChannel,
    IncidentContactTarget,
    prepare_incident_contact_preview,
)
from src.domain.services.incident_signal import (
    IncidentSignal,
    IncidentSignalKind,
    IncidentSignalOutcome,
    correlate_incident_signals,
)
from src.domain.services.manager_case_projection import FeatureCaseProjection
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    EffectCapability,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.persistence.incident_repository import (
    IncidentConflict,
    PostgresIncidentRepository,
)
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.incidents")
_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_REPORT_ROLES = frozenset({"owner", "hq_admin", "store_manager", "staff"})
_MANAGE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_OPAQUE_REF = r"^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]{1,480}$"

ConnFactory = Callable[[], Connection]


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class ReportedFactBody(_Model):
    fact_code: str = Field(
        alias="factCode", min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$"
    )
    value_ref: str = Field(alias="valueRef", pattern=_OPAQUE_REF)
    source_ref: str = Field(alias="sourceRef", pattern=_OPAQUE_REF)
    observed_at: datetime = Field(alias="observedAt")
    status: Literal["reported", "unknown", "disputed"] = "reported"
    confidence: float = Field(ge=0, le=1)


class IncidentIntakeBody(_Model):
    store_id: UUID = Field(alias="storeId")
    incident_type: IncidentType = Field(alias="incidentType")
    source_ref: str = Field(alias="sourceRef", pattern=_OPAQUE_REF)
    redacted_summary_ref: str = Field(
        alias="redactedSummaryRef", pattern=r"^redacted:[A-Za-z0-9._:/-]{1,480}$"
    )
    started_at: datetime = Field(alias="startedAt")
    next_check_at: datetime = Field(alias="nextCheckAt")
    current_danger: bool | None = Field(default=None, alias="currentDanger")
    major_operational_impact: bool = Field(default=False, alias="majorOperationalImpact")
    facts: tuple[ReportedFactBody, ...] = Field(default=(), max_length=50)


class IncidentSignalBody(_Model):
    kind: IncidentSignalKind
    source_ref: str = Field(alias="sourceRef", pattern=_OPAQUE_REF)
    state_code: str = Field(alias="stateCode", pattern=r"^[a-z][a-z0-9_]{0,99}$")
    observed_at: datetime = Field(alias="observedAt")
    stale_after: datetime = Field(alias="staleAfter")
    confidence: float = Field(ge=0, le=1)
    consecutive_failures: int = Field(default=0, alias="consecutiveFailures", ge=0)
    human_confirmed: bool = Field(default=False, alias="humanConfirmed")
    major_operational_impact: bool = Field(default=False, alias="majorOperationalImpact")


class IncidentSignalIntakeBody(_Model):
    store_id: UUID = Field(alias="storeId")
    signals: tuple[IncidentSignalBody, ...] = Field(min_length=1, max_length=20)
    next_check_minutes: int = Field(default=15, alias="nextCheckMinutes", ge=1, le=1440)


class FactBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    fact_code: str = Field(
        alias="factCode", min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$"
    )
    value_ref: str = Field(alias="valueRef", pattern=_OPAQUE_REF)
    source_ref: str = Field(alias="sourceRef", pattern=_OPAQUE_REF)
    observed_at: datetime = Field(alias="observedAt")
    status: IncidentFactStatus
    confidence: float = Field(ge=0, le=1)


class AcknowledgeBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    occurred_at: datetime = Field(alias="occurredAt")
    next_check_at: datetime = Field(alias="nextCheckAt")


class RunbookStepBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    occurred_at: datetime = Field(alias="occurredAt")
    next_check_at: datetime = Field(alias="nextCheckAt")
    evidence_refs: tuple[str, ...] = Field(alias="evidenceRefs", min_length=1, max_length=50)


class ClosureAttestationBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    resolution_code: IncidentResolutionCode = Field(alias="resolutionCode")
    occurred_at: datetime = Field(alias="occurredAt")
    evidence_refs: tuple[str, ...] = Field(alias="evidenceRefs", min_length=1, max_length=50)
    residual_risk_ref: str = Field(alias="residualRiskRef", pattern=_OPAQUE_REF)


class ReopenBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    occurred_at: datetime = Field(alias="occurredAt")
    next_check_at: datetime = Field(alias="nextCheckAt")
    evidence_ref: str = Field(alias="evidenceRef", pattern=_OPAQUE_REF)


class TakeoverBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    occurred_at: datetime = Field(alias="occurredAt")
    next_check_at: datetime = Field(alias="nextCheckAt")
    reason_ref: str = Field(alias="reasonRef", pattern=_OPAQUE_REF)


class IncidentContactTargetBody(_Model):
    role: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    subject_ref: str = Field(alias="subjectRef", pattern=_OPAQUE_REF)
    consent_or_contract_ref: str = Field(alias="consentOrContractRef", pattern=_OPAQUE_REF)
    last_confirmed_at: datetime = Field(alias="lastConfirmedAt")


class IncidentContactPreviewBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    channel: IncidentContactChannel
    targets: tuple[IncidentContactTargetBody, ...] = Field(min_length=1, max_length=20)
    immutable_summary_ref: str = Field(
        alias="immutableSummaryRef", pattern=r"^redacted:[A-Za-z0-9._:/-]{1,480}$"
    )
    execute_before: datetime = Field(alias="executeBefore")


class IncidentFactDTO(_Model):
    fact_ref: str = Field(alias="factRef")
    fact_code: str = Field(alias="factCode")
    value_ref: str = Field(alias="valueRef")
    source_ref: str = Field(alias="sourceRef")
    observed_at: datetime = Field(alias="observedAt")
    status: str
    confidence: float
    verified_by: str | None = Field(alias="verifiedBy")


class RunbookStepDTO(_Model):
    execution_ref: str = Field(alias="executionRef")
    step_code: str = Field(alias="stepCode")
    actor_ref: str = Field(alias="actorRef")
    occurred_at: datetime = Field(alias="occurredAt")
    evidence_refs: tuple[str, ...] = Field(alias="evidenceRefs")
    evidence_basis: Literal["manual_attestation"] = Field(
        default="manual_attestation", alias="evidenceBasis"
    )
    external_effect_performed: Literal[False] = Field(
        default=False, alias="externalEffectPerformed"
    )


class ClosureAttestationDTO(_Model):
    attestation_ref: str = Field(alias="attestationRef")
    resolution_code: str = Field(alias="resolutionCode")
    actor_ref: str = Field(alias="actorRef")
    occurred_at: datetime = Field(alias="occurredAt")
    evidence_refs: tuple[str, ...] = Field(alias="evidenceRefs")
    residual_risk_ref: str = Field(alias="residualRiskRef")
    determination_scope: Literal["operational_human_attestation_only"] = Field(
        default="operational_human_attestation_only", alias="determinationScope"
    )


class IncidentEventDTO(_Model):
    event_ref: str = Field(alias="eventRef")
    event_type: str = Field(alias="eventType")
    actor_ref: str = Field(alias="actorRef")
    occurred_at: datetime = Field(alias="occurredAt")
    evidence_refs: tuple[str, ...] = Field(alias="evidenceRefs")


class IncidentSummaryDTO(_Model):
    incident_id: str = Field(alias="incidentId")
    tenant_id: str = Field(alias="tenantId")
    store_id: str = Field(alias="storeId")
    incident_type: str = Field(alias="incidentType")
    severity: str
    confidence: float
    state: str
    owner_ref: str | None = Field(alias="ownerRef")
    commander_role: str | None = Field(alias="commanderRole")
    started_at: datetime = Field(alias="startedAt")
    next_check_at: datetime = Field(alias="nextCheckAt")
    resolved_at: datetime | None = Field(alias="resolvedAt")
    version: int
    human_first_required: bool = Field(alias="humanFirstRequired")
    runbook_status: Literal["reviewed_frozen", "blocked_unreviewed"] = Field(alias="runbookStatus")


class IncidentDTO(IncidentSummaryDTO):
    source_ref: str = Field(alias="sourceRef")
    redacted_summary_ref: str = Field(alias="redactedSummaryRef")
    facts: tuple[IncidentFactDTO, ...]
    runbook_id: str | None = Field(alias="runbookId")
    runbook_version: int | None = Field(alias="runbookVersion")
    runbook_step_codes: tuple[str, ...] = Field(alias="runbookStepCodes")
    runbook_blocker: Literal["reviewed_runbook_required"] | None = Field(alias="runbookBlocker")
    step_attestations: tuple[RunbookStepDTO, ...] = Field(alias="stepAttestations")
    closure_attestations: tuple[ClosureAttestationDTO, ...] = Field(alias="closureAttestations")
    timeline: tuple[IncidentEventDTO, ...]
    human_first_cta: str | None = Field(alias="humanFirstCta")
    limitations: tuple[str, ...]
    external_effect_performed: Literal[False] = Field(
        default=False, alias="externalEffectPerformed"
    )
    execution_performed: Literal[False] = Field(default=False, alias="executionPerformed")


class IncidentListDTO(_Model):
    items: tuple[IncidentSummaryDTO, ...]


class IncidentMutationDTO(_Model):
    item: IncidentDTO
    deduplicated: bool = False
    external_effect_performed: Literal[False] = Field(
        default=False, alias="externalEffectPerformed"
    )
    execution_performed: Literal[False] = Field(default=False, alias="executionPerformed")


class IncidentSignalIntakeDTO(_Model):
    outcome: str
    reason_code: str = Field(alias="reasonCode")
    contributing_source_refs: tuple[str, ...] = Field(alias="contributingSourceRefs")
    dedupe_key: str | None = Field(alias="dedupeKey")
    item: IncidentDTO | None
    deduplicated: bool = False
    external_effect_performed: Literal[False] = Field(
        default=False, alias="externalEffectPerformed"
    )
    execution_performed: Literal[False] = Field(default=False, alias="executionPerformed")


class IncidentContactPreviewDTO(_Model):
    incident_id: str = Field(alias="incidentId")
    incident_version: int = Field(alias="incidentVersion")
    channel: str
    target_refs: tuple[str, ...] = Field(alias="targetRefs")
    immutable_summary_ref: str = Field(alias="immutableSummaryRef")
    execute_before: datetime = Field(alias="executeBefore")
    payload_hash: str = Field(alias="payloadHash", pattern=r"^[0-9a-f]{64}$")
    risk_tier: Literal["R3"] = Field(default="R3", alias="riskTier")
    approval_contract: Literal["A1"] = Field(default="A1", alias="approvalContract")
    execution_status: Literal["approval_required"] = Field(
        default="approval_required", alias="executionStatus"
    )
    approval_created: Literal[False] = Field(default=False, alias="approvalCreated")
    outbox_created: Literal[False] = Field(default=False, alias="outboxCreated")
    external_effect_performed: Literal[False] = Field(
        default=False, alias="externalEffectPerformed"
    )


class ReviewedRunbookDTO(_Model):
    runbook_id: str = Field(alias="runbookId")
    version: int
    incident_type: str = Field(alias="incidentType")
    severity_min: int = Field(alias="severityMin")
    severity_max: int = Field(alias="severityMax")
    step_codes: tuple[str, ...] = Field(alias="stepCodes")
    forbidden_actions: tuple[str, ...] = Field(alias="forbiddenActions")
    review_signature_ref: str = Field(alias="reviewSignatureRef")
    reviewed_by: str = Field(alias="reviewedBy")
    effective_from: datetime = Field(alias="effectiveFrom")
    expires_at: datetime = Field(alias="expiresAt")
    execution_status: Literal["reviewed_registry_projection_only"] = Field(
        default="reviewed_registry_projection_only", alias="executionStatus"
    )


def _human_cta(incident: Incident) -> str | None:
    if incident.incident_type is IncidentType.SAFETY_OR_MEDICAL:
        return "call_112_or_119_directly"
    if incident.incident_type is IncidentType.PRIVACY_OR_SECURITY:
        return "contact_scoped_security_or_privacy_owner_now"
    if incident.severity is IncidentSeverity.S3:
        return "contact_responsible_human_now"
    return None


def _summary(incident: Incident) -> IncidentSummaryDTO:
    return IncidentSummaryDTO(
        incidentId=incident.incident_id,
        tenantId=incident.tenant_id,
        storeId=incident.store_id,
        incidentType=incident.incident_type.value,
        severity=incident.severity.value,
        confidence=incident.confidence,
        state=incident.state.value,
        ownerRef=incident.owner_ref,
        commanderRole=incident.commander_role,
        startedAt=incident.started_at,
        nextCheckAt=incident.next_check_at,
        resolvedAt=incident.resolved_at,
        version=incident.version,
        humanFirstRequired=incident.human_first_required,
        runbookStatus=incident.runbook_status,
    )


def _detail(incident: Incident) -> IncidentDTO:
    summary = _summary(incident)
    runbook = incident.runbook
    return IncidentDTO(
        **summary.model_dump(by_alias=True),
        sourceRef=incident.source_ref,
        redactedSummaryRef=incident.redacted_summary_ref,
        facts=tuple(
            IncidentFactDTO(
                factRef=item.fact_ref,
                factCode=item.fact_code,
                valueRef=item.value_ref,
                sourceRef=item.source_ref,
                observedAt=item.observed_at,
                status=item.status.value,
                confidence=item.confidence,
                verifiedBy=item.verified_by,
            )
            for item in incident.facts
        ),
        runbookId=None if runbook is None else runbook.runbook_id,
        runbookVersion=None if runbook is None else runbook.version,
        runbookStepCodes=() if runbook is None else runbook.step_codes,
        runbookBlocker="reviewed_runbook_required" if runbook is None else None,
        stepAttestations=tuple(
            RunbookStepDTO(
                executionRef=item.execution_ref,
                stepCode=item.step_code,
                actorRef=item.actor_ref,
                occurredAt=item.occurred_at,
                evidenceRefs=item.evidence_refs,
            )
            for item in incident.step_attestations
        ),
        closureAttestations=tuple(
            ClosureAttestationDTO(
                attestationRef=item.attestation_ref,
                resolutionCode=item.resolution_code.value,
                actorRef=item.actor_ref,
                occurredAt=item.occurred_at,
                evidenceRefs=item.evidence_refs,
                residualRiskRef=item.residual_risk_ref,
            )
            for item in incident.closure_attestations
        ),
        timeline=tuple(
            IncidentEventDTO(
                eventRef=item.event_ref,
                eventType=item.event_type.value,
                actorRef=item.actor_ref,
                occurredAt=item.occurred_at,
                evidenceRefs=item.evidence_refs,
            )
            for item in incident.events
        ),
        humanFirstCta=_human_cta(incident),
        limitations=(
            "no_safety_medical_legal_or_insurance_determination",
            "no_emergency_service_or_external_contact_execution",
            "no_physical_device_control",
        ),
    )


def _incident_case_projection(incident: Incident) -> FeatureCaseProjection:
    case_severity = {
        IncidentSeverity.S0: CaseSeverity.INFO,
        IncidentSeverity.S1: CaseSeverity.ATTENTION,
        IncidentSeverity.S2: CaseSeverity.URGENT,
        IncidentSeverity.S3: CaseSeverity.CRITICAL,
    }[incident.severity]
    user_attention = (
        UserAttention.IMMEDIATE
        if incident.severity in {IncidentSeverity.S2, IncidentSeverity.S3}
        else UserAttention.DECISION
        if incident.severity is IncidentSeverity.S1
        else UserAttention.DIGEST
    )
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
        severity=case_severity,
        user_attention=user_attention,
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="role:store-manager",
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


class PostgresIncidentService:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory
        self._repo = PostgresIncidentRepository(conn_factory)
        self._case_projector = PostgresFeatureCaseProjector(conn_factory)

    def _scope(
        self,
        identity: ProductIdentity,
        store_id: str,
        *,
        authority: Literal["read", "report", "manage"],
    ) -> GucTenantScope:
        allowed = {"read": _READ_ROLES, "report": _REPORT_ROLES, "manage": _MANAGE_ROLES}[authority]
        if identity.role not in allowed:
            raise PermissionDenied("incident action is outside the role boundary")
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT store_id::text FROM tenant_memberships WHERE tenant_id=%s "
                    "AND user_id=%s AND role=%s AND status='active' FOR SHARE",
                    (identity.tenant_id, identity.actor_id, identity.role),
                )
                memberships = cur.fetchall()
                if not memberships:
                    raise PermissionDenied("active tenant membership is required")
                if identity.role != "hq_admin" and store_id not in {
                    item["store_id"] for item in memberships if item["store_id"] is not None
                }:
                    raise PermissionDenied("store is outside the active membership scope")
                cur.execute(
                    "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, store_id),
                )
                if cur.fetchone() is None:
                    raise PermissionDenied("store is outside the tenant scope")
        return scope

    @staticmethod
    def _expected(incident: Incident, version: int) -> None:
        if incident.version != version:
            raise IncidentConflict("incident version/store conflict")

    def list(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        state_filter: IncidentState | None,
    ) -> IncidentListDTO:
        scope = self._scope(identity, store_id, authority="read")
        return IncidentListDTO(
            items=tuple(
                _summary(item)
                for item in self._repo.list(scope, store_id=store_id, state=state_filter, limit=100)
            )
        )

    def get(self, identity: ProductIdentity, *, store_id: str, incident_id: str) -> IncidentDTO:
        scope = self._scope(identity, store_id, authority="read")
        return _detail(self._repo.load(incident_id, scope, store_id=store_id))

    def intake(self, identity: ProductIdentity, body: IncidentIntakeBody) -> IncidentMutationDTO:
        store_id = str(body.store_id)
        scope = self._scope(identity, store_id, authority="report")
        severity, _ = classify_incident_severity(
            body.incident_type,
            current_danger=body.current_danger,
            major_operational_impact=body.major_operational_impact,
        )
        runbook = self._repo.select_reviewed_runbook(
            scope,
            incident_type=body.incident_type,
            severity=severity,
            at=body.started_at,
        )
        facts = tuple(
            IncidentFact(
                fact_ref=f"fact:{uuid4()}",
                fact_code=item.fact_code,
                value_ref=item.value_ref,
                source_ref=item.source_ref,
                observed_at=item.observed_at,
                status=IncidentFactStatus(item.status),
                confidence=item.confidence,
            )
            for item in body.facts
        )
        proposed = intake_manual_incident(
            incident_id=str(uuid4()),
            tenant_id=identity.tenant_id,
            store_id=store_id,
            incident_type=body.incident_type,
            current_danger=body.current_danger,
            major_operational_impact=body.major_operational_impact,
            declared_by=identity.actor_id,
            source_ref=body.source_ref,
            redacted_summary_ref=body.redacted_summary_ref,
            started_at=body.started_at,
            next_check_at=body.next_check_at,
            facts=facts,
            reported_event_ref=f"event:{uuid4()}",
            runbook=runbook,
        )
        stored = self._repo.create(proposed, scope, store_id=store_id)
        self._case_projector.project(
            _incident_case_projection(stored),
            scope,
            actor_type="product_user",
            actor_ref=identity.actor_id,
        )
        return IncidentMutationDTO(
            item=_detail(stored), deduplicated=stored.incident_id != proposed.incident_id
        )

    def _ingest_signal_set(
        self,
        *,
        tenant_id: str,
        store_id: str,
        scope: GucTenantScope,
        declared_by: str,
        signals: tuple[IncidentSignal, ...],
        now: datetime,
        next_check_minutes: int,
        actor_type: Literal["product_user", "system_worker"],
    ) -> IncidentSignalIntakeDTO:
        """Persist a deterministic correlation result without crossing an effect seam."""

        if any(signal.observed_at > now for signal in signals):
            raise InvalidValue("incident signal observation cannot be in the future")
        correlation = correlate_incident_signals(signals, now=now)
        decision = correlation.decision
        if decision.outcome is not IncidentSignalOutcome.CREATE_REPORTED_INCIDENT:
            return IncidentSignalIntakeDTO(
                outcome=decision.outcome.value,
                reasonCode=decision.reason_code,
                contributingSourceRefs=correlation.contributing_source_refs,
                dedupeKey=correlation.dedupe_key,
                item=None,
            )
        if decision.incident_type is None or correlation.dedupe_key is None:
            raise InvalidValue("incident signal correlation did not bind an incident")
        latest_by_source: dict[str, IncidentSignal] = {}
        for signal in signals:
            if signal.source_ref not in correlation.contributing_source_refs:
                continue
            current = latest_by_source.get(signal.source_ref)
            if current is None or signal.observed_at > current.observed_at:
                latest_by_source[signal.source_ref] = signal
        contributing = tuple(
            latest_by_source[source_ref]
            for source_ref in correlation.contributing_source_refs
        )
        started_at = max(signal.observed_at for signal in contributing)
        major_impact = any(signal.major_operational_impact for signal in contributing)
        severity, _ = classify_incident_severity(
            decision.incident_type,
            current_danger=None,
            major_operational_impact=major_impact,
        )
        runbook = self._repo.select_reviewed_runbook(
            scope,
            incident_type=decision.incident_type,
            severity=severity,
            at=started_at,
        )
        facts = tuple(
            IncidentFact(
                fact_ref=f"fact:{uuid4()}",
                fact_code=f"signal_{signal.kind.value}",
                value_ref=f"signal-state:{signal.kind.value}/{signal.state_code}",
                source_ref=signal.source_ref,
                observed_at=signal.observed_at,
                status=decision.fact_status,
                confidence=signal.confidence,
            )
            for signal in contributing
        )
        proposed = intake_manual_incident(
            incident_id=str(uuid4()),
            tenant_id=tenant_id,
            store_id=store_id,
            incident_type=decision.incident_type,
            current_danger=None,
            major_operational_impact=major_impact,
            declared_by=declared_by,
            source_ref=correlation.dedupe_key,
            redacted_summary_ref=f"redacted:{correlation.dedupe_key}",
            started_at=started_at,
            next_check_at=now + timedelta(minutes=next_check_minutes),
            facts=facts,
            reported_event_ref=f"event:{uuid4()}",
            runbook=runbook,
        )
        stored = self._repo.create(proposed, scope, store_id=store_id)
        self._case_projector.project(
            _incident_case_projection(stored),
            scope,
            actor_type=actor_type,
            actor_ref=declared_by,
        )
        return IncidentSignalIntakeDTO(
            outcome=decision.outcome.value,
            reasonCode=decision.reason_code,
            contributingSourceRefs=correlation.contributing_source_refs,
            dedupeKey=correlation.dedupe_key,
            item=_detail(stored),
            deduplicated=stored.incident_id != proposed.incident_id,
        )

    def ingest_manager_signal_attestations(
        self,
        identity: ProductIdentity,
        body: IncidentSignalIntakeBody,
    ) -> IncidentSignalIntakeDTO:
        """Accept reported human attestations, never trusted runtime telemetry."""

        store_id = str(body.store_id)
        scope = self._scope(identity, store_id, authority="manage")
        now = datetime.now(UTC)
        if any(item.kind is IncidentSignalKind.RUNTIME_CONNECTOR for item in body.signals):
            raise InvalidValue("runtime connector signals are accepted only from the worker")
        if any(not item.human_confirmed for item in body.signals):
            raise InvalidValue("manager signal attestation must be explicitly confirmed")
        signals = tuple(
            IncidentSignal(
                kind=item.kind,
                source_ref=item.source_ref,
                state_code=item.state_code,
                observed_at=item.observed_at,
                stale_after=item.stale_after,
                confidence=item.confidence,
                consecutive_failures=item.consecutive_failures,
                human_confirmed=item.human_confirmed,
                major_operational_impact=item.major_operational_impact,
            )
            for item in body.signals
        )
        return self._ingest_signal_set(
            tenant_id=identity.tenant_id,
            store_id=store_id,
            declared_by=identity.actor_id,
            scope=scope,
            signals=signals,
            now=now,
            next_check_minutes=body.next_check_minutes,
            actor_type="product_user",
        )

    def ingest_trusted_signals(
        self,
        *,
        tenant_id: str,
        store_id: str,
        signals: tuple[IncidentSignal, ...],
        now: datetime,
        next_check_minutes: int = 15,
    ) -> IncidentSignalIntakeDTO:
        """Worker-only seam for signals reconstructed from durable Store OS rows."""

        if not signals:
            raise InvalidValue("trusted incident signal batch cannot be empty")
        scope = GucTenantScope(
            tenant_id,
            actor_id="system:incident-signal-worker",
            actor_role="service",
        )
        return self._ingest_signal_set(
            tenant_id=tenant_id,
            store_id=store_id,
            scope=scope,
            declared_by="system:incident-signal-worker",
            signals=signals,
            now=now,
            next_check_minutes=next_check_minutes,
            actor_type="system_worker",
        )

    def add_fact(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        incident_id: str,
        body: FactBody,
    ) -> IncidentMutationDTO:
        scope = self._scope(identity, store_id, authority="manage")
        incident = self._repo.load(incident_id, scope, store_id=store_id)
        self._expected(incident, body.expected_version)
        desired = add_incident_fact(
            incident,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            fact=IncidentFact(
                fact_ref=f"fact:{uuid4()}",
                fact_code=body.fact_code,
                value_ref=body.value_ref,
                source_ref=body.source_ref,
                observed_at=body.observed_at,
                status=body.status,
                confidence=body.confidence,
                verified_by=(
                    identity.actor_id if body.status is IncidentFactStatus.KNOWN else None
                ),
            ),
            actor_ref=identity.actor_id,
            event_ref=f"event:{uuid4()}",
        )
        return self._stored(desired, incident, scope, store_id)

    def acknowledge(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        incident_id: str,
        body: AcknowledgeBody,
    ) -> IncidentMutationDTO:
        scope = self._scope(identity, store_id, authority="manage")
        incident = self._repo.load(incident_id, scope, store_id=store_id)
        self._expected(incident, body.expected_version)
        desired = acknowledge_incident(
            incident,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            actor_ref=identity.actor_id,
            commander_role=identity.role,
            occurred_at=body.occurred_at,
            next_check_at=body.next_check_at,
            event_ref=f"event:{uuid4()}",
        )
        result = self._stored(desired, incident, scope, store_id)
        self._case_projector.transition(
            _incident_case_projection(desired),
            scope,
            target=CaseLifecycle.ASSESSING,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=body.occurred_at,
        )
        return result

    def complete_step(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        incident_id: str,
        step_code: str,
        body: RunbookStepBody,
    ) -> IncidentMutationDTO:
        scope = self._scope(identity, store_id, authority="manage")
        incident = self._repo.load(incident_id, scope, store_id=store_id)
        self._expected(incident, body.expected_version)
        desired = attest_runbook_step(
            incident,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            attestation=RunbookStepAttestation(
                execution_ref=f"execution:{uuid4()}",
                step_code=step_code,
                actor_ref=identity.actor_id,
                occurred_at=body.occurred_at,
                evidence_refs=body.evidence_refs,
            ),
            event_ref=f"event:{uuid4()}",
            next_check_at=body.next_check_at,
        )
        result = self._stored(desired, incident, scope, store_id)
        self._case_projector.transition(
            _incident_case_projection(desired),
            scope,
            target=CaseLifecycle.EXECUTING,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=body.occurred_at,
            evidence_refs=body.evidence_refs,
        )
        return result

    def attest_closure(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        incident_id: str,
        body: ClosureAttestationBody,
    ) -> IncidentMutationDTO:
        scope = self._scope(identity, store_id, authority="manage")
        incident = self._repo.load(incident_id, scope, store_id=store_id)
        self._expected(incident, body.expected_version)
        attestation = IncidentClosureAttestation(
            attestation_ref=f"attestation:{uuid4()}",
            resolution_code=body.resolution_code,
            actor_ref=identity.actor_id,
            occurred_at=body.occurred_at,
            evidence_refs=body.evidence_refs,
            residual_risk_ref=body.residual_risk_ref,
        )
        desired = close_incident(
            incident,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            attestation=attestation,
            event_ref=f"event:{uuid4()}",
        )
        result = self._stored(desired, incident, scope, store_id)
        self._case_projector.transition(
            _incident_case_projection(desired),
            scope,
            target=CaseLifecycle.RESOLVED,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=body.occurred_at,
            evidence_refs=body.evidence_refs,
            completion_attestation_ref=attestation.attestation_ref,
        )
        return result

    def reopen(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        incident_id: str,
        body: ReopenBody,
    ) -> IncidentMutationDTO:
        scope = self._scope(identity, store_id, authority="manage")
        incident = self._repo.load(incident_id, scope, store_id=store_id)
        self._expected(incident, body.expected_version)
        desired = reopen_incident(
            incident,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            actor_ref=identity.actor_id,
            evidence_ref=body.evidence_ref,
            occurred_at=body.occurred_at,
            next_check_at=body.next_check_at,
            event_ref=f"event:{uuid4()}",
        )
        result = self._stored(desired, incident, scope, store_id)
        self._case_projector.transition(
            _incident_case_projection(desired),
            scope,
            target=CaseLifecycle.ASSESSING,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=body.occurred_at,
            evidence_refs=(body.evidence_ref,),
            reopen_signal="incident_recurred",
        )
        return result

    def take_over(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        incident_id: str,
        body: TakeoverBody,
    ) -> IncidentMutationDTO:
        scope = self._scope(identity, store_id, authority="manage")
        incident = self._repo.load(incident_id, scope, store_id=store_id)
        self._expected(incident, body.expected_version)
        desired = take_over_incident(
            incident,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            actor_ref=identity.actor_id,
            commander_role=identity.role,
            reason_ref=body.reason_ref,
            occurred_at=body.occurred_at,
            next_check_at=body.next_check_at,
            event_ref=f"event:{uuid4()}",
        )
        result = self._stored(desired, incident, scope, store_id)
        self._case_projector.transition(
            _incident_case_projection(desired),
            scope,
            target=CaseLifecycle.NEEDS_TAKEOVER,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=body.occurred_at,
            evidence_refs=(body.reason_ref,),
        )
        return result

    def prepare_contact_preview(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        incident_id: str,
        body: IncidentContactPreviewBody,
    ) -> IncidentContactPreviewDTO:
        scope = self._scope(identity, store_id, authority="manage")
        incident = self._repo.load(incident_id, scope, store_id=store_id)
        self._expected(incident, body.expected_version)
        preview = prepare_incident_contact_preview(
            incident,
            channel=body.channel,
            targets=tuple(
                IncidentContactTarget(
                    role=target.role,
                    subject_ref=target.subject_ref,
                    consent_or_contract_ref=target.consent_or_contract_ref,
                    last_confirmed_at=target.last_confirmed_at,
                )
                for target in body.targets
            ),
            immutable_summary_ref=body.immutable_summary_ref,
            execute_before=body.execute_before,
            now=datetime.now(UTC),
        )
        return IncidentContactPreviewDTO(
            incidentId=preview.incident_id,
            incidentVersion=preview.incident_version,
            channel=preview.channel.value,
            targetRefs=tuple(target.subject_ref for target in preview.targets),
            immutableSummaryRef=preview.immutable_summary_ref,
            executeBefore=preview.execute_before,
            payloadHash=preview.payload_hash,
        )

    def get_runbook(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        runbook_id: str,
        version: int,
    ) -> ReviewedRunbookDTO:
        scope = self._scope(identity, store_id, authority="read")
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM incident_runbook_versions WHERE tenant_id=%s "
                    "AND runbook_id=%s AND version=%s",
                    (identity.tenant_id, runbook_id, version),
                )
                row = cur.fetchone()
        if row is None:
            raise KeyError(runbook_id)
        return ReviewedRunbookDTO(
            runbookId=str(row["runbook_id"]),
            version=int(row["version"]),
            incidentType=str(row["incident_type"]),
            severityMin=int(row["severity_min"]),
            severityMax=int(row["severity_max"]),
            stepCodes=tuple(row["step_codes"]),
            forbiddenActions=tuple(row["forbidden_actions"]),
            reviewSignatureRef=str(row["review_signature_ref"]),
            reviewedBy=str(row["reviewed_by"]),
            effectiveFrom=row["effective_from"],
            expiresAt=row["expires_at"],
        )

    def _stored(
        self,
        desired: Incident,
        current: Incident,
        scope: GucTenantScope,
        store_id: str,
    ) -> IncidentMutationDTO:
        return IncidentMutationDTO(
            item=_detail(
                self._repo.compare_and_set(desired, current.version, scope, store_id=store_id)
            )
        )


def create_incident_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresIncidentService | None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "incident identity verification unavailable",
        )

    def configured() -> PostgresIncidentService:
        if service is None:
            raise HTTPException(status_code=503, detail="incidents_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, (PermissionDenied, CrossTenantAccess)):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, KeyError):
            raise HTTPException(status_code=404, detail="incident_not_found") from exc
        if isinstance(exc, IncidentConflict):
            raise HTTPException(status_code=409, detail="incident_conflict") from exc
        if isinstance(exc, IllegalTransition) and "reviewed_runbook_required" in str(exc):
            raise HTTPException(status_code=409, detail="reviewed_runbook_required") from exc
        if isinstance(exc, (InvalidValue, IllegalTransition)):
            raise HTTPException(status_code=422, detail="invalid_incident_state") from exc
        raise exc

    @router.post(
        "/v1/incidents",
        response_model=IncidentMutationDTO,
        status_code=status.HTTP_201_CREATED,
    )
    def intake(request: Request, body: IncidentIntakeBody) -> IncidentMutationDTO:
        try:
            return configured().intake(identity(request), body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/incidents/manual-signal-attestations",
        response_model=IncidentSignalIntakeDTO,
        status_code=status.HTTP_200_OK,
    )
    def ingest_manager_signal_attestations(
        request: Request,
        body: IncidentSignalIntakeBody,
    ) -> IncidentSignalIntakeDTO:
        try:
            return configured().ingest_manager_signal_attestations(identity(request), body)
        except Exception as exc:
            translate(exc)

    @router.get("/v1/incidents", response_model=IncidentListDTO)
    def list_incidents(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        state_filter: Annotated[IncidentState | None, Query(alias="state")] = None,
    ) -> IncidentListDTO:
        try:
            return configured().list(
                identity(request), store_id=str(store_id), state_filter=state_filter
            )
        except Exception as exc:
            translate(exc)

    @router.get("/v1/incidents/{incident_id}", response_model=IncidentDTO)
    def detail(
        incident_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> IncidentDTO:
        try:
            return configured().get(
                identity(request), store_id=str(store_id), incident_id=str(incident_id)
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/incidents/{incident_id}/facts", response_model=IncidentMutationDTO)
    def add_fact(
        incident_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: FactBody,
    ) -> IncidentMutationDTO:
        try:
            return configured().add_fact(
                identity(request), store_id=str(store_id), incident_id=str(incident_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/incidents/{incident_id}/acknowledge", response_model=IncidentMutationDTO)
    def acknowledge(
        incident_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: AcknowledgeBody,
    ) -> IncidentMutationDTO:
        try:
            return configured().acknowledge(
                identity(request), store_id=str(store_id), incident_id=str(incident_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/incidents/{incident_id}/assign", response_model=IncidentMutationDTO)
    def assign_owner(
        incident_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: AcknowledgeBody,
    ) -> IncidentMutationDTO:
        """Assign the authenticated manager while preserving the acknowledge contract."""

        try:
            return configured().acknowledge(
                identity(request),
                store_id=str(store_id),
                incident_id=str(incident_id),
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/incidents/{incident_id}/steps/{step_code}/complete",
        response_model=IncidentMutationDTO,
    )
    def complete_step(
        incident_id: UUID,
        step_code: str,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: RunbookStepBody,
    ) -> IncidentMutationDTO:
        try:
            return configured().complete_step(
                identity(request),
                store_id=str(store_id),
                incident_id=str(incident_id),
                step_code=step_code,
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/incidents/{incident_id}/manual-attestations",
        response_model=IncidentMutationDTO,
    )
    def attest_closure(
        incident_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: ClosureAttestationBody,
    ) -> IncidentMutationDTO:
        try:
            return configured().attest_closure(
                identity(request), store_id=str(store_id), incident_id=str(incident_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/incidents/{incident_id}/close", response_model=IncidentMutationDTO)
    def close_with_attestation(
        incident_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: ClosureAttestationBody,
    ) -> IncidentMutationDTO:
        try:
            return configured().attest_closure(
                identity(request),
                store_id=str(store_id),
                incident_id=str(incident_id),
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/incidents/{incident_id}/reopen", response_model=IncidentMutationDTO)
    def reopen(
        incident_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: ReopenBody,
    ) -> IncidentMutationDTO:
        try:
            return configured().reopen(
                identity(request), store_id=str(store_id), incident_id=str(incident_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/incidents/{incident_id}/take-over", response_model=IncidentMutationDTO)
    def take_over(
        incident_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: TakeoverBody,
    ) -> IncidentMutationDTO:
        try:
            return configured().take_over(
                identity(request), store_id=str(store_id), incident_id=str(incident_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/incidents/{incident_id}/approval-request",
        response_model=IncidentContactPreviewDTO,
    )
    def prepare_contact_preview(
        incident_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: IncidentContactPreviewBody,
    ) -> IncidentContactPreviewDTO:
        """Freeze an A1 preview; the existing runtime owns approval/outbox creation."""

        try:
            return configured().prepare_contact_preview(
                identity(request),
                store_id=str(store_id),
                incident_id=str(incident_id),
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.get(
        "/v1/runbooks/{runbook_id}/versions/{version}",
        response_model=ReviewedRunbookDTO,
    )
    def reviewed_runbook(
        runbook_id: UUID,
        version: int,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> ReviewedRunbookDTO:
        try:
            return configured().get_runbook(
                identity(request),
                store_id=str(store_id),
                runbook_id=str(runbook_id),
                version=version,
            )
        except Exception as exc:
            translate(exc)

    return router


__all__ = ["IncidentDTO", "PostgresIncidentService", "create_incident_router"]
