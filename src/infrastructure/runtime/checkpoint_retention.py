"""Bounded retention for terminal LangGraph checkpoint threads."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger(__name__)

_TERMINAL_STATUS_VALUES = tuple(sorted(status.value for status in TERMINAL_STATES))


@dataclass(frozen=True)
class CheckpointRetentionReport:
    """Non-sensitive sweep evidence returned to the scheduler."""

    deleted_threads: int
    backlog_may_remain: bool


class PostgresCheckpointSweeper:
    """Delete old checkpoints only after the owning run is durably terminal.

    Candidate discovery uses the tenant-scoped application connection.  Deletion
    uses a separately tenant-bound ``PostgresSaver`` so the existing checkpoint
    RLS policy remains the final authorization boundary.

    Autonomous manager checkpoints also expire at their frozen private input's
    deadline. The source/run/output ledgers remain intact: accepted work and
    idempotent results have independent lifetimes (manager SPEC sections 2, 7.6).
    """

    def __init__(
        self,
        conn_factory: Callable[[], Any],
        checkpointer_factory: Callable[[str], Any],
        *,
        retention_days: int = 30,
        batch_size: int = 100,
    ) -> None:
        if type(retention_days) is not int or not 1 <= retention_days <= 3650:
            raise ValueError("retention_days must be an integer between 1 and 3650")
        if type(batch_size) is not int or not 1 <= batch_size <= 1000:
            raise ValueError("batch_size must be an integer between 1 and 1000")
        self._connect = conn_factory
        self._checkpointer_factory = checkpointer_factory
        self._retention_days = retention_days
        self._batch_size = batch_size

    def sweep(
        self,
        tenant_id: str,
        *,
        now: datetime | None = None,
    ) -> CheckpointRetentionReport:
        """Prune one bounded tenant batch; any failure is propagated for alerting."""
        tenant = _canonical_uuid(tenant_id, "tenant_id")
        observed_at = now or datetime.now(UTC)
        if observed_at.tzinfo is None or observed_at.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        cutoff = observed_at - timedelta(days=self._retention_days)

        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant).apply(conn)
            rows = conn.execute(
                """
                SELECT runs.run_id::text AS run_id
                FROM graph_runs AS runs
                WHERE runs.status = ANY(%s)
                  AND runs.lease_owner IS NULL
                  AND runs.lease_expires_at IS NULL
                  AND (
                    runs.updated_at < %s
                    OR CASE
                      WHEN runs.capability = 'mgr01'
                        AND runs.runtime_identity->'authority_context'->>'manager_stage' = 'agent'
                      THEN coalesce(
                        nullif(
                          runs.runtime_identity->'authority_context'
                            ->>'manager_input_expires_at', ''
                        ),
                        'missing-manager-source-expiry'
                      )::timestamptz <= clock_timestamp()
                      ELSE false
                    END
                  )
                  AND (
                    EXISTS (
                      SELECT 1 FROM checkpoints AS cp
                      WHERE cp.thread_id = runs.tenant_id::text || ':' || runs.run_id::text
                    )
                    OR EXISTS (
                      SELECT 1 FROM checkpoint_writes AS writes
                      WHERE writes.thread_id = runs.tenant_id::text || ':' || runs.run_id::text
                    )
                    OR EXISTS (
                      SELECT 1 FROM checkpoint_blobs AS blobs
                      WHERE blobs.thread_id = runs.tenant_id::text || ':' || runs.run_id::text
                    )
                  )
                ORDER BY runs.updated_at, runs.run_id
                FOR UPDATE OF runs SKIP LOCKED
                LIMIT %s
                """,
                (list(_TERMINAL_STATUS_VALUES), cutoff, self._batch_size),
            ).fetchall()

            deleted = 0
            if rows:
                checkpointer = self._checkpointer_factory(tenant)
                try:
                    for row in rows:
                        raw_run_id = row["run_id"] if isinstance(row, Mapping) else row[0]
                        run_id = _canonical_uuid(str(raw_run_id), "run_id")
                        checkpointer.delete_thread(f"{tenant}:{run_id}")
                        deleted += 1
                finally:
                    _close_checkpointer(checkpointer)

        report = CheckpointRetentionReport(
            deleted_threads=deleted,
            backlog_may_remain=len(rows) == self._batch_size,
        )
        _log.info(
            "checkpoint retention sweep completed tenant=%s deleted=%d backlog_may_remain=%s",
            tenant,
            report.deleted_threads,
            report.backlog_may_remain,
        )
        return report


def _canonical_uuid(value: str, field: str) -> str:
    try:
        parsed = uuid.UUID(value)
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"{field} must be a UUID") from exc
    canonical = str(parsed)
    if value != canonical:
        raise ValueError(f"{field} must be a canonical UUID")
    return canonical


def _close_checkpointer(checkpointer: Any) -> None:
    close = getattr(checkpointer, "close", None)
    if callable(close):
        close()
        return
    conn = getattr(checkpointer, "conn", None)
    if conn is not None and not getattr(conn, "closed", False):
        conn.close()
