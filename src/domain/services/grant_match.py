"""지원금 매칭 규칙 — 업종·지역·매출·직원수 적격 + 마감임박도 (PLAN_04 Phase 1·6 · SPEC §9.4).

결정적 룰(코드). 비적격·마감경과 공고는 매칭에서 제외하고, 적격 공고는 마감 임박순으로
정렬해 D-7 이내를 urgent로 표시한다. 도메인 순수 — `today`를 주입받아 now() 의존을 배제한다.
매칭은 '추천 후보'까지만(T3): 어디에도 자격 확정/제출 개념이 없다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from src.domain.entities.grant import Grant, TenantProfile

# 마감 임박(urgent) 기준 — D-7 이내(0 ≤ 잔여일 ≤ 7).
URGENT_WINDOW_DAYS = 7


@dataclass(frozen=True)
class GrantMatch:
    """매칭 결과 — 적격 공고 + 마감임박도."""

    grant: Grant
    days_to_deadline: int | None
    urgent: bool


EligibilityRuleStatus = Literal["pass", "fail", "unknown"]


@dataclass(frozen=True)
class GrantProfileFacts:
    """Possibly incomplete store facts used by the product read model."""

    biz_type: str | None
    region: str | None
    annual_revenue_krw: int | None
    employee_count: int | None


@dataclass(frozen=True)
class EligibilityRule:
    field: str
    status: EligibilityRuleStatus
    source_value: str


@dataclass(frozen=True)
class GrantEligibilityAssessment:
    status: EligibilityRuleStatus
    rules: tuple[EligibilityRule, ...]


def explain_eligibility(
    profile: GrantProfileFacts, grant: Grant
) -> GrantEligibilityAssessment:
    """Return pass/fail/unknown without treating missing profile facts as failure."""

    rules: list[EligibilityRule] = []

    def categorical(
        field: str, actual: str | None, allowed: tuple[str, ...]
    ) -> None:
        if not allowed:
            status: EligibilityRuleStatus = "pass"
        elif not actual:
            status = "unknown"
        else:
            status = "pass" if actual in allowed else "fail"
        rules.append(EligibilityRule(field, status, actual or "missing"))

    categorical("biz_type", profile.biz_type, grant.eligible_biz_types)
    categorical("region", profile.region, grant.eligible_regions)

    if grant.max_revenue_krw is None:
        revenue_status: EligibilityRuleStatus = "pass"
    elif profile.annual_revenue_krw is None:
        revenue_status = "unknown"
    else:
        revenue_status = (
            "pass" if profile.annual_revenue_krw <= grant.max_revenue_krw else "fail"
        )
    rules.append(
        EligibilityRule(
            "annual_revenue_krw",
            revenue_status,
            str(profile.annual_revenue_krw)
            if profile.annual_revenue_krw is not None
            else "missing",
        )
    )

    employee_restricted = (
        grant.min_employee_count is not None or grant.max_employee_count is not None
    )
    if not employee_restricted:
        employee_status: EligibilityRuleStatus = "pass"
    elif profile.employee_count is None:
        employee_status = "unknown"
    elif (
        grant.min_employee_count is not None
        and profile.employee_count < grant.min_employee_count
    ) or (
        grant.max_employee_count is not None
        and profile.employee_count > grant.max_employee_count
    ):
        employee_status = "fail"
    else:
        employee_status = "pass"
    rules.append(
        EligibilityRule(
            "employee_count",
            employee_status,
            str(profile.employee_count) if profile.employee_count is not None else "missing",
        )
    )

    statuses = {rule.status for rule in rules}
    overall: EligibilityRuleStatus = (
        "fail" if "fail" in statuses else "unknown" if "unknown" in statuses else "pass"
    )
    return GrantEligibilityAssessment(overall, tuple(rules))


def is_eligible(profile: TenantProfile, grant: Grant) -> bool:
    """업종·지역·매출 상한·직원수 4축 적격 판정. 빈 제한은 '제한 없음'으로 해석.

    직원수(4번째 축): 공고가 직원수 요건(min/max 중 하나라도 not None)을 가지면
    `profile.employee_count`가 None(미입력)일 때 fail-closed로 배제한다(오탐 방지, SPEC §9.4).
    직원수 제한이 없는 공고는 프로필 직원수와 무관하게 이 축을 통과한다(기존 3축 보존).
    """
    if grant.eligible_biz_types and profile.biz_type not in grant.eligible_biz_types:
        return False
    if grant.eligible_regions and profile.region not in grant.eligible_regions:
        return False
    if grant.max_revenue_krw is not None and profile.annual_revenue_krw > grant.max_revenue_krw:
        return False
    if grant.min_employee_count is not None or grant.max_employee_count is not None:
        # 직원수 요건 공고 — 미입력이면 매칭 보류(fail-closed).
        count = profile.employee_count
        if count is None:
            return False
        if grant.min_employee_count is not None and count < grant.min_employee_count:
            return False
        if grant.max_employee_count is not None and count > grant.max_employee_count:
            return False
    return True


def days_to_deadline(apply_end: str | None, *, today: date) -> int | None:
    """`"YYYYMMDD"` 마감일까지 잔여일. 과거면 음수, 미상이면 None."""
    if not apply_end:
        return None
    deadline = datetime.strptime(apply_end, "%Y%m%d").date()
    return (deadline - today).days


def match_grants(
    profile: TenantProfile, grants: tuple[Grant, ...], *, today: date
) -> list[GrantMatch]:
    """적격·미마감 공고만 추려 마감 임박순으로 정렬한 매칭 목록."""
    matches: list[GrantMatch] = []
    for grant in grants:
        if not is_eligible(profile, grant):
            continue
        days = days_to_deadline(grant.apply_end, today=today)
        if days is not None and days < 0:  # 마감 경과 → 제외
            continue
        urgent = days is not None and 0 <= days <= URGENT_WINDOW_DAYS
        matches.append(GrantMatch(grant=grant, days_to_deadline=days, urgent=urgent))
    # 마감 임박순 — 마감일 미상(None)은 가장 뒤로.
    matches.sort(key=lambda m: (m.days_to_deadline is None, m.days_to_deadline or 0))
    return matches
