"""Write-path 엔티티 — PendingWrite/ApprovalRequest/AuditLog/AutonomyState.

PLAN_01 Phase 1 · SPEC §2.2·§5.5. write-path 상태머신을 도메인에서 강제한다.
승인/거부는 admin role만(SPEC §5.4), 제안자≠승인자(SPEC §5.5.1).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ..errors import PermissionDenied
from ..interfaces.ports.runtime_control import ActionRiskTier
from ..value_objects.enums import AutonomyLevel, Role, coerce_autonomy_level
from ..value_objects.identifiers import TenantId
from ..value_objects.write_path import WriteState, transition

# commit/approve/reject 가능 role (SPEC §5.4 — agent는 △ staging까지만).
ADMIN_ROLES: frozenset[Role] = frozenset({Role.PLATFORM, Role.TENANT, Role.STORE_MGR})

# 타입 별칭 — diff는 경계를 넘는 구조화 변경(dict)
Diff = dict[str, object]


@dataclass(frozen=True)
class PendingWrite:
    """staging 변경 (SPEC §2.2). 상태 진행은 새 인스턴스를 반환(immutable)."""

    id: str
    kind: str
    target: str
    diff: Diff
    proposer: str
    status: WriteState = WriteState.PROPOSED

    def _to(self, target_state: WriteState) -> PendingWrite:
        return replace(self, status=transition(self.status, target_state))

    def stage(self) -> PendingWrite:
        return self._to(WriteState.STAGED)

    def approve(self) -> PendingWrite:
        return self._to(WriteState.APPROVED)

    def commit(self) -> PendingWrite:
        return self._to(WriteState.COMMITTED)

    def reject(self) -> PendingWrite:
        return self._to(WriteState.REJECTED)


@dataclass(frozen=True)
class ApprovalRequest:
    """승인 요청 — propose 후 admin이 승인/거부 (SPEC §5.5.1).

    role 재검증은 도메인이 강제(프롬프트가 아니라 코드). approver는 제안자와 분리한다.
    """

    id: str
    pending_write_id: str
    requester_actor_id: str
    required_role: Role
    action_risk_tier: ActionRiskTier
    target_kind: str
    target_id: str
    status: WriteState = WriteState.STAGED
    approver_actor_id: str | None = None

    def _require_admin(self, approver: object) -> None:
        role = getattr(approver, "role", None)
        actor_id = getattr(approver, "id", None)
        if role not in ADMIN_ROLES:
            raise PermissionDenied(f"role {role!r}로는 승인/거부할 수 없다 (SPEC §5.4)")
        if actor_id is not None and actor_id == self.requester_actor_id:
            raise PermissionDenied("제안자와 승인자는 분리되어야 한다 (SPEC §5.5.1)")

    def approve(self, approver: object) -> ApprovalRequest:
        self._require_admin(approver)
        return replace(
            self,
            status=transition(self.status, WriteState.APPROVED),
            approver_actor_id=getattr(approver, "id", None),
        )

    def reject(self, approver: object, reason: str) -> ApprovalRequest:
        self._require_admin(approver)
        return replace(
            self,
            status=transition(self.status, WriteState.REJECTED),
            approver_actor_id=getattr(approver, "id", None),
        )


@dataclass(frozen=True)
class AuditLog:
    """감사 로그 (SPEC §2.2·§17). commit/approve/reject/autonomy 변경을 남긴다."""

    id: str
    actor_id: str
    action: str
    target: str
    ts: str
    diff_ref: str | None = None


@dataclass(frozen=True)
class AutonomyState:
    """capability별 자율성 (SPEC §2.2). level ∈ AutonomyLevel(문자열은 정규화)."""

    id: str
    tenant_id: TenantId
    capability: str
    level: AutonomyLevel

    def __post_init__(self) -> None:
        object.__setattr__(self, "level", coerce_autonomy_level(self.level))
