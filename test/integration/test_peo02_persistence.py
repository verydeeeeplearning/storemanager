"""PEO-02 영속 루프 — 실 PostgresStateRepository(로컬 storeos-db)로 입력→분류→영속→기록부.

fake가 아닌 실 어댑터 + RLS(GucTenantScope)로 근태 루프를 검증. DB 미가용 시 graceful skip.
PLAN_35 PEO-02 영속 계층.
"""

from datetime import date, datetime

import pytest
from src.application.use_cases.record_attendance import (
    load_attendance_ledger,
    submit_work_session,
)
from src.domain.entities.attendance import WorkSession
from src.domain.entities.shift import TimeWindow
from src.domain.value_objects.attendance import AttendanceStatus

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration


def _dt(h: int, m: int = 0, day: int = 25) -> datetime:
    return datetime(2026, 6, day, h, m)


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A1')",
        (DB_STORE_A, DB_TENANT_A),
    )


def _session(sid: str, *, actual_in, actual_out, reason=None, day: int = 25) -> WorkSession:
    return WorkSession(
        session_id=sid,
        staff_id="staff-1",
        store_id=DB_STORE_A,
        work_date=date(2026, 6, day),
        planned=TimeWindow(start_at=_dt(10, day=day), end_at=_dt(16, day=day)),
        actual_in=actual_in,
        actual_out=actual_out,
        early_leave_reason=reason,
    )


def test_peo02_submit_classifies_and_persists_on_real_pg(_seed, pg_repo, scope_a):
    # 10:06 출근 → 지각(grace 5분 초과)
    record = submit_work_session(
        session=_session("ws-1", actual_in=_dt(10, 6), actual_out=_dt(16)),
        repo=pg_repo,
        scope=scope_a,
    )
    assert record.status is AttendanceStatus.LATE
    assert record.late_minutes == 6


def test_peo02_ledger_aggregates_from_real_pg(_seed, pg_repo, scope_a):
    submit_work_session(  # 24일 정시
        session=_session("ws-1", actual_in=_dt(10, day=24), actual_out=_dt(16, day=24), day=24),
        repo=pg_repo,
        scope=scope_a,
    )
    submit_work_session(  # 25일 지각
        session=_session("ws-2", actual_in=_dt(10, 30, day=25), actual_out=_dt(16, day=25), day=25),
        repo=pg_repo,
        scope=scope_a,
    )
    ledger = load_attendance_ledger(
        staff_id="staff-1", month="2026-06", repo=pg_repo, scope=scope_a
    )
    assert ledger.staff_id == "staff-1"
    assert ledger.by_status[AttendanceStatus.ON_TIME] == 1
    assert ledger.by_status[AttendanceStatus.LATE] == 1
