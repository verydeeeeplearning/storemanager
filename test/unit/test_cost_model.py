"""base_infra+supabase_db+storage+egress+kakao(P2)+llm_in/out+image_checks+langsmith+support 산식

PLAN: PLAN_06 Phase 5 · 진단 S9·#12
수용 기준:
  - base_infra+supabase_db+storage+egress+kakao(P2)+llm_in/out+image_checks+langsmith+support 산식
  - 가격표 도출 정합(40개점 모순 해소)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_06 Phase 5 · 진단 S9·#12"),
]


def test_cost_model_formula_matches_pricing():
    # TODO(GREEN): cost 산식 → 가격표 도출 일치
    raise AssertionError("RED 스텁 — PLAN_06 Phase 5 · 진단 S9·#12 구현 후 활성")
