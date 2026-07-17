"""감사 rls-sql-2 회귀(실 PG): 전역(tenant_id NULL) 행은 app role에게 읽기 전용.

과거 `tenant_or_global FOR ALL USING(... OR NULL)`은 DELETE에 WITH CHECK가 적용되지 않아 임의
테넌트가 전역 grants_catalog/labor_rate_set 행을 DELETE하거나 UPDATE로 탈취할 수 있었다. 명령별
정책 분리(0002_rls.sql) 후, app role(GUC=테넌트)은 전역 행을 SELECT만 가능하고 INSERT/UPDATE/
DELETE는 차단돼야 한다. 이 불변식은 **실 Postgres RLS로만 검증** 가능하다(fake로 만들면 감사가
경고한 거짓 GREEN이 된다) — 로컬 PG 미가용 시 conftest가 skip, CI(PG 서비스)에서 실행된다.
"""

import psycopg
import pytest
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.security]

_GLOBAL_ID = "99999999-9999-9999-9999-999999999999"


def _seed_global(pg_admin) -> None:
    pg_admin.execute(
        "INSERT INTO grants_catalog(id, tenant_id, source, biz_type, region) "
        "VALUES (%s, NULL, 'gov', 'cafe', 'seoul') ON CONFLICT (id) DO NOTHING",
        (_GLOBAL_ID,),
    )


def test_app_reads_global_but_cannot_delete_or_update(seed_tenants, pg_admin, app_conn_factory):
    _seed_global(pg_admin)
    conn = app_conn_factory()
    try:
        # set_config local → 같은 트랜잭션 내에서 GUC 유지(트랜잭션을 commit하지 않음).
        GucTenantScope(seed_tenants["tenant_a"]).apply(conn)
        # 읽기는 허용(자기+전역).
        assert (
            conn.execute(
                "SELECT count(*) FROM grants_catalog WHERE id = %s", (_GLOBAL_ID,)
            ).fetchone()[0]
            == 1
        )
        # DELETE는 차단 — RLS write 정책이 전역 행을 USING에서 제외(rowcount 0).
        assert conn.execute("DELETE FROM grants_catalog WHERE id = %s", (_GLOBAL_ID,)).rowcount == 0
        # UPDATE-탈취도 차단(rowcount 0).
        assert (
            conn.execute(
                "UPDATE grants_catalog SET tenant_id = %s WHERE id = %s",
                (seed_tenants["tenant_a"], _GLOBAL_ID),
            ).rowcount
            == 0
        )
        conn.commit()
    finally:
        conn.close()
    # 전역 행은 여전히 존재·미변조(superuser 확인).
    row = pg_admin.execute(
        "SELECT tenant_id, region FROM grants_catalog WHERE id = %s", (_GLOBAL_ID,)
    ).fetchone()
    assert row is not None and row["tenant_id"] is None  # 탈취되지 않음


def test_app_cannot_insert_global_row(seed_tenants, app_conn_factory):
    conn = app_conn_factory()
    try:
        GucTenantScope(seed_tenants["tenant_a"]).apply(conn)
        # 전역(NULL) INSERT는 WITH CHECK(tenant=GUC) 위반 → RLS 거부.
        with pytest.raises(psycopg.errors.Error):
            conn.execute(
                "INSERT INTO grants_catalog(id, tenant_id, source) "
                "VALUES (gen_random_uuid(), NULL, 'x')"
            )
        conn.rollback()
    finally:
        conn.close()
