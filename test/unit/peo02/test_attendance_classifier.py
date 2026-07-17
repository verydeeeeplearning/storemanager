from datetime import date, datetime

import pytest
from src.domain.entities.attendance import AttendanceRecord, WorkSession
from src.domain.entities.shift import Shift, TimeWindow
from src.domain.errors import InsufficientInputError
from src.domain.services.attendance_classifier import (
    build_ledger,
    classify,
    crosscheck,
)
from src.domain.value_objects.attendance import AttendanceStatus

D = date(2026, 6, 25)


def _dt(h: int, m: int = 0) -> datetime:
    return datetime(2026, 6, 25, h, m)


def _planned(start_h: int, end_h: int) -> TimeWindow:
    return TimeWindow(start_at=_dt(start_h), end_at=_dt(end_h))


def _session(**kw) -> WorkSession:
    base = dict(session_id="s1", staff_id="staff-1", store_id="store-1", work_date=D)
    base.update(kw)
    return WorkSession(**base)


def test_unscheduled_when_no_planned():
    rec = classify(_session(actual_in=_dt(10), actual_out=_dt(16)))
    assert rec.status is AttendanceStatus.UNSCHEDULED


def test_absent_when_planned_but_no_clock_in():
    rec = classify(_session(planned=_planned(10, 16)))
    assert rec.status is AttendanceStatus.RECORD_MISSING


def test_sick_leave_takes_priority_over_absent():
    rec = classify(_session(planned=_planned(10, 16), sick_leave=True))
    assert rec.status is AttendanceStatus.SICK_LEAVE


def test_on_time_within_grace():
    # 5분 grace: 10:05 출근은 정시
    rec = classify(_session(planned=_planned(10, 16), actual_in=_dt(10, 5), actual_out=_dt(16)))
    assert rec.status is AttendanceStatus.ON_TIME


def test_late_beyond_grace():
    # 10:06 출근 → 지각(6분)
    rec = classify(_session(planned=_planned(10, 16), actual_in=_dt(10, 6), actual_out=_dt(16)))
    assert rec.status is AttendanceStatus.LATE
    assert rec.late_minutes == 6


def test_early_leave_requires_reason():
    with pytest.raises(InsufficientInputError):
        classify(
            _session(planned=_planned(10, 16), actual_in=_dt(10), actual_out=_dt(14))
        )


def test_early_leave_with_reason_classified():
    rec = classify(
        _session(
            planned=_planned(10, 16),
            actual_in=_dt(10),
            actual_out=_dt(14),
            early_leave_reason="병원 예약",
        )
    )
    assert rec.status is AttendanceStatus.EARLY_LEAVE
    assert rec.early_minutes == 120


def test_early_leave_within_grace_is_on_time():
    # 15:56 퇴근(4분 조기)은 grace 내 → 정시
    rec = classify(
        _session(planned=_planned(10, 16), actual_in=_dt(10), actual_out=_dt(15, 56))
    )
    assert rec.status is AttendanceStatus.ON_TIME


def test_crosscheck_planned_vs_actual():
    shift = Shift(shift_id="sh1", staff_id="staff-1", start_at=_dt(10), end_at=_dt(16))
    session = _session(planned=_planned(10, 16), actual_in=_dt(10), actual_out=_dt(15))
    diff = crosscheck(shift, session)
    assert diff["planned_hours"] == 6.0
    assert diff["actual_hours"] == 5.0
    assert diff["delta_hours"] == -1.0


def test_build_ledger_aggregates_by_status():
    def rec(status: AttendanceStatus, hours: float) -> AttendanceRecord:
        return AttendanceRecord(
            work_date=D, staff_id="staff-1", status=status, worked_hours=hours
        )

    recs = [
        rec(AttendanceStatus.ON_TIME, 8.0),
        rec(AttendanceStatus.LATE, 7.0),
        rec(AttendanceStatus.ON_TIME, 8.0),
    ]
    ledger = build_ledger(recs, "2026-06")
    assert ledger.by_status[AttendanceStatus.ON_TIME] == 2
    assert ledger.by_status[AttendanceStatus.LATE] == 1
    assert ledger.total_worked_hours == 23.0


def test_build_ledger_rejects_multi_staff():
    recs = [
        AttendanceRecord(work_date=D, staff_id="a", status=AttendanceStatus.ON_TIME),
        AttendanceRecord(work_date=D, staff_id="b", status=AttendanceStatus.ON_TIME),
    ]
    with pytest.raises(InsufficientInputError):
        build_ledger(recs, "2026-06")
