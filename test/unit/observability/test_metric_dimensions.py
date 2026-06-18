"""Metric dimension contract.

PLAN: PLAN_26 observability
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_26 metric dimensions"),
]


def test_metrics_include_tenant_model_tool_prompt_agent_and_feature_dimensions():
    raise AssertionError("RED 스텁 — metric dimensions 구현 후 활성")
