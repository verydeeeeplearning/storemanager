"""Notify driver contract.

PLAN: PLAN_02 Phase 5
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_02 notify driver"),
]


def test_notify_send_uses_outbox_fallback_and_opt_out_policy():
    raise AssertionError("RED 스텁 — notify driver 구현 후 활성")
