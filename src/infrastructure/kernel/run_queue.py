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

from src.domain.value_objects.run_state import TERMINAL_STATES, RunStatus

ConnFactory = Callable[[], Connection]

# tick이 claim 가능한 status — 비terminal ∧ 사람 게이트(승인 대기)·종료중 제외.
_NON_CLAIMABLE = TERMINAL_STATES | {RunStatus.WAITING_APPROVAL, RunStatus.CANCELLING}
CLAIMABLE_STATES: tuple[str, ...] = tuple(s.value for s in RunStatus if s not in _NON_CLAIMABLE)

_DEFAULT_LEASE_SECONDS = 300  # wall-clock 상한 — 만료 시 다음 tick이 재claim(부분 진행 durable)


@dataclass(frozen=True)
class ClaimedRun:
    """claim된 run 핸들 — driver가 구동할 최소 식별/버전."""

    run_id: str
    run_version: int
    status: str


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
            ClaimedRun(run_id=str(r["run_id"]), run_version=r["run_version"], status=r["status"])
            for r in rows
        )

    def release(self, run_id: str, scope: Any) -> None:
        """부분 진행 후 lease 해제 — 다음 tick이 재개(status 유지)."""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            conn.execute(
                "UPDATE graph_runs SET lease_owner = NULL, lease_expires_at = NULL, "
                "updated_at = now() WHERE run_id = %s",
                (run_id,),
            )

    def complete(self, run_id: str, scope: Any, *, termination_reason: str = "completed") -> None:
        """run 종료 — terminal status + lease 해제(재claim 불가)."""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            conn.execute(
                "UPDATE graph_runs SET status = %s, termination_reason = %s, "
                "lease_owner = NULL, lease_expires_at = NULL, "
                "run_version = run_version + 1, updated_at = now() WHERE run_id = %s",
                (RunStatus.COMPLETED.value, termination_reason, run_id),
            )
