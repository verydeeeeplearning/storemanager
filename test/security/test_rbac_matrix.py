"""role×tool: agent는 propose_* 만, commit/approve는 admin role만, 우회 직접호출 거부.

PLAN: PLAN_01 Phase 5 · SPEC §5.4
GREEN: `authorize_tool_for_role` 매트릭스가 권한을 코드로 강제한다(프롬프트 아님).
"""

import pytest
from src.application.rbac import authorize_tool_for_role
from src.domain.errors import InvalidValue, PermissionDenied

pytestmark = [pytest.mark.security]


def test_rbac_role_tool_matrix():
    # agent: read/propose 허용, commit 거부(staging까지만).
    authorize_tool_for_role("agent", "read")
    authorize_tool_for_role("agent", "propose")
    with pytest.raises(PermissionDenied):
        authorize_tool_for_role("agent", "commit")

    # admin(tenant/platform/store_mgr): commit/propose 허용.
    authorize_tool_for_role("tenant", "commit")
    authorize_tool_for_role("platform", "commit")
    authorize_tool_for_role("store_mgr", "commit")
    authorize_tool_for_role("tenant", "propose")

    # staff(비-admin 인간): commit·propose 거부.
    with pytest.raises(PermissionDenied):
        authorize_tool_for_role("staff", "commit")
    with pytest.raises(PermissionDenied):
        authorize_tool_for_role("staff", "propose")

    # 검토 UI 우회 직접 commit 호출(agent) 거부.
    with pytest.raises(PermissionDenied):
        authorize_tool_for_role("agent", "commit")

    # 미지 tool category는 fail-closed.
    with pytest.raises(PermissionDenied):
        authorize_tool_for_role("tenant", "mystery")

    # 미지 role은 InvalidValue(정규화 실패 — 권한 부여 안 함).
    with pytest.raises(InvalidValue):
        authorize_tool_for_role("superuser", "read")
