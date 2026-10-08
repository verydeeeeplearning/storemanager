"""RBAC role×tool 매트릭스 — application 정책 (PLAN_01 Phase 5 · SPEC §5.4).

agent는 propose까지만(staging). commit/approve는 admin role만. read/context/driver/domain은
인증된 모든 role. 미지 category는 fail-closed. 권한은 프롬프트가 아니라 이 매트릭스로 강제하며,
검토 UI를 우회한 직접 commit 호출도 여기서 server-side로 거부된다.
"""

from __future__ import annotations

from src.domain.entities.write import ADMIN_ROLES
from src.domain.errors import PermissionDenied
from src.domain.value_objects.enums import Role, coerce_role

# commit/approve 가능 role (SPEC §5.4). agent 제외. 정의는 도메인 `write.ADMIN_ROLES` 한 곳이다
# (승인 엔티티와 이 매트릭스가 같은 집합을 써야 권한이 어긋나지 않는다 - PLAN_70 D-19).
_ALL_AUTHED: frozenset[Role] = frozenset(Role)
# propose 가능 role — agent(주 업무) + admin.
_PROPOSE_ROLES: frozenset[Role] = ADMIN_ROLES | {Role.AGENT}

# tool category → 허용 role 집합.
_CATEGORY_ALLOW: dict[str, frozenset[Role]] = {
    "read": _ALL_AUTHED,
    "context": _ALL_AUTHED,
    "driver": _ALL_AUTHED,
    "domain": _ALL_AUTHED,
    "notify": _ALL_AUTHED,
    "propose": _PROPOSE_ROLES,
    "commit": ADMIN_ROLES,
}


def authorize_tool_for_role(role: Role | str, category: str) -> None:
    """role이 해당 tool category를 호출할 수 있는지 강제. 위반/미지 category는 PermissionDenied."""
    resolved = coerce_role(role)
    allowed = _CATEGORY_ALLOW.get(category)
    if allowed is None:
        raise PermissionDenied(f"알 수 없는 tool category {category!r} (fail-closed)")
    if resolved not in allowed:
        raise PermissionDenied(
            f"role {resolved.value}는 {category} tool을 호출할 수 없다 (SPEC §5.4)"
        )
