"""LAB-01 자격 판정 use case — 법정 임계 로드 → 결정론 판정. 자동 확정/제출 없음 (PLAN_36 §9-7).

Clean Arch: 포트(StateRepository)·도메인(labor_eligibility)에만 의존. 임계값은 RULE-DATA
(labor_rate_set, 전역)에서 로드해 코드가 *참조*만 한다(하드코딩 금지). AI는 계산/판정 초안만 —
근로자성 판단·자격 분쟁은 escalate_eligibility_dispute(LaborerOutsourcingPort.handoff) 위임(R4).
입사일(hire_date) 미상은 추정하지 않고 fail-closed 한다.
"""

from __future__ import annotations

from datetime import date

from src.application.use_cases.run_payroll import load_rate_set
from src.domain.entities.payroll import EligibilityDetermination, EmploymentTenure
from src.domain.entities.shift import StaffProfile
from src.domain.errors import InsufficientInputError
from src.domain.interfaces.ports import (
    HandoffResult,
    LaborerHandoff,
    LaborerOutsourcingPort,
    StateRepository,
    TenantScope,
)
from src.domain.services.labor_eligibility import determine_eligibility


def run_labor_eligibility(
    *,
    profile: StaffProfile,
    reference_date: date,
    weekly_contracted_hours: float,
    attendance_rate: float | None,
    perfect_attendance_months: int | None = None,
    rate_set_ref: str,
    repo: StateRepository,
    scope: TenantScope,
) -> EligibilityDetermination:
    """법정 임계 로드 → 결정론 자격 판정. 입사일 미상은 fail-closed(추정 금지)."""
    rate_set = load_rate_set(effective_from=rate_set_ref, repo=repo, scope=scope)
    if profile.hire_date is None:
        raise InsufficientInputError(
            f"입사일(hire_date) 미상: {profile.staff_id} — 계속근로기간 산정 불가(추정 금지)"
        )
    tenure = EmploymentTenure(
        hire_date=profile.hire_date,
        reference_date=reference_date,
        weekly_contracted_hours=weekly_contracted_hours,
        attendance_rate=attendance_rate,
        perfect_attendance_months=perfect_attendance_months,
    )
    return determine_eligibility(tenure, rate_set)


def escalate_eligibility_dispute(
    *, handoff: LaborerHandoff, port: LaborerOutsourcingPort
) -> HandoffResult:
    """자격 분쟁·근로자성 판단 등 자격 필요 행위는 노무사 포트로만 위임(R4 자동 판정·제출 금지).

    본 모듈에 직접 '제출/확정' 경로는 존재하지 않는다 — 위임은 이 handoff seam 하나뿐이다.
    """
    return port.handoff(handoff)
