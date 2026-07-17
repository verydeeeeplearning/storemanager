"""사진 캡처 무결성 — manual_checks insert + append-only + RLS (PLAN_03 Phase 2 · SPEC §12.2).

GREEN: receive_manual_photo가 업로드 메타(서버 captured_at·sha256)를 manual_checks에 insert.
app role은 UPDATE/DELETE 권한 없음(append-only, 진단 §D-3). 타 테넌트 tenant_id는 거부. Postgres.
"""

import uuid

import psycopg
import pytest
from src.application.use_cases.receive_manual_photo import receive_manual_photo
from src.domain.value_objects.driver_data import StoredFile
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]


def _stored(tenant: str, store: str) -> StoredFile:
    return StoredFile(
        key=f"{tenant}/{store}/abc123.jpg",
        tenant_id=tenant,
        sha256="a" * 64,
        size=2048,
        content_type="image/jpeg",
        captured_at="2026-06-19T10:00:00Z",
        signed_url="https://signed/x",
    )


def test_manual_capture_integrity(seed_tenants, pg_repo, app_conn_factory):
    tenant = seed_tenants["tenant_a"]
    store = seed_tenants["store_a"]
    scope = GucTenantScope(tenant)
    submitted_by = str(uuid.uuid4())

    row = receive_manual_photo(
        stored=_stored(tenant, store),
        store_id=store,
        manual_id="m-kitchen-close",
        submitted_by=submitted_by,
        repo=pg_repo,
        scope=scope,
    )
    assert row["content_sha256"] == "a" * 64
    assert str(row["tenant_id"]) == tenant
    assert str(row["captured_at"]).startswith("2026-06-19")  # 서버 시각 기록
    assert row["status"] == "received"

    # 조회로 적재 확인.
    found = pg_repo.query("manual_checks", {"manual_id": "m-kitchen-close"}, scope)
    assert len(found) == 1

    # append-only: app role은 UPDATE 권한 없음 → InsufficientPrivilege.
    conn = app_conn_factory()
    with conn, conn.transaction():
        scope.apply(conn)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE manual_checks SET status='tampered'")


def test_manual_capture_rejects_cross_tenant_tenant_id(seed_tenants, pg_repo):
    # scope=tenant_a인데 stored.tenant_id=tenant_b → RLS/FK로 거부(cross-tenant 차단).
    tenant_a = seed_tenants["tenant_a"]
    tenant_b = seed_tenants["tenant_b"]
    store_a = seed_tenants["store_a"]
    scope = GucTenantScope(tenant_a)
    with pytest.raises(psycopg.Error):
        receive_manual_photo(
            stored=_stored(tenant_b, store_a),
            store_id=store_a,
            manual_id="x",
            submitted_by=str(uuid.uuid4()),
            repo=pg_repo,
            scope=scope,
        )
