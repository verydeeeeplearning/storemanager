"""스케줄 충돌 감지 — 중복 배정·휴게 미준수 (결정적).

PLAN: PLAN_05 Phase 1
수용 기준:
  - 중복 배정(동일 직원 시간 겹침) 충돌 감지
  - 휴게 미준수(교대 내 법정 휴게 미달) 충돌 감지
"""

from datetime import datetime

from src.domain.entities.shift import ConflictCode, Shift
from src.domain.services.labor_constraints import detect_conflicts


def _shift(sid: str, staff: str, start_h: int, end_h: int, *, brk: int = 0) -> Shift:
    return Shift(
        shift_id=sid,
        staff_id=staff,
        start_at=datetime(2026, 6, 15, start_h, 0),
        end_at=datetime(2026, 6, 15, end_h, 0),
        break_minutes=brk,
    )


def test_double_booking_detected():
    """동일 직원의 09:00-13:00 ∩ 12:00-16:00 겹침 → DOUBLE_BOOKING."""
    shifts = [_shift("a", "s1", 9, 13), _shift("b", "s1", 12, 16)]
    conflicts = detect_conflicts(shifts)
    assert any(c.code is ConflictCode.DOUBLE_BOOKING for c in conflicts)


def test_no_conflict_when_disjoint():
    """겹치지 않는 교대(09-12, 13-16, 둘 다 휴게 불필요) → 충돌 0."""
    shifts = [_shift("a", "s1", 9, 12), _shift("b", "s1", 13, 16)]
    assert detect_conflicts(shifts) == ()


def test_different_staff_same_time_not_conflict():
    """다른 직원이 같은 시간이면 중복 배정 아님."""
    shifts = [_shift("a", "s1", 9, 13), _shift("b", "s2", 9, 13)]
    assert not any(c.code is ConflictCode.DOUBLE_BOOKING for c in detect_conflicts(shifts))


def test_insufficient_break_conflict():
    """근로 8h인데 휴게 0 → INSUFFICIENT_BREAK 충돌."""
    shifts = [_shift("a", "s1", 9, 17, brk=0)]  # gross 8h, 휴게0 → 근로 8h, 60분 필요
    conflicts = detect_conflicts(shifts)
    assert any(c.code is ConflictCode.INSUFFICIENT_BREAK for c in conflicts)
