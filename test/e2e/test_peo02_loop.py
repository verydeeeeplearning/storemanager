"""PEO-02 전체 운영 루프 — 입력→분류→영속→알림→기록부 누적 (PLAN_35 §7 Phase 5).

직원이 근무시간을 입력하면 결정론 분류 → 영속 → 점주/대표 알림 → 일별 기록이 월 출퇴근
기록부로 누적되어 LAB-01(노무) 입력이 된다. 루프가 1개 capability에서 닫힘을 검증한다.
fake(InMemoryStateRepository)로 동작을 고정하고, 실 PG는 test/integration/test_peo02_persistence.py.
"""

from datetime import date, datetime

import pytest
from src.application.use_cases.notify_attendance import notify_attendance
from src.application.use_cases.record_attendance import (
    load_attendance_ledger,
    submit_work_session,
)
from src.domain.entities.attendance import WorkSession
from src.domain.entities.shift import TimeWindow
from src.domain.value_objects.attendance import AttendanceStatus
from src.infrastructure.drivers.notify import InAppNotifyDriver

from test.fakes import FakeTenantScope, InMemoryStateRepository

pytestmark = [pytest.mark.e2e_loop]

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "store-1"


def _session(sid: str, *, in_h, in_m=0, out_h=16, day: int, reason=None) -> WorkSession:
    return WorkSession(
        session_id=sid,
        staff_id="staff-1",
        store_id=_STORE,
        work_date=date(2026, 6, day),
        planned=TimeWindow(start_at=datetime(2026, 6, day, 10), end_at=datetime(2026, 6, day, 16)),
        actual_in=datetime(2026, 6, day, in_h, in_m),
        actual_out=datetime(2026, 6, day, out_h),
        early_leave_reason=reason,
    )


def test_peo02_full_loop():
    repo = InMemoryStateRepository()
    scope = FakeTenantScope(_TENANT)
    sent: list = []
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: sent.append((t["id"], m)))

    # Sense+Decide: 24일 정시 입력 → 분류·영속(ON_TIME).
    rec1 = submit_work_session(session=_session("ws-1", in_h=10, day=24), repo=repo, scope=scope)
    assert rec1.status is AttendanceStatus.ON_TIME

    # Act: 점주·대표 알림(근무 완료).
    results = notify_attendance(
        session=_session("ws-1", in_h=10, day=24),
        record=rec1,
        targets=({"id": "owner"}, {"id": "mgr"}),
        notifier=notifier,
        staff_name="이알바",
    )
    assert [r.status for r in results] == ["delivered", "delivered"]
    assert "근무 완료" in sent[0][1]["text"]

    # Sense+Decide: 25일 지각(10:30) 입력 → 분류·영속(LATE).
    rec2 = submit_work_session(
        session=_session("ws-2", in_h=10, in_m=30, day=25), repo=repo, scope=scope
    )
    assert rec2.status is AttendanceStatus.LATE
    assert rec2.late_minutes == 30

    notify_attendance(
        session=_session("ws-2", in_h=10, in_m=30, day=25),
        record=rec2,
        targets=({"id": "owner"},),
        notifier=notifier,
        staff_name="이알바",
    )
    assert "지각" in sent[-1][1]["text"]

    # Learn/누적: 월 출퇴근 기록부 — 노무(LAB-01) 입력원.
    ledger = load_attendance_ledger(staff_id="staff-1", month="2026-06", repo=repo, scope=scope)
    assert ledger.by_status[AttendanceStatus.ON_TIME] == 1
    assert ledger.by_status[AttendanceStatus.LATE] == 1
    assert len(ledger.records) == 2
