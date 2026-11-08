"""Current operator-provisioned service authority; never a human owner fallback."""

from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from psycopg.rows import dict_row

from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)


@dataclass(frozen=True)
class ServiceIdentity:
    tenant_id: str
    actor_id: str
    role: Literal["platform_service_account"] = field(
        default="platform_service_account", init=False
    )

    def __post_init__(self) -> None:
        UUID(self.tenant_id)
        UUID(self.actor_id)


@dataclass(frozen=True)
class ServiceExecutionScope:
    connect: Any
    tenant_id: str
    actor_id: str
    actor_role: str = field(default="platform_service_account", init=False)
    store_id: str | None = None

    def apply(self, conn: Any) -> None:
        GucTenantScope(self.tenant_id, self.actor_id, self.actor_role).apply(conn)
        access = PostgresManagerRepositoryAccess(self.connect)
        with conn.cursor(row_factory=dict_row) as cur:
            actor = access.resolve_service_in_transaction(cur, self.tenant_id)
            if actor.principal_id != self.actor_id:
                raise PermissionDenied("execution service principal changed")
            access.bind_in_transaction(cur, ManagerWorkScope(self.tenant_id, self.store_id), actor)

    def assert_identity(self, cur: Any, identity: Any) -> None:
        principal = resolve_platform_service_principal_from_cursor(cur, self.tenant_id)
        authority = identity.authority_context
        if (
            identity.actor_id != principal.principal_id
            or identity.actor_id != self.actor_id
            or identity.actor_role != self.actor_role
            or identity.auth_type != "platform_service_account"
            or authority.get("service_credential_version") != principal.credential_version
            or authority.get("service_revocation_epoch") != principal.revocation_epoch
        ):
            raise PermissionDenied("frozen service authority is no longer current")
