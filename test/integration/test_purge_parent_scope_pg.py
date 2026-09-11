"""Governance children retain their parent's existing hold-overlap rule.

These are proposed PG regressions. Direct document-purge behavior is preserved;
they do not decide which shared documents a real legal hold should cover.
"""

from dataclasses import replace
from uuid import uuid4

import pytest
from src.domain.value_objects.knowledge import DocumentRef
from src.infrastructure.okf import ingest_processor
from src.infrastructure.okf.ingest_queue import PostgresKnowledgeIngestion
from src.infrastructure.okf.ingest_worker import drain_purge_jobs
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_TENANT_A
from test.integration.test_governance_lifecycle_pg import _identity as _store_identity
from test.integration.test_governance_purge_effects_pg import service as service
from test.integration.test_purge_admission_pg import _hold

pytestmark = pytest.mark.integration


def _identity():
    # These parent-hold scenarios explicitly authorize tenant-wide operations.
    # Store-bound denial is exercised by test_governance_return_artifact_pg.py.
    return replace(_store_identity(), store_id=None)


def _enqueue(factory, *, store_id=None):
    doc_id = f"parent-scope-{uuid4()}"
    queue = PostgresKnowledgeIngestion(factory)
    track_id = queue.enqueue(
        DocumentRef(
            tenant_id=DB_TENANT_A,
            store_id=store_id,
            scope="tenant",
            doc_id=doc_id,
            storage_key=f"synthetic/{doc_id}.pdf",
            content_type="application/pdf",
            content_hash=doc_id,
            source_type="manual",
            trust_level="tenant_admin",
            review_status="approved",
            sensitivity="internal",
        ),
        idempotency_key=doc_id,
    )
    return queue, track_id, doc_id


def _governance_queue(service, factory, *, parent_store=None):
    _, track_id, doc_id = _enqueue(factory, store_id=parent_store)
    parent = service.plan_purge(
        _identity(),
        scope_kind="tenant" if parent_store is None else "store",
        store_id=parent_store,
        legal_hold_state="clear",
        legal_hold_ref="review://synthetic-clear",
        resource_kinds=["knowledge_original", "knowledge_derived", "knowledge_index"],
        authority_ref="contract://synthetic-parent",
    )
    service.approve_purge(
        _identity(),
        parent["requestId"],
        manifest_digest=parent["manifestDigest"],
        approval_ref="review://synthetic-parent-approved",
    )
    queued = service.execute_purge(_identity(), parent["requestId"])
    assert queued["counts"]["pending"] == 3
    return track_id, doc_id, parent


@pytest.mark.parametrize("hold_boundary", ["before_claim", "before_admission"])
def test_store_hold_blocks_unadmitted_tenant_parent_with_unscoped_document(
    service, app_conn_factory, admin_conn_factory, pg_admin, hold_boundary
):
    track_id, _, parent = _governance_queue(service, app_conn_factory)
    row = pg_admin.execute(
        "SELECT store_id,governance_purge_request_id FROM okf_ingest_jobs WHERE track_id=%s",
        (track_id,),
    ).fetchone()
    assert row["store_id"] is None
    assert str(row["governance_purge_request_id"]) == parent["requestId"]
    worker = "parent-scope-worker"
    with admin_conn_factory() as conn:
        if hold_boundary == "before_admission":
            job = ingest_processor.claim_pending_purge_job(conn, worker)
            assert job is not None
        held = _hold(service)
        assert held["inFlightEffectCount"] == 0
        if hold_boundary == "before_claim":
            assert ingest_processor.claim_pending_purge_job(conn, worker) is None
        else:
            with pytest.raises(ingest_processor.PurgeAdmissionBlocked, match="legal hold"):
                ingest_processor.admit_purge_job(conn, job, worker_id=worker)
    assert pg_admin.execute(
        "SELECT 1 FROM okf_ingest_jobs WHERE track_id=%s", (track_id,)
    ).fetchone()
    assert (
        pg_admin.execute(
            "SELECT 1 FROM okf_purge_admissions WHERE track_id=%s", (track_id,)
        ).fetchone()
        is None
    )
    assert (
        pg_admin.execute(
            "SELECT 1 FROM okf_purge_receipts WHERE track_id=%s", (track_id,)
        ).fetchone()
        is None
    )


def test_store_hold_after_tenant_parent_admission_reports_inflight_and_keeps_receipt(
    service, app_conn_factory, admin_conn_factory, pg_admin
):
    track_id, doc_id, parent = _governance_queue(service, app_conn_factory)
    held_responses, effects = [], []

    def synthetic_delete(job):
        held_responses.append(_hold(service))
        effects.append(job["doc_id"])

    with admin_conn_factory() as conn:
        result = drain_purge_jobs(conn, purge=synthetic_delete, worker_id="tenant-parent-effect")
    assert result.purged == 1 and effects == [doc_id]
    held = held_responses[0]
    assert held["holdAppliesTo"] == "not_yet_admitted"
    assert held["inFlightEffectCount"] == 1
    assert held["inFlightEffects"][0]["resourceRef"] == doc_id
    # Keep physical provenance truthful even when the parent scope is broader.
    assert held["inFlightEffects"][0]["storeId"] is None
    assert (
        pg_admin.execute("SELECT 1 FROM okf_ingest_jobs WHERE track_id=%s", (track_id,)).fetchone()
        is None
    )
    assert pg_admin.execute(
        "SELECT 1 FROM okf_purge_receipts WHERE track_id=%s", (track_id,)
    ).fetchone()
    # The later hold must not discard a completed, previously admitted effect.
    observed = service.execute_purge(_identity(), parent["requestId"])
    by_kind = {item["resourceKind"]: item for item in observed["items"]}
    assert by_kind["knowledge_index"]["status"] == "completed"
    assert by_kind["knowledge_derived"]["status"] == "completed"


def test_store_b_parent_remains_disjoint_from_store_a_hold(
    service, app_conn_factory, admin_conn_factory, pg_admin
):
    store_b = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'store B')",
        (store_b, DB_TENANT_A),
    )
    _, doc_id, _ = _governance_queue(service, app_conn_factory, parent_store=store_b)
    held = _hold(service)
    effects, observed_hold_counts = [], []

    def synthetic_delete(job):
        observed_hold_counts.append(
            service.get_purge(_identity(), held["requestId"])["inFlightEffectCount"]
        )
        effects.append(job["doc_id"])

    with admin_conn_factory() as conn:
        result = drain_purge_jobs(conn, purge=synthetic_delete, worker_id="store-b-effect")
    assert result.purged == 1 and effects == [doc_id]
    assert observed_hold_counts == [0]


def test_direct_unscoped_document_retains_existing_non_governance_rule(
    service, app_conn_factory, admin_conn_factory, pg_admin
):
    queue, track_id, doc_id = _enqueue(app_conn_factory)
    queue.delete(doc_id, GucTenantScope(DB_TENANT_A))
    row = pg_admin.execute(
        "SELECT governance_purge_request_id FROM okf_ingest_jobs WHERE track_id=%s", (track_id,)
    ).fetchone()
    assert row["governance_purge_request_id"] is None
    held = _hold(service)
    effects, observed_hold_counts = [], []

    def synthetic_delete(job):
        observed_hold_counts.append(
            service.get_purge(_identity(), held["requestId"])["inFlightEffectCount"]
        )
        effects.append(job["doc_id"])

    with admin_conn_factory() as conn:
        result = drain_purge_jobs(conn, purge=synthetic_delete, worker_id="direct-document")
    assert result.purged == 1 and effects == [doc_id]
    assert observed_hold_counts == [0]
