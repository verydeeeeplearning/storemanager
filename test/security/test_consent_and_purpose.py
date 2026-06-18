"""Consent and purpose limitation checks.

PLAN: PLAN_06 P1
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_06 consent and purpose limitation"),
]


def test_unconsented_staff_data_is_not_used_for_schedule_generation():
    raise AssertionError("RED 스텁 — 미동의 직원 데이터 사용 차단 구현 후 활성")


def test_tax_or_sensitive_data_cannot_be_reused_for_unrelated_purpose():
    raise AssertionError("RED 스텁 — 목적 외 이용 차단 구현 후 활성")
