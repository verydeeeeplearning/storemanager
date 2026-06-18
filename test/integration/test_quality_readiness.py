"""Quality readiness gates for eval-driven promotion and deployment.

PLAN: PLAN_06 P4/P6
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_06 quality readiness"),
]


def test_quality_readiness_blocks_promotion_on_silent_wrong_answers():
    raise AssertionError("RED 스텁 — quality readiness gate 구현 후 활성")


def test_citation_or_user_correction_regression_blocks_deploy():
    raise AssertionError("RED 스텁 — citation/correction regression gate 구현 후 활성")
