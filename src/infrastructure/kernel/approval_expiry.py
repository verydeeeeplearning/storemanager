"""Bounded tenant-scoped expiry and recovery of durable HITL approvals."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.interfaces.ports import (
    HITL_APPROVAL_TIMEOUT_KEY,
    MAX_HITL_APPROVAL_TIMEOUT_MS,
    MIN_HITL_APPROVAL_TIMEOUT_MS,
)
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]
_ORPHAN_GRACE = timedelta(minutes=1)


@dataclass(frozen=True)
class ApprovalExpiryReport:
    timed_out_runs: int
    invalid_policy_runs: int = 0
    backlog_may_remain: bool = False
    orphan_requeued_runs: int = 0


class PostgresApprovalExpirySweeper:
    """Expire pending approvals and recover bounded zero-approval waiting runs.

    Each category has its own batch bound, so an expiry backlog cannot starve
    orphan recovery. Requeueing supplies no approval decision or external effect.
    """

    def __init__(self, conn_factory: ConnFactory, *, batch_size: int = 100) -> None:
        if type(batch_size) is not int or not 1 <= batch_size <= 1000:
            raise ValueError("batch_size must be an integer between one and 1000")
        self._connect = conn_factory
        self._batch_size = batch_size

    def sweep(
        self,
        tenant_id: str,
        *,
        now: datetime | None = None,
    ) -> ApprovalExpiryReport:
        effective_now = now or datetime.now(UTC)
        if effective_now.tzinfo is None or effective_now.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        scope = GucTenantScope(tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT approval.id,approval.run_id,"
                    "(approval.execute_before IS NOT NULL "
                    "AND approval.execute_before <= %s) AS execution_deadline_expired,"
                    f"CASE WHEN run.snapshot_schema_version={ACTIVE_SNAPSHOT_SCHEMA_VERSION} "
                    "AND frozen.timeout_ms BETWEEN %s AND %s "
                    "THEN true ELSE false END AS timeout_valid "
                    "FROM approval_requests AS approval "
                    "JOIN graph_runs AS run ON run.tenant_id=approval.tenant_id "
                    "AND run.run_id=approval.run_id "
                    "CROSS JOIN LATERAL (SELECT CASE WHEN "
                    "jsonb_typeof(run.policy_snapshot->'approval_thresholds'->%s) "
                    "= 'string' AND "
                    "run.policy_snapshot->'approval_thresholds'->>%s "
                    "~ '^[1-9][0-9]{0,10}$' THEN "
                    "(run.policy_snapshot->'approval_thresholds'->>%s)::bigint "
                    "ELSE NULL END AS timeout_ms) AS frozen "
                    "WHERE approval.status='pending' "
                    "AND approval.target_kind<>'soft_memory' "
                    "AND run.status='waiting_approval' "
                    "AND ((approval.execute_before IS NOT NULL "
                    "AND approval.execute_before <= %s) OR CASE WHEN "
                    f"run.snapshot_schema_version={ACTIVE_SNAPSHOT_SCHEMA_VERSION} "
                    "AND frozen.timeout_ms BETWEEN %s AND %s "
                    "THEN approval.created_at + "
                    "(frozen.timeout_ms * interval '1 millisecond') <= %s "
                    "ELSE true END) "
                    "ORDER BY approval.created_at,approval.id LIMIT %s "
                    "FOR UPDATE OF approval SKIP LOCKED",
                    (
                        effective_now,
                        MIN_HITL_APPROVAL_TIMEOUT_MS,
                        MAX_HITL_APPROVAL_TIMEOUT_MS,
                        HITL_APPROVAL_TIMEOUT_KEY,
                        HITL_APPROVAL_TIMEOUT_KEY,
                        HITL_APPROVAL_TIMEOUT_KEY,
                        effective_now,
                        MIN_HITL_APPROVAL_TIMEOUT_MS,
                        MAX_HITL_APPROVAL_TIMEOUT_MS,
                        effective_now,
                        self._batch_size,
                    ),
                )
                candidates = list(cur.fetchall())
                timed_out = 0
                invalid_policy = 0
                for candidate in candidates:
                    timeout_valid = bool(candidate["timeout_valid"])
                    execution_expired = bool(candidate["execution_deadline_expired"])
                    timed_out_candidate = timeout_valid or execution_expired
                    terminal_status = "timed_out" if timed_out_candidate else "failed"
                    termination_reason = (
                        "timed_out" if timed_out_candidate else "version_unavailable"
                    )
                    cur.execute(
                        "SELECT status FROM graph_runs WHERE run_id=%s FOR UPDATE",
                        (candidate["run_id"],),
                    )
                    run = cur.fetchone()
                    if run is None or run["status"] != "waiting_approval":
                        continue
                    cur.execute(
                        "UPDATE approval_requests SET status='expired',decided_at=%s,"
                        "decided_by=NULL WHERE id=%s AND status='pending'",
                        (effective_now, candidate["id"]),
                    )
                    if cur.rowcount != 1:
                        raise RuntimeError("approval expiry lost its CAS race")
                    cur.execute(
                        "UPDATE graph_runs SET status=%s,termination_reason=%s,"
                        "lease_owner=NULL,lease_expires_at=NULL,"
                        "run_version=run_version+1,updated_at=%s "
                        "WHERE run_id=%s AND status='waiting_approval'",
                        (
                            terminal_status,
                            termination_reason,
                            effective_now,
                            candidate["run_id"],
                        ),
                    )
                    if cur.rowcount != 1:
                        raise RuntimeError("approval expiry requires a waiting_approval run")
                    cur.execute(
                        "INSERT INTO graph_checkpoints(tenant_id,run_id,event_name,payload_ref) "
                        "VALUES (%s,%s,%s,NULL)",
                        (
                            tenant_id,
                            candidate["run_id"],
                            (
                                "approval.execution_expired"
                                if execution_expired
                                else "approval.timed_out"
                                if timeout_valid
                                else "approval.version_unavailable"
                            ),
                        ),
                    )
                    timed_out += int(timed_out_candidate)
                    invalid_policy += int(not timed_out_candidate)
                recovered, unavailable, orphan_candidates = self._recover_orphans(
                    cur, tenant_id, effective_now
                )
                invalid_policy += unavailable
        return ApprovalExpiryReport(
            timed_out_runs=timed_out,
            invalid_policy_runs=invalid_policy,
            backlog_may_remain=(
                len(candidates) == self._batch_size or orphan_candidates == self._batch_size
            ),
            orphan_requeued_runs=recovered,
        )

    def _recover_orphans(self, cur: Any, tenant_id: str, now: datetime) -> tuple[int, int, int]:
        """Repair only old waiting runs without any durable approval row.

        WAITING_APPROVAL -> RESUMING is an existing queue transition. Here it
        grants a new staging attempt, never an approval: AgentGraphDriver must
        retain the interrupt until a real decision exists and must not seed a
        missing recovery checkpoint. The run lock fences stale workers and
        conflicts with approval INSERT's parent-row foreign-key lock.

        Lease validity uses the database clock, as claim/renew do. The caller's
        expiry clock must not invalidate a worker's still-live database lease.
        """
        cur.execute(
            "SELECT run.run_id,run.run_version,run.snapshot_schema_version "
            "FROM graph_runs AS run "
            "WHERE run.tenant_id=%s AND run.status='waiting_approval' "
            "AND run.execution_mode='live' AND run.stop_requested_at IS NULL "
            "AND run.updated_at <= %s "
            "AND ((run.lease_owner IS NULL AND run.lease_expires_at IS NULL) "
            "OR run.lease_expires_at <= now()) "
            "AND NOT EXISTS (SELECT 1 FROM approval_requests AS approval "
            "WHERE approval.tenant_id=run.tenant_id AND approval.run_id=run.run_id) "
            "ORDER BY run.updated_at,run.run_id LIMIT %s FOR UPDATE OF run SKIP LOCKED",
            (tenant_id, now - _ORPHAN_GRACE, self._batch_size),
        )
        candidates = list(cur.fetchall())
        recovered = 0
        unavailable = 0
        for candidate in candidates:
            resumable = candidate["snapshot_schema_version"] == ACTIVE_SNAPSHOT_SCHEMA_VERSION
            # Historical snapshot versions are terminalization-only; do not
            # upgrade or backfill authority merely to recover an approval.
            status = "resuming" if resumable else "failed"
            reason = None if resumable else "version_unavailable"
            cur.execute(
                "UPDATE graph_runs AS run SET status=%s,termination_reason=%s,"
                "lease_owner=NULL,lease_expires_at=NULL,run_version=run_version+1,updated_at=%s "
                "WHERE run.tenant_id=%s AND run.run_id=%s AND run.run_version=%s "
                "AND run.status='waiting_approval' AND run.execution_mode='live' "
                "AND run.stop_requested_at IS NULL "
                "AND ((run.lease_owner IS NULL AND run.lease_expires_at IS NULL) "
                "OR run.lease_expires_at <= now()) "
                "AND NOT EXISTS (SELECT 1 FROM approval_requests AS approval "
                "WHERE approval.tenant_id=run.tenant_id AND approval.run_id=run.run_id)",
                (
                    status,
                    reason,
                    now,
                    tenant_id,
                    candidate["run_id"],
                    candidate["run_version"],
                ),
            )
            if cur.rowcount != 1:
                continue
            cur.execute(
                "INSERT INTO graph_checkpoints(tenant_id,run_id,event_name,payload_ref) "
                "VALUES (%s,%s,%s,NULL)",
                (
                    tenant_id,
                    candidate["run_id"],
                    "approval.orphan_requeued"
                    if resumable
                    else "approval.orphan_version_unavailable",
                ),
            )
            recovered += int(resumable)
            unavailable += int(not resumable)
        return recovered, unavailable, len(candidates)
