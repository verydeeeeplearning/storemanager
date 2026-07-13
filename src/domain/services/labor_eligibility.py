"""노무 자격 결정론 판정 — 연차(근로기준법 §60)·퇴직금(퇴직급여법 §4). LLM 없음, 추정 없음.

주 소정근로 15h 임계는 labor_payroll.LaborRateSet.weekly_holiday_threshold_hours를 재사용한다
(중복 정의 금지). 실 임계값(출근율 80%·계속근로 365일)은 RULE-DATA(LaborRateSet)로 주입 —
하드코딩 금지, 미적재 시 fail-closed. AI는 *계산*만, 판단/분쟁은 LaborerOutsourcingPort 위임(R4).

- 연차: 주 15h↑ ∧ 연 출근율 ≥ annual_leave_min_attendance_rate.
- 퇴직금: 4주평균 주 15h↑ ∧ 계속근로 ≥ severance_min_service_days.
"""

from __future__ import annotations

from ..entities.payroll import EligibilityDetermination, EmploymentTenure
from ..errors import InsufficientInputError
from .labor_payroll import LaborRateSet

_RULE_REF = "근로기준법 제60조(연차)·근로자퇴직급여보장법 제4조(퇴직금)"


def determine_eligibility(
    tenure: EmploymentTenure, rate_set: LaborRateSet
) -> EligibilityDetermination:
    """결정론 자격 판정. 임계값 미적재·출근율 미상은 '자격없음' 단정 대신 fail-closed."""
    if rate_set.annual_leave_min_attendance_rate is None:
        raise InsufficientInputError(
            f"연차 출근율 임계 미적재(rate_set={rate_set.effective_from}) — 사람 승인 필요"
        )
    if rate_set.severance_min_service_days is None:
        raise InsufficientInputError(
            f"퇴직금 계속근로 임계 미적재(rate_set={rate_set.effective_from}) — 사람 승인 필요"
        )
    if tenure.attendance_rate is None:
        raise InsufficientInputError("출근율 미상 — 연차 자격 판정 불가(추정 금지, 사람 입력 필요)")

    weekly_ok = tenure.weekly_contracted_hours >= rate_set.weekly_holiday_threshold_hours
    attendance_ok = tenure.attendance_rate >= rate_set.annual_leave_min_attendance_rate
    service_ok = tenure.service_days >= rate_set.severance_min_service_days

    if service_ok and attendance_ok:
        annual_leave_days = 15
        annual_leave_basis = "annual_15_days"
    else:
        if tenure.perfect_attendance_months is None:
            raise InsufficientInputError(
                "1년 미만 또는 출근율 80% 미만 연차 산정에는 개근월 수가 필요함(추정 금지)"
            )
        annual_leave_days = tenure.perfect_attendance_months
        annual_leave_basis = "monthly_perfect_attendance"
    if not weekly_ok:
        annual_leave_days = 0
    annual_leave_eligible = annual_leave_days > 0
    severance_eligible = weekly_ok and service_ok

    reasons = (
        f"weekly_15h={'ok' if weekly_ok else 'no'}(={tenure.weekly_contracted_hours}h)",
        f"attendance={'ok' if attendance_ok else 'no'}(={tenure.attendance_rate})",
        f"service={'ok' if service_ok else 'no'}(={tenure.service_days}d)",
        f"annual_leave_basis={annual_leave_basis}(={annual_leave_days}d)",
    )
    return EligibilityDetermination(
        annual_leave_eligible=annual_leave_eligible,
        severance_eligible=severance_eligible,
        reasons=reasons,
        rule_ref=f"{_RULE_REF} (rate_set={rate_set.effective_from})",
        annual_leave_days=annual_leave_days,
    )
