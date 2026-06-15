"""사진+체크리스트 → 판정 status+confidence

PLAN: PLAN_03 Phase 3
수용 기준:
  - 사진+체크리스트 → 판정 status+confidence
  - 흐림/누락 → invalid
  - 결과 audit

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_03 Phase 3"),
]


def test_manual_eval_status_confidence():
    # TODO(GREEN): Vision 판정 status/confidence; invalid 케이스; autonomy L3 게이트
    raise AssertionError("RED 스텁 — PLAN_03 Phase 3 구현 후 활성")
