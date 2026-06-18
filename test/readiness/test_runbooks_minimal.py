"""Minimum production runbooks.

PLAN: PLAN_26 readiness
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.readiness,
    pytest.mark.awaiting_impl("PLAN_26 minimal runbooks"),
]


def test_security_incident_and_dependency_failure_runbooks_exist():
    raise AssertionError("RED 스텁 — minimal runbook assets 구현 후 활성")
