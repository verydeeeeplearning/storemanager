"""실제 DB 카탈로그로 매니저 자료의 반환·파기 경계를 확인한다 (PLAN_68 R68-16).

harness 센서는 마이그레이션 파일을 읽는다. 이 파일은 적용된 DB를 읽으므로 두 방식의 결과가 다르면
(예: 마이그레이션이 동적으로 표를 만들거나 지우는 경우) 여기서 드러난다.
"""

from __future__ import annotations

import pytest
from src.infrastructure.governance.manager_data import (
    DELETED_TABLES,
    HELD_KINDS,
    MANAGER_PURGE_KINDS,
    MANAGER_TABLE_DISPOSITION,
    enumerate_refs,
)

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration


def test_database_manager_tables_equal_the_classification(seed_tenants, pg_admin) -> None:
    rows = pg_admin.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema='public' "
        "AND table_type='BASE TABLE' AND (table_name LIKE 'agent\\_%' "
        "OR table_name LIKE 'manager\\_%' OR table_name LIKE 'store_workflow%')"
    ).fetchall()
    assert {row["table_name"] for row in rows} == set(MANAGER_TABLE_DISPOSITION)


def test_purge_executors_only_delete_from_tables_without_a_delete_guard(
    seed_tenants, pg_admin
) -> None:
    for kind, tables in DELETED_TABLES.items():
        for table in tables:
            guards = pg_admin.execute(
                "SELECT tg.tgname FROM pg_trigger tg WHERE tg.tgrelid=%s::regclass "
                "AND NOT tg.tgisinternal AND (tg.tgtype & 8)<>0",
                (f"public.{table}",),
            ).fetchall()
            assert not guards, (kind, table, [row["tgname"] for row in guards])


def test_every_manager_purge_kind_enumerates_against_the_real_schema(
    seed_tenants, pg_admin
) -> None:
    with pg_admin.cursor() as cur:
        for kind in sorted(MANAGER_PURGE_KINDS):
            for store in (DB_STORE_A, None):
                refs = enumerate_refs(cur, kind, tenant_id=DB_TENANT_A, store_id=store)
                assert isinstance(refs, list), (kind, store)
    assert set(DELETED_TABLES) | set(HELD_KINDS) == MANAGER_PURGE_KINDS
