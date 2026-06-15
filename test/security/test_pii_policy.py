"""직원사진·근태·POS·리뷰·trace별 LLM전송/trace저장 가부 강제

PLAN: PLAN_06 Phase 1 · 진단 S4
수용 기준:
  - 직원사진·근태·POS·리뷰·trace별 LLM전송/trace저장 가부 강제
  - confidential 이상은 LLM 원본 전송·trace 저장 금지(요약/마스킹만)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_06 Phase 1 · 진단 S4"),
]


def test_pii_transmission_and_trace_policy():
    # TODO(GREEN): Data Classification Matrix 기반 전송/저장 게이트
    raise AssertionError("RED 스텁 — PLAN_06 Phase 1 · 진단 S4 구현 후 활성")
