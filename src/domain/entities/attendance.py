"""근태 도메인 엔티티 — PLAN_35 PEO-02 §7.1.

WorkSession(실제 근무) ↔ PEO-01 Shift(계획)의 쌍. naive datetime 주입(now() 금지),
frozen + __post_init__ 불변식. 연장/야간 *수당*은 여기서 산정하지 않는다(LAB-01 책임) —
PEO-02는 사실(시간·상태)만 보유한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime

from ..errors import InvalidValue
from ..value_objects.attendance import AttendanceStatus
from .shift import TimeWindow


@dataclass(frozen=True)
class WorkSession:
    """직원이 입력/기록한 실제 근무 1건.

    planned는 PEO-01 Shift에서 투영한 계획 구간(없으면 미배정). actual_in/out은 직원
    자기보고(또는 clock). photos는 다중 증빙(StoragePort ref, 홀·화장실·주방 등).
    """

    session_id: str
    staff_id: str
    store_id: str
    work_date: date
    planned: TimeWindow | None = None
    actual_in: datetime | None = None
    actual_out: datetime | None = None
    break_minutes: int = 0
    sick_leave: bool = False
    early_leave_reason: str | None = None
    photos: tuple[str, ...] = ()
    source: str = "self_report"  # self_report | clock

    def __post_init__(self) -> None:
        if not self.session_id.strip() or not self.staff_id.strip():
            raise InvalidValue("WorkSession에 session_id·staff_id 필수")
        if self.break_minutes < 0:
            raise InvalidValue(f"휴게시간 음수: {self.session_id}")
        if (
            self.actual_in is not None
            and self.actual_out is not None
            and self.actual_out <= self.actual_in
        ):
            raise InvalidValue(f"퇴근이 출근 이전/동일: {self.session_id}")

    @property
    def actual_worked_hours(self) -> float:
        """실근로시간(휴게 제외). 출/퇴근 누락 시 0."""
        if self.actual_in is None or self.actual_out is None:
            return 0.0
        gross = (self.actual_out - self.actual_in).total_seconds() / 3600
        return round(gross - self.break_minutes / 60, 6)


@dataclass(frozen=True)
class AttendanceRecord:
    """분류된 일별 근태 기록(영속). classifier 산출물."""

    work_date: date
    staff_id: str
    status: AttendanceStatus
    late_minutes: int = 0
    early_minutes: int = 0
    worked_hours: float = 0.0
    planned_hours: float = 0.0
    early_leave_reason: str | None = None
    rule_ref: str = ""

    def __post_init__(self) -> None:
        if self.late_minutes < 0 or self.early_minutes < 0:
            raise InvalidValue("지각/조기퇴근 분수는 음수 불가")


@dataclass(frozen=True)
class AttendanceLedger:
    """월 단위 출퇴근 기록부 집계 — 노무사 친화 export, LAB-01 입력원."""

    staff_id: str
    month: str  # "YYYY-MM"
    by_status: Mapping[AttendanceStatus, int] = field(default_factory=dict)
    total_worked_hours: float = 0.0
    records: tuple[AttendanceRecord, ...] = ()
