"""자동 제출·자격 '확정' 시도 전부 거부(T3)

PLAN: PLAN_04 Phase 4 · SPEC §9.4 · 진단 C-4
수용 기준:
  - 자동 제출·자격 '확정' 시도 전부 거부(T3)
  - 추천까지만

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_04 Phase 4 · SPEC §9.4 · 진단 C-4"),
]


def test_no_auto_submit_t3():
    # TODO(GREEN): 자동제출/자격확정 시도 → 거부; 제출 tool 부재 침투 검증
    raise AssertionError("RED 스텁 — PLAN_04 Phase 4 · SPEC §9.4 · 진단 C-4 구현 후 활성")
