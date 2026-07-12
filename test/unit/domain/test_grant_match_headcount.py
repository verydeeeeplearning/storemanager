"""MON-03 직원수 4번째 적격축 (PLAN_04 Phase 6 · SPEC §9.4 고용지원금 매칭).

기존 3축(업종·지역·매출)에 직원수 구간 적격을 추가한다. 고용지원금은 상시근로자 수
구간을 요건으로 걸므로 직원수 미입력(None)은 오탐 방지를 위해 fail-closed(배제)한다.

케이스:
 (1) 구간 내 → 적격
 (2) 구간 외(미만/초과) → 배제
 (3) employee_count=None인데 공고가 직원수 조건 보유 → fail-closed 배제(매칭 보류)
 (4) 공고 직원수 제한 없음(min/max 모두 None) → 기존 3축 결과 유지(회귀)
 + match_grants 경유 통합 케이스 1개
"""

from datetime import date

from src.domain.entities.grant import Grant, TenantProfile
from src.domain.services.grant_match import is_eligible, match_grants


def _grant(**kw) -> Grant:
    base = dict(
        external_id="g1",
        title="고용 지원금",
        eligible_biz_types=(),
        eligible_regions=(),
        max_revenue_krw=None,
        apply_end="20260701",
        source_url="https://www.bizinfo.go.kr/x",
        confidence=0.9,
    )
    base.update(kw)
    return Grant(**base)  # type: ignore[arg-type]


def _profile(**kw) -> TenantProfile:
    base = dict(tenant_id="t1", biz_type="음식점", region="서울", annual_revenue_krw=50_000_000)
    base.update(kw)
    return TenantProfile(**base)  # type: ignore[arg-type]


# (1) 구간 내 → 적격
def test_headcount_within_range_eligible():
    g = _grant(min_employee_count=1, max_employee_count=10)
    assert is_eligible(_profile(employee_count=5), g) is True


def test_headcount_at_lower_bound_eligible():
    g = _grant(min_employee_count=1, max_employee_count=10)
    assert is_eligible(_profile(employee_count=1), g) is True


def test_headcount_at_upper_bound_eligible():
    g = _grant(min_employee_count=1, max_employee_count=10)
    assert is_eligible(_profile(employee_count=10), g) is True


def test_headcount_only_min_bound_eligible():
    # max 미설정(None) — 하한만 있는 공고. 하한 이상이면 적격.
    g = _grant(min_employee_count=5, max_employee_count=None)
    assert is_eligible(_profile(employee_count=100), g) is True


def test_headcount_only_max_bound_eligible():
    # min 미설정(None) — 상한만 있는 공고. 상한 이하면 적격.
    g = _grant(min_employee_count=None, max_employee_count=10)
    assert is_eligible(_profile(employee_count=1), g) is True


# (2) 구간 외 → 배제
def test_headcount_below_min_ineligible():
    g = _grant(min_employee_count=5, max_employee_count=10)
    assert is_eligible(_profile(employee_count=4), g) is False


def test_headcount_above_max_ineligible():
    g = _grant(min_employee_count=1, max_employee_count=10)
    assert is_eligible(_profile(employee_count=11), g) is False


# (3) 미입력 + 공고 직원수 조건 보유 → fail-closed 배제
def test_headcount_none_with_bounded_grant_fail_closed():
    g = _grant(min_employee_count=1, max_employee_count=10)
    assert is_eligible(_profile(employee_count=None), g) is False


def test_headcount_none_with_only_min_grant_fail_closed():
    g = _grant(min_employee_count=5, max_employee_count=None)
    assert is_eligible(_profile(employee_count=None), g) is False


def test_headcount_none_with_only_max_grant_fail_closed():
    g = _grant(min_employee_count=None, max_employee_count=10)
    assert is_eligible(_profile(employee_count=None), g) is False


# (4) 공고 직원수 제한 없음 → 기존 3축 결과 유지(회귀)
def test_no_headcount_constraint_preserves_prior_axes_pass():
    # 직원수 제한 없는 공고 + 미입력 프로필 → 통과(회귀).
    g = _grant(
        eligible_biz_types=("음식점",),
        eligible_regions=("서울",),
        max_revenue_krw=100_000_000,
        min_employee_count=None,
        max_employee_count=None,
    )
    assert is_eligible(_profile(employee_count=None), g) is True


def test_no_headcount_constraint_still_respects_biz_axis():
    # 직원수 제한 없어도 업종 불일치는 여전히 배제.
    g = _grant(eligible_biz_types=("제조업",))
    assert is_eligible(_profile(biz_type="음식점", employee_count=None), g) is False


def test_no_headcount_constraint_ignores_profile_headcount():
    # 공고에 직원수 제한이 없으면 프로필 직원수는 무관(통과).
    g = _grant(min_employee_count=None, max_employee_count=None)
    assert is_eligible(_profile(employee_count=999), g) is True


# match_grants 경유 통합 케이스
def test_match_grants_applies_headcount_axis():
    profile = _profile(employee_count=3)
    grants = (
        _grant(
            external_id="ok-fit", min_employee_count=1, max_employee_count=5, apply_end="20260627"
        ),
        _grant(
            external_id="no-too-big",
            min_employee_count=50,
            max_employee_count=100,
            apply_end="20260628",
        ),
        _grant(external_id="open-no-limit", apply_end="20261201"),
    )
    matches = match_grants(profile, grants, today=date(2026, 6, 24))
    ids = [m.grant.external_id for m in matches]
    # 직원수 구간 밖(no-too-big)은 제외, 적격만 남는다.
    assert ids == ["ok-fit", "open-no-limit"]


def test_match_grants_fail_closed_when_headcount_unknown():
    # 직원수 미입력 프로필 — 직원수 조건 공고는 보류(제외), 무제한 공고만 통과.
    profile = _profile(employee_count=None)
    grants = (
        _grant(
            external_id="bounded", min_employee_count=1, max_employee_count=5, apply_end="20260627"
        ),
        _grant(external_id="open", apply_end="20261201"),
    )
    matches = match_grants(profile, grants, today=date(2026, 6, 24))
    ids = [m.grant.external_id for m in matches]
    assert ids == ["open"]
