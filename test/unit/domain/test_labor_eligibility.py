"""LAB-01 연차·퇴직금 자격 결정론 판정 — 근로기준법 §60 / 근로자퇴직급여보장법 §4 (PLAN_36 §9-7).

주 소정근로 15h 임계는 labor_payroll.weekly_holiday_threshold_hours를 재사용한다.
- 연차: 주 15h↑ ∧ 연 출근율 80%↑.
- 퇴직금: 계속근로 1년(365일)↑ ∧ 4주평균 주 15h↑.
경계값(14.9/15.0h·364/365일·79/80%)을 강제하고, 입력 부족 시 '자격없음' 단정 대신
InsufficientInputError로 fail-closed 한다(추정 금지). 실 임계(80%·365일)는 DRAFT.
"""

from datetime import date

import pytest
from src.domain.entities.payroll import EligibilityDetermination, EmploymentTenure
from src.domain.errors import InsufficientInputError
from src.domain.services.labor_eligibility import determine_eligibility
from src.domain.services.labor_payroll import LaborRateSet

RATES = LaborRateSet(
    effective_from="2026-01-01",
    pension_rate=0.05,
    health_rate=0.03,
    employment_rate=0.01,
    long_term_care_rate=0.005,
    minimum_wage_hourly=9000,
    weekly_holiday_threshold_hours=15.0,
    annual_leave_min_attendance_rate=0.8,  # ⚠️DRAFT
    severance_min_service_days=365,  # ⚠️DRAFT
)


def _tenure(
    *,
    service_days: int = 400,
    weekly_hours: float = 20.0,
    attendance: float | None = 0.95,
    perfect_months: int | None = 12,
) -> EmploymentTenure:
    hire = date(2025, 1, 1)
    return EmploymentTenure(
        hire_date=hire,
        reference_date=date.fromordinal(hire.toordinal() + service_days),
        weekly_contracted_hours=weekly_hours,
        attendance_rate=attendance,
        perfect_attendance_months=perfect_months,
    )


def test_returns_determination_when_all_inputs_present():
    det = determine_eligibility(_tenure(), RATES)
    assert isinstance(det, EligibilityDetermination)
    assert det.annual_leave_eligible is True
    assert det.annual_leave_days == 15
    assert det.severance_eligible is True
    assert det.rule_ref


# ── 주 소정근로 15h 경계 (연차·퇴직금 공통) ──
def test_weekly_hours_boundary_below_15_excludes_both():
    det = determine_eligibility(_tenure(weekly_hours=14.9), RATES)
    assert det.annual_leave_eligible is False
    assert det.severance_eligible is False


def test_weekly_hours_boundary_at_15_includes_both():
    det = determine_eligibility(_tenure(weekly_hours=15.0), RATES)
    assert det.annual_leave_eligible is True
    assert det.severance_eligible is True


# ── 계속근로 365일 경계 (퇴직금) ──
def test_service_days_boundary_364_not_severance():
    det = determine_eligibility(_tenure(service_days=364), RATES)
    assert det.severance_eligible is False


def test_service_days_boundary_365_severance():
    det = determine_eligibility(_tenure(service_days=365), RATES)
    assert det.severance_eligible is True


# ── 출근율 80% 경계 (연차) ──
def test_attendance_boundary_79pct_not_annual_leave():
    det = determine_eligibility(_tenure(attendance=0.79, perfect_months=0), RATES)
    assert det.annual_leave_eligible is False
    assert det.annual_leave_days == 0


def test_attendance_boundary_80pct_annual_leave():
    det = determine_eligibility(_tenure(attendance=0.80), RATES)
    assert det.annual_leave_eligible is True
    assert det.annual_leave_days == 15


def test_under_one_year_accrues_one_day_per_perfect_attendance_month():
    det = determine_eligibility(
        _tenure(service_days=300, attendance=0.70, perfect_months=9), RATES
    )
    assert det.annual_leave_eligible is True
    assert det.annual_leave_days == 9


def test_low_attendance_without_monthly_attendance_fails_closed():
    with pytest.raises(InsufficientInputError):
        determine_eligibility(
            _tenure(service_days=300, attendance=0.70, perfect_months=None), RATES
        )


# ── fail-closed: 입력 부족 시 '자격없음' 단정 금지 ──
def test_missing_attendance_rate_fails_closed_not_ineligible():
    with pytest.raises(InsufficientInputError):
        determine_eligibility(_tenure(attendance=None), RATES)


def test_missing_severance_threshold_fails_closed():
    from dataclasses import replace

    rates = replace(RATES, severance_min_service_days=None)
    with pytest.raises(InsufficientInputError):
        determine_eligibility(_tenure(), rates)


def test_missing_annual_leave_threshold_fails_closed():
    from dataclasses import replace

    rates = replace(RATES, annual_leave_min_attendance_rate=None)
    with pytest.raises(InsufficientInputError):
        determine_eligibility(_tenure(), rates)
