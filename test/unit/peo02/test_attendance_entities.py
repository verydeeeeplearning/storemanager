from datetime import date, datetime

import pytest
from src.domain.entities.attendance import (
    AttendanceLedger,
    AttendanceRecord,
    WorkSession,
)
from src.domain.errors import InvalidValue
from src.domain.value_objects.attendance import AttendanceStatus


def _dt(h: int, m: int = 0) -> datetime:
    return datetime(2026, 6, 25, h, m)


def test_work_session_rejects_out_before_in():
    with pytest.raises(InvalidValue):
        WorkSession(
            session_id="s1",
            staff_id="staff-1",
            store_id="store-1",
            work_date=date(2026, 6, 25),
            actual_in=_dt(16),
            actual_out=_dt(10),
        )


def test_work_session_rejects_negative_break():
    with pytest.raises(InvalidValue):
        WorkSession(
            session_id="s1",
            staff_id="staff-1",
            store_id="store-1",
            work_date=date(2026, 6, 25),
            break_minutes=-5,
        )


def test_work_session_requires_ids():
    with pytest.raises(InvalidValue):
        WorkSession(
            session_id=" ",
            staff_id="staff-1",
            store_id="store-1",
            work_date=date(2026, 6, 25),
        )


def test_actual_worked_hours_excludes_break():
    session = WorkSession(
        session_id="s1",
        staff_id="staff-1",
        store_id="store-1",
        work_date=date(2026, 6, 25),
        actual_in=_dt(10),
        actual_out=_dt(16),
        break_minutes=60,
    )
    assert session.actual_worked_hours == 5.0


def test_actual_worked_hours_zero_when_no_clock():
    session = WorkSession(
        session_id="s1",
        staff_id="staff-1",
        store_id="store-1",
        work_date=date(2026, 6, 25),
    )
    assert session.actual_worked_hours == 0.0


def test_attendance_record_rejects_negative_minutes():
    with pytest.raises(InvalidValue):
        AttendanceRecord(
            work_date=date(2026, 6, 25),
            staff_id="staff-1",
            status=AttendanceStatus.LATE,
            late_minutes=-1,
        )


def test_attendance_ledger_holds_records():
    rec = AttendanceRecord(
        work_date=date(2026, 6, 25),
        staff_id="staff-1",
        status=AttendanceStatus.ON_TIME,
        worked_hours=8.0,
    )
    ledger = AttendanceLedger(
        staff_id="staff-1",
        month="2026-06",
        by_status={AttendanceStatus.ON_TIME: 1},
        total_worked_hours=8.0,
        records=(rec,),
    )
    assert ledger.records[0].status is AttendanceStatus.ON_TIME
    assert ledger.by_status[AttendanceStatus.ON_TIME] == 1
