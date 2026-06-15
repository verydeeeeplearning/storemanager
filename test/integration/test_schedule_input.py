"""가용시간(USER-INPUT)·피크(POS/입력)·매장규칙(OKF) 수집

PLAN: PLAN_05 Phase 2
수용 기준:
  - 가용시간(USER-INPUT)·피크(POS/입력)·매장규칙(OKF) 수집
  - 결측 시 degrade

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_05 Phase 2"),
]


def test_schedule_input_collection_degrade():
    # TODO(GREEN): 입력 수집 + 결측 강등(SPEC §14.2)
    raise AssertionError("RED 스텁 — PLAN_05 Phase 2 구현 후 활성")
