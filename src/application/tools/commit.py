"""commit/approve tool — admin이 별도 세션에서 승인 → server-side commit (PLAN_01 P5 · SPEC §4.4).

agent는 절대 commit할 수 없다(RBAC + ApprovalGate role 재검증, 이중 방어). 검토 UI를 우회한
직접 호출도 actor.role을 server-side로 재검증하므로 거부된다.
"""

from __future__ import annotations

from typing import Any

from src.application.rbac import authorize_tool_for_role
from src.domain.interfaces.ports import ApprovalGate, CommitResult


def approve_request(*, actor: Any, req_id: str, gate: ApprovalGate) -> CommitResult:
    """admin actor가 승인 → server-side commit. 비-admin은 PermissionDenied(매트릭스+게이트)."""
    authorize_tool_for_role(actor.role, "commit")  # server-side role 재검증
    return gate.approve(req_id, actor)


def reject_request(*, actor: Any, req_id: str, reason: str, gate: ApprovalGate) -> None:
    """admin actor가 거부. 비-admin은 PermissionDenied."""
    authorize_tool_for_role(actor.role, "commit")
    gate.reject(req_id, actor, reason)
