"""근로기준법 제약 체크 + 스케줄 충돌 감지 — 결정적(LLM 없음).

PLAN_05 PEO-01 Phase 1 · SPEC §8.2 · §14.2.

원칙:
- 도메인 순수: 외부 의존 0, now() 미사용(시간은 Shift에 주입).
- 한도는 RULE-DATA 테이블(LaborLimits, effective_from으로 개정 버전관리).
- **근로기준법 위반 0 보장이 목표(MUST)**. 위반은 추정 없이 결정적으로 *전수* 산출한다.
- 입력 불충분 시 추정(LLM fallback) 금지 → InsufficientInputError(사람 입력 요청).
- 본 모듈이 제약 로직의 **단일 캡슐화 지점(PLAN_31 T5-F2)** — 우회 경로 없음.

자정·주 경계 안전성(거짓 0 방지):
- 자정을 넘는 교대의 실근로는 점유 캘린더 날짜별로 분해해(`_worked_by_date`) 각 날짜·주에
  올바르게 귀속한다(교대 전체를 시작일의 주에 통째로 더하지 않는다).
- 주52h(제53조)·연소자 주35h(제69조)는 사업장이 정한 주 시작요일을 알 수 없으므로 **임의의
  연속 7일** 슬라이딩 윈도우 최대합으로 검사한다 — 어떤 주 정의에서도 실제 위반을 놓치지
  않는 보수적(zero false-negative) 방식이다(과탐은 L1 의견제공이라 사람이 확인).
- 연속근무(제55조)는 교대가 점유한 모든 캘린더 날짜를 세어 자정 교차 근무일을 누락하지 않는다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import combinations

from src.domain.entities.shift import (
    ConflictCode,
    ConstraintCode,
    ConstraintViolation,
    ScheduleConflict,
    Shift,
    StaffProfile,
)
from src.domain.errors import InsufficientInputError

#: 이 초안이 **어떤 규칙집합으로 평가됐는지**를 기록에 남기는 값 (PLAN_54 C6 Phase 4).
#:
#: 🔴 이 상수가 없어서 `CreateScheduleDraftBody.ruleset_version` 을 **호출자가 지어내고**
#:    있었다(테스트는 `"labor-rules:test-v1"`). 규칙을 실제로 적용하는 것은 이 모듈인데
#:    "무슨 규칙으로 봤는가" 는 클라이언트가 적는 구조라, 기록이 사실과 어긋날 수 있다.
#: 🔒 `margin_observation.RULESET_VERSION` 과 같은 자리·같은 규약이다 — 규칙을 캡슐화한
#:    모듈이 자기 버전을 소유한다.
#: ⚠️ **서버는 이 값을 검증하지 않는다.** 지금은 받은 문자열을 그대로 저장한다. 그래서
#:    제품 경로가 이 상수만 보내는지를 `test_contract_enum_label_parity` 가 대신 고정한다.
RULESET_VERSION = "f03.labor-constraints.v1"

_PRECISION = 6


@dataclass(frozen=True)
class LaborLimits:
    """근로기준법 한도 테이블(RULE-DATA). effective_from으로 법 개정 버전관리.

    조문 근거: 제53조(연장근로 제한)·제54조(휴게)·제55조(주휴일)·제56조(야간)·
    제69조(연소자 근로시간)·제70조(연소자·임산부 야간/휴일근로 제한).
    """

    effective_from: str
    max_weekly_hours: float = 52.0  # 제53조: 법정 40 + 연장 12
    weekly_window_days: int = 7  # 제53조 '1주' — 임의 연속 7일(주 시작요일 무가정)
    break_threshold_4h: float = 4.0  # 제54조: 근로 4h → 휴게 30분
    break_threshold_8h: float = 8.0  # 제54조: 근로 8h → 휴게 60분
    break_min_4h: int = 30
    break_min_8h: int = 60
    max_consecutive_days: int = 6  # 제55조: 7일 중 1일 유급휴일(주휴일)
    night_start_hour: int = 22  # 제56조: 야간 22:00~06:00
    night_end_hour: int = 6
    minor_max_daily_hours: float = 7.0  # 제69조: 연소자 1일 7h(연장 합의 시 8)
    minor_max_weekly_hours: float = 35.0  # 제69조: 연소자 1주 35h(연장 합의 시 40)


# 주52h 전면 시행(5인 이상 사업장, 2021-07-01 영세사업장 포함 확대) 기준 기본 한도.
DEFAULT_LIMITS = LaborLimits(effective_from="2021-07-01")


def required_break_minutes(worked_hours: float, *, limits: LaborLimits = DEFAULT_LIMITS) -> int:
    """실근로시간에 대한 법정 최소 휴게(분). 제54조: 8h→60, 4h→30, 그 미만→0."""
    if worked_hours >= limits.break_threshold_8h:
        return limits.break_min_8h
    if worked_hours >= limits.break_threshold_4h:
        return limits.break_min_4h
    return 0


def overlaps_night(shift: Shift, *, limits: LaborLimits = DEFAULT_LIMITS) -> bool:
    """교대가 야간시간대(22:00~06:00)와 한 순간이라도 겹치면 True(자정 교차 포함)."""
    start, end = shift.start_at, shift.end_at
    day = start.date() - timedelta(days=1)  # 전일 22:00 밴드가 당일 새벽에 걸칠 수 있음
    last = end.date()
    while day <= last:
        midnight = datetime.combine(day, datetime.min.time())
        band_start = midnight.replace(hour=limits.night_start_hour)  # day 22:00
        band_end = (midnight + timedelta(days=1)).replace(hour=limits.night_end_hour)  # 익일 06:00
        if start < band_end and end > band_start:
            return True
        day += timedelta(days=1)
    return False


def _worked_by_date(shift: Shift) -> dict[date, float]:
    """교대 실근로시간을 점유 캘린더 날짜별로 분해(자정 교차 대응).

    각 날짜의 gross 점유 비율로 worked_hours를 결정적으로 배분(휴게도 비례 차감됨).
    정확히 자정에 끝나는 교대는 다음 날을 점유하지 않는다.
    """
    start, end = shift.start_at, shift.end_at
    total_seconds = (end - start).total_seconds()
    worked = shift.worked_hours
    out: dict[date, float] = defaultdict(float)
    cursor = start
    while cursor < end:
        next_midnight = datetime.combine(cursor.date() + timedelta(days=1), datetime.min.time())
        segment_end = min(end, next_midnight)
        share = (segment_end - cursor).total_seconds() / total_seconds if total_seconds else 0.0
        out[cursor.date()] += round(worked * share, _PRECISION)
        cursor = segment_end
    return dict(out)


def _max_window_sum(date_worked: Mapping[date, float], *, window_days: int) -> float:
    """임의의 연속 window_days일 내 실근로 최대합(주 시작요일 무가정, 보수적 전수)."""
    days = sorted(date_worked)
    best = 0.0
    for anchor in days:
        total = sum(
            hours for day, hours in date_worked.items() if 0 <= (day - anchor).days < window_days
        )
        best = max(best, total)
    return round(best, _PRECISION)


def _require_profile(staff_id: str, profiles: Mapping[str, StaffProfile]) -> StaffProfile:
    """프로필 부재 시 추정하지 않고 fail-closed(연소자 여부 미상 → 사람 입력 요청)."""
    profile = profiles.get(staff_id)
    if profile is None:
        raise InsufficientInputError(
            f"직원 프로필 없음(연소자 여부 미상): {staff_id} — 추정 금지, 사람 입력 필요"
        )
    return profile


def _max_consecutive_run(dates: Sequence[date]) -> int:
    """정렬된 distinct 날짜에서 최장 연속 근무일 수."""
    if not dates:
        return 0
    longest = run = 1
    for prev, cur in zip(dates, dates[1:], strict=False):
        if (cur - prev).days == 1:
            run += 1
            longest = max(longest, run)
        else:
            run = 1
    return longest


def check_labor_constraints(
    shifts: Sequence[Shift],
    *,
    profiles: Mapping[str, StaffProfile],
    limits: LaborLimits = DEFAULT_LIMITS,
) -> tuple[ConstraintViolation, ...]:
    """교대 집합의 근로기준법 위반을 결정적으로 전수 산출.

    프로필이 없는 직원이 있으면 InsufficientInputError(추정 금지). 반환은
    (staff_id, code, detail) 정렬로 안정적이다. 빈 튜플 = 위반 0(준수).
    """
    violations: list[ConstraintViolation] = []
    by_staff: dict[str, list[Shift]] = defaultdict(list)
    for shift in shifts:
        by_staff[shift.staff_id].append(shift)

    for staff_id, staff_shifts in by_staff.items():
        profile = _require_profile(staff_id, profiles)  # fail-closed(추정 금지)

        # 1) 휴게(제54조) — 교대별
        for shift in staff_shifts:
            req = required_break_minutes(shift.worked_hours, limits=limits)
            if shift.break_minutes < req:
                violations.append(
                    ConstraintViolation(
                        ConstraintCode.INSUFFICIENT_BREAK,
                        staff_id,
                        f"근로 {shift.worked_hours}h 휴게 {shift.break_minutes}<{req}분",
                        "근로기준법 제54조(휴게)",
                    )
                )

        # 자정 교차를 고려한 날짜별 실근로 분해(주·일·연속근무 공용)
        date_worked: dict[date, float] = defaultdict(float)
        for shift in staff_shifts:
            for work_day, hours in _worked_by_date(shift).items():
                date_worked[work_day] += hours

        # 2) 주52h(제53조) — 임의 연속 7일 최대합(보수적, 주 정의 무가정)
        window_total = _max_window_sum(date_worked, window_days=limits.weekly_window_days)
        if window_total > limits.max_weekly_hours:
            violations.append(
                ConstraintViolation(
                    ConstraintCode.WEEKLY_HOURS_EXCEEDED,
                    staff_id,
                    f"{limits.weekly_window_days}일합 {window_total}h>{limits.max_weekly_hours}h",
                    "근로기준법 제53조(연장근로의 제한)",
                )
            )

        # 3) 연속근무(제55조 주휴일) — 점유한 모든 캘린더 날짜
        work_days = sorted(day for day, hours in date_worked.items() if hours > 0)
        run = _max_consecutive_run(work_days)
        if run > limits.max_consecutive_days:
            violations.append(
                ConstraintViolation(
                    ConstraintCode.CONSECUTIVE_DAYS_EXCEEDED,
                    staff_id,
                    f"연속근무 {run}일 > {limits.max_consecutive_days}일(주휴일 미보장)",
                    "근로기준법 제55조(휴일)",
                )
            )

        # 4) 연소자 보호(제69·70조) — 프로필이 연소자일 때만
        if profile.is_minor:
            for shift in staff_shifts:
                if overlaps_night(shift, limits=limits):
                    violations.append(
                        ConstraintViolation(
                            ConstraintCode.MINOR_NIGHT_WORK,
                            staff_id,
                            f"연소자 야간근로 배정({shift.shift_id})",
                            "근로기준법 제70조(야간·휴일 근로의 제한)",
                        )
                    )
            for work_day, hours in date_worked.items():
                total = round(hours, _PRECISION)
                if total > limits.minor_max_daily_hours:
                    violations.append(
                        ConstraintViolation(
                            ConstraintCode.MINOR_HOURS_EXCEEDED,
                            staff_id,
                            f"연소자 1일 {total}h>{limits.minor_max_daily_hours}h ({work_day})",
                            "근로기준법 제69조(근로시간)",
                        )
                    )
            minor_window = _max_window_sum(date_worked, window_days=limits.weekly_window_days)
            if minor_window > limits.minor_max_weekly_hours:
                violations.append(
                    ConstraintViolation(
                        ConstraintCode.MINOR_HOURS_EXCEEDED,
                        staff_id,
                        f"연소자 연속7일 {minor_window}h>{limits.minor_max_weekly_hours}h",
                        "근로기준법 제69조(근로시간)",
                    )
                )

    violations.sort(key=lambda v: (v.staff_id, v.code.value, v.detail))
    return tuple(violations)


def detect_conflicts(
    shifts: Sequence[Shift], *, limits: LaborLimits = DEFAULT_LIMITS
) -> tuple[ScheduleConflict, ...]:
    """스케줄 충돌(중복 배정·휴게 미준수)을 결정적으로 감지.

    - DOUBLE_BOOKING: 동일 직원의 두 교대가 시간상 겹침.
    - INSUFFICIENT_BREAK: 교대 내 법정 휴게 미달(제54조) — 충돌 표면에서도 노출.
    """
    conflicts: list[ScheduleConflict] = []
    by_staff: dict[str, list[Shift]] = defaultdict(list)
    for shift in shifts:
        by_staff[shift.staff_id].append(shift)

    for staff_id, staff_shifts in by_staff.items():
        ordered = sorted(staff_shifts, key=lambda s: (s.start_at, s.end_at, s.shift_id))
        for first, second in combinations(ordered, 2):
            if first.start_at < second.end_at and second.start_at < first.end_at:
                conflicts.append(
                    ScheduleConflict(
                        ConflictCode.DOUBLE_BOOKING,
                        staff_id,
                        f"중복 배정: {first.shift_id} ∩ {second.shift_id}",
                    )
                )
        for shift in ordered:
            req = required_break_minutes(shift.worked_hours, limits=limits)
            if shift.break_minutes < req:
                conflicts.append(
                    ScheduleConflict(
                        ConflictCode.INSUFFICIENT_BREAK,
                        staff_id,
                        f"휴게 미준수: {shift.shift_id} {shift.break_minutes}<{req}분",
                    )
                )

    conflicts.sort(key=lambda c: (c.staff_id, c.code.value, c.detail))
    return tuple(conflicts)
