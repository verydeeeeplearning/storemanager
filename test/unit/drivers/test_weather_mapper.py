"""KMA weather mapper contract.

PLAN: PLAN_02 Phase 4
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_02 weather mapper"),
]


def test_weather_response_maps_to_weather_data():
    raise AssertionError("RED 스텁 — weather mapper 구현 후 활성")
