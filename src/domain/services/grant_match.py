"""지원금 적격 규칙 — 업종·지역·매출·직원수 적격과 마감 잔여일 (PLAN_04 Phase 1·6 · SPEC §9.4).

결정적 룰(코드). 도메인 순수 — `today`를 주입받아 now() 의존을 배제한다.
매칭은 '추천 후보'까지만(T3): 어디에도 자격 확정/제출 개념이 없다.
(마감 임박 D-7 표시와 임박순 정렬을 하던 `match_grants` 는 2026-10-07 PLAN_70 에서 제거했다.)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from src.domain.entities.grant import (
    Grant,
    RequirementConfirmation,
    RequirementOutcome,
    TenantProfile,
)

GRANT_DEADLINE_FORMATS: tuple[str, ...] = ("%Y-%m-%d", "%Y%m%d")
"""공고 마감일이 실제로 오는 형식들. **관측된 순서**로 둔다.

🚨 이 목록의 출처는 추측이 아니라 사고다(2026-08-16). 수집 쪽은 처음 `("%Y%m%d",)`
하나였고 실 키로 기업마당을 호출한 **첫 공고에서 바로 깨졌다** — `reqstBeginEndDe` 가
`2026-08-01 ~ 2026-08-28` 처럼 하이픈을 쓴다. 대역(stub)으로는 영원히 못 보는 오류다.

🔴 **그때 수집만 고쳤다.** 읽기 경로 세 곳은 `YYYYMMDD` 가정을 그대로 들고 있어서,
   같은 값이 세 가지 다른 증상을 냈다 — 목록 전체 422 · 조용한 마감일 누락 · 500.
   그래서 목록을 **도메인 한 곳**에 두고 수집·읽기가 같은 것을 본다(PLAN_54 C9 Phase 1).

⚠️ 관대해지는 것과 **삼키는 것**은 다르다. 여기 없는 형식은 여전히 "모름" 이다.
"""


def parse_apply_end(apply_end: str | None) -> date | None:
    """공고 마감일 문자열 → 날짜. 모르는 형식이면 `None`.

    🔒 **정본은 이 함수 하나다.** 읽기 경로가 각자 `strptime` 을 부르던 것이 이 결함의
       원인이었다 — 한 곳을 고쳐도 나머지가 다른 증상으로 남는다.
    """
    if not apply_end:
        return None
    text = apply_end.strip()
    for shape in GRANT_DEADLINE_FORMATS:
        try:
            return datetime.strptime(text, shape).date()
        except ValueError:
            continue
    return None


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
    requirement_known: bool = True
    """공고에서 이 축의 요건을 읽었는가. `False` 면 `status` 는 항상 `unknown` 이고,
    원인이 매장 정보가 아니라 **공고 쪽**이다(P71-F030). 점주가 원문으로 확인한 축은 `True` 다."""
    owner_confirmed: bool = False
    """공고에서 읽지 못한 축을 점주의 확인이 해소했는가(P71-F030 후보 3). `status` 는 그 확인의
    결과다 - 충족과 해당 없음은 `pass`, 불충족은 `fail`."""


@dataclass(frozen=True)
class GrantEligibilityAssessment:
    status: EligibilityRuleStatus
    rules: tuple[EligibilityRule, ...]


def _requirement_known(grant: Grant, field: str, *, stated: bool) -> bool:
    """공고의 이 축 요건을 알고 있는가.

    값이 적혀 있으면 그것이 공고가 말한 제한이다. 값이 비어 있으면 '제한 없음'인지
    '읽지 못함'인지 값만으로 알 수 없으므로, 읽었다고 표시된 축만 '제한 없음'으로 본다.
    `extracted_axes is None` 은 호출자가 요건을 완전하게 구성했다는 뜻이다.
    """
    return stated or grant.extracted_axes is None or field in grant.extracted_axes


def explain_eligibility(
    profile: GrantProfileFacts,
    grant: Grant,
    confirmation: RequirementConfirmation | None = None,
) -> GrantEligibilityAssessment:
    """Return pass/fail/unknown without treating missing facts as pass or failure.

    🔴 `pass` 는 **공고의 요건을 알고 있고 매장이 그 안에 든다**는 뜻이다. 공고 쪽 요건을 읽지
       못한 축은 매장 정보가 충분해도 `unknown` 이다(P71-F030). 예전에는 빈 값을 '제한 없음'으로
       읽어서, 요건을 하나도 모르는 공고가 4축 모두 `pass` 였다.

    `confirmation` 은 점주가 현재 공고 개정을 원문으로 확인한 기록이다(P71-F030 후보 3). 공고에서
    **읽지 못한 축**만 이 확인이 해소한다. 읽은 축은 확인이 있어도 공고가 말한 값으로 판정한다.
    확인을 넘기지 않으면 읽지 못한 축은 `unknown` 이다. 이 기본값이 안전한 쪽이다.
    """

    rules: list[EligibilityRule] = []

    def unconfirmed(field: str, actual: str | None) -> None:
        if confirmation is not None and field in confirmation.covered_axes:
            status: EligibilityRuleStatus = (
                "fail" if confirmation.outcome is RequirementOutcome.NOT_MET else "pass"
            )
            rules.append(EligibilityRule(field, status, actual or "missing", True, True))
            return
        rules.append(EligibilityRule(field, "unknown", actual or "missing", False))

    def categorical(field: str, actual: str | None, allowed: tuple[str, ...]) -> None:
        if not _requirement_known(grant, field, stated=bool(allowed)):
            unconfirmed(field, actual)
            return
        if not allowed:
            status: EligibilityRuleStatus = "pass"
        elif not actual:
            status = "unknown"
        else:
            status = "pass" if actual in allowed else "fail"
        rules.append(EligibilityRule(field, status, actual or "missing"))

    categorical("biz_type", profile.biz_type, grant.eligible_biz_types)
    categorical("region", profile.region, grant.eligible_regions)

    revenue_value = (
        str(profile.annual_revenue_krw) if profile.annual_revenue_krw is not None else None
    )
    if not _requirement_known(
        grant, "annual_revenue_krw", stated=grant.max_revenue_krw is not None
    ):
        unconfirmed("annual_revenue_krw", revenue_value)
    else:
        if grant.max_revenue_krw is None:
            revenue_status: EligibilityRuleStatus = "pass"
        elif profile.annual_revenue_krw is None:
            revenue_status = "unknown"
        else:
            revenue_status = (
                "pass" if profile.annual_revenue_krw <= grant.max_revenue_krw else "fail"
            )
        rules.append(
            EligibilityRule("annual_revenue_krw", revenue_status, revenue_value or "missing")
        )

    employee_restricted = (
        grant.min_employee_count is not None or grant.max_employee_count is not None
    )
    employee_value = str(profile.employee_count) if profile.employee_count is not None else None
    if not _requirement_known(grant, "employee_count", stated=employee_restricted):
        unconfirmed("employee_count", employee_value)
    else:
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
            EligibilityRule("employee_count", employee_status, employee_value or "missing")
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


def can_prepare_dossier(assessment: GrantEligibilityAssessment) -> bool:
    """Known notice rules may be prepared while missing store facts are asked."""
    return assessment.status == "pass" or (
        assessment.status == "unknown"
        and all(rule.requirement_known and rule.status != "fail" for rule in assessment.rules)
    )


def days_to_deadline(apply_end: str | None, *, today: date) -> int | None:
    """마감일까지 잔여일. 과거면 음수, 미상이면 `None`.

    🔴 예전에는 `strptime(apply_end, "%Y%m%d")` 를 직접 불렀다. 실 공고의 하이픈 날짜가
       오면 `ValueError` 이고 **잡는 곳이 없어 500** 이었다.
    """
    deadline = parse_apply_end(apply_end)
    return (deadline - today).days if deadline is not None else None
