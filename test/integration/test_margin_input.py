"""레시피/원가 USER-INPUT 등록, 판매량 POS(Phase 2)/입력

PLAN: PLAN_05B Phase 2
수용 기준:
  - 레시피/원가 USER-INPUT 등록, 판매량 POS(Phase 2)/입력
  - 결측 시 품질 score 표시

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_05B Phase 2"),
]


def test_margin_input_quality_score():
    # TODO(GREEN): 입력 등록 + 결측 품질 score
    raise AssertionError("RED 스텁 — PLAN_05B Phase 2 구현 후 활성")
