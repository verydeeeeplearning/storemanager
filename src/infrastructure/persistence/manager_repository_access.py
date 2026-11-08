"""Current human/service authority for scoped manager metadata repositories."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import CrossTenantAccess, PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity, ManagerRepositoryActor
from src.infrastructure.api.authz import (
    active_membership_store_ids,
    is_tenant_wide,
    require_store_in_scope,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)

_ROLES = frozenset({"owner", "hq_admin", "store_manager"})


class PostgresManagerRepositoryAccess:
    """Only metadata scope is granted here; private conversations keep their own ACL.

    Human authorization_ref binds the current membership row, service refs bind
    the operator-owned credential version. Neither an old ref nor an event's
    originator grants access. Current rows remain locked through each short write.
    """

    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory

    @contextmanager
    def _tenant_session(
        self, tenant_id: str, *, repeatable_read: bool = False
    ) -> Iterator[tuple[Any, Any]]:
        with self._connect() as conn, conn.transaction():
            if repeatable_read:
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT rolname,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
                )
                role = cur.fetchone()
                if (
                    role is None
                    or role["rolname"] != "app"
                    or role["rolsuper"]
                    or role["rolbypassrls"]
                ):
                    raise PermissionDenied("manager metadata requires the app database role")
                GucTenantScope(tenant_id).apply(conn)
                yield conn, cur

    @staticmethod
    def _human_scope(
        conn: Any, cur: Any, identity: AuthoringIdentity, scope: ManagerWorkScope
    ) -> None:
        if identity.role not in _ROLES:
            raise PermissionDenied("role cannot access manager metadata")
        GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
        active_membership_store_ids(cur, identity)
        if scope.store_id is None:
            if not is_tenant_wide(identity):
                raise PermissionDenied("tenant-wide manager scope requires a tenant-wide role")
        else:
            require_store_in_scope(cur, identity, scope.store_id)
        cur.execute(
            "SELECT 1 FROM proactive_service_principals "
            "WHERE tenant_id=%s AND principal_id::text=%s",
            (identity.tenant_id, identity.actor_id),
        )
        if cur.fetchone() is not None:
            raise PermissionDenied("logical service principal cannot become a human actor")

    def resolve_human(
        self, identity: AuthoringIdentity, *, scope: ManagerWorkScope
    ) -> ManagerRepositoryActor:
        if identity.tenant_id != scope.tenant_id:
            raise CrossTenantAccess("repository identity and scope differ")
        with self._tenant_session(scope.tenant_id) as (conn, cur):
            return self.resolve_human_in_transaction(cur, identity, scope=scope)

    def resolve_human_in_transaction(
        self, cur: Any, identity: AuthoringIdentity, *, scope: ManagerWorkScope
    ) -> ManagerRepositoryActor:
        if identity.tenant_id != scope.tenant_id:
            raise CrossTenantAccess("repository identity and scope differ")
        cur.execute("SELECT rolname,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
        role = cur.fetchone()
        if role is None or role["rolname"] != "app" or role["rolsuper"] or role["rolbypassrls"]:
            raise PermissionDenied("manager metadata requires the app database role")
        self._human_scope(cur.connection, cur, identity, scope)
        cur.execute(
            "SELECT id::text,statement_timestamp() AS authenticated_at FROM tenant_memberships "
            "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
            "ORDER BY id LIMIT 1 FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("current membership is unavailable")
        return ManagerRepositoryActor(
            identity.tenant_id,
            identity.actor_id,
            "human",
            f"membership:{row['id']}",
            row["authenticated_at"],
            0,
        )

    def resolve_service(self, tenant_id: str) -> ManagerRepositoryActor:
        with self._tenant_session(tenant_id) as (_, cur):
            return self.resolve_service_in_transaction(cur, tenant_id)

    def resolve_service_in_transaction(self, cur: Any, tenant_id: str) -> ManagerRepositoryActor:
        principal = resolve_platform_service_principal_from_cursor(cur, tenant_id)
        cur.execute("SELECT statement_timestamp() AS authenticated_at")
        return ManagerRepositoryActor(
            tenant_id,
            principal.principal_id,
            "service",
            f"proactive-credential:{principal.credential_version}",
            cur.fetchone()["authenticated_at"],
            principal.revocation_epoch,
        )

    def bind_in_transaction(
        self, cur: Any, scope: ManagerWorkScope, actor: ManagerRepositoryActor
    ) -> None:
        """Bind current authority on a caller-owned app transaction, never open/commit another."""
        actor.require_scope(scope)
        conn = cur.connection
        cur.execute("SELECT rolname,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
        role = cur.fetchone()
        if role is None or role["rolname"] != "app" or role["rolsuper"] or role["rolbypassrls"]:
            raise PermissionDenied("manager metadata requires the app database role")
        if actor.principal_kind == "human":
            if actor.revocation_epoch != 0 or not actor.authorization_ref.startswith("membership:"):
                raise PermissionDenied(
                    "human repository actor needs its current membership binding"
                )
            try:
                membership_id = str(UUID(actor.authorization_ref.removeprefix("membership:")))
            except ValueError as exc:
                raise PermissionDenied("membership binding is invalid") from exc
            cur.execute(
                "SELECT role FROM tenant_memberships WHERE tenant_id=%s AND id=%s "
                "AND user_id=%s AND status='active' FOR SHARE",
                (actor.tenant_id, membership_id, actor.principal_id),
            )
            member = cur.fetchone()
            if member is None or member["role"] not in _ROLES:
                raise PermissionDenied("current membership is unavailable")
            identity = ProductIdentity(
                tenant_id=actor.tenant_id, actor_id=actor.principal_id, role=member["role"]
            )
            self._human_scope(conn, cur, identity, scope)
            credential_version = ""
            membership_ref = membership_id
        else:
            principal = resolve_platform_service_principal_from_cursor(cur, actor.tenant_id)
            if (
                actor.principal_id != principal.principal_id
                or actor.authorization_ref != f"proactive-credential:{principal.credential_version}"
                or actor.revocation_epoch != principal.revocation_epoch
            ):
                raise PermissionDenied("service repository credential is stale")
            GucTenantScope(actor.tenant_id, actor.principal_id, "platform_service_account").apply(
                conn
            )
            if scope.store_id is not None:
                cur.execute(
                    "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (actor.tenant_id, scope.store_id),
                )
                if cur.fetchone() is None:
                    raise PermissionDenied("store is outside service tenant scope")
            credential_version = principal.credential_version
            membership_ref = ""
        for name, value in (
            ("app.manager_principal_kind", actor.principal_kind),
            ("app.manager_membership_ref", membership_ref),
            ("app.manager_credential_version", credential_version),
            ("app.manager_revocation_epoch", str(actor.revocation_epoch)),
        ):
            cur.execute("SELECT set_config(%s,%s,true)", (name, value))

    @contextmanager
    def session(
        self,
        scope: ManagerWorkScope,
        actor: ManagerRepositoryActor,
        *,
        repeatable_read: bool = False,
    ) -> Iterator[Any]:
        actor.require_scope(scope)
        with self._tenant_session(scope.tenant_id, repeatable_read=repeatable_read) as (_, cur):
            self.bind_in_transaction(cur, scope, actor)
            yield cur
