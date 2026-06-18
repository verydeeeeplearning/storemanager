"""Fallback/degraded/explicit-failure runtime paths.

PLAN: PLAN_26 degraded mode
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_26 degraded mode"),
]


def test_driver_or_model_failure_moves_to_fallback_degraded_or_explicit_failure():
    raise AssertionError("RED 스텁 — degraded mode 구현 후 활성")
