"""근태 상태 VO — PLAN_35 PEO-02 §7.1. 결정론 분류 산출(추정 없음).

`attendance_classifier`가 계획(PEO-01 Shift)과 실제(WorkSession)를 비교해 산출한다.
"""

from __future__ import annotations

from enum import StrEnum


class AttendanceStatus(StrEnum):
    """근태 상태 — 결정론 룰엔진 산출."""

    ON_TIME = "on_time"  # 정시 출근
    LATE = "late"  # 지각 (actual_in > planned.start + grace)
    RECORD_MISSING = "record_missing"  # planned 있음 ∧ 출근 기록 없음; 사실 확인 전 중립 상태
    CONFIRMED_ABSENCE = "confirmed_absence"  # 사람 확인/정정 절차를 거친 결근 사실
    SICK_LEAVE = "sick_leave"  # 병결
    EARLY_LEAVE = "early_leave"  # 조기퇴근 (actual_out < planned.end - grace), 사유 필수
    UNSCHEDULED = "unscheduled"  # 스케줄 미배정 — 기록만, 근태평가 제외
