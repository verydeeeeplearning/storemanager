"""Tenant connector credential isolation.

PLAN: PLAN_26 connector credential isolation
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_26 connector credentials"),
]


def test_tenant_connector_credentials_cannot_cross_use_or_leak_to_trace():
    raise AssertionError("RED 스텁 — connector credential 격리 구현 후 활성")
