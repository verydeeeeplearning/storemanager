"""테넌트 멤버십·store 스코프 인가 프리미티브 — 단일 정본 (진단 #16).

같은 의미의 멤버십 조회·스코프 판정 SQL이 api 모듈 12곳에 복붙되며 이미 변형이
발생했다(store_id 캐스트 2종, stores 확인 lock 모드 편차, tenant-wide role 집합 편차).
코어 판정(멤버십 존재 → store 스코프 → store 실재)은 이 모듈이 정본이다.

모듈별 고유 정책은 여기로 흡수하지 않고 명시 인자/호출부에 남긴다:
- 사전 role 게이트·verified identity.store_id 대조 → 각 모듈 호출부
- tenant-wide role 집합(기본 hq_admin, operation_sessions는 owner 포함) → 인자
- stores 실재 확인 잠금 모드(share/update/none) → 인자
"""

from __future__ import annotations

from typing import Any, Protocol

from src.domain.errors import PermissionDenied

TENANT_WIDE_ROLES_DEFAULT = frozenset({"hq_admin"})

_STORE_LOCK_SQL = {"share": " FOR SHARE", "update": " FOR UPDATE", None: ""}


class _Identity(Protocol):
    # read-only property — frozen dataclass·Literal role(str 서브타입)과 호환.
    @property
    def tenant_id(self) -> str: ...

    @property
    def actor_id(self) -> str: ...

    @property
    def role(self) -> str: ...


def active_membership_store_ids(cur: Any, identity: _Identity) -> tuple[str, ...]:
    """active 멤버십의 store_id 목록(중복 제거·정렬·str 정규화).

    멤버십이 하나도 없으면 PermissionDenied. store_id가 NULL(테넌트 전역 멤버십)인
    행은 목록에서 제외되지만 멤버십 존재로는 인정된다.
    """
    cur.execute(
        "SELECT store_id::text FROM tenant_memberships "
        "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' FOR SHARE",
        (identity.tenant_id, identity.actor_id, identity.role),
    )
    rows = cur.fetchall()
    if not rows:
        raise PermissionDenied("active tenant membership is required")
    return tuple(sorted({str(row["store_id"]) for row in rows if row["store_id"] is not None}))


def require_store_exists(
    cur: Any, identity: _Identity, store_id: str, *, store_lock: str | None = "share"
) -> None:
    """store가 이 테넌트에 실재하는지 확인(스코프 판정과 분리된 실재 확인)."""
    cur.execute(
        "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s" + _STORE_LOCK_SQL[store_lock],
        (identity.tenant_id, store_id),
    )
    if cur.fetchone() is None:
        raise PermissionDenied("store is outside the tenant scope")


def require_store_in_scope(
    cur: Any,
    identity: _Identity,
    store_id: str,
    *,
    tenant_wide_roles: frozenset[str] = TENANT_WIDE_ROLES_DEFAULT,
    store_lock: str | None = "share",
) -> tuple[str, ...]:
    """store_id가 호출자의 active 스코프 안임을 강제하고 멤버십 store 목록을 반환.

    tenant_wide_roles의 role은 매장 단위 멤버십 없이 테넌트 전 매장에 접근한다.
    """
    member_store_ids = active_membership_store_ids(cur, identity)
    if identity.role not in tenant_wide_roles and store_id not in member_store_ids:
        raise PermissionDenied("store is outside the active membership scope")
    require_store_exists(cur, identity, store_id, store_lock=store_lock)
    return member_store_ids
