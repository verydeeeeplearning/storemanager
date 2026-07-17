"""업종·지역·매출 규모 적격 판정 + 마감임박도 (PLAN_04 Phase 1 · SPEC §9.4).

GREEN: 매칭 규칙은 결정적(룰) — 업종·지역·매출 적격을 코드로 판정하고, 비적격은 제외한다.
마감임박도(D-n)는 today 기준 결정적 계산(도메인 순수, now() 주입 없음 → today를 인자로).
T3: 매칭은 '추천 후보'까지만 — 도메인 어디에도 '자격 확정/제출' 개념이 없다.
"""

from datetime import date

from src.domain.entities.grant import Grant, TenantProfile
from src.domain.services.grant_match import (
    GrantProfileFacts,
    days_to_deadline,
    explain_eligibility,
    is_eligible,
    match_grants,
)


def _grant(**kw) -> Grant:
    base = dict(
        external_id="g1",
        title="소상공인 지원금",
        eligible_biz_types=("음식점",),
        eligible_regions=("서울",),
        max_revenue_krw=100_000_000,
        apply_end="20260701",
        source_url="https://www.bizinfo.go.kr/x",
        confidence=0.9,
    )
    base.update(kw)
    return Grant(**base)  # type: ignore[arg-type]


def _profile(**kw) -> TenantProfile:
    base = dict(
        tenant_id="t1",
        biz_type="음식점",
        region="서울",
        annual_revenue_krw=50_000_000,
    )
    base.update(kw)
    return TenantProfile(**base)  # type: ignore[arg-type]


def test_eligible_all_match():
    assert is_eligible(_profile(), _grant()) is True


def test_ineligible_biz_type():
    assert is_eligible(_profile(biz_type="제조업"), _grant()) is False


def test_ineligible_region():
    assert is_eligible(_profile(region="부산"), _grant()) is False


def test_ineligible_over_revenue():
    # 매출 상한 초과 → 비적격.
    assert is_eligible(_profile(annual_revenue_krw=200_000_000), _grant()) is False


def test_empty_eligibility_means_open():
    # 빈 업종/지역 = 전업종·전국, max_revenue None = 매출 무관 → 누구나 적격.
    g = _grant(eligible_biz_types=(), eligible_regions=(), max_revenue_krw=None)
    assert (
        is_eligible(_profile(biz_type="제조업", region="부산", annual_revenue_krw=9_999_999_999), g)
        is True
    )


def test_days_to_deadline():
    assert days_to_deadline("20260701", today=date(2026, 6, 24)) == 7
    assert days_to_deadline("20260624", today=date(2026, 6, 24)) == 0
    # 이미 마감(과거) → 음수.
    assert days_to_deadline("20260620", today=date(2026, 6, 24)) == -4
    # 마감일 미상 → None.
    assert days_to_deadline(None, today=date(2026, 6, 24)) is None


def test_match_grants_filters_ineligible_and_labels_urgency():
    profile = _profile()
    grants = (
        _grant(external_id="ok-urgent", apply_end="20260627"),  # D-3 적격·임박
        _grant(external_id="ok-far", apply_end="20261201"),  # 적격·여유
        _grant(external_id="no-biz", eligible_biz_types=("제조업",)),  # 비적격(업종)
        _grant(external_id="expired", apply_end="20260101"),  # 마감 경과 → 제외
    )
    matches = match_grants(profile, grants, today=date(2026, 6, 24))
    ids = [m.grant.external_id for m in matches]

    # 비적격·마감경과는 제외, 적격만 남는다.
    assert ids == ["ok-urgent", "ok-far"]
    urgent = {m.grant.external_id: m.urgent for m in matches}
    assert urgent == {"ok-urgent": True, "ok-far": False}
    # 임박도 정렬: 마감 가까운 순.
    assert matches[0].days_to_deadline < matches[1].days_to_deadline


def test_explain_eligibility_keeps_missing_profile_facts_unknown():
    grant = _grant(min_employee_count=1)
    assessment = explain_eligibility(
        GrantProfileFacts(
            biz_type=None,
            region=grant.eligible_regions[0],
            annual_revenue_krw=None,
            employee_count=None,
        ),
        grant,
    )

    assert assessment.status == "unknown"
    assert {rule.field: rule.status for rule in assessment.rules} == {
        "biz_type": "unknown",
        "region": "pass",
        "annual_revenue_krw": "unknown",
        "employee_count": "unknown",
    }


def test_explain_eligibility_fail_wins_over_unknown():
    assessment = explain_eligibility(
        GrantProfileFacts(None, "different-region", None, None),
        _grant(min_employee_count=1),
    )

    assert assessment.status == "fail"
