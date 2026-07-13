"""LAB-01 §56 휴일 단계 가산 + 근로자의날 유급휴일 특례 (PLAN_36 Phase6).

휴일근로 8시간 이내는 통상임금 0.5, 초과분은 1.0(휴일 0.5 + 연장 0.5) 가산한다(제56조).
flat 0.5 회귀를 방지한다. 근로자의날(근로자의날제정법)은 상시근로자 5인 미만 사업장에도
유급휴일 특례가 적용된다(공휴일 유급휴일은 5인 이상만).
"""

from datetime import date, datetime

from src.domain.entities.payroll import PayItem, PayrollInput
from src.domain.entities.shift import Shift
from src.domain.services.labor_payroll import LaborRateSet, compute_payslip

RATES = LaborRateSet(
    effective_from="2026-01-01",
    pension_rate=0.05,
    health_rate=0.03,
    employment_rate=0.01,
    long_term_care_rate=0.005,
    minimum_wage_hourly=9000,
)


def _shift(day: int, sh: int, eh: int, *, break_min: int = 0) -> Shift:
    return Shift(
        shift_id=f"h-{day}-{sh}",
        staff_id="staff-1",
        start_at=datetime(2026, 5, day, sh, 0),
        end_at=datetime(2026, 5, day, eh, 0),
        break_minutes=break_min,
    )


def _input(*shifts: Shift, headcount: int, wage: int = 10000) -> PayrollInput:
    return PayrollInput(
        staff_id="staff-1",
        month="2026-05",
        hourly_wage=wage,
        rate_set_ref=RATES.effective_from,
        worked_shifts=tuple(shifts),
        regular_headcount=headcount,
    )


def test_holiday_stepped_premium_within_and_beyond_8h():
    # 공휴일(어린이날) 10:00-20:00 break60 → 9h. within 8h*0.5 + beyond 1h*1.0.
    hol = date(2026, 5, 5)
    slip = compute_payslip(
        _input(_shift(5, 10, 20, break_min=60), headcount=5),
        RATES,
        holiday_dates=frozenset({hol}),
    )
    # 8*10000*0.5 + 1*10000*(0.5+0.5) = 40000 + 10000 = 50000
    assert slip.items[PayItem.HOLIDAY] == 50000


def test_holiday_overtime_premium_is_not_double_counted_in_gross():
    hol = date(2026, 5, 5)
    slip = compute_payslip(
        _input(_shift(5, 10, 20, break_min=60), headcount=5),
        RATES,
        holiday_dates=frozenset({hol}),
    )
    assert slip.items[PayItem.OVERTIME] == 0
    assert slip.gross == 140000  # base 90000 + holiday/overtime premiums 50000


def test_flat_half_regression_guard():
    # flat 0.5 방식이면 9h*10000*0.5 = 45000. 단계 가산이면 45000이 아니어야 한다.
    hol = date(2026, 5, 5)
    slip = compute_payslip(
        _input(_shift(5, 10, 20, break_min=60), headcount=5),
        RATES,
        holiday_dates=frozenset({hol}),
    )
    assert slip.items[PayItem.HOLIDAY] != 45000


def test_public_holiday_exempt_under_five():
    # 공휴일 유급휴일(관공서 공휴일 → 근로기준법 §55②)은 5인 이상만 → 5인 미만은 휴일가산 0.
    hol = date(2026, 5, 5)
    slip = compute_payslip(
        _input(_shift(5, 10, 18), headcount=4),  # 8h
        RATES,
        holiday_dates=frozenset({hol}),
    )
    assert slip.items[PayItem.HOLIDAY] == 0


def test_laborers_day_special_applies_under_five():
    # 근로자의날은 규모 무관 유급휴일 특례 → 5인 미만도 휴일가산 적용.
    ld = date(2026, 5, 1)
    slip = compute_payslip(
        _input(_shift(1, 10, 18), headcount=4),  # 8h
        RATES,
        laborers_day_dates=frozenset({ld}),
    )
    assert slip.items[PayItem.HOLIDAY] == 40000  # 8*10000*0.5
