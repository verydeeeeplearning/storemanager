"""LAB-01 5인 미만 사업장 가산 면제 — 근로기준법 제11조 적용범위 (PLAN_36 Phase6).

상시근로자 5인 미만 사업장은 연장·야간·휴일 가산(제56조)이 적용되지 않는다
(BASE·주휴수당은 규모 무관). 상시근로자 수 미상이면 추정하지 않고
InsufficientInputError로 fail-closed 한다(추정 금지).
"""

from datetime import datetime

import pytest
from src.domain.entities.payroll import PayItem, PayrollInput
from src.domain.entities.shift import Shift
from src.domain.errors import InsufficientInputError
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
        shift_id=f"sh-{day}-{sh}",
        staff_id="staff-1",
        start_at=datetime(2026, 6, day, sh, 0),
        end_at=datetime(2026, 6, day, eh, 0)
        if eh > sh
        else datetime(2026, 6, day + 1, eh, 0),
        break_minutes=break_min,
    )


def _input(*shifts: Shift, headcount: int | None, wage: int = 10000) -> PayrollInput:
    return PayrollInput(
        staff_id="staff-1",
        month="2026-06",
        hourly_wage=wage,
        rate_set_ref=RATES.effective_from,
        worked_shifts=tuple(shifts),
        regular_headcount=headcount,
    )


def test_headcount_unknown_raises_insufficient_input():
    inp = _input(_shift(25, 10, 20, break_min=60), headcount=None)
    with pytest.raises(InsufficientInputError):
        compute_payslip(inp, RATES)


def test_under_five_exempts_overtime():
    # 10:00-20:00 break60 → 실근로 9h, 연장 1h. 5인 미만 → OVERTIME 0(BASE는 유지).
    slip = compute_payslip(_input(_shift(25, 10, 20, break_min=60), headcount=4), RATES)
    assert slip.items[PayItem.BASE] == 90000  # 9h * 10000 (규모 무관)
    assert slip.items[PayItem.OVERTIME] == 0


def test_five_or_more_applies_overtime():
    slip = compute_payslip(_input(_shift(25, 10, 20, break_min=60), headcount=5), RATES)
    assert slip.items[PayItem.OVERTIME] == 5000  # 1h * 10000 * 0.5


def test_under_five_exempts_night():
    # 20:00-02:00 6h, 야간 22-02 = 4h. 5인 미만 → NIGHT 0.
    slip = compute_payslip(_input(_shift(25, 20, 2), headcount=4), RATES)
    assert slip.items[PayItem.BASE] == 60000  # 6h (규모 무관)
    assert slip.items[PayItem.NIGHT] == 0


def test_five_or_more_applies_night():
    slip = compute_payslip(_input(_shift(25, 20, 2), headcount=5), RATES)
    assert slip.items[PayItem.NIGHT] == 20000  # 4h * 10000 * 0.5


def test_weekly_holiday_applies_regardless_of_headcount():
    # 같은 주(23·24·25) 각 6h = 18h ≥ 15h, 무결근 → 주휴 min(8, 18/40*8=3.6)=3.6h.
    # 주휴수당(제55조)은 5인 미만도 규모 무관 적용.
    slip = compute_payslip(
        _input(_shift(23, 10, 16), _shift(24, 10, 16), _shift(25, 10, 16), headcount=4),
        RATES,
    )
    assert slip.items[PayItem.WEEKLY_HOLIDAY] == 36000  # 3.6h * 10000
