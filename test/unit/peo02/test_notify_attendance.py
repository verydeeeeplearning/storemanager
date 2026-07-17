"""PEO-02 점주/대표 알림 — 결정론 메시지 빌더 + NotifyPort 발송 (PLAN_35 §7 Phase 5).

직원이 근무시간을 입력하면 점주·대표에게 알림이 간다("이알바 오늘 10–16시 근무 완료").
지각·결근·조기퇴근·병가도 각 상태에 맞는 메시지로 통지한다. opt-out 사용자는 건너뛴다.
"""

from datetime import date, datetime

from src.application.use_cases.notify_attendance import notify_attendance
from src.domain.entities.attendance import AttendanceRecord, WorkSession
from src.domain.entities.shift import TimeWindow
from src.domain.services.attendance_notice import build_attendance_message
from src.domain.value_objects.attendance import AttendanceStatus
from src.infrastructure.drivers.notify import InAppNotifyDriver


def _session(actual_in, actual_out, *, reason=None, sick=False) -> WorkSession:
    return WorkSession(
        session_id="ws-1",
        staff_id="staff-1",
        store_id="store-1",
        work_date=date(2026, 6, 25),
        planned=TimeWindow(start_at=datetime(2026, 6, 25, 10), end_at=datetime(2026, 6, 25, 16)),
        actual_in=actual_in,
        actual_out=actual_out,
        early_leave_reason=reason,
        sick_leave=sick,
    )


def _record(status: AttendanceStatus, **kw) -> AttendanceRecord:
    return AttendanceRecord(work_date=date(2026, 6, 25), staff_id="staff-1", status=status, **kw)


# ─────────────────────────── 메시지 빌더(결정론, 순수) ───────────────────────────
def test_message_on_completion_shows_work_window():
    session = _session(datetime(2026, 6, 25, 10), datetime(2026, 6, 25, 16))
    record = _record(AttendanceStatus.ON_TIME, worked_hours=6.0)
    msg = build_attendance_message(session, record, staff_name="이알바")
    assert msg["type"] == "attendance"
    assert msg["status"] == "on_time"
    assert msg["staff_id"] == "staff-1"
    assert "이알바" in msg["text"]
    assert "10" in msg["text"] and "16" in msg["text"]  # 근무 구간(10–16시)
    assert "완료" in msg["text"]


def test_message_late_includes_minutes():
    session = _session(datetime(2026, 6, 25, 10, 12), datetime(2026, 6, 25, 16))
    record = _record(AttendanceStatus.LATE, late_minutes=12)
    msg = build_attendance_message(session, record, staff_name="이알바")
    assert msg["status"] == "late"
    assert "지각" in msg["text"]
    assert "12" in msg["text"]


def test_message_missing_record_is_neutral():
    session = _session(None, None)
    record = _record(AttendanceStatus.RECORD_MISSING)
    msg = build_attendance_message(session, record, staff_name="이알바")
    assert msg["status"] == "record_missing"
    assert msg["text"] == "이알바 출근 기록 누락 — 사실 확인 필요"
    assert "무단" not in msg["text"]


def test_message_early_leave_includes_reason():
    session = _session(datetime(2026, 6, 25, 10), datetime(2026, 6, 25, 14), reason="병원")
    record = _record(AttendanceStatus.EARLY_LEAVE, early_minutes=120, early_leave_reason="병원")
    msg = build_attendance_message(session, record, staff_name="이알바")
    assert msg["status"] == "early_leave"
    assert "조기퇴근" in msg["text"]
    assert "병원" in msg["text"]


def test_message_falls_back_to_staff_id_without_name():
    session = _session(datetime(2026, 6, 25, 10), datetime(2026, 6, 25, 16))
    record = _record(AttendanceStatus.ON_TIME)
    msg = build_attendance_message(session, record)
    assert "staff-1" in msg["text"]


# ─────────────────────────── use case: NotifyPort 발송 ───────────────────────────
def test_notify_sends_to_owner_and_manager():
    sent: list = []
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: sent.append((t, m, c)))
    session = _session(datetime(2026, 6, 25, 10), datetime(2026, 6, 25, 16))
    record = _record(AttendanceStatus.ON_TIME, worked_hours=6.0)

    results = notify_attendance(
        session=session,
        record=record,
        targets=({"id": "owner"}, {"id": "mgr"}),
        notifier=notifier,
        staff_name="이알바",
    )

    assert len(results) == 2
    assert all(r.status == "delivered" for r in results)
    assert {t["id"] for t, _m, _c in sent} == {"owner", "mgr"}
    # 모든 수신자에 동일 메시지(결정론).
    assert all(m["status"] == "on_time" for _t, m, _c in sent)


def test_notify_respects_opt_out():
    sent: list = []
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: sent.append(t), opt_out={"mgr"})
    session = _session(datetime(2026, 6, 25, 10), datetime(2026, 6, 25, 16))
    record = _record(AttendanceStatus.ON_TIME)

    results = notify_attendance(
        session=session,
        record=record,
        targets=({"id": "owner"}, {"id": "mgr"}),
        notifier=notifier,
    )

    statuses = {r.target_id: r.status for r in results}
    assert statuses["owner"] == "delivered"
    assert statuses["mgr"] == "skipped_opt_out"  # opt-out은 발송 안 함
    assert sent == [{"id": "owner"}]


def test_notify_deterministic_order_by_target_id():
    sent: list = []
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: sent.append(t["id"]))
    session = _session(datetime(2026, 6, 25, 10), datetime(2026, 6, 25, 16))
    record = _record(AttendanceStatus.ON_TIME)

    notify_attendance(
        session=session,
        record=record,
        targets=({"id": "mgr"}, {"id": "owner"}, {"id": "admin"}),
        notifier=notifier,
    )
    assert sent == ["admin", "mgr", "owner"]  # id 정렬(결정적 순서)
