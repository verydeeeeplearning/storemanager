"""근태 알림 메시지 빌더 — 결정론·순수 (PLAN_35 PEO-02 §7 Phase 5).

WorkSession(시간)·AttendanceRecord(상태)로 점주/대표에게 보낼 알림 payload를 만든다.
추정·LLM 없음 — 상태별 고정 문안. 외부 의존 0(도메인 순수). 발송은 application use case가
NotifyPort로 수행하고, 본 모듈은 '무엇을 보낼지'만 결정한다.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..entities.attendance import AttendanceRecord, WorkSession
from ..value_objects.attendance import AttendanceStatus


def _fmt_hour(at: datetime | None) -> str:
    """근무 구간 표시 — 정각이면 "10시", 분이 있으면 "10:06"."""
    if at is None:
        return "?"
    return f"{at.hour}시" if at.minute == 0 else f"{at.hour}:{at.minute:02d}"


def _window_text(session: WorkSession) -> str:
    return f"{_fmt_hour(session.actual_in)}~{_fmt_hour(session.actual_out)}"


def build_attendance_message(
    session: WorkSession,
    record: AttendanceRecord,
    *,
    staff_name: str | None = None,
    link: str = "",
) -> dict[str, Any]:
    """상태별 점주/대표 알림 payload(결정론). text는 사람 친화 요약."""
    name = staff_name or record.staff_id
    status = record.status

    if status is AttendanceStatus.LATE:
        text = f"{name} 지각 ({record.late_minutes}분, 출근 {_fmt_hour(session.actual_in)})"
    elif status is AttendanceStatus.RECORD_MISSING:
        text = f"{name} 출근 기록 누락 — 사실 확인 필요"
    elif status is AttendanceStatus.CONFIRMED_ABSENCE:
        text = f"{name} 결근 확인됨"
    elif status is AttendanceStatus.SICK_LEAVE:
        text = f"{name} 병가"
    elif status is AttendanceStatus.EARLY_LEAVE:
        reason = record.early_leave_reason or "사유 미입력"
        text = f"{name} 조기퇴근 ({record.early_minutes}분, 사유: {reason})"
    elif status is AttendanceStatus.UNSCHEDULED:
        text = f"{name} 미배정 근무 기록 {_window_text(session)}"
    else:  # ON_TIME
        text = f"{name} 오늘 {_window_text(session)} 근무 완료"

    return {
        "type": "attendance",
        "status": status.value,
        "staff_id": record.staff_id,
        "work_date": record.work_date.isoformat(),
        "text": text,
        "link": link,
    }
