"""Real restore-order probe: pre-HQ02 data -> migration-time recipient snapshot."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from test.conftest import _ADMIN_DSN, _MIGRATIONS, DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration


def test_legacy_restore_then_upgrade_records_observed_snapshot_without_rewriting_history(
    pg_migrated,
):
    database = "storeos_hq02_upgrade_" + uuid4().hex
    template_id, distribution_id, empty_distribution_id = (str(uuid4()) for _ in range(3))
    historical = datetime(2020, 1, 1, tzinfo=UTC)
    created = False
    with psycopg.connect(_ADMIN_DSN, autocommit=True) as admin:
        try:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
            created = True
            dsn = make_conninfo(_ADMIN_DSN, dbname=database)
            with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as conn:
                for migration in sorted(_MIGRATIONS.glob("*.sql")):
                    if migration.name[:4] >= "0128":
                        break
                    conn.execute(migration.read_text(encoding="utf-8"))
                conn.execute(
                    "INSERT INTO tenants(id,name) VALUES(%s,'Restored tenant')", (DB_TENANT_A,)
                )
                conn.execute(
                    "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'Restored store')",
                    (DB_STORE_A, DB_TENANT_A),
                )
                conn.execute(
                    "INSERT INTO operation_templates(tenant_id,store_id,template_id,version,"
                    "operation_kind,effective_from,timezone,calendar_rule,content_sha256,"
                    "created_by) "
                    "VALUES(%s,NULL,%s,1,'opening',%s,'Asia/Seoul','daily',%s,'legacy-author')",
                    (DB_TENANT_A, template_id, historical, "a" * 64),
                )
                for identifier in (distribution_id, empty_distribution_id):
                    conn.execute(
                        "INSERT INTO declaration_distributions(tenant_id,distribution_id,"
                        "template_id,"
                        "template_version,effective_from,in_flight_policy,distributed_by,"
                        "distributed_at) "
                        "VALUES(%s,%s,%s,1,%s,'keep','legacy-publisher',%s)",
                        (DB_TENANT_A, identifier, template_id, historical, historical),
                    )
                conn.execute(
                    "INSERT INTO declaration_distribution_targets(tenant_id,distribution_id,"
                    "store_id,reached_at) VALUES(%s,%s,%s,%s)",
                    (DB_TENANT_A, distribution_id, DB_STORE_A, historical),
                )
                before_upgrade = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
                migration = next(_MIGRATIONS.glob("0128_*.sql"))
                conn.execute(migration.read_text(encoding="utf-8"))
                rows = conn.execute(
                    "SELECT distribution_id::text,notification_store_ids::text[],"
                    "notification_snapshot_source,notification_snapshot_at,distributed_at "
                    "FROM declaration_distributions ORDER BY distribution_id"
                ).fetchall()
                by_id = {row["distribution_id"]: row for row in rows}
                assert by_id[distribution_id]["notification_store_ids"] == [DB_STORE_A]
                assert by_id[empty_distribution_id]["notification_store_ids"] == []
                for row in rows:
                    assert row["notification_snapshot_source"] == "migration_snapshot"
                    assert row["notification_snapshot_at"] >= before_upgrade
                    assert row["distributed_at"] == historical
                assert (
                    conn.execute(
                        "SELECT reached_at FROM declaration_distribution_targets"
                    ).fetchone()["reached_at"]
                    == historical
                )
                assert (
                    conn.execute(
                        "SELECT count(*) AS n FROM declaration_acknowledgements"
                    ).fetchone()["n"]
                    == 0
                )
                assert conn.execute("SELECT count(*) AS n FROM tenants").fetchone()["n"] == 1
        finally:
            if created:
                # Only this test's exact newly created database is removed.
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(database)))
