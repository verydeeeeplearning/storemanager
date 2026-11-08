"""Bind the existing current human repository grant on every execution transaction."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope


@dataclass(frozen=True)
class ManagerExecutionScope:
    connect: Any
    tenant_id: str
    actor_id: str
    actor_role: str
    store_id: str | None = None

    def __post_init__(self) -> None:
        if not self.actor_id or self.actor_role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("canonical current human scope is required")
        if self.actor_role == "store_manager" and self.store_id is None:
            raise PermissionDenied("store manager execution requires an explicit bound store")

    def apply(self, conn: Any) -> None:
        if self.actor_role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("manager execution requires its current human grant")
        GucTenantScope(self.tenant_id, self.actor_id, self.actor_role).apply(conn)
        access = PostgresManagerRepositoryAccess(self.connect)
        identity = ProductIdentity(
            self.tenant_id, self.actor_id, cast(ProductRole, self.actor_role)
        )
        scope = ManagerWorkScope(self.tenant_id, self.store_id)
        with conn.cursor(row_factory=dict_row) as cur:
            actor = access.resolve_human_in_transaction(cur, identity, scope=scope)
            access.bind_in_transaction(cur, scope, actor)
