"""핵심 엔티티 — Actor. PLAN_01 Phase 1 · SPEC §2.2·§5.2.

외부 무의존(Clean Arch). role은 Role enum으로 강제 정규화한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..value_objects.enums import Role, coerce_role
from ..value_objects.identifiers import StoreId, TenantId


@dataclass(frozen=True)
class Actor:
    """런타임 주체 — 인증 config로만 주입(메시지 비파싱, SPEC §5.2).

    권한 상승 차단을 위해 frozen. store_scope는 actor가 접근 가능한 매장 집합.
    """

    id: str
    role: Role
    tenant_id: TenantId
    store_scope: tuple[StoreId, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        object.__setattr__(self, "role", coerce_role(self.role))
