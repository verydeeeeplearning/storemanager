"""Staff consent and third-party entry safeguards.

PLAN: PLAN_05 P2 · PLAN_06 P1
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_05/06 staff consent safeguards"),
]


def test_staff_registration_requires_self_consent_ref():
    raise AssertionError("RED 스텁 — 직원 본인 동의 플래그 구현 후 활성")


def test_third_party_or_non_employee_staff_entry_is_rejected():
    raise AssertionError("RED 스텁 — 제3자/미고용 직원 등록 거부 구현 후 활성")
