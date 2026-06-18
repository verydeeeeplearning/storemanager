"""Vision gateway contract.

PLAN: PLAN_02 Phase 2 · PLAN_27 ModelGateway
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_02 vision gateway"),
]


def test_vision_call_goes_through_model_gateway_with_versions_and_cost():
    raise AssertionError("RED 스텁 — vision gateway 구현 후 활성")
