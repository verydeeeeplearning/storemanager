"""F05 observation evidence is tenant-scoped, append-only, and composite-bound."""

from __future__ import annotations

from datetime import date
from uuid import uuid4

import pytest
from psycopg.errors import ForeignKeyViolation, InsufficientPrivilege
from psycopg.types.json import Jsonb
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.integration, pytest.mark.security]


def test_margin_observation_force_rls_append_only_and_composite_fk(pg_admin, app_conn_factory):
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
    for snapshot_id, tenant_id, store_id, key in (
        (snapshot_a, DB_TENANT_A, DB_STORE_A, "a"),
        (snapshot_b, DB_TENANT_B, DB_STORE_B, "b"),
    ):
        pg_admin.execute(
            "INSERT INTO margin_snapshots("
            "id,tenant_id,store_id,business_date,recipe_watermark,sales_watermark,"
            "menu_lines,total_sales_krw,total_direct_cost_krw,direct_cost_margin_krw,"
            "direct_cost_margin_rate,exclusions,confidence,ruleset_version,data_source_mode,"
            "calculation_status,observed_at,request_hash,idempotency_key,created_by,created_role) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,1,1,0,0,'{}',1,"
            "'f05.margin-observation.v1','USER_INPUT','complete',now(),%s,%s,'actor','owner')",
            (
                snapshot_id,
                tenant_id,
                store_id,
                date(2026, 7, 14),
                f"recipe:{key}",
                f"sales:{key}",
                Jsonb([]),
                key * 64,
                f"margin-observation:{key}",
            ),
        )

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        assert conn.execute("SELECT count(*) FROM margin_snapshots").fetchone()[0] == 1
        with pytest.raises(InsufficientPrivilege):
            conn.execute(
                "UPDATE margin_snapshots SET confidence=0 WHERE tenant_id=%s AND id=%s",
                (DB_TENANT_A, snapshot_a),
            )

    with pytest.raises(ForeignKeyViolation):
        pg_admin.execute(
            "INSERT INTO margin_exceptions("
            "id,tenant_id,store_id,snapshot_id,type,subject_ref,observed_value,baseline,"
            "evidence_refs,state,severity,high_impact,exception_fingerprint,created_by) "
            "VALUES (%s,%s,%s,%s,'negative_margin','menu:x',%s,%s,'{}','open',"
            "'urgent',true,%s,'actor')",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_B,
                snapshot_a,
                Jsonb({"direct_cost_margin_krw": -1}),
                Jsonb({"direct_cost_margin_rate_gte": 0}),
                "f" * 64,
            ),
        )


def _insert_snapshot(conn, *, tenant_id: str, store_id: str, role: str, key: str) -> None:
    conn.execute(
        "INSERT INTO margin_snapshots("
        "id,tenant_id,store_id,business_date,recipe_watermark,sales_watermark,"
        "menu_lines,total_sales_krw,total_direct_cost_krw,direct_cost_margin_krw,"
        "direct_cost_margin_rate,exclusions,confidence,ruleset_version,data_source_mode,"
        "calculation_status,observed_at,request_hash,idempotency_key,created_by,created_role) "
        "VALUES (%s,%s,%s,%s,'recipe:x','sales:x',%s,1,1,0,0,'{}',1,"
        "'f05.margin-observation.v1','USER_INPUT','complete',now(),%s,%s,%s,%s)",
        (
            str(uuid4()),
            tenant_id,
            store_id,
            date(2026, 7, 14),
            Jsonb([]),
            "c" * 64,
            key,
            "actor",
            role,
        ),
    )


@pytest.mark.parametrize(
    ("role", "allowed"),
    [
        # 🔴 가입이 만드는 유일한 점주 행이 `store_id IS NULL` 인데 0066 트리거는
        #    `hq_admin` 에게만 예외를 줬다 — 조회는 200, 기록은 42501 이었다.
        ("owner", True),
        ("hq_admin", True),
        # 🔒 **`store_id IS NULL` 자체가 통행증이 아니다.** 매장 범위 역할은 매장 범위
        #    행을 가져야 한다. 이 갈래가 없으면 트리거에서 역할 조건을 통째로 지워도
        #    위 두 줄은 그대로 초록이다.
        ("store_manager", False),
    ],
)
def test_only_tenant_wide_roles_may_record_with_a_null_store_membership(
    pg_admin, app_conn_factory, role: str, allowed: bool
) -> None:
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A')", (DB_STORE_A, DB_TENANT_A)
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,'actor',NULL,%s,'active')",
        (str(uuid4()), DB_TENANT_A, role),
    )

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="actor", actor_role=role).apply(conn)
        if allowed:
            _insert_snapshot(
                conn, tenant_id=DB_TENANT_A, store_id=DB_STORE_A, role=role, key=f"ok:{role}"
            )
        else:
            with pytest.raises(InsufficientPrivilege):
                _insert_snapshot(
                    conn, tenant_id=DB_TENANT_A, store_id=DB_STORE_A, role=role, key=f"no:{role}"
                )
