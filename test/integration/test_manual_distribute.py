"""본사 커스텀 매뉴얼 버전 배포(L2)

PLAN: PLAN_03 Phase 4
수용 기준:
  - 본사 커스텀 매뉴얼 버전 배포(L2)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_03 Phase 4"),
]


def test_manual_distribute_version():
    # TODO(GREEN): 매뉴얼 버전 배포 + L2 승인 게이트
    raise AssertionError("RED 스텁 — PLAN_03 Phase 4 구현 후 활성")
