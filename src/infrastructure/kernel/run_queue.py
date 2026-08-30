"""DB-as-queue RunQueue — graph_runs lease 기반 claim (PLAN_34 §3.3 · IMPL_TRAJECTORY A1).

Redis/SQS 없이 Postgres만으로 자율 루프 큐를 구현한다(D34-3). `lease_owner`/`lease_expires_at`로
가시성 타임아웃을, `FOR UPDATE SKIP LOCKED`로 동시 워커 이중 claim 0을 보장한다. claim 대상은
비-terminal이며 사람 게이트(waiting_approval)·종료중(cancelling)이 아닌 run이다. TenantScope로
RLS를 강제(테넌트 워커) — 전역 워커는 service-role 경로로 주입한다(composition).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.interfaces.ports import TerminationReason
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.domain.value_objects.run_state import TERMINAL_STATES, RunStatus

ConnFactory = Callable[[], Connection]

# tick이 claim 가능한 status — 비terminal ∧ 사람 게이트(승인 대기)·종료중 제외.
_NON_CLAIMABLE = TERMINAL_STATES | {RunStatus.WAITING_APPROVAL, RunStatus.CANCELLING}
CLAIMABLE_STATES: tuple[str, ...] = tuple(s.value for s in RunStatus if s not in _NON_CLAIMABLE)

# 종료 reason → terminal status (F-D-4). 동명 terminal status가 있으면 그것으로, 없으면 COMPLETED.
# budget_exhausted/policy_drift/거부 run이 status=completed로 뭉쳐 거짓 completed가 되지 않게 한다.
_DEFAULT_LEASE_SECONDS = 600


def _validate_lease_seconds(value: int) -> int:
    if type(value) is not int or not 30 <= value <= 3600:
        raise ValueError("lease_seconds must be an integer between 30 and 3600")
    return value


_TERMINAL_STATUS_BY_REASON: dict[str, str] = {
    RunStatus.BUDGET_EXHAUSTED.value: RunStatus.BUDGET_EXHAUSTED.value,
    RunStatus.APPROVAL_REJECTED.value: RunStatus.APPROVAL_REJECTED.value,
    RunStatus.POLICY_DENIED.value: RunStatus.POLICY_DENIED.value,
    RunStatus.MODEL_BLOCKED.value: RunStatus.MODEL_BLOCKED.value,
    RunStatus.POLICY_DRIFT.value: RunStatus.POLICY_DRIFT.value,
    RunStatus.TIMED_OUT.value: RunStatus.TIMED_OUT.value,
    RunStatus.FAILED.value: RunStatus.FAILED.value,
    RunStatus.CANCELLED.value: RunStatus.CANCELLED.value,
    TerminationReason.VERSION_UNAVAILABLE.value: RunStatus.FAILED.value,
}


@dataclass(frozen=True)
class ClaimedRun:
    """claim된 run 핸들 — driver가 구동할 최소 식별/버전."""

    run_id: str
    run_version: int
    status: str
    lease_owner: str = ""


class PostgresRunQueue:
    """RunQueue — graph_runs lease로 claim. conn_factory는 app role(또는 service-role) 커넥션."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        lease_seconds: int = _DEFAULT_LEASE_SECONDS,
    ) -> None:
        self._connect = conn_factory
        self._lease_seconds = _validate_lease_seconds(lease_seconds)

    def claim_due(
        self,
        worker_id: str,
        scope: Any,
        *,
        limit: int = 10,
        lease_seconds: int | None = None,
        exclude_run_ids: tuple[str, ...] = (),
    ) -> tuple[ClaimedRun, ...]:
        """due/resumable run을 lease 획득하며 claim. 이미 유효 lease면 제외(이중 claim 0)."""
        if type(limit) is not int or not 0 <= limit <= 100:
            raise ValueError("limit must be an integer between zero and 100")
        if limit == 0:
            return ()
        effective_lease = _validate_lease_seconds(
            self._lease_seconds if lease_seconds is None else lease_seconds
        )
        stmt = (
            "UPDATE graph_runs SET lease_owner = %(worker)s, "
            "lease_expires_at = now() + make_interval(secs => %(lease)s), "
            "run_version = run_version + 1, updated_at = now() "
            "WHERE run_id IN ("
            "  SELECT candidate.run_id FROM graph_runs candidate"
            "  WHERE candidate.status = ANY(%(states)s)"
            "    AND candidate.execution_mode = 'live'"
            "    AND candidate.stop_requested_at IS NULL"
            "    AND (candidate.lease_owner IS NULL OR candidate.lease_expires_at < now())"
            "    AND candidate.run_id::text <> ALL(%(excluded)s::text[])"
            "    AND (COALESCE(candidate.runtime_identity->'authority_context'"
            "      ->>'authority_kind','') <> 'product_preparation' OR EXISTS ("
            "      SELECT 1 FROM schedule_approval_runtime_links link "
            "      WHERE link.tenant_id=candidate.tenant_id "
            "      AND link.run_id=candidate.run_id))"
            "  ORDER BY candidate.created_at"
            "  FOR UPDATE SKIP LOCKED"
            "  LIMIT %(limit)s"
            ") RETURNING run_id, run_version, status"
        )
        params = {
            "worker": worker_id,
            "lease": effective_lease,
            "states": list(CLAIMABLE_STATES),
            "limit": limit,
            "excluded": list(exclude_run_ids),
        }
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            self._consume_abandoned_stop_requests(conn, scope)
            # Legacy v1/v2 runs lack the complete delegation freeze and cannot be
            # leased. Close them directly so one row cannot poison the claim batch.
            # one legacy row cannot poison the whole SKIP LOCKED claim batch.
            conn.execute(
                "UPDATE graph_runs SET status = 'failed', "
                "termination_reason = 'version_unavailable', lease_owner = NULL, "
                "lease_expires_at = NULL, run_version = run_version + 1, "
                # 🔒 활성 버전 **아래 전부**다 (PLAN_54 C3 Phase 2). `IN (1,2)` 로
                #    적어 두면 v3 이 legacy 가 되는 순간 그 행들이 조용히 큐에 남아
                #    영원히 claim 되지도, 종결되지도 않는다.
                "updated_at = now() "
                f"WHERE snapshot_schema_version < {ACTIVE_SNAPSHOT_SCHEMA_VERSION} "
                "AND execution_mode = 'live' AND status = ANY(%s) "
                "AND stop_requested_at IS NULL "
                "AND (lease_owner IS NULL OR lease_expires_at < now())",
                (list(CLAIMABLE_STATES),),
            )
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(stmt, params)
                rows = cur.fetchall()
        return tuple(
            ClaimedRun(
                run_id=str(r["run_id"]),
                run_version=r["run_version"],
                status=r["status"],
                lease_owner=worker_id,
            )
            for r in rows
        )

    @staticmethod
    def _consume_stop_locked(cur: Any, row: dict[str, Any], tenant_id: str) -> None:
        status = RunStatus(str(row["status"]))
        if status not in {RunStatus.CREATED, RunStatus.WAITING_APPROVAL, RunStatus.CANCELLING}:
            cur.execute(
                "UPDATE graph_runs SET status='cancelling',run_version=run_version+1,"
                "updated_at=now() WHERE tenant_id=%s AND run_id=%s AND status=%s",
                (tenant_id, row["run_id"], status.value),
            )
            if cur.rowcount != 1:
                raise RuntimeError("run stop transition lost its row lock")
        cur.execute(
            "UPDATE graph_runs SET status='cancelled',termination_reason='cancelled',"
            "stop_consumed_at=now(),lease_owner=NULL,lease_expires_at=NULL,"
            "run_version=run_version+1,updated_at=now() WHERE tenant_id=%s AND run_id=%s "
            "AND status=ANY(%s) AND stop_requested_at IS NOT NULL "
            "AND stop_consumed_at IS NULL",
            (
                tenant_id,
                row["run_id"],
                [
                    RunStatus.CREATED.value,
                    RunStatus.WAITING_APPROVAL.value,
                    RunStatus.CANCELLING.value,
                ],
            ),
        )
        if cur.rowcount != 1:
            raise RuntimeError("run stop consumption lost its row lock")
        cur.execute(
            "INSERT INTO graph_checkpoints(tenant_id,run_id,event_name,payload_ref) "
            "VALUES (%s,%s,'runtime.stop.cancelled',NULL)",
            (tenant_id, row["run_id"]),
        )

    def _consume_abandoned_stop_requests(self, conn: Connection, scope: Any) -> None:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT run_id,status FROM graph_runs WHERE stop_requested_at IS NOT NULL "
                "AND stop_consumed_at IS NULL AND status<>ALL(%s) "
                "AND (lease_owner IS NULL OR lease_expires_at<=now()) "
                "ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 100",
                (list(s.value for s in TERMINAL_STATES),),
            )
            for row in cur.fetchall():
                self._consume_stop_locked(cur, dict(row), str(scope.tenant_id))

    def consume_stop_request(
        self,
        run_id: str,
        scope: Any,
        *,
        worker_id: str,
        run_version: int,
    ) -> bool:
        """Finish the current step, then consume only its fenced stop request."""

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT run_id,status,lease_owner,stop_requested_run_version "
                    "FROM graph_runs WHERE run_id=%s FOR UPDATE",
                    (run_id,),
                )
                row = cur.fetchone()
                if (
                    row is None
                    or row["status"] in {state.value for state in TERMINAL_STATES}
                    or row["lease_owner"] != worker_id
                    or row["stop_requested_run_version"] != run_version
                ):
                    return False
                self._consume_stop_locked(cur, dict(row), str(scope.tenant_id))
                return True

    def renew(
        self,
        run_id: str,
        scope: Any,
        *,
        worker_id: str,
        run_version: int,
        lease_seconds: int | None = None,
    ) -> bool:
        """Extend a live lease without changing its fencing generation.

        An expired lease is never resurrected. The next worker must reclaim it,
        which increments ``run_version`` and fences the previous owner.
        """
        effective_lease = _validate_lease_seconds(
            self._lease_seconds if lease_seconds is None else lease_seconds
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            cur = conn.execute(
                "UPDATE graph_runs SET "
                "lease_expires_at = now() + make_interval(secs => %s), "
                "updated_at = now() WHERE run_id = %s AND lease_owner = %s "
                "AND run_version = %s AND lease_expires_at > now() "
                "AND stop_requested_at IS NULL "
                "AND execution_mode = 'live' AND status = ANY(%s)",
                (
                    effective_lease,
                    run_id,
                    worker_id,
                    run_version,
                    list(CLAIMABLE_STATES),
                ),
            )
            return cur.rowcount == 1

    def release(self, run_id: str, scope: Any, *, worker_id: str, run_version: int) -> bool:
        """부분 진행 후 lease 해제 — 다음 tick이 재개(status 유지)."""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            cur = conn.execute(
                "UPDATE graph_runs SET lease_owner = NULL, lease_expires_at = NULL, "
                "updated_at = now() "
                "WHERE run_id = %s AND lease_owner = %s AND run_version = %s "
                "AND lease_expires_at > now() AND stop_requested_at IS NULL",
                (run_id, worker_id, run_version),
            )
            return cur.rowcount == 1

    def park_waiting(self, run_id: str, scope: Any, *, worker_id: str, run_version: int) -> bool:
        """gate interrupt → WAITING_APPROVAL 주차(lease 해제). 승인 전까지 claim 제외(durable HITL).

        claim_due가 WAITING_APPROVAL을 제외하므로, 승인(mark_resuming)으로 RESUMING 전이되기 전엔
        다음 tick이 재구동하지 않는다(불필요한 재invoke 0). 종료 run은 건드리지 않는다(WHERE 가드).
        """
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            cur = conn.execute(
                "UPDATE graph_runs SET status = %s, lease_owner = NULL, "
                "lease_expires_at = NULL, run_version = run_version + 1, updated_at = now() "
                "WHERE run_id = %s AND lease_owner = %s AND run_version = %s "
                "AND lease_expires_at > now() "
                "AND stop_requested_at IS NULL "
                "AND status <> ALL(%s)",
                (
                    RunStatus.WAITING_APPROVAL.value,
                    run_id,
                    worker_id,
                    run_version,
                    list(s.value for s in TERMINAL_STATES),
                ),
            )
            return cur.rowcount == 1

    def mark_resuming(self, run_id: str, scope: Any) -> None:
        """승인 처리 — WAITING_APPROVAL → RESUMING(claim 가능). 사람 승인 게이트의 큐측 전이.

        WHERE status=WAITING_APPROVAL 가드로 미주차/종료 run의 오전이를 막는다. RESUMING은 claimable
        이라 다음 tick이 재claim해 durable checkpoint에서 resume한다(결정은 resume_resolver가 주입).
        """
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            conn.execute(
                "UPDATE graph_runs SET status = %s, lease_owner = NULL, "
                "lease_expires_at = NULL, run_version = run_version + 1, updated_at = now() "
                "WHERE run_id = %s AND status = %s AND stop_requested_at IS NULL",
                (RunStatus.RESUMING.value, run_id, RunStatus.WAITING_APPROVAL.value),
            )

    def complete(
        self,
        run_id: str,
        scope: Any,
        *,
        worker_id: str,
        run_version: int,
        termination_reason: str = "completed",
    ) -> bool:
        """run 종료 — termination_reason에서 파생한 terminal status + lease 해제(재claim 불가).

        F-D-4: budget_exhausted/policy_drift 등 비정상 종료를 거짓 'completed' status로 덮지 않는다
        (reason↔status 정합). 매핑에 없는 reason은 COMPLETED. 워커 소유 종료라 도메인 transition을
        우회하는 raw 전이다(park_waiting/mark_resuming/processor와 일관 — 큐 계층 규약).
        """
        status = _TERMINAL_STATUS_BY_REASON.get(termination_reason, RunStatus.COMPLETED.value)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            cur = conn.execute(
                "UPDATE graph_runs SET status = %s, termination_reason = %s, "
                "lease_owner = NULL, lease_expires_at = NULL, "
                "run_version = run_version + 1, updated_at = now() "
                "WHERE run_id = %s AND lease_owner = %s AND run_version = %s "
                "AND lease_expires_at > now() "
                "AND stop_requested_at IS NULL "
                "AND status <> ALL(%s)",
                (
                    status,
                    termination_reason,
                    run_id,
                    worker_id,
                    run_version,
                    list(s.value for s in TERMINAL_STATES),
                ),
            )
            return cur.rowcount == 1
