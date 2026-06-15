"""수집→매칭→초안→알림→(수령 성공/실패 telemetry)→업종별 매칭 개선 propose

PLAN: PLAN_04 Phase 5
수용 기준:
  - 수집→매칭→초안→알림→(수령 성공/실패 telemetry)→업종별 매칭 개선 propose

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.e2e_loop,
    pytest.mark.awaiting_impl("PLAN_04 Phase 5"),
]


def test_mon03_full_loop():
    # TODO(GREEN): 전체 루프 + Learn 단계 매칭 규칙 propose
    raise AssertionError("RED 스텁 — PLAN_04 Phase 5 구현 후 활성")
