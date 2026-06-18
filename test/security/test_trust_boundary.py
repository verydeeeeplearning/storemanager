"""Prompt/tool/context trust-boundary hardening.

PLAN: PLAN_26 Tool 레지스트리 보강
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_26 trust boundary"),
]


def test_tool_output_and_mcp_descriptions_cannot_change_role_tenant_or_policy():
    raise AssertionError("RED 스텁 — trust boundary 구현 후 활성")
