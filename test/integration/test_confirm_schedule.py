"""1-click 확정(L2, store_mgr+ 권한) → notify_send 직원 모바일웹

PLAN: PLAN_05 Phase 4
수용 기준:
  - 1-click 확정(L2, store_mgr+ 권한) → notify_send 직원 모바일웹
  - audit

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_05 Phase 4"),
]


def test_confirm_schedule_l2_authz():
    # TODO(GREEN): 확정 권한(store_mgr+) + 확정 전 사람 승인 + audit
    raise AssertionError("RED 스텁 — PLAN_05 Phase 4 구현 후 활성")
