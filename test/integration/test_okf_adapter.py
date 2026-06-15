"""테넌트 스코프 검색·view

PLAN: PLAN_01 Phase 7 · SPEC §6
수용 기준:
  - 테넌트 스코프 검색·view
  - propose_patch는 staging만
  - 전역 bundle 주입 금지

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_01 Phase 7 · SPEC §6"),
]


def test_okf_adapter_scoped_and_staging_only():
    # TODO(GREEN): tenant namespace 검색/view; propose는 PendingWrite만
    raise AssertionError("RED 스텁 — PLAN_01 Phase 7 · SPEC §6 구현 후 활성")
