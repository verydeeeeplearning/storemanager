"""D-7/D-3 cron 알림(notify_send), 만료 처리

PLAN: PLAN_04 Phase 4
수용 기준:
  - D-7/D-3 cron 알림(notify_send), 만료 처리

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_04 Phase 4"),
]


def test_grant_deadline_notify():
    # TODO(GREEN): 마감 임박 알림 + 만료 전이
    raise AssertionError("RED 스텁 — PLAN_04 Phase 4 구현 후 활성")
