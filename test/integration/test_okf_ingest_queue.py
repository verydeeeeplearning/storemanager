"""PostgresKnowledgeIngestion — 인입 잡 큐(okf_ingest_jobs) (PLAN_32 §2.1·§3).

enqueue 멱등·status·재색인·파기·테넌트 격리(RLS)·workspace fail-closed(D3)를 실 storeos-db로 검증.
DB 미가용 시 fixture가 graceful skip.
"""

import pytest
from src.domain.value_objects.knowledge import DocumentRef, IngestStatus
from src.infrastructure.okf.ingest_processor import claim_pending_job
from src.infrastructure.okf.ingest_queue import PostgresKnowledgeIngestion, workspace_for
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration


def _ref(tenant: str, doc_id: str, **kw) -> DocumentRef:
    base = dict(
        tenant_id=tenant, scope="tenant", doc_id=doc_id, storage_key=f"s/{doc_id}",
        content_type="application/pdf", content_hash=f"h-{doc_id}", source_type="manual",
        trust_level="tenant_admin", review_status="approved", sensitivity="internal",
    )
    base.update(kw)
    return DocumentRef(**base)  # type: ignore[arg-type]


def test_enqueue_returns_track_and_pending(seed_tenants, app_conn_factory):
    q = PostgresKnowledgeIngestion(app_conn_factory)
    scope = GucTenantScope(DB_TENANT_A)
    tid = q.enqueue(_ref(DB_TENANT_A, "doc1"), idempotency_key="idem-1")
    assert tid
    assert q.status(tid, scope) == IngestStatus.PENDING


def test_enqueue_rejects_global_without_platform_admin_path(seed_tenants, app_conn_factory):
    q = PostgresKnowledgeIngestion(app_conn_factory)
    ref = DocumentRef(
        tenant_id="",
        scope="global",
        doc_id="law1",
        storage_key="s/law1",
        content_type="text/plain",
        content_hash="h-law1",
        source_type="law_ref",
        trust_level="official",
        review_status="approved",
        sensitivity="public",
    )
    with pytest.raises(ValueError, match="global OKF ingest"):
        q.enqueue(ref, idempotency_key="global-1")


def test_enqueue_is_idempotent(seed_tenants, app_conn_factory):
    q = PostgresKnowledgeIngestion(app_conn_factory)
    t1 = q.enqueue(_ref(DB_TENANT_A, "doc1"), idempotency_key="idem-x")
    t2 = q.enqueue(_ref(DB_TENANT_A, "doc1"), idempotency_key="idem-x")
    assert t1 == t2  # 같은 (tenant, key) → 같은 track_id, 중복 적재 0


def test_cross_tenant_status_isolated(seed_tenants, app_conn_factory):
    q = PostgresKnowledgeIngestion(app_conn_factory)
    tid = q.enqueue(_ref(DB_TENANT_A, "doc1"), idempotency_key="idem-a")
    assert q.status(tid, GucTenantScope(DB_TENANT_A)) == IngestStatus.PENDING
    with pytest.raises(LookupError):  # 타 테넌트는 조회 불가(RLS)
        q.status(tid, GucTenantScope(DB_TENANT_B))


def test_reindex_resets_to_pending(seed_tenants, app_conn_factory):
    q = PostgresKnowledgeIngestion(app_conn_factory)
    scope = GucTenantScope(DB_TENANT_A)
    tid = q.enqueue(_ref(DB_TENANT_A, "docR"), idempotency_key="idem-r")
    assert q.reindex("docR", scope) == tid  # 같은 잡 track 반환
    assert q.status(tid, scope) == IngestStatus.PENDING


def test_expired_processing_lease_is_reclaimed(
    seed_tenants, app_conn_factory, pg_admin, admin_conn_factory
):
    q = PostgresKnowledgeIngestion(app_conn_factory)
    tid = q.enqueue(_ref(DB_TENANT_A, "doc-lease"), idempotency_key="idem-lease")
    pg_admin.execute(
        "UPDATE okf_ingest_jobs SET status='processing', lease_owner='dead-worker', "
        "lease_expires_at=now() - interval '1 minute' WHERE track_id=%s",
        (tid,),
    )

    with admin_conn_factory() as conn:
        job = claim_pending_job(conn, "new-worker")

    assert job is not None
    assert str(job["track_id"]) == tid
    row = pg_admin.execute(
        "SELECT status, lease_owner, attempts FROM okf_ingest_jobs WHERE track_id=%s",
        (tid,),
    ).fetchone()
    assert row["status"] == "processing"
    assert row["lease_owner"] == "new-worker"
    assert row["attempts"] == 1


def test_delete_removes_job(seed_tenants, app_conn_factory):
    q = PostgresKnowledgeIngestion(app_conn_factory)
    scope = GucTenantScope(DB_TENANT_A)
    tid = q.enqueue(_ref(DB_TENANT_A, "docD"), idempotency_key="idem-d")
    q.delete("docD", scope)
    with pytest.raises(LookupError):
        q.status(tid, scope)


def test_workspace_global_is_law_common():
    ref = DocumentRef(
        tenant_id="", scope="global", doc_id="law1", storage_key="s", content_type="text/plain",
        content_hash="h", source_type="law_ref", trust_level="official",
        review_status="approved", sensitivity="public",
    )
    assert workspace_for(ref) == "law_common"


def test_workspace_fail_closed_on_empty_tenant():
    with pytest.raises(ValueError):
        workspace_for(_ref("", "doc"))  # 빈 tenant + scope=tenant → 거부(D3)
