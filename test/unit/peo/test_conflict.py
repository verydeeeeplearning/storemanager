"""중복 배정·휴게 미준수 충돌 감지

PLAN: PLAN_05 Phase 1
수용 기준:
  - 중복 배정·휴게 미준수 충돌 감지

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_05 Phase 1"),
]


def test_schedule_conflict_detection():
    # TODO(GREEN): 충돌 케이스 감지 + 경고
    raise AssertionError("RED 스텁 — PLAN_05 Phase 1 구현 후 활성")
