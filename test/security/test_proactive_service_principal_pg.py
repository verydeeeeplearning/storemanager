"""Real-PG RLS and credential lifecycle checks for proactive service identity."""

from __future__ import annotations

import pytest
from psycopg.errors import InsufficientPrivilege, RaiseException
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.automation_worker import (
    PostgresPlatformServicePrincipalResolver,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]


def test_principal_is_read_only_tenant_scoped_and_rotation_audited(
    seed_tenants, pg_admin, app_conn_factory
) -> None:
    tenant_a = seed_tenants["tenant_a"]
    tenant_b = seed_tenants["tenant_b"]
    principal_a = "99999999-9999-9999-9999-999999999999"
    principal_b = "88888888-8888-8888-8888-888888888888"
    for tenant_id, principal_id, version in (
        (tenant_a, principal_a, "scheduler-a-v1"),
        (tenant_b, principal_b, "scheduler-b-v1"),
    ):
        pg_admin.execute(
            "INSERT INTO proactive_service_principals("
            "tenant_id,principal_id,credential_version,revocation_epoch,"
            "active,change_reason_ref) VALUES (%s,%s,%s,0,true,'audit://bootstrap')",
            (tenant_id, principal_id, version),
        )

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_a).apply(conn)
        assert conn.execute(
            "SELECT principal_id::text FROM proactive_service_principals"
        ).fetchall() == [(principal_a,)]
        assert (
            conn.execute(
                "SELECT principal_id FROM app.lock_proactive_service_principal(%s::uuid)",
                (tenant_b,),
            ).fetchall()
            == []
        )
        with pytest.raises(InsufficientPrivilege):
            conn.execute(
                "UPDATE proactive_service_principals SET active=false WHERE tenant_id=%s",
                (tenant_a,),
            )

    pg_admin.execute(
        "UPDATE proactive_service_principals SET credential_version='scheduler-a-v2',"
        "revocation_epoch=1,active=true,change_reason_ref='audit://rotation/1' "
        "WHERE tenant_id=%s",
        (tenant_a,),
    )
    resolved = PostgresPlatformServicePrincipalResolver(app_conn_factory)(tenant_a)
    assert resolved.credential_version == "scheduler-a-v2"
    assert resolved.revocation_epoch == 1

    pg_admin.execute(
        "UPDATE proactive_service_principals SET revocation_epoch=2,active=false,"
        "change_reason_ref='audit://revocation/2' WHERE tenant_id=%s",
        (tenant_a,),
    )
    with pytest.raises(PermissionDenied, match="revoked or inconsistent"):
        PostgresPlatformServicePrincipalResolver(app_conn_factory)(tenant_a)
    assert [
        row["action"]
        for row in pg_admin.execute(
            "SELECT action FROM proactive_service_principal_audit "
            "WHERE tenant_id=%s ORDER BY revocation_epoch",
            (tenant_a,),
        ).fetchall()
    ] == ["provisioned", "rotated", "revoked"]
    with pytest.raises(RaiseException, match="append-only"):
        pg_admin.execute(
            "DELETE FROM proactive_service_principal_audit WHERE tenant_id=%s",
            (tenant_a,),
        )
