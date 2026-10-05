"""PLAN68 D68-17 manager tick heartbeat (0149).

기록은 maintenance 역할의 함수가 숫자를 직접 측정해 남긴다. 접수 화면은 마지막 성공 시각과
같은 조회의 DB 시각을 읽는다. 두 경로 모두 tenant, 매장, actor, 메시지 식별자를 다루지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg.rows import dict_row

ConnFactory = Callable[[], Any]


@dataclass(frozen=True, slots=True)
class ManagerWorkerHeartbeat:
    last_attempt_at: datetime
    last_success_at: datetime | None
    in_flight_leases: int
    oldest_due_wait_seconds: int | None


@dataclass(frozen=True, slots=True)
class ManagerWorkerLivenessSnapshot:
    last_success_at: datetime | None
    observed_at: datetime


def record_manager_worker_heartbeat(
    maintenance: Callable[[], AbstractContextManager[Any]], *, success: bool
) -> ManagerWorkerHeartbeat:
    """tick 이 manager pass 를 마친 뒤 maintenance 역할로 1행을 갱신한다."""

    with maintenance() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT last_attempt_at,last_success_at,in_flight_leases,oldest_due_wait_seconds "
            "FROM app.record_manager_worker_heartbeat(%s)",
            (success,),
        )
        return ManagerWorkerHeartbeat(**cur.fetchone())


def manager_worker_last_success(connect: ConnFactory) -> datetime | None:
    with connect() as conn, conn.transaction():
        row = conn.execute("SELECT app.manager_worker_last_success()").fetchone()
        value: datetime | None = row[0]
        return value


def manager_worker_liveness_snapshot(connect: ConnFactory) -> ManagerWorkerLivenessSnapshot:
    """Read the existing success function and the DB clock in one statement."""
    with connect() as conn, conn.transaction():
        row = conn.execute("SELECT app.manager_worker_last_success(), clock_timestamp()").fetchone()
        return ManagerWorkerLivenessSnapshot(last_success_at=row[0], observed_at=row[1])
