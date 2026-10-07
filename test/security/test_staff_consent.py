"""직원 등록 동의/제3자 차단 — 개인정보보호법 게이트 (PEO-01 D6 · PLAN_06 PII).

PLAN: PLAN_05 P2 · PLAN_06 P1 · PLAN_70 Phase 2 C3
수용 기준:
  - 고용 직원만·본인 동의 증빙(self_consent_ref) 필수 등록
  - 제3자(지원자)/미고용 직원 정보 임의 입력 거부

게이트의 소유자는 도메인 `StaffRegistration` 이다. 제품 경로(`api/invitations.py` 의 수락)는
DB 트랜잭션 앞에서 이 엔티티를 만들고 요청 모델이 `selfConsentRef` 를 필수로 요구한다.
예전에는 `register_staff` use case 를 거쳐 이 시험을 했으나, 그 use case 는 호출처가 없어
2026-10-07 PLAN_70 에서 지웠고 시험은 게이트의 실소유자를 직접 부른다.
"""

import pytest
from src.domain.entities.shift import EmploymentStatus, StaffRegistration
from src.domain.errors import ConsentRequired, InvalidValue, ThirdPartyDataRejected

pytestmark = [pytest.mark.security]


def _registration(**overrides) -> StaffRegistration:
    values = dict(
        staff_id="s1",
        name="김직원",
        employment_status=EmploymentStatus.EMPLOYED,
        self_consent_ref="consent:abc",
    )
    values.update(overrides)
    return StaffRegistration(**values)  # type: ignore[arg-type]


def test_staff_registration_requires_self_consent_ref():
    """고용 직원이라도 본인 동의 증빙이 없으면 등록 거부(ConsentRequired)."""
    with pytest.raises(ConsentRequired):
        _registration(self_consent_ref="")  # 동의 없음


def test_third_party_or_non_employee_staff_entry_is_rejected():
    """지원자(제3자)/미고용자 정보 임의 입력 거부(ThirdPartyDataRejected)."""
    with pytest.raises(ThirdPartyDataRejected):
        _registration(
            staff_id="applicant1",
            name="지원자",
            employment_status=EmploymentStatus.APPLICANT,  # 미고용 제3자
            self_consent_ref="consent:xyz",
        )


def test_is_minor_flag_is_projected_to_the_profile():
    """연소자 플래그가 to_profile()로 보존(유실 시 야간/한도 보호 누락). 양성 대조도 겸한다."""
    reg = _registration(staff_id="m1", name="연소자", self_consent_ref="consent:m", is_minor=True)

    assert reg.to_profile().is_minor is True


def test_blank_staff_id_or_name_rejected():
    """staff_id·name 공백/빈값 등록 거부(InvalidValue) — 다른 VO와 일관."""
    with pytest.raises(InvalidValue):
        _registration(staff_id="  ", name="이름", self_consent_ref="consent:x")
