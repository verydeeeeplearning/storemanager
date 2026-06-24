"""노무/급여 결정론 계산 — PLAN_36 LAB-01 §7.3. LLM 없음, 추정 없음.

세무(MON-01)와 동일: 법정 계산식은 코드(MutabilityTier T0), 법정 *값*(요율·배수·한도)은
LaborRateSet(RULE-DATA, effective_from 버전)으로 주입 — 하드코딩 금지. AI는 계산/초안만,
제출/판단은 LaborerOutsourcingPort 핸드오프(R4 자동제출 금지).

조문 근거: 제55조(주휴)·제56조(연장·야간·휴일 가산).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from ..entities.payroll import LaborFilingDraft, PayItem, PayrollInput, Payslip
from ..entities.shift import Shift
from ..value_objects.attendance import AttendanceStatus

_PRECISION = 6
_RULE_REF = "근로기준법 제55·56조"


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
    holiday_premium: float = 0.5  # 휴일 가산
    weekly_holiday_threshold_hours: float = 15.0  # 주 15h↑ 주휴 발생(제55조)
    daily_regular_hours: float = 8.0  # 1일 소정근로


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


def compute_payslip(
    inp: PayrollInput,
    rate_set: LaborRateSet,
    *,
    holiday_dates: frozenset[date] = frozenset(),
) -> Payslip:
    """결정론 급여명세서 산출. 모든 법정값은 rate_set(버전) 참조."""
    wage = inp.hourly_wage
    regular_hours = 0.0
    overtime_hours = 0.0
    night_hours = 0.0
    holiday_hours = 0.0
    weekly: dict[tuple[int, int], float] = defaultdict(float)

    for shift in inp.worked_shifts:
        worked = shift.worked_hours
        regular_hours += worked
        overtime_hours += _overtime_hours(shift, rate_set.daily_regular_hours)
        night_hours += _night_hours(shift.start_at, shift.end_at)
        if shift.start_at.date() in holiday_dates:
            holiday_hours += worked
        iso = shift.start_at.isocalendar()
        weekly[(iso[0], iso[1])] += worked

    # 주휴수당(제55조): 주 소정 15h↑ 주에 대해 (주 소정/40)*8h, 8h 상한. 개근(무단결근 0) 조건.
    absent = 0
    if inp.ledger is not None:
        absent = inp.ledger.by_status.get(AttendanceStatus.ABSENT, 0)
    weekly_holiday_hours = 0.0
    if absent == 0:
        for hours in weekly.values():
            if hours >= rate_set.weekly_holiday_threshold_hours:
                weekly_holiday_hours += min(8.0, hours / 40.0 * 8.0)

    base = round(regular_hours * wage)
    overtime_pay = round(overtime_hours * wage * rate_set.overtime_premium)
    night_pay = round(night_hours * wage * rate_set.night_premium)
    holiday_pay = round(holiday_hours * wage * rate_set.holiday_premium)
    weekly_holiday_pay = round(weekly_holiday_hours * wage)

    items: dict[PayItem, int] = {
        PayItem.BASE: base,
        PayItem.OVERTIME: overtime_pay,
        PayItem.NIGHT: night_pay,
        PayItem.HOLIDAY: holiday_pay,
        PayItem.WEEKLY_HOLIDAY: weekly_holiday_pay,
    }
    gross = sum(items.values())

    deductions: dict[str, int] = {
        "pension": round(gross * rate_set.pension_rate),
        "health": round(gross * rate_set.health_rate),
        "employment": round(gross * rate_set.employment_rate),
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


def total_premium_hours(shifts: Sequence[Shift], rate_set: LaborRateSet) -> dict[str, float]:
    """진단용 — 연장·야간 시간 합(테스트/검증 보조)."""
    ot = sum(_overtime_hours(s, rate_set.daily_regular_hours) for s in shifts)
    night = sum(_night_hours(s.start_at, s.end_at) for s in shifts)
    return {"overtime": round(ot, _PRECISION), "night": round(night, _PRECISION)}
