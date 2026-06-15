"""마감 cron + 미수신 → 관리자 대시보드 알림 + 직원 모바일웹 링크(notify_send)

PLAN: PLAN_03 Phase 4
수용 기준:
  - 마감 cron + 미수신 → 관리자 대시보드 알림 + 직원 모바일웹 링크(notify_send)
  - opt-out

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_03 Phase 4"),
]


def test_manual_missing_notify():
    # TODO(GREEN): 미수신 알림 발송 + opt-out 존중
    raise AssertionError("RED 스텁 — PLAN_03 Phase 4 구현 후 활성")
