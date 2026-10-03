"""Current membership resolver for private conversation ports, using canonical authz."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from psycopg.rows import dict_row

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import AgentRuntimeUnavailable, PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity, ManagerConversationAccessPort
from src.infrastructure.api.authz import (
    active_membership_store_ids,
    is_tenant_wide,
    require_store_in_scope,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope


class PostgresManagerConversationAccess(ManagerConversationAccessPort):
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory

    def resolve(self, identity: AuthoringIdentity) -> ConversationAccess:
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("manager conversations require an operations role")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles "
                    "WHERE rolname=current_user"
                )
                role = cur.fetchone()
                if (
                    role is None
                    or role["rolname"] != "app"
                    or role["rolsuper"]
                    or role["rolbypassrls"]
                ):
                    raise AgentRuntimeUnavailable(
                        "manager conversations require the app database role"
                    )
                member_stores = active_membership_store_ids(cur, identity)
                stores: tuple[str, ...]
                if is_tenant_wide(identity):
                    cur.execute(
                        "SELECT id::text FROM stores WHERE tenant_id=%s ORDER BY id",
                        (identity.tenant_id,),
                    )
                    stores = tuple(str(row["id"]) for row in cur.fetchall())
                elif identity.store_id is not None:
                    require_store_in_scope(cur, identity, identity.store_id)
                    stores = (identity.store_id,)
                else:
                    stores = member_stores
        return ConversationAccess(
            tenant_id=identity.tenant_id,
            actor_id=identity.actor_id,
            authorized_store_ids=frozenset(stores),
            role=identity.role,
        )
