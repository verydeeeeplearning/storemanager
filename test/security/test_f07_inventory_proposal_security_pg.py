"""Real-PG FORCE RLS and append-only checks for F07 evidence."""

from __future__ import annotations

from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from psycopg.types.json import Jsonb
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.integration, pytest.mark.security]


def test_f07_force_rls_hides_other_tenant_and_blocks_mutation(pg_admin, app_conn_factory) -> None:
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A'),(%s,%s,'B')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    snapshot_a = str(uuid4())
    snapshot_b = str(uuid4())
    rows = Jsonb(
        [
            {
                "sku": "beans",
                "quantity": 1,
                "unit": "kg",
                "daily_usage_units": 1,
                "unit_cost_krw": 1,
                "confidence": 1,
            }
        ]
    )
    for snapshot_id, tenant_id, store_id, key in (
        (snapshot_a, DB_TENANT_A, DB_STORE_A, "a"),
        (snapshot_b, DB_TENANT_B, DB_STORE_B, "b"),
    ):
        pg_admin.execute(
            "INSERT INTO inventory_snapshots("
            "id,tenant_id,store_id,observed_at,source_mode,source_watermark,lines,"
            "idempotency_key,created_by) VALUES (%s,%s,%s,now(),'USER_INPUT',%s,%s,%s,'actor')",
            (snapshot_id, tenant_id, store_id, f"manual:{key}", rows, f"snapshot:{key}"),
        )
    proposal_id = str(uuid4())
    version_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO orders(id,tenant_id,store_id,status) VALUES (%s,%s,%s,'recommended')",
        (proposal_id, DB_TENANT_A, DB_STORE_A),
    )
    pg_admin.execute(
        "INSERT INTO order_proposal_versions("
        "id,tenant_id,store_id,proposal_id,version,supplier_id,item_lines,"
        "expected_cost_krw,policy_versions,inventory_watermark,demand_watermark,"
        "data_source_mode,payload_hash,idempotency_key,created_by) "
        "VALUES (%s,%s,%s,%s,1,'manual',%s,1,'{}','legacy:inventory',"
        "'legacy:demand','USER_INPUT',%s,'proposal:v1','actor')",
        (
            version_id,
            DB_TENANT_A,
            DB_STORE_A,
            proposal_id,
            Jsonb(
                [
                    {
                        "sku": "beans",
                        "unit": "kg",
                        "quantity": 1,
                        "unit_cost_krw": 1,
                        "total_krw": 1,
                    }
                ]
            ),
            "0" * 64,
        ),
    )

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        assert [str(row[0]) for row in conn.execute("SELECT id FROM inventory_snapshots")] == [
            snapshot_a
        ]
        with pytest.raises(InsufficientPrivilege):
            conn.execute(
                "UPDATE inventory_snapshots SET source_watermark='tampered' WHERE id=%s",
                (snapshot_a,),
            )
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        with pytest.raises(InsufficientPrivilege):
            conn.execute(
                "UPDATE order_proposal_versions SET expected_cost_krw=99 WHERE id=%s",
                (version_id,),
            )
