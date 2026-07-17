from dataclasses import replace
from datetime import datetime

import pytest
from src.domain.entities.attendance import AttendanceLedger
from src.domain.entities.payroll import PayItem, PayrollInput
from src.domain.entities.shift import Shift
from src.domain.errors import InsufficientInputError
from src.domain.services.labor_payroll import (
    LaborRateSet,
    compute_payslip,
    draft_filing,
)
from src.domain.value_objects.attendance import AttendanceStatus

RATES = LaborRateSet(
    effective_from="2026-01-01",
    pension_rate=0.05,
    health_rate=0.03,
    employment_rate=0.01,
    long_term_care_rate=0.005,  # ⚠️DRAFT — 노무사 사인오프 게이트(lab01_calc_accuracy)
    minimum_wage_hourly=9000,  # ⚠️DRAFT — 테스트 시급(10000) 미만이라 하한 무영향
)


def _shift(day: int, sh: int, eh: int, *, break_min: int = 0) -> Shift:
    return Shift(
        shift_id=f"sh-{day}-{sh}",
        staff_id="staff-1",
        start_at=datetime(2026, 6, day, sh, 0),
        end_at=datetime(2026, 6, day, eh, 0) if eh > sh else datetime(2026, 6, day + 1, eh, 0),
        break_minutes=break_min,
    )


def _input(*shifts: Shift, wage: int = 10000, headcount: int = 5) -> PayrollInput:
    return PayrollInput(
        staff_id="staff-1",
        month="2026-06",
        hourly_wage=wage,
        rate_set_ref=RATES.effective_from,
        worked_shifts=tuple(shifts),
        regular_headcount=headcount,
    )


def test_overtime_premium_beyond_8h():
    # 10:00-20:00, 휴게 60분 → 실근로 9h, 연장 1h
    slip = compute_payslip(_input(_shift(25, 10, 20, break_min=60)), RATES)
    assert slip.items[PayItem.BASE] == 90000  # 9h * 10000
    assert slip.items[PayItem.OVERTIME] == 5000  # 1h * 10000 * 0.5


def test_weekly_40h_boundary_has_no_overtime():
    slip = compute_payslip(
        _input(*(_shift(day, 10, 18) for day in range(22, 27))),
        RATES,
    )
    assert slip.items[PayItem.OVERTIME] == 0


def test_weekly_hours_beyond_40_are_overtime():
    slip = compute_payslip(
        _input(
            *(_shift(day, 10, 18) for day in range(22, 27)),
            _shift(27, 10, 11),
        ),
        RATES,
    )
    assert slip.items[PayItem.OVERTIME] == 5000  # 1h * 10000 * 0.5


def test_weekly_overtime_does_not_double_count_daily_overtime():
    slip = compute_payslip(
        _input(*(_shift(day, 10, 19) for day in range(22, 27))),
        RATES,
    )
    # 45h total: daily overtime 5h and weekly overtime 5h are the same hours.
    assert slip.items[PayItem.OVERTIME] == 25000


def test_night_premium_22_to_06():
    # 20:00-02:00(익일) 6h, 야간 22-02 = 4h
    slip = compute_payslip(_input(_shift(25, 20, 2)), RATES)
    assert slip.items[PayItem.BASE] == 60000  # 6h
    assert slip.items[PayItem.NIGHT] == 20000  # 4h * 10000 * 0.5


def test_weekly_holiday_when_over_threshold_and_no_absent():
    # 같은 주(2026-06-23 화·24 수·25 목) 각 6h = 18h ≥ 15h → 주휴 min(8, 18/40*8=3.6)=3.6h
    slip = compute_payslip(
        _input(_shift(23, 10, 16), _shift(24, 10, 16), _shift(25, 10, 16)), RATES
    )
    assert slip.items[PayItem.WEEKLY_HOLIDAY] == 36000  # 3.6h * 10000


def test_missing_clock_record_does_not_infer_absence_for_weekly_holiday():
    payroll_input = replace(
        _input(_shift(23, 10, 16), _shift(24, 10, 16), _shift(25, 10, 16)),
        ledger=AttendanceLedger(
            staff_id="staff-1",
            month="2026-06",
            by_status={AttendanceStatus.RECORD_MISSING: 1},
        ),
    )

    slip = compute_payslip(payroll_input, RATES)

    assert slip.items[PayItem.WEEKLY_HOLIDAY] == 36000


def test_human_confirmed_absence_blocks_weekly_holiday():
    payroll_input = replace(
        _input(_shift(23, 10, 16), _shift(24, 10, 16), _shift(25, 10, 16)),
        ledger=AttendanceLedger(
            staff_id="staff-1",
            month="2026-06",
            by_status={AttendanceStatus.CONFIRMED_ABSENCE: 1},
        ),
    )

    slip = compute_payslip(payroll_input, RATES)

    assert slip.items[PayItem.WEEKLY_HOLIDAY] == 0


def test_no_weekly_holiday_below_threshold():
    slip = compute_payslip(_input(_shift(25, 10, 16)), RATES)  # 6h < 15h
    assert slip.items[PayItem.WEEKLY_HOLIDAY] == 0


def test_deductions_and_net_consistent():
    slip = compute_payslip(_input(_shift(25, 10, 18)), RATES)  # 8h, OT 0
    assert slip.items[PayItem.BASE] == 80000
    assert slip.gross == 80000
    assert slip.deductions["pension"] == 4000  # 80000*0.05
    assert slip.deductions["health"] == 2400
    assert slip.deductions["employment"] == 800
    assert slip.deductions["long_term_care"] == 400  # 80000*0.005
    assert slip.net == 80000 - (4000 + 2400 + 800 + 400)


def test_minimum_wage_floor_lifts_below_minimum():
    rates = replace(RATES, minimum_wage_hourly=12000)  # 시급 10000 < 하한 12000
    slip = compute_payslip(_input(_shift(25, 10, 18)), rates)  # 8h
    assert slip.items[PayItem.BASE] == 96000  # 8h * 12000(하한 적용)


def test_missing_long_term_care_rate_fails_closed():
    rates = replace(RATES, long_term_care_rate=None)
    with pytest.raises(InsufficientInputError):
        compute_payslip(_input(_shift(25, 10, 18)), rates)


def test_missing_minimum_wage_fails_closed():
    rates = replace(RATES, minimum_wage_hourly=None)
    with pytest.raises(InsufficientInputError):
        compute_payslip(_input(_shift(25, 10, 18)), rates)


def test_rate_set_version_recorded_in_rule_ref():
    slip = compute_payslip(_input(_shift(25, 10, 18)), RATES)
    assert "2026-01-01" in slip.rule_ref


def test_draft_filing_is_always_draft():
    draft = draft_filing("4대보험_취득신고", "payload-ref")
    assert draft.status == "draft"
