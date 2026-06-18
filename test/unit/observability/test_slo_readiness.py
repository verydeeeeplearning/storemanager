"""SLO readiness threshold checks.

PLAN: PLAN_26 readiness
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_26 SLO readiness"),
]


def test_slo_thresholds_cover_ttft_cost_success_and_hallucination_rate():
    raise AssertionError("RED 스텁 — SLO readiness 구현 후 활성")
