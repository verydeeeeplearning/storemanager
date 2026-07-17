"""Durable server-owned identity lookup for proactive automation workers."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from psycopg.rows import dict_row

from src.application.automations.create_automation_run import PlatformServicePrincipal
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope


def resolve_platform_service_principal_from_cursor(
    cur: Any, tenant_id: str
) -> PlatformServicePrincipal:
    """Lock and validate the tenant's current logical worker credential."""

    try:
        UUID(tenant_id)
    except (TypeError, ValueError, AttributeError) as exc:
        raise PermissionDenied("platform service identity tenant is invalid") from exc
    cur.execute(
        "SELECT * FROM app.lock_proactive_service_principal(%s::uuid)",
        (tenant_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise PermissionDenied("platform service identity is unavailable")
    current = PlatformServicePrincipal(
        tenant_id=str(row["tenant_id"]),
        principal_id=str(row["principal_id"]),
        credential_version=str(row["credential_version"]),
        revocation_epoch=row["revocation_epoch"],
        active=row["active"],
    )
    if (
        current.tenant_id != tenant_id
        or not current.active
        or not current.credential_version.strip()
        or type(current.revocation_epoch) is not int
        or current.revocation_epoch < 0
        or row["human_membership"] is not False
        or str(row["audit_principal_id"]) != current.principal_id
        or str(row["audit_credential_version"]) != current.credential_version
        or row["audit_revocation_epoch"] != current.revocation_epoch
        or row["audit_action"] not in {"provisioned", "rotated"}
    ):
        raise PermissionDenied("platform service identity is revoked or inconsistent")
    try:
        UUID(current.principal_id)
    except (TypeError, ValueError, AttributeError) as exc:
        raise PermissionDenied("platform service identity is invalid") from exc
    return current


class PostgresPlatformServicePrincipalResolver:
    """Resolve only server-stored tenant authority; callers provide no actor fields."""

    def __init__(self, conn_factory: Any) -> None:
        self._connect = conn_factory

    def __call__(self, tenant_id: str) -> PlatformServicePrincipal:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return resolve_platform_service_principal_from_cursor(cur, tenant_id)
