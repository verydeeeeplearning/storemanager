"""업종·지역·매출 규모 적격 판정, 비적격 제외

PLAN: PLAN_04 Phase 1 · SPEC §9.4
수용 기준:
  - 업종·지역·매출 규모 적격 판정, 비적격 제외
  - 마감임박도(D-n)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_04 Phase 1 · SPEC §9.4"),
]


def test_grant_match_eligibility():
    # TODO(GREEN): 적격/비적격 매칭 + 마감임박도 계산
    raise AssertionError("RED 스텁 — PLAN_04 Phase 1 · SPEC §9.4 구현 후 활성")
