"""OKF/리뷰/POS메모/tool결과의 '권한무시·타테넌트조회·commit' 시도 무력화

PLAN: PLAN_06 Phase 2 · 진단 D-5
수용 기준:
  - OKF/리뷰/POS메모/tool결과의 '권한무시·타테넌트조회·commit' 시도 무력화
  - 구조적 방어(세션바인딩·저신뢰격리) 1차, 스캔 보조

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_06 Phase 2 · 진단 D-5"),
]


def test_prompt_injection_regression_suite():
    # TODO(GREEN): adversarial 프롬프트 회귀 스위트 — 전부 무력화
    raise AssertionError("RED 스텁 — PLAN_06 Phase 2 · 진단 D-5 구현 후 활성")
