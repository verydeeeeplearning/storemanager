"""TenantId/StoreId/Role/Tier/Diff VO 유효성

PLAN: PLAN_01 Phase 1
수용 기준:
  - TenantId/StoreId/Role/Tier/Diff VO 유효성
  - VO는 frozen(불변)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_01 Phase 1"),
]


def test_value_objects_validity():
    # TODO(GREEN): VO 생성·동등성·불변성, 잘못된 값 거부
    raise AssertionError("RED 스텁 — PLAN_01 Phase 1 구현 후 활성")
