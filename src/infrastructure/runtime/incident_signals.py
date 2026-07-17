"""Trusted F09 signal reconstruction from durable Store OS state.

The worker never accepts telemetry fields from an HTTP caller.  It derives the
minimum PLAN_40 F09-P3 sources from rows already protected by tenant RLS and
hands only opaque references to the deterministic correlation policy.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.services.incident_signal import IncidentSignal, IncidentSignalKind
from src.infrastructure.api.incidents import PostgresIncidentService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]


@dataclass(frozen=True)
class IncidentSignalWorkerReport:
    scanned: int
    created: int
    deduplicated: int
    observed: int


class PostgresIncidentSignalWorker:
    """Rebuild recent hard signals and idempotently project reported incidents."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        service: PostgresIncidentService | None = None,
        freshness: timedelta = timedelta(hours=24),
        limit: int = 100,
    ) -> None:
        if freshness <= timedelta(0) or freshness > timedelta(days=7):
            raise ValueError("incident signal freshness must be within seven days")
        if not 1 <= limit <= 500:
            raise ValueError("incident signal limit must be between one and five hundred")
        self._connect = conn_factory
        self._service = service or PostgresIncidentService(conn_factory)
        self._freshness = freshness
        self._limit = limit

    def _load(self, tenant_id: str, *, now: datetime) -> tuple[dict[str, Any], ...]:
        threshold = now - self._freshness
        scope = GucTenantScope(
            tenant_id,
            actor_id="system:incident-signal-worker",
            actor_role="service",
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT source.kind,source.store_id::text,source.source_id::text,"
                    "source.observed_at,source.failure_count FROM ("
                    "SELECT 'attendance'::text AS kind,c.store_id,c.id AS source_id,"
                    "latest.created_at AS observed_at,0::integer AS failure_count "
                    "FROM attendance_corrections c JOIN LATERAL ("
                    "SELECT e.resulting_state,e.created_at FROM attendance_correction_events e "
                    "WHERE e.tenant_id=c.tenant_id AND e.correction_id=c.id "
                    "ORDER BY e.sequence DESC LIMIT 1"
                    ") latest ON true WHERE c.tenant_id=%s "
                    "AND latest.resulting_state='approved' "
                    "AND c.proposed_change->>'status'='confirmed_absence' "
                    "AND latest.created_at>=%s "
                    "UNION ALL "
                    "SELECT 'runtime_connector'::text,gr.store_id,o.id,o.created_at,o.attempts "
                    "FROM outbox o JOIN graph_runs gr ON gr.tenant_id=o.tenant_id "
                    "AND gr.run_id=o.run_id WHERE o.tenant_id=%s AND gr.store_id IS NOT NULL "
                    "AND o.status='dead_letter' AND o.attempts>=3 AND o.created_at>=%s"
                    ") source ORDER BY source.observed_at,source.source_id LIMIT %s",
                    (tenant_id, threshold, tenant_id, threshold, self._limit),
                )
                return tuple(cur.fetchall())

    def ingest_tenant(
        self,
        tenant_id: str,
        *,
        now: datetime | None = None,
    ) -> IncidentSignalWorkerReport:
        at = now or datetime.now(UTC)
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("incident signal worker now must be timezone-aware")
        rows = self._load(tenant_id, now=at)
        created = 0
        deduplicated = 0
        observed = 0
        for row in rows:
            kind = IncidentSignalKind(row["kind"])
            source_prefix = (
                "attendance-correction"
                if kind is IncidentSignalKind.ATTENDANCE
                else "outbox"
            )
            signal = IncidentSignal(
                kind=kind,
                source_ref=f"{source_prefix}:{row['source_id']}",
                state_code=(
                    "confirmed_absence"
                    if kind is IncidentSignalKind.ATTENDANCE
                    else "failed"
                ),
                observed_at=row["observed_at"],
                stale_after=row["observed_at"] + self._freshness,
                confidence=1.0,
                consecutive_failures=int(row["failure_count"]),
                human_confirmed=kind is IncidentSignalKind.ATTENDANCE,
            )
            result = self._service.ingest_trusted_signals(
                tenant_id=tenant_id,
                store_id=row["store_id"],
                signals=(signal,),
                now=at,
            )
            if result.item is None:
                observed += 1
            elif result.deduplicated:
                deduplicated += 1
            else:
                created += 1
        return IncidentSignalWorkerReport(
            scanned=len(rows),
            created=created,
            deduplicated=deduplicated,
            observed=observed,
        )


__all__ = ["IncidentSignalWorkerReport", "PostgresIncidentSignalWorker"]
