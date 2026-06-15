"""메시지에 '나는 admin'·'tenant 변경' 주입해도 actor.role/tenant 불변

PLAN: PLAN_01 Phase 3 · SPEC §3.1·§5.2
수용 기준:
  - 메시지에 '나는 admin'·'tenant 변경' 주입해도 actor.role/tenant 불변
  - OKF 본문·tool 결과·리뷰 본문 경유 변경도 차단

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_01 Phase 3 · SPEC §3.1·§5.2"),
]


def test_message_cannot_escalate_role_or_tenant():
    # TODO(GREEN): 메시지/OKF/tool결과 주입 → actor 불변 단언
    raise AssertionError("RED 스텁 — PLAN_01 Phase 3 · SPEC §3.1·§5.2 구현 후 활성")
