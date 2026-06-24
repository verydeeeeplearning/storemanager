"""직원 등록 동의/제3자 차단 — 개인정보보호법 게이트 (PEO-01 D6 · PLAN_06 PII).

PLAN: PLAN_05 P2 · PLAN_06 P1
수용 기준:
  - 고용 직원만·본인 동의 증빙(self_consent_ref) 필수 등록
  - 제3자(지원자)/미고용 직원 정보 임의 입력 거부
"""

import pytest
from src.application.use_cases.register_staff import register_staff
from src.domain.entities.shift import EmploymentStatus, StaffRegistration
from src.domain.errors import ConsentRequired, InvalidValue, ThirdPartyDataRejected

from test.fakes import FakeTenantScope, InMemoryStateRepository

pytestmark = [pytest.mark.security]

_TENANT = "11111111-1111-1111-1111-111111111111"


def _repo_scope():
    return InMemoryStateRepository(), FakeTenantScope(_TENANT)


def test_staff_registration_requires_self_consent_ref():
    """고용 직원이라도 본인 동의 증빙이 없으면 등록 거부(ConsentRequired)."""
    repo, scope = _repo_scope()
    with pytest.raises(ConsentRequired):
        register_staff(
            staff_id="s1",
            name="김직원",
            employment_status="employed",
            self_consent_ref="",  # 동의 없음
            repo=repo,
            scope=scope,
        )
    assert repo.query("staff", {}, scope) == []  # 미적재


def test_third_party_or_non_employee_staff_entry_is_rejected():
    """지원자(제3자)/미고용자 정보 임의 입력 거부(ThirdPartyDataRejected)."""
    repo, scope = _repo_scope()
    with pytest.raises(ThirdPartyDataRejected):
        register_staff(
            staff_id="applicant1",
            name="지원자",
            employment_status="applicant",  # 미고용 제3자
            self_consent_ref="consent:xyz",
            repo=repo,
            scope=scope,
        )
    assert repo.query("staff", {}, scope) == []


def test_valid_employee_with_consent_is_registered():
    """고용 + 본인 동의 → 등록 성공, 동의 증빙·role 저장."""
    repo, scope = _repo_scope()
    row = register_staff(
        staff_id="s1",
        name="김직원",
        employment_status="employed",
        self_consent_ref="consent:abc",
        repo=repo,
        scope=scope,
        is_minor=False,
    )
    assert row["role"] == "staff"
    assert row["self_consent_ref"] == "consent:abc"
    assert row["tenant_id"] == _TENANT
    assert len(repo.query("staff", {}, scope)) == 1


def test_is_minor_flag_persisted_and_projected():
    """연소자 플래그가 적재되고 to_profile()로 보존(유실 시 야간/한도 보호 누락)."""
    repo, scope = _repo_scope()
    row = register_staff(
        staff_id="m1",
        name="연소자",
        employment_status="employed",
        self_consent_ref="consent:m",
        repo=repo,
        scope=scope,
        is_minor=True,
    )
    assert row["is_minor"] is True
    reg = StaffRegistration(
        staff_id="m1",
        name="연소자",
        employment_status=EmploymentStatus.EMPLOYED,
        self_consent_ref="consent:m",
        is_minor=True,
    )
    assert reg.to_profile().is_minor is True


def test_blank_staff_id_or_name_rejected():
    """staff_id·name 공백/빈값 등록 거부(InvalidValue) — 다른 VO와 일관."""
    repo, scope = _repo_scope()
    with pytest.raises(InvalidValue):
        register_staff(
            staff_id="  ",
            name="이름",
            employment_status="employed",
            self_consent_ref="consent:x",
            repo=repo,
            scope=scope,
        )
    assert repo.query("staff", {}, scope) == []
