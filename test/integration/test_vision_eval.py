"""Vision evaluation driver contract.

PLAN: PLAN_02 Phase 2 · PLAN_03 EXE-01
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_02 vision eval"),
]


def test_photo_and_checklist_produce_status_confidence_or_invalid():
    raise AssertionError("RED 스텁 — vision eval 구현 후 활성")
