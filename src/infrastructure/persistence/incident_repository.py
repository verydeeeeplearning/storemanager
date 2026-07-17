"""Tenant/store-scoped PostgreSQL persistence for bounded F09 incidents."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from src.domain.entities.incident import (
    Incident,
    IncidentClosureAttestation,
    IncidentEvent,
    IncidentEventType,
    IncidentFact,
    IncidentFactStatus,
    IncidentResolutionCode,
    IncidentSeverity,
    IncidentState,
    IncidentType,
    ReviewedRunbookBinding,
    RunbookStepAttestation,
)
from src.domain.errors import CrossTenantAccess

ConnFactory = Callable[[], Connection]


class IncidentConflict(RuntimeError):
    """The expected version, source replay, or append-only history conflicted."""


_INCIDENT_COLUMNS = (
    "incident_id",
    "tenant_id",
    "store_id",
    "incident_type",
    "severity",
    "confidence",
    "state",
    "declared_by",
    "owner_ref",
    "commander_role",
    "source_ref",
    "redacted_summary_ref",
    "started_at",
    "next_check_at",
    "resolved_at",
    "runbook_id",
    "runbook_version",
    "feature_id",
    "capability_id",
    "version",
    "updated_at",
)
_INSERT_INCIDENT = (
    f"INSERT INTO incidents({','.join(_INCIDENT_COLUMNS)}) VALUES "
    f"({','.join('%s' for _ in _INCIDENT_COLUMNS)})"
)
_MUTABLE_COLUMNS = (
    "state",
    "owner_ref",
    "commander_role",
    "next_check_at",
    "resolved_at",
    "version",
    "updated_at",
)
_UPDATE_INCIDENT = (
    "UPDATE incidents SET "
    + ",".join(f"{column}=%s" for column in _MUTABLE_COLUMNS)
    + " WHERE tenant_id=%s AND store_id=%s AND incident_id=%s AND version=%s "
    "RETURNING incident_id"
)
_SEVERITY_RANK = {
    IncidentSeverity.S0: 0,
    IncidentSeverity.S1: 1,
    IncidentSeverity.S2: 2,
    IncidentSeverity.S3: 3,
}


def _incident_values(incident: Incident) -> dict[str, Any]:
    runbook = incident.runbook
    return {
        "incident_id": incident.incident_id,
        "tenant_id": incident.tenant_id,
        "store_id": incident.store_id,
        "incident_type": incident.incident_type.value,
        "severity": incident.severity.value,
        "confidence": incident.confidence,
        "state": incident.state.value,
        "declared_by": incident.declared_by,
        "owner_ref": incident.owner_ref,
        "commander_role": incident.commander_role,
        "source_ref": incident.source_ref,
        "redacted_summary_ref": incident.redacted_summary_ref,
        "started_at": incident.started_at,
        "next_check_at": incident.next_check_at,
        "resolved_at": incident.resolved_at,
        "runbook_id": None if runbook is None else runbook.runbook_id,
        "runbook_version": None if runbook is None else runbook.version,
        "feature_id": incident.feature_id,
        "capability_id": incident.capability_id,
        "version": incident.version,
        "updated_at": incident.updated_at,
    }


def _is_prefix(current: tuple[Any, ...], desired: tuple[Any, ...]) -> bool:
    return len(desired) >= len(current) and desired[: len(current)] == current


class PostgresIncidentRepository:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    @staticmethod
    def _assert_scope(incident: Incident, scope: Any, store_id: str) -> None:
        if incident.tenant_id != scope.tenant_id or incident.store_id != store_id:
            raise CrossTenantAccess("incident tenant/store scope mismatch")

    @staticmethod
    def _insert_children(
        cur: Any,
        incident: Incident,
        *,
        facts: tuple[IncidentFact, ...],
        steps: tuple[RunbookStepAttestation, ...],
        closures: tuple[IncidentClosureAttestation, ...],
        events: tuple[IncidentEvent, ...],
        first_event_version: int,
    ) -> None:
        prefix = (incident.tenant_id, incident.store_id, incident.incident_id)
        for fact in facts:
            cur.execute(
                "INSERT INTO incident_facts(tenant_id,store_id,incident_id,fact_ref,"
                "fact_code,value_ref,source_ref,observed_at,status,confidence,verified_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    *prefix,
                    fact.fact_ref,
                    fact.fact_code,
                    fact.value_ref,
                    fact.source_ref,
                    fact.observed_at,
                    fact.status.value,
                    fact.confidence,
                    fact.verified_by,
                ),
            )
        for step in steps:
            cur.execute(
                "INSERT INTO incident_step_attestations(tenant_id,store_id,incident_id,"
                "execution_ref,incident_version,step_code,actor_ref,occurred_at,evidence_refs,"
                "manual,external_effect_performed) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,false)",
                (
                    *prefix,
                    step.execution_ref,
                    incident.version,
                    step.step_code,
                    step.actor_ref,
                    step.occurred_at,
                    list(step.evidence_refs),
                    step.manual,
                ),
            )
        for closure in closures:
            cur.execute(
                "INSERT INTO incident_closure_attestations(tenant_id,store_id,incident_id,"
                "attestation_ref,incident_version,resolution_code,actor_ref,occurred_at,"
                "evidence_refs,residual_risk_ref,external_effect_performed) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,false)",
                (
                    *prefix,
                    closure.attestation_ref,
                    incident.version,
                    closure.resolution_code.value,
                    closure.actor_ref,
                    closure.occurred_at,
                    list(closure.evidence_refs),
                    closure.residual_risk_ref,
                ),
            )
        for offset, event in enumerate(events):
            cur.execute(
                "INSERT INTO incident_events(tenant_id,store_id,incident_id,event_ref,"
                "incident_version,event_type,actor_ref,occurred_at,evidence_refs,"
                "external_effect_performed) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,false)",
                (
                    *prefix,
                    event.event_ref,
                    first_event_version + offset,
                    event.event_type.value,
                    event.actor_ref,
                    event.occurred_at,
                    list(event.evidence_refs),
                ),
            )

    @staticmethod
    def _load_cur(cur: Any, incident_id: str, tenant_id: str, store_id: str) -> Incident:
        key = (tenant_id, store_id, incident_id)
        cur.execute(
            "SELECT * FROM incidents WHERE tenant_id=%s AND store_id=%s AND incident_id=%s",
            key,
        )
        row = cur.fetchone()
        if row is None:
            raise KeyError(incident_id)
        cur.execute(
            "SELECT * FROM incident_facts WHERE tenant_id=%s AND store_id=%s AND incident_id=%s "
            "ORDER BY observed_at,fact_ref",
            key,
        )
        facts = tuple(
            IncidentFact(
                fact_ref=item["fact_ref"],
                fact_code=item["fact_code"],
                value_ref=item["value_ref"],
                source_ref=item["source_ref"],
                observed_at=item["observed_at"],
                status=IncidentFactStatus(item["status"]),
                confidence=item["confidence"],
                verified_by=item["verified_by"],
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT * FROM incident_step_attestations WHERE tenant_id=%s AND store_id=%s "
            "AND incident_id=%s ORDER BY incident_version,execution_ref",
            key,
        )
        steps = tuple(
            RunbookStepAttestation(
                execution_ref=item["execution_ref"],
                step_code=item["step_code"],
                actor_ref=item["actor_ref"],
                occurred_at=item["occurred_at"],
                evidence_refs=tuple(item["evidence_refs"]),
                manual=item["manual"],
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT * FROM incident_closure_attestations WHERE tenant_id=%s AND store_id=%s "
            "AND incident_id=%s ORDER BY incident_version,attestation_ref",
            key,
        )
        closures = tuple(
            IncidentClosureAttestation(
                attestation_ref=item["attestation_ref"],
                resolution_code=IncidentResolutionCode(item["resolution_code"]),
                actor_ref=item["actor_ref"],
                occurred_at=item["occurred_at"],
                evidence_refs=tuple(item["evidence_refs"]),
                residual_risk_ref=item["residual_risk_ref"],
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT * FROM incident_events WHERE tenant_id=%s AND store_id=%s AND incident_id=%s "
            "ORDER BY incident_version",
            key,
        )
        events = tuple(
            IncidentEvent(
                event_ref=item["event_ref"],
                event_type=IncidentEventType(item["event_type"]),
                actor_ref=item["actor_ref"],
                occurred_at=item["occurred_at"],
                evidence_refs=tuple(item["evidence_refs"]),
            )
            for item in cur.fetchall()
        )
        runbook = None
        if row["runbook_id"] is not None:
            cur.execute(
                "SELECT review_signature_ref,step_codes FROM incident_runbook_versions "
                "WHERE tenant_id=%s AND runbook_id=%s AND version=%s",
                (tenant_id, row["runbook_id"], row["runbook_version"]),
            )
            runbook_row = cur.fetchone()
            if runbook_row is None:
                raise IncidentConflict("frozen reviewed runbook is unavailable")
            runbook = ReviewedRunbookBinding(
                runbook_id=str(row["runbook_id"]),
                version=row["runbook_version"],
                review_signature_ref=runbook_row["review_signature_ref"],
                step_codes=tuple(runbook_row["step_codes"]),
            )
        return Incident(
            incident_id=str(row["incident_id"]),
            tenant_id=str(row["tenant_id"]),
            store_id=str(row["store_id"]),
            incident_type=IncidentType(row["incident_type"]),
            severity=IncidentSeverity(row["severity"]),
            confidence=row["confidence"],
            state=IncidentState(row["state"]),
            declared_by=row["declared_by"],
            owner_ref=row["owner_ref"],
            commander_role=row["commander_role"],
            source_ref=row["source_ref"],
            redacted_summary_ref=row["redacted_summary_ref"],
            started_at=row["started_at"],
            next_check_at=row["next_check_at"],
            resolved_at=row["resolved_at"],
            runbook=runbook,
            facts=facts,
            step_attestations=steps,
            closure_attestations=closures,
            events=events,
            feature_id=row["feature_id"],
            capability_id=row["capability_id"],
            version=row["version"],
            updated_at=row["updated_at"],
        )

    def select_reviewed_runbook(
        self,
        scope: Any,
        *,
        incident_type: IncidentType,
        severity: IncidentSeverity,
        at: datetime,
    ) -> ReviewedRunbookBinding | None:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT runbook_id::text,version,review_signature_ref,step_codes "
                    "FROM incident_runbook_versions WHERE tenant_id=%s AND incident_type=%s "
                    "AND severity_min<=%s AND severity_max>=%s AND effective_from<=%s "
                    "AND expires_at>%s ORDER BY version DESC,runbook_id LIMIT 1",
                    (
                        scope.tenant_id,
                        incident_type.value,
                        _SEVERITY_RANK[severity],
                        _SEVERITY_RANK[severity],
                        at,
                        at,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                return ReviewedRunbookBinding(
                    row["runbook_id"],
                    row["version"],
                    row["review_signature_ref"],
                    tuple(row["step_codes"]),
                )

    def load(self, incident_id: str, scope: Any, *, store_id: str) -> Incident:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self._load_cur(cur, incident_id, scope.tenant_id, store_id)

    def list(
        self,
        scope: Any,
        *,
        store_id: str,
        state: IncidentState | None = None,
        limit: int = 100,
    ) -> tuple[Incident, ...]:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT incident_id::text FROM incidents WHERE tenant_id=%s AND store_id=%s "
                    "AND (%s::text IS NULL OR state=%s) "
                    "ORDER BY (state='resolved'),severity DESC,next_check_at,incident_id LIMIT %s",
                    (
                        scope.tenant_id,
                        store_id,
                        state.value if state else None,
                        state.value if state else None,
                        limit,
                    ),
                )
                ids = [item["incident_id"] for item in cur.fetchall()]
                return tuple(
                    self._load_cur(cur, incident_id, scope.tenant_id, store_id)
                    for incident_id in ids
                )

    def create(self, incident: Incident, scope: Any, *, store_id: str) -> Incident:
        self._assert_scope(incident, scope, store_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT incident_id::text FROM incidents WHERE tenant_id=%s "
                        "AND store_id=%s AND source_ref=%s",
                        (scope.tenant_id, store_id, incident.source_ref),
                    )
                    existing = cur.fetchone()
                    if existing is not None:
                        stored = self._load_cur(
                            cur, existing["incident_id"], scope.tenant_id, store_id
                        )
                        if (
                            stored.incident_type is not incident.incident_type
                            or stored.redacted_summary_ref != incident.redacted_summary_ref
                        ):
                            raise IncidentConflict("source replay changed incident binding")
                        return stored
                    values = _incident_values(incident)
                    cur.execute(
                        _INSERT_INCIDENT,
                        tuple(values[column] for column in _INCIDENT_COLUMNS),
                    )
                    self._insert_children(
                        cur,
                        incident,
                        facts=incident.facts,
                        steps=incident.step_attestations,
                        closures=incident.closure_attestations,
                        events=incident.events,
                        first_event_version=1,
                    )
                    return incident
        except UniqueViolation as exc:
            raise IncidentConflict("incident identity or source already exists") from exc

    def compare_and_set(
        self,
        desired: Incident,
        expected_version: int,
        scope: Any,
        *,
        store_id: str,
    ) -> Incident:
        self._assert_scope(desired, scope, store_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT version FROM incidents WHERE tenant_id=%s AND store_id=%s "
                        "AND incident_id=%s FOR UPDATE",
                        (scope.tenant_id, store_id, desired.incident_id),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise KeyError(desired.incident_id)
                    if row["version"] != expected_version:
                        raise IncidentConflict("incident version/store conflict")
                    current = self._load_cur(cur, desired.incident_id, scope.tenant_id, store_id)
                    histories = (
                        (current.facts, desired.facts),
                        (current.step_attestations, desired.step_attestations),
                        (current.closure_attestations, desired.closure_attestations),
                        (current.events, desired.events),
                    )
                    if any(not _is_prefix(old, new) for old, new in histories):
                        raise IncidentConflict("incident history is append-only")
                    self._insert_children(
                        cur,
                        desired,
                        facts=desired.facts[len(current.facts) :],
                        steps=desired.step_attestations[len(current.step_attestations) :],
                        closures=desired.closure_attestations[len(current.closure_attestations) :],
                        events=desired.events[len(current.events) :],
                        first_event_version=len(current.events) + 1,
                    )
                    values = _incident_values(desired)
                    cur.execute(
                        _UPDATE_INCIDENT,
                        tuple(values[column] for column in _MUTABLE_COLUMNS)
                        + (scope.tenant_id, store_id, desired.incident_id, expected_version),
                    )
                    if cur.fetchone() is None:
                        raise IncidentConflict("incident version/store conflict")
                    return desired
        except UniqueViolation as exc:
            raise IncidentConflict("incident history already exists") from exc


__all__ = ["IncidentConflict", "PostgresIncidentRepository"]
