"""테넌트 프로필 → 매칭 목록 + 초안 생성(grant_draft, L1)

PLAN: PLAN_04 Phase 3
수용 기준:
  - 테넌트 프로필 → 매칭 목록 + 초안 생성(grant_draft, L1)
  - 제출 tool 호출 불가, confidence 저장

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_04 Phase 3"),
]


def test_grant_draft_no_submit_tool():
    # TODO(GREEN): 초안 생성(L1); 제출 경로 부재 확인
    raise AssertionError("RED 스텁 — PLAN_04 Phase 3 구현 후 활성")
