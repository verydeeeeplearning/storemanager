"""propose tool — agent/admin이 staging 변경을 제안 (PLAN_01 Phase 5 · SPEC §4.3·§5.5).

propose는 commit이 아니다 — `PendingWrite`를 staging으로만 올리고 `ApprovalRequest`를 만든다.
실제 외부효과·commit은 별도 admin 승인(commit.py) 후에만. role은 RBAC 매트릭스로 강제한다.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from src.application.rbac import authorize_tool_for_role
from src.domain.entities.write import Diff, PendingWrite
from src.domain.interfaces.ports import ApprovalGate, ApprovalRequestId, IdGen


def propose_write(
    *,
    actor: Any,
    kind: str,
    target: str,
    diff: Diff,
    gate: ApprovalGate,
    ids: IdGen | None = None,
) -> ApprovalRequestId:
    """staging 제안. actor.role이 propose 권한이 있어야 하며(없으면 PermissionDenied),
    도메인 write-path(proposed→staged)를 강제한 뒤 ApprovalGate에 등록한다.

    🔒 `ids` 는 `IdGen` 포트다(2026-09-05, ARCH-4). 전에는 `uuid4()` 를 여기서 직접 불렀고,
       그러면 이 함수가 만든 `PendingWrite.id` 를 테스트가 **고정할 수 없다**. 승인 요청
       식별자는 감사 추적이 따라가는 값이라 재현 가능해야 한다. 시각을 `Clock` 으로 주입하는
       것과 같은 이유이며, 이 레포는 시각 쪽에는 이미 위생 센서까지 두고 있다.

    ⚠️ 기본값은 주입 지점 그 자체이므로 `uuid4()` 를 남긴다. 여기에 하드 실패를 두면
       기존 호출자가 전부 깨지고, 그 대가로 얻는 것이 없다.
    """
    authorize_tool_for_role(actor.role, "propose")
    new_id = ids.new() if ids is not None else str(uuid4())
    pw: PendingWrite = PendingWrite(
        id=new_id, kind=kind, target=target, diff=diff, proposer=actor.id
    ).stage()
    return gate.stage(pw)
