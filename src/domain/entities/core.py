"""핵심 엔티티 — Tenant/Store/User/Actor. PLAN_01 Phase 1 · SPEC §2.2·§5.2.

외부 무의존(Clean Arch). role은 Role enum으로 강제 정규화한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..value_objects.enums import Role, coerce_role
from ..value_objects.identifiers import StoreId, TenantId


@dataclass(frozen=True)
class Tenant:
    """본사/사업자 단위 (SPEC §2.2)."""

    id: TenantId
    name: str
    plan: str = "free"
    status: str = "active"


@dataclass(frozen=True)
class Store:
    """매장(지점) — 항상 tenant에 종속 (tenant_id 필수)."""

    id: StoreId
    tenant_id: TenantId
    name: str
    biz_type: str
    region: str


@dataclass(frozen=True)
class User:
    """사용자 + 권한. role ∈ Role (문자열은 정규화, 미지값은 InvalidValue)."""

    id: str
    tenant_id: TenantId
    role: Role
    store_id: StoreId | None = None
    channel_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "role", coerce_role(self.role))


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
