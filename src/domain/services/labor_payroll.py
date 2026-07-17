"""노무/급여 결정론 계산 — PLAN_36 LAB-01 §7.3. LLM 없음, 추정 없음.

세무(MON-01)와 동일: 법정 계산식은 코드(MutabilityTier T0), 법정 *값*(요율·배수·한도)은
LaborRateSet(RULE-DATA, effective_from 버전)으로 주입 — 하드코딩 금지. AI는 계산/초안만,
제출/판단은 LaborerOutsourcingPort 핸드오프(R4 자동제출 금지).

조문 근거: 제55조(주휴)·제56조(연장·야간·휴일 가산).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from ..entities.payroll import LaborFilingDraft, PayItem, PayrollInput, Payslip
from ..entities.shift import Shift
from ..errors import InsufficientInputError
from ..value_objects.attendance import AttendanceStatus

_PRECISION = 6
# 제11조(5인 미만 적용범위)·제55조(주휴)·제56조(연장·야간·휴일 단계 가산)·근로자의날제정법.
_RULE_REF = "근로기준법 제11·55·56조·근로자의날제정법"
# 상시근로자 5인 이상이어야 연장·야간·휴일 가산(제56조)이 강제된다(제11조 단서).
_SMALL_BUSINESS_THRESHOLD = 5
_WEEKLY_REGULAR_HOURS = 40.0


@dataclass(frozen=True)
class LaborRateSet:
    """법정값 테이블(RULE-DATA). effective_from으로 연도/개정 버전관리.

    요율/배수/한도는 사람 승인(maker/checker) 후 이 테이블로 주입한다. 코드는 *참조*만 한다.
    근로자 부담 4대보험: 국민연금·건강보험·고용보험(산재는 사업주 부담 → 공제 제외).
    """

    effective_from: str
    pension_rate: float  # 국민연금 근로자부담
    health_rate: float  # 건강보험 근로자부담
    employment_rate: float  # 고용보험 근로자부담
    overtime_premium: float = 0.5  # 연장 가산(통상임금 ×1.5 = base 1.0 + 가산 0.5)
    night_premium: float = 0.5  # 야간 가산
    holiday_premium: float = 0.5  # 휴일 8h 이내 가산(초과분은 +연장가산 = 1.0, 제56조)
    weekly_holiday_threshold_hours: float = 15.0  # 주 15h↑ 주휴 발생(제55조)
    daily_regular_hours: float = 8.0  # 1일 소정근로
    # 장기요양보험 근로자부담 요율(gross 대비). None=미적재 → 계산 fail-closed(하드코딩 금지).
    long_term_care_rate: float | None = None
    # 최저임금 시급(원). None=미적재 → 계산 fail-closed. 시급이 하한 미만이면 하한으로 올린다.
    minimum_wage_hourly: int | None = None
    # 연차 자격 최소 출근율(0~1, §60). None=미적재 → 자격 판정 fail-closed.
    annual_leave_min_attendance_rate: float | None = None
    # 퇴직금 자격 최소 계속근로 일수(퇴직급여법 §4). None=미적재 → 자격 판정 fail-closed.
    severance_min_service_days: int | None = None


def _night_hours(start: datetime, end: datetime) -> float:
    """근무 구간 중 야간(22:00~06:00) 시간. 자정 교차 안전."""
    total = 0.0
    d = start.date() - timedelta(days=1)
    last = end.date() + timedelta(days=1)
    while d <= last:
        night_start = datetime.combine(d, time(22, 0))
        night_end = night_start + timedelta(hours=8)  # 22:00 → 익일 06:00
        overlap = (min(end, night_end) - max(start, night_start)).total_seconds()
        if overlap > 0:
            total += overlap
        d += timedelta(days=1)
    return round(total / 3600, _PRECISION)


def _overtime_hours(shift: Shift, daily_regular: float) -> float:
    """1일 소정근로(기본 8h) 초과분 = 연장."""
    return round(max(0.0, shift.worked_hours - daily_regular), _PRECISION)


def _holiday_pay_for_shift(
    shift: Shift,
    worked: float,
    wage: int,
    rate_set: LaborRateSet,
    *,
    holiday_dates: frozenset[date],
    laborers_day_dates: frozenset[date],
    premiums_apply: bool,
) -> float:
    """제56조 휴일 단계 가산: 8h 이내 holiday_premium, 초과분 +연장가산(=1.0).

    - 근로자의날(laborers_day_dates)은 규모 무관 유급휴일 특례 → 항상 가산.
    - 관공서 공휴일(holiday_dates)은 유급휴일 §55② → 5인 이상(premiums_apply)만 가산.
    - 초과분 연장가산은 5인 이상에서만 더해진다(5인 미만 근로자의날은 휴일가산만).
    """
    d = shift.start_at.date()
    is_laborers = d in laborers_day_dates
    is_public_holiday = d in holiday_dates
    if not (is_laborers or (is_public_holiday and premiums_apply)):
        return 0.0
    within = min(worked, rate_set.daily_regular_hours)
    beyond = max(0.0, worked - rate_set.daily_regular_hours)
    beyond_premium = rate_set.holiday_premium + (
        rate_set.overtime_premium if premiums_apply else 0.0
    )
    return within * wage * rate_set.holiday_premium + beyond * wage * beyond_premium


def compute_payslip(
    inp: PayrollInput,
    rate_set: LaborRateSet,
    *,
    holiday_dates: frozenset[date] = frozenset(),
    laborers_day_dates: frozenset[date] = frozenset(),
) -> Payslip:
    """결정론 급여명세서 산출. 모든 법정값은 rate_set(버전) 참조.

    holiday_dates=관공서 공휴일(유급휴일 §55② — 5인 이상만), laborers_day_dates=근로자의날
    (규모 무관 유급휴일 특례). 상시근로자 수 미상·법정 요율 미적재는 추정하지 않고 fail-closed.
    """
    # 5인 미만 사업장은 연장·야간·휴일 가산이 면제된다(제11조). 규모 미상은 추정 금지(fail-closed).
    if inp.regular_headcount is None:
        raise InsufficientInputError(
            "상시근로자 수 미상 — 5인 미만 가산 면제 판정 불가(추정 금지, 사람 입력 필요)"
        )
    premiums_apply = (
        inp.five_plus_applicable
        if inp.five_plus_applicable is not None
        else inp.regular_headcount >= _SMALL_BUSINESS_THRESHOLD
    )

    # 최저임금 하한: 시급이 하한 미만이면 하한으로 올린다. 하한 미적재는 fail-closed.
    if rate_set.minimum_wage_hourly is None:
        raise InsufficientInputError(
            f"최저임금 미적재(rate_set={rate_set.effective_from}) — 사람 승인 필요"
        )
    wage = max(inp.hourly_wage, rate_set.minimum_wage_hourly)

    regular_hours = 0.0
    night_hours = 0.0
    holiday_pay_accum = 0.0
    weekly: dict[tuple[int, int], float] = defaultdict(float)
    weekly_daily_overtime: dict[tuple[int, int], float] = defaultdict(float)
    weekly_holiday_overtime: dict[tuple[int, int], float] = defaultdict(float)

    for shift in inp.worked_shifts:
        worked = shift.worked_hours
        regular_hours += worked
        daily_overtime = _overtime_hours(shift, rate_set.daily_regular_hours)
        night_hours += _night_hours(shift.start_at, shift.end_at)
        holiday_pay_accum += _holiday_pay_for_shift(
            shift,
            worked,
            wage,
            rate_set,
            holiday_dates=holiday_dates,
            laborers_day_dates=laborers_day_dates,
            premiums_apply=premiums_apply,
        )
        iso = shift.start_at.isocalendar()
        week = (iso[0], iso[1])
        weekly[week] += worked
        weekly_daily_overtime[week] += daily_overtime
        if premiums_apply and shift.start_at.date() in holiday_dates | laborers_day_dates:
            weekly_holiday_overtime[week] += daily_overtime

    overtime_hours = 0.0
    for week, hours in weekly.items():
        # 제56조 일 8h·주 40h 기준 중 큰 초과분만 적용해 같은 시간을 중복 가산하지 않는다.
        statutory_overtime = max(
            weekly_daily_overtime[week], max(0.0, hours - _WEEKLY_REGULAR_HOURS)
        )
        # 휴일 8h 초과분은 HOLIDAY 항목에서 이미 연장 가산까지 지급한다.
        overtime_hours += max(0.0, statutory_overtime - weekly_holiday_overtime[week])

    # 주휴수당(제55조): 주 소정 15h↑ 주에 대해 (주 소정/40)*8h, 8h 상한.
    # clock-in 누락(RECORD_MISSING)은 권리 계산에서 결근으로 추정하지 않는다.
    # 주휴는 규모 무관(5인 미만도 적용).
    absent = 0
    if inp.ledger is not None:
        absent = inp.ledger.by_status.get(AttendanceStatus.CONFIRMED_ABSENCE, 0)
    weekly_holiday_hours = 0.0
    if absent == 0:
        for hours in weekly.values():
            if hours >= rate_set.weekly_holiday_threshold_hours:
                weekly_holiday_hours += min(8.0, hours / 40.0 * 8.0)

    base = round(regular_hours * wage)
    # 5인 미만은 연장·야간 가산 면제(제11조). 휴일 가산은 shift 단위에서 규모 반영.
    overtime_pay = round(overtime_hours * wage * rate_set.overtime_premium) if premiums_apply else 0
    night_pay = round(night_hours * wage * rate_set.night_premium) if premiums_apply else 0
    holiday_pay = round(holiday_pay_accum)
    weekly_holiday_pay = round(weekly_holiday_hours * wage)

    items: dict[PayItem, int] = {
        PayItem.BASE: base,
        PayItem.OVERTIME: overtime_pay,
        PayItem.NIGHT: night_pay,
        PayItem.HOLIDAY: holiday_pay,
        PayItem.WEEKLY_HOLIDAY: weekly_holiday_pay,
    }
    gross = sum(items.values())

    # 장기요양보험 공제(요율 미적재는 fail-closed — 하드코딩 금지).
    if rate_set.long_term_care_rate is None:
        raise InsufficientInputError(
            f"장기요양보험 요율 미적재(rate_set={rate_set.effective_from}) — 사람 승인 필요"
        )
    deductions: dict[str, int] = {
        "pension": round(gross * rate_set.pension_rate),
        "health": round(gross * rate_set.health_rate),
        "employment": round(gross * rate_set.employment_rate),
        "long_term_care": round(gross * rate_set.long_term_care_rate),
    }
    net = gross - sum(deductions.values())

    return Payslip(
        staff_id=inp.staff_id,
        month=inp.month,
        items=items,
        deductions=deductions,
        gross=gross,
        net=net,
        rule_ref=f"{_RULE_REF} (rate_set={rate_set.effective_from})",
    )


def draft_filing(kind: str, payload_ref: str) -> LaborFilingDraft:
    """신고서 *초안*만 생성. 실제 제출은 LaborerOutsourcingPort.handoff 경유(R4 금지)."""
    return LaborFilingDraft(kind=kind, payload_ref=payload_ref, status="draft")
