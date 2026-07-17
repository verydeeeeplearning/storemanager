"""agent는 ApprovalRequest만 생성(propose) → 별도 admin 세션 승인 → server-side commit.

PLAN: PLAN_01 Phase 5 · 진단 S3
GREEN: propose_write는 staging만, approve_request는 admin role 재검증 후 commit한다.
"""

import pytest
from src.application.tools.commit import approve_request
from src.application.tools.propose import propose_write
from src.domain.errors import PermissionDenied


def test_agent_creates_request_admin_commits(make_actor, fake_approval_gate):
    agent = make_actor(role="agent", actor_id="agent-1")
    admin = make_actor(role="tenant", actor_id="admin-1")

    # agent는 propose만 — ApprovalRequest(staging) 생성.
    req_id = propose_write(
        actor=agent,
        kind="manual_update",
        target="okf/manual/x",
        diff={"field": "v"},
        gate=fake_approval_gate,
    )
    assert req_id

    # agent는 commit/approve 불가(staging까지만).
    with pytest.raises(PermissionDenied):
        approve_request(actor=agent, req_id=req_id, gate=fake_approval_gate)

    # 별도 admin 세션이 승인 → server-side commit.
    result = approve_request(actor=admin, req_id=req_id, gate=fake_approval_gate)
    assert result["state"] == "committed"
