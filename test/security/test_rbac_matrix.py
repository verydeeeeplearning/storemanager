"""role×tool: agent는 propose_* 만

PLAN: PLAN_01 Phase 5 · SPEC §5.4
수용 기준:
  - role×tool: agent는 propose_* 만
  - commit_*/approve_* 는 admin role만
  - 검토 UI 우회 직접호출 거부

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_01 Phase 5 · SPEC §5.4"),
]


def test_rbac_role_tool_matrix():
    # TODO(GREEN): role×tool 매트릭스 전수; 우회 직접호출 PermissionError
    raise AssertionError("RED 스텁 — PLAN_01 Phase 5 · SPEC §5.4 구현 후 활성")
