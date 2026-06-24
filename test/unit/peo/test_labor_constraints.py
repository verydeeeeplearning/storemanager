"""근로기준법 제약 전수 케이스 — 위반 0 보장 + 추정 금지(결정적 룰엔진).

PLAN: PLAN_05 Phase 1 · SPEC §8.2 · §14.2
수용 기준:
  - 주52h 초과·휴게 미준수·연속근무·야간(연소자)·연소자 한도 위반 케이스 표 전수
  - 준수 스케줄 위반 0 보장(결정적, LLM 금지)
  - 입력 불충분(프로필 부재) → InsufficientInputError raise, LLM fallback 경로 없음
"""

from datetime import datetime

import pytest
from src.domain.entities.shift import ConstraintCode, Shift, StaffProfile
from src.domain.errors import InsufficientInputError
from src.domain.services.labor_constraints import (
    DEFAULT_LIMITS,
    check_labor_constraints,
    required_break_minutes,
)

# 2026-06-15 = 월요일(ISO week 25). 케이스 날짜 기준점.
_MON = 15


def _shift(staff: str, day: int, start_h: int, end_h: int, *, brk: int = 0, sid: str = "") -> Shift:
    """간이 교대 생성: 2026-06-{day} start_h~end_h, 휴게 brk분. end_h=24는 익일 00:00."""
    return Shift(
        shift_id=sid or f"{staff}-{day}-{start_h}",
        staff_id=staff,
        start_at=datetime(2026, 6, day, start_h, 0),
        end_at=datetime(2026, 6, day + end_h // 24, end_h % 24, 0),
        break_minutes=brk,
    )


def _codes(shifts: list[Shift], profiles: dict[str, StaffProfile]) -> set[ConstraintCode]:
    return {v.code for v in check_labor_constraints(shifts, profiles=profiles)}


def test_compliant_schedule_zero_violation():
    """월~금 09:00-18:00(근로 8h, 휴게 60분), 성인 → 위반 0건(준수 보장)."""
    staff = "s1"
    shifts = [_shift(staff, _MON + i, 9, 18, brk=60) for i in range(5)]  # 5일 연속, 주40h
    violations = check_labor_constraints(shifts, profiles={staff: StaffProfile(staff)})
    assert violations == ()


def test_weekly_hours_exceeded_over_52():
    """6일 × 근로 9h = 54h > 52h → WEEKLY_HOURS_EXCEEDED."""
    staff = "s1"
    shifts = [_shift(staff, _MON + i, 9, 19, brk=60) for i in range(6)]  # 일 9h × 6 = 54h
    codes = _codes(shifts, {staff: StaffProfile(staff)})
    assert ConstraintCode.WEEKLY_HOURS_EXCEEDED in codes


def test_weekly_hours_boundary_52_ok():
    """주 정확히 52h(경계)는 위반 아님 — 초과(>)만 위반."""
    staff = "s1"
    # 5일 × 8h(휴게60) = 40h + 6일째 12h(근로12, 휴게60→gross13) = 52h 정확
    shifts = [_shift(staff, _MON + i, 9, 18, brk=60) for i in range(5)]
    shifts.append(_shift(staff, _MON + 5, 8, 21, brk=60, sid="s1-sat"))  # gross13-1=12h
    codes = _codes(shifts, {staff: StaffProfile(staff)})
    assert ConstraintCode.WEEKLY_HOURS_EXCEEDED not in codes


def test_insufficient_break_8h_needs_60():
    """근로 8h인데 휴게 30분 → INSUFFICIENT_BREAK (제54조 8h→60분)."""
    staff = "s1"
    shift = _shift(staff, _MON, 9, 17, brk=30)  # gross8 - 0.5 = 7.5h... 정확히 8h 만들기:
    shift = Shift(
        shift_id="s1-x",
        staff_id=staff,
        start_at=datetime(2026, 6, _MON, 9, 0),
        end_at=datetime(2026, 6, _MON, 17, 30),
        break_minutes=30,  # gross 8.5h - 0.5 = 8.0h 근로 → 60분 필요
    )
    codes = _codes([shift], {staff: StaffProfile(staff)})
    assert ConstraintCode.INSUFFICIENT_BREAK in codes


def test_break_boundaries_ok():
    """근로 8h/휴게60, 근로 4h/휴게30, 근로 3h/휴게0 → 모두 준수."""
    staff = "s1"
    ok8 = _shift(staff, _MON, 9, 18, brk=60)  # 근로 8h, 휴게 60
    ok4 = _shift(staff, _MON + 1, 9, 13, brk=30, sid="ok4")  # gross4 -0.5=3.5h <4 → 휴게0 필요
    ok4b = Shift(  # 근로 정확히 4h, 휴게 30
        shift_id="ok4b",
        staff_id=staff,
        start_at=datetime(2026, 6, _MON + 2, 9, 0),
        end_at=datetime(2026, 6, _MON + 2, 13, 30),
        break_minutes=30,
    )
    ok3 = _shift(staff, _MON + 3, 9, 12, brk=0, sid="ok3")  # 근로 3h → 휴게 0 필요
    codes = _codes([ok8, ok4, ok4b, ok3], {staff: StaffProfile(staff)})
    assert ConstraintCode.INSUFFICIENT_BREAK not in codes


def test_required_break_table():
    """휴게 한도 테이블 경계: 3h→0, 4h→30, 7.99h→30, 8h→60."""
    assert required_break_minutes(3.0) == 0
    assert required_break_minutes(4.0) == 30
    assert required_break_minutes(7.99) == 30
    assert required_break_minutes(8.0) == 60


def test_consecutive_days_exceeded_7():
    """7일 연속근무(주휴일 미보장) → CONSECUTIVE_DAYS_EXCEEDED."""
    staff = "s1"
    shifts = [_shift(staff, _MON + i, 9, 11) for i in range(7)]  # 일 2h(휴게 불필요) × 7일
    codes = _codes(shifts, {staff: StaffProfile(staff)})
    assert ConstraintCode.CONSECUTIVE_DAYS_EXCEEDED in codes


def test_consecutive_days_6_ok():
    """6일 연속은 주휴일 보장 → 위반 아님."""
    staff = "s1"
    shifts = [_shift(staff, _MON + i, 9, 11) for i in range(6)]
    codes = _codes(shifts, {staff: StaffProfile(staff)})
    assert ConstraintCode.CONSECUTIVE_DAYS_EXCEEDED not in codes


def test_minor_night_work_prohibited():
    """연소자 야간(22:00~) 배정 → MINOR_NIGHT_WORK (제70조)."""
    staff = "minor1"
    shift = _shift(staff, _MON, 22, 24, sid="night")  # 22:00-24:00 야간 2h
    codes = _codes([shift], {staff: StaffProfile(staff, is_minor=True)})
    assert ConstraintCode.MINOR_NIGHT_WORK in codes


def test_adult_night_work_is_legal():
    """성인 야간근로는 합법 — 제약 위반 아님(가산수당은 PEO-02 계산 영역)."""
    staff = "adult1"
    shift = _shift(staff, _MON, 22, 24, sid="night")
    codes = _codes([shift], {staff: StaffProfile(staff, is_minor=False)})
    assert ConstraintCode.MINOR_NIGHT_WORK not in codes


def test_minor_daily_hours_exceeded():
    """연소자 1일 8h(>7h 한도) → MINOR_HOURS_EXCEEDED (제69조)."""
    staff = "minor1"
    shift = _shift(staff, _MON, 9, 18, brk=60)  # 근로 8h > 연소자 7h
    codes = _codes([shift], {staff: StaffProfile(staff, is_minor=True)})
    assert ConstraintCode.MINOR_HOURS_EXCEEDED in codes


def test_insufficient_input_raises_no_llm_fallback():
    """프로필 부재 직원 → InsufficientInputError. 추정으로 빈 결과 반환 금지."""
    shift = _shift("ghost", _MON, 9, 18, brk=60)
    with pytest.raises(InsufficientInputError):
        check_labor_constraints([shift], profiles={})  # 'ghost' 프로필 없음


def test_default_limits_versioned():
    """한도 테이블은 effective_from으로 버전관리(법 개정 추적)."""
    assert DEFAULT_LIMITS.effective_from == "2021-07-01"
    assert DEFAULT_LIMITS.max_weekly_hours == 52.0


def test_weekly_hours_across_week_boundary_detected():
    """주 경계(토~목)를 가로지르는 66h도 연속 7일 윈도우로 검출(거짓 0 방지)."""
    staff = "s1"
    # 6/20(토)~6/25(목) 6일 × 근로 11h(gross12-휴게60) = 66h. ISO 월요일주로는 분산되나 검출돼야.
    shifts = [_shift(staff, 20 + i, 9, 21, brk=60) for i in range(6)]
    codes = _codes(shifts, {staff: StaffProfile(staff)})
    assert ConstraintCode.WEEKLY_HOURS_EXCEEDED in codes


def test_overnight_shift_counts_end_day_for_consecutive():
    """자정 넘는 교대의 종료일도 근무일로 세어 7일 연속(주휴일 미보장) 검출."""
    staff = "s1"
    shifts = [_shift(staff, _MON + i, 9, 11) for i in range(5)]  # 월~금 2h
    shifts.append(_shift(staff, _MON + 5, 22, 30, brk=60, sid="ovn"))  # 토22:00→일06:00
    codes = _codes(shifts, {staff: StaffProfile(staff)})
    assert ConstraintCode.CONSECUTIVE_DAYS_EXCEEDED in codes  # 월~일 7일 연속


def test_minor_weekly_hours_isolated_from_daily():
    """연소자 일일 한도(7h)는 만족하나 주 35h만 초과 → 주 위반 검출(연속7일 detail)."""
    staff = "minor1"
    # 6일 × 근로 6h(gross6.5-휴게30, 일일 6≤7 OK) = 36h > 35h
    shifts = [_shift(staff, _MON + i, 9, 16, brk=30) for i in range(6)]
    violations = check_labor_constraints(
        shifts, profiles={staff: StaffProfile(staff, is_minor=True)}
    )
    weekly_minor = [
        v
        for v in violations
        if v.code is ConstraintCode.MINOR_HOURS_EXCEEDED and "연속7일" in v.detail
    ]
    assert weekly_minor  # 주 한도 분기 격리 검출


def test_minor_night_work_cross_midnight():
    """연소자 자정 교차 야간(22:00→익일 02:00) → MINOR_NIGHT_WORK."""
    staff = "minor1"
    shift = _shift(staff, _MON, 22, 26, brk=30, sid="ovn")  # 4h, 자정 교차
    codes = _codes([shift], {staff: StaffProfile(staff, is_minor=True)})
    assert ConstraintCode.MINOR_NIGHT_WORK in codes


def test_minor_early_morning_is_night():
    """연소자 새벽(00:00-06:00) → 야간근로 판정(MINOR_NIGHT_WORK)."""
    staff = "minor1"
    shift = _shift(staff, _MON, 0, 6, brk=30, sid="dawn")
    codes = _codes([shift], {staff: StaffProfile(staff, is_minor=True)})
    assert ConstraintCode.MINOR_NIGHT_WORK in codes


def test_adult_cross_midnight_not_minor_night():
    """성인 자정 교차 야간은 합법 — MINOR_NIGHT_WORK 아님."""
    staff = "a"
    shift = _shift(staff, _MON, 22, 26, brk=30, sid="ovn")
    codes = _codes([shift], {staff: StaffProfile(staff)})
    assert ConstraintCode.MINOR_NIGHT_WORK not in codes
