"""0355의 매장·공통 원본 참조를 0356에서 이력을 바꾸지 않고 보존합니다."""

from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import _ADMIN_DSN, _MIGRATIONS, DB_STORE_A, DB_TENANT_A
from test.fakes import InMemoryPhotoStorage
from test.integration.test_tax_handoff_packets_pg import _document
from test.integration.test_tax_handoff_pg import _END, _START, _STORE_C

pytestmark = pytest.mark.integration


def test_existing_store_and_shared_original_links_survive_private_original_upgrade(pg_migrated):
    assert conninfo_to_dict(_ADMIN_DSN)["host"] in {"localhost", "127.0.0.1"}
    database = "storeos_tax_private_upgrade_" + uuid4().hex
    created = False
    storage = InMemoryPhotoStorage({})
    with psycopg.connect(_ADMIN_DSN, autocommit=True) as control:
        try:
            control.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
            created = True
            dsn = make_conninfo(_ADMIN_DSN, dbname=database)
            with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as conn:
                for migration in sorted(_MIGRATIONS.glob("*.sql")):
                    if migration.name[:4] >= "0356":
                        break
                    conn.execute(migration.read_text("utf8"))
                conn.execute(
                    "INSERT INTO tenants(id,name) VALUES(%s,'synthetic upgrade')", (DB_TENANT_A,)
                )
                for store in (DB_STORE_A, _STORE_C):
                    conn.execute(
                        "INSERT INTO stores(id,tenant_id,name,onboarding_state) "
                        "VALUES(%s,%s,'synthetic store','STORE_ACTIVE')",
                        (store, DB_TENANT_A),
                    )
                conn.execute(
                    "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
                    "VALUES(%s,%s,'tax-owner',%s,'owner','active')",
                    (str(uuid4()), DB_TENANT_A, DB_STORE_A),
                )
                local, _, _ = _document(conn, storage)
                shared, _, _ = _document(conn, storage, store=None)
                for index, (store, track) in enumerate(
                    ((DB_STORE_A, local), (DB_STORE_A, shared), (_STORE_C, shared))
                ):
                    conn.execute(
                        "INSERT INTO tax_handoff_evidence_links "
                        "(tenant_id,store_id,link_ref,track_id,period_start,period_end,kind_key,"
                        "created_by,created_at) VALUES(%s,%s,%s,%s,%s,%s,'sales',%s,%s)",
                        (
                            DB_TENANT_A,
                            store,
                            str(uuid4()),
                            track,
                            _START,
                            _END,
                            f"legacy-author-{index}",
                            datetime(2026, 10, 18, tzinfo=UTC),
                        ),
                    )
                before = conn.execute(
                    "SELECT * FROM tax_handoff_evidence_links ORDER BY link_ref"
                ).fetchall()
                migration = next(_MIGRATIONS.glob("0356_*.sql"))
                conn.execute(migration.read_text("utf8"))
                assert (
                    conn.execute(
                        "SELECT * FROM tax_handoff_evidence_links ORDER BY link_ref"
                    ).fetchall()
                    == before
                )
                sources = conn.execute(
                    "SELECT document_ref::text,store_id::text,legacy_track_id::text,"
                    "private_original_ref FROM tax_handoff_document_sources"
                ).fetchall()
                assert len(sources) == 2
                by_ref = {row["document_ref"]: row for row in sources}
                assert by_ref[local]["store_id"] == DB_STORE_A
                assert by_ref[shared]["store_id"] is None
                assert all(
                    row["legacy_track_id"] == row["document_ref"]
                    and row["private_original_ref"] is None
                    for row in sources
                )
                assert (
                    conn.execute("SELECT count(*) n FROM tax_handoff_originals").fetchone()["n"]
                    == 0
                )
                foreign_keys = conn.execute(
                    "SELECT confrelid::regclass::text target FROM pg_constraint "
                    "WHERE conrelid='tax_handoff_evidence_links'::regclass AND contype='f'"
                ).fetchall()
                assert "tax_handoff_document_sources" in {row["target"] for row in foreign_keys}
                assert "okf_ingest_jobs" not in {row["target"] for row in foreign_keys}
                with conn.transaction():
                    GucTenantScope(DB_TENANT_A, actor_id="tax-owner", actor_role="owner").apply(
                        conn
                    )
                    for store, track, expected in (
                        (DB_STORE_A, local, True),
                        (_STORE_C, local, False),
                        (DB_STORE_A, shared, True),
                        (_STORE_C, shared, True),
                    ):
                        assert (
                            conn.execute(
                                "SELECT app.tax_evidence_source_available(%s,%s,%s) available",
                                (DB_TENANT_A, store, track),
                            ).fetchone()["available"]
                            is expected
                        )
        finally:
            if created:
                # 이 시험이 방금 생성한 정확한 DB만 제거합니다.
                control.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(database)))
