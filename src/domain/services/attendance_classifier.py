"""근태 결정론 분류 — PLAN_35 PEO-02 §7.2. LLM 없음, 추정 없음.

계획(PEO-01 Shift→WorkSession.planned)과 실제(actual_in/out)를 비교해 AttendanceStatus를
결정론으로 산출한다. grace(허용오차)는 점주 테넌트 설정값(기본 5분). EARLY_LEAVE는 사유가
없으면 InsufficientInputError(추정 금지). 월 집계는 build_ledger.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import timedelta

from ..entities.attendance import AttendanceLedger, AttendanceRecord, WorkSession
from ..entities.shift import Shift, TimeWindow
from ..errors import InsufficientInputError
from ..value_objects.attendance import AttendanceStatus

DEFAULT_GRACE_MINUTES = 5
_PRECISION = 6


def _planned_hours(window: TimeWindow | None) -> float:
    if window is None:
        return 0.0
    return round((window.end_at - window.start_at).total_seconds() / 3600, _PRECISION)


def classify(
    session: WorkSession, *, grace_minutes: int = DEFAULT_GRACE_MINUTES
) -> AttendanceRecord:
    """단일 WorkSession을 근태 상태로 분류(결정론).

    우선순위: 미배정 → 병결 → 기록 누락/확인 필요 → 지각/조기퇴근/정시.
    """
    grace = timedelta(minutes=max(0, grace_minutes))
    planned = session.planned
    planned_hours = _planned_hours(planned)

    def _record(
        status: AttendanceStatus, *, late: int = 0, early: int = 0
    ) -> AttendanceRecord:
        return AttendanceRecord(
            work_date=session.work_date,
            staff_id=session.staff_id,
            status=status,
            late_minutes=late,
            early_minutes=early,
            worked_hours=session.actual_worked_hours,
            planned_hours=planned_hours,
            early_leave_reason=session.early_leave_reason,
            rule_ref="근로기준법(근태 기록)",
        )

    # 1) 스케줄 미배정 → 근태평가 제외(기록만)
    if planned is None:
        return _record(AttendanceStatus.UNSCHEDULED)

    # 2) 병결(직원 선언) — 점주 정정 가능
    if session.sick_leave:
        return _record(AttendanceStatus.SICK_LEAVE)

    # 3) 기록 누락/확인 필요 — clock-in 부재만으로 결근·과실을 확정하지 않는다.
    if session.actual_in is None:
        return _record(AttendanceStatus.RECORD_MISSING)

    # 4) 조기퇴근 — 사유 필수(추정 금지)
    if session.actual_out is not None and session.actual_out < planned.end_at - grace:
        if not (session.early_leave_reason or "").strip():
            raise InsufficientInputError(
                f"조기퇴근 사유 누락: {session.session_id}"
            )
        early_min = int((planned.end_at - session.actual_out).total_seconds() // 60)
        return _record(AttendanceStatus.EARLY_LEAVE, early=early_min)

    # 5) 지각
    if session.actual_in > planned.start_at + grace:
        late_min = int((session.actual_in - planned.start_at).total_seconds() // 60)
        return _record(AttendanceStatus.LATE, late=late_min)

    # 6) 정시
    return _record(AttendanceStatus.ON_TIME)


def crosscheck(shift: Shift, session: WorkSession) -> dict[str, float]:
    """계획(Shift) vs 실제(WorkSession) 차이(시간). 점주 크로스체크용."""
    planned = round(shift.worked_hours, _PRECISION)
    actual = session.actual_worked_hours
    return {
        "planned_hours": planned,
        "actual_hours": actual,
        "delta_hours": round(actual - planned, _PRECISION),
    }


def build_ledger(
    records: Sequence[AttendanceRecord], month: str
) -> AttendanceLedger:
    """월 출퇴근 기록부 집계(노무사 친화). records는 동일 staff·동일 month 가정."""
    if not records:
        raise InsufficientInputError("기록부 집계에 최소 1건 필요")
    staff_ids = {r.staff_id for r in records}
    if len(staff_ids) != 1:
        raise InsufficientInputError("기록부는 단일 직원 기준 집계")
    by_status: dict[AttendanceStatus, int] = defaultdict(int)
    total = 0.0
    for r in records:
        by_status[r.status] += 1
        total += r.worked_hours
    return AttendanceLedger(
        staff_id=next(iter(staff_ids)),
        month=month,
        by_status=dict(by_status),
        total_worked_hours=round(total, _PRECISION),
        records=tuple(records),
    )
