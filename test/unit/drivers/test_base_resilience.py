"""Driver base resilience contract.

PLAN: PLAN_02 Phase 1
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_02 driver base resilience"),
]


def test_driver_timeout_or_5xx_returns_driver_error_without_breaking_graph():
    raise AssertionError("RED 스텁 — DriverError/degraded cache 구현 후 활성")
