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
from src.domain.value_objects.run_state import TERMINAL_STATES, RunStatus

ConnFactory = Callable[[], Connection]

# tick이 claim 가능한 status — 비terminal ∧ 사람 게이트(승인 대기)·종료중 제외.
_NON_CLAIMABLE = TERMINAL_STATES | {RunStatus.WAITING_APPROVAL, RunStatus.CANCELLING}
CLAIMABLE_STATES: tuple[str, ...] = tuple(s.value for s in RunStatus if s not in _NON_CLAIMABLE)

_DEFAULT_LEASE_SECONDS = 300  # wall-clock 상한 — 만료 시 다음 tick이 재claim(부분 진행 durable)

# 종료 reason → terminal status (F-D-4). 동명 terminal status가 있으면 그것으로, 없으면 COMPLETED.
# budget_exhausted/policy_drift/거부 run이 status=completed로 뭉쳐 거짓 completed가 되지 않게 한다.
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

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def claim_due(
        self,
        worker_id: str,
        scope: Any,
        *,
        limit: int = 10,
        lease_seconds: int = _DEFAULT_LEASE_SECONDS,
    ) -> tuple[ClaimedRun, ...]:
        """due/resumable run을 lease 획득하며 claim. 이미 유효 lease면 제외(이중 claim 0)."""
        stmt = (
            "UPDATE graph_runs SET lease_owner = %(worker)s, "
            "lease_expires_at = now() + make_interval(secs => %(lease)s), "
            "run_version = run_version + 1, updated_at = now() "
            "WHERE run_id IN ("
            "  SELECT run_id FROM graph_runs"
            "  WHERE status = ANY(%(states)s)"
            "    AND execution_mode = 'live'"
            "    AND (lease_owner IS NULL OR lease_expires_at < now())"
            "  ORDER BY created_at"
            "  FOR UPDATE SKIP LOCKED"
            "  LIMIT %(limit)s"
            ") RETURNING run_id, run_version, status"
        )
        params = {
            "worker": worker_id,
            "lease": lease_seconds,
            "states": list(CLAIMABLE_STATES),
            "limit": limit,
        }
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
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

    def release(self, run_id: str, scope: Any, *, worker_id: str, run_version: int) -> bool:
        """부분 진행 후 lease 해제 — 다음 tick이 재개(status 유지)."""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            cur = conn.execute(
                "UPDATE graph_runs SET lease_owner = NULL, lease_expires_at = NULL, "
                "updated_at = now() "
                "WHERE run_id = %s AND lease_owner = %s AND run_version = %s",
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
                "WHERE run_id = %s AND status = %s",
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
