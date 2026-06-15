"""원가·판매가·판매량 → 순마진·마진율·로스 구간

PLAN: PLAN_05B Phase 1 · SPEC §9.3
수용 기준:
  - 원가·판매가·판매량 → 순마진·마진율·로스 구간
  - 경계값(원가>판매가 등) 케이스 표, 결정적(LLM 없음)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_05B Phase 1 · SPEC §9.3"),
]


def test_margin_calc_deterministic():
    # TODO(GREEN): 순마진/로스 결정적 계산 + 경계값 케이스 표
    raise AssertionError("RED 스텁 — PLAN_05B Phase 1 · SPEC §9.3 구현 후 활성")
