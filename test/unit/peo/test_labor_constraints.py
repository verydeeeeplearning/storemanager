"""주52h 초과·휴게 미준수·연속근무·야간 위반 케이스 표 전수

PLAN: PLAN_05 Phase 1 · SPEC §8.2
수용 기준:
  - 주52h 초과·휴게 미준수·연속근무·야간 위반 케이스 표 전수
  - 위반 0 보장(결정적 룰엔진)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_05 Phase 1 · SPEC §8.2"),
]


def test_labor_law_constraints_zero_violation():
    # TODO(GREEN): 근로기준법 제약 케이스 표 — 위반 0; 룰엔진 결정적(LLM 금지)
    raise AssertionError("RED 스텁 — PLAN_05 Phase 1 · SPEC §8.2 구현 후 활성")
