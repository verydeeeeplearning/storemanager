"""Grant·TenantProfile 직원수 필드 field-shape 회귀 (PLAN_04 Phase 6 · MON-03 직원수 매칭축).

MON-03 4번째 적격축(직원수)을 위해 도메인에 추가한 필드의 기본값 계약을 고정한다.
- TenantProfile.employee_count: None = 미입력(fail-closed 신호). 하위호환 default.
- Grant.min_employee_count / max_employee_count: 둘 다 None = 직원수 제한 없음.
  (eligible_biz_types=() '전업종' 관례와 정합 — 제한 부재는 통과.)
frozen dataclass·외부의존 0 유지를 함께 확인한다.
"""

from dataclasses import FrozenInstanceError, fields

import pytest
from src.domain.entities.grant import Grant, TenantProfile


def test_tenant_profile_employee_count_defaults_none():
    # 미입력이 기본 — 실제 직원수를 모르면 None(=fail-closed 신호)이다.
    profile = TenantProfile(
        tenant_id="t1", biz_type="음식점", region="서울", annual_revenue_krw=50_000_000
    )
    assert profile.employee_count is None


def test_tenant_profile_employee_count_settable():
    profile = TenantProfile(
        tenant_id="t1",
        biz_type="음식점",
        region="서울",
        annual_revenue_krw=50_000_000,
        employee_count=5,
    )
    assert profile.employee_count == 5


def test_grant_employee_bounds_default_none():
    # 직원수 제한 없는 공고 — min/max 모두 None(제한 없음).
    grant = Grant(
        external_id="g1",
        title="소상공인 지원금",
        eligible_biz_types=(),
        eligible_regions=(),
        max_revenue_krw=None,
        apply_end="20260701",
        source_url="https://www.bizinfo.go.kr/x",
        confidence=0.9,
    )
    assert grant.min_employee_count is None
    assert grant.max_employee_count is None


def test_grant_employee_bounds_settable():
    grant = Grant(
        external_id="g1",
        title="고용 지원금",
        eligible_biz_types=(),
        eligible_regions=(),
        max_revenue_krw=None,
        apply_end="20260701",
        source_url="https://www.bizinfo.go.kr/x",
        confidence=0.9,
        min_employee_count=1,
        max_employee_count=10,
    )
    assert grant.min_employee_count == 1
    assert grant.max_employee_count == 10


def test_new_fields_present_in_dataclass_shape():
    tp_names = {f.name for f in fields(TenantProfile)}
    assert "employee_count" in tp_names
    g_names = {f.name for f in fields(Grant)}
    assert {"min_employee_count", "max_employee_count"} <= g_names


def test_entities_remain_frozen():
    profile = TenantProfile(
        tenant_id="t1", biz_type="음식점", region="서울", annual_revenue_krw=50_000_000
    )
    with pytest.raises(FrozenInstanceError):
        profile.employee_count = 3  # type: ignore[misc]
