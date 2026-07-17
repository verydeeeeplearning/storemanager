"""propose tool — agent/admin이 staging 변경을 제안 (PLAN_01 Phase 5 · SPEC §4.3·§5.5).

propose는 commit이 아니다 — `PendingWrite`를 staging으로만 올리고 `ApprovalRequest`를 만든다.
실제 외부효과·commit은 별도 admin 승인(commit.py) 후에만. role은 RBAC 매트릭스로 강제한다.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from src.application.rbac import authorize_tool_for_role
from src.domain.entities.write import Diff, PendingWrite
from src.domain.interfaces.ports import ApprovalGate, ApprovalRequestId


def propose_write(
    *,
    actor: Any,
    kind: str,
    target: str,
    diff: Diff,
    gate: ApprovalGate,
) -> ApprovalRequestId:
    """staging 제안. actor.role이 propose 권한이 있어야 하며(없으면 PermissionDenied),
    도메인 write-path(proposed→staged)를 강제한 뒤 ApprovalGate에 등록한다."""
    authorize_tool_for_role(actor.role, "propose")
    pw: PendingWrite = PendingWrite(
        id=str(uuid4()), kind=kind, target=target, diff=diff, proposer=actor.id
    ).stage()
    return gate.stage(pw)
