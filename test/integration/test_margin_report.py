"""실시간 순마진 리포트(margin_calc+state_query), 로스 구간 경보

PLAN: PLAN_05B Phase 3
수용 기준:
  - 실시간 순마진 리포트(margin_calc+state_query), 로스 구간 경보
  - cross-tenant 격리

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_05B Phase 3"),
]


def test_margin_report_realtime_loss_alert():
    # TODO(GREEN): 실시간 리포트 + 로스 경보 + 테넌트 격리
    raise AssertionError("RED 스텁 — PLAN_05B Phase 3 구현 후 활성")
