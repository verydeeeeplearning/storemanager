"""Hold ordering follows durable effect admission, not a later receipt check."""

from uuid import uuid4

import pytest
from src.domain.value_objects.knowledge import DocumentRef
from src.infrastructure.okf import ingest_processor
from src.infrastructure.okf.ingest_queue import PostgresKnowledgeIngestion
from src.infrastructure.okf.ingest_worker import drain_purge_jobs
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_governance_lifecycle_pg import _identity
from test.integration.test_governance_purge_effects_pg import service as service

pytestmark = pytest.mark.integration


def _queue(factory, doc, tenant=DB_TENANT_A, store=DB_STORE_A):
    queue = PostgresKnowledgeIngestion(factory)
    track = queue.enqueue(
        DocumentRef(
            tenant_id=tenant,
            store_id=store,
            scope="tenant",
            doc_id=doc,
            storage_key=f"synthetic/{doc}.pdf",
            content_type="application/pdf",
            content_hash=doc,
            source_type="manual",
            trust_level="tenant_admin",
            review_status="approved",
            sensitivity="internal",
        ),
        idempotency_key=doc,
    )
    queue.delete(doc, GucTenantScope(tenant))
    return track


def _hold(service):
    return service.plan_purge(
        _identity(),
        scope_kind="store",
        store_id=DB_STORE_A,
        legal_hold_state="held",
        legal_hold_ref="legal://synthetic-hold",
        resource_kinds=["knowledge_index"],
        authority_ref="legal://synthetic-request",
    )


def test_hold_after_admission_reports_inflight_and_does_not_discard_actual_receipt(
    service, app_conn_factory, admin_conn_factory, pg_admin
):
    track = _queue(app_conn_factory, "admitted-document")
    effects, holds = [], []

    def delete_external(job):
        holds.append(_hold(service))
        effects.append(job["doc_id"])  # Synthetic external effect boundary only.

    with admin_conn_factory() as conn:
        result = drain_purge_jobs(conn, purge=delete_external, worker_id="worker-admitted")
    assert effects == ["admitted-document"] and result.purged == 1
    assert len(holds[0]["inFlightEffects"]) == 1
    assert holds[0]["holdAppliesTo"] == "not_yet_admitted"
    assert (
        pg_admin.execute("SELECT 1 FROM okf_ingest_jobs WHERE track_id=%s", (track,)).fetchone()
        is None
    )
    assert pg_admin.execute(
        "SELECT 1 FROM okf_purge_receipts WHERE track_id=%s", (track,)
    ).fetchone()


def test_hold_between_lease_claim_and_admission_prevents_effect(
    service, app_conn_factory, admin_conn_factory, pg_admin
):
    track = _queue(app_conn_factory, "reserved-document")
    with admin_conn_factory() as conn:
        job = ingest_processor.claim_pending_purge_job(conn, "reserved-worker")
        held = _hold(service)
        with pytest.raises(ingest_processor.PurgeAdmissionBlocked):
            ingest_processor.admit_purge_job(conn, job, worker_id="reserved-worker")
    assert held["inFlightEffects"] == []
    assert pg_admin.execute("SELECT 1 FROM okf_ingest_jobs WHERE track_id=%s", (track,)).fetchone()
    assert (
        pg_admin.execute("SELECT 1 FROM okf_purge_receipts WHERE track_id=%s", (track,)).fetchone()
        is None
    )


def test_expired_admission_remains_inflight_and_hold_blocks_new_attempt(
    service, app_conn_factory, admin_conn_factory, pg_admin
):
    track = _queue(app_conn_factory, "expired-admission")
    with admin_conn_factory() as conn:
        job = ingest_processor.claim_pending_purge_job(conn, "expired-worker")
        admission = ingest_processor.admit_purge_job(conn, job, worker_id="expired-worker")
    pg_admin.execute(
        "UPDATE okf_ingest_jobs SET lease_expires_at=now()-interval '1 second' WHERE track_id=%s",
        (track,),
    )
    held = _hold(service)
    assert held["inFlightEffects"][0]["admissionId"] == admission
    with admin_conn_factory() as conn:
        result = drain_purge_jobs(
            conn, purge=lambda _: pytest.fail("hold allowed new effect"), worker_id="later-worker"
        )
    assert result.claimed == 0


def test_hold_in_one_store_does_not_block_other_store_or_tenant(
    service, app_conn_factory, admin_conn_factory, pg_admin
):
    other_store = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'same tenant other store')",
        (other_store, DB_TENANT_A),
    )
    _queue(app_conn_factory, "held-scope")
    _queue(app_conn_factory, "other-store", store=other_store)
    _queue(app_conn_factory, "other-tenant", tenant=DB_TENANT_B, store=DB_STORE_B)
    held = _hold(service)
    assert held["inFlightEffects"] == []
    effects = []
    with admin_conn_factory() as conn:
        result = drain_purge_jobs(
            conn, purge=lambda job: effects.append(job["doc_id"]), worker_id="other-scopes"
        )
    assert result.purged == 2 and set(effects) == {"other-store", "other-tenant"}


def test_late_completed_attempt_records_receipt_without_deleting_new_owner_job(
    service, app_conn_factory, admin_conn_factory, pg_admin
):
    track = _queue(app_conn_factory, "two-attempts")
    with admin_conn_factory() as conn:
        first = ingest_processor.claim_pending_purge_job(conn, "worker-first")
        first_id = ingest_processor.admit_purge_job(conn, first, worker_id="worker-first")
    pg_admin.execute(
        "UPDATE okf_ingest_jobs SET lease_expires_at=now()-interval '1 second' WHERE track_id=%s",
        (track,),
    )
    with admin_conn_factory() as conn:
        second = ingest_processor.claim_pending_purge_job(conn, "worker-second")
        second_id = ingest_processor.admit_purge_job(conn, second, worker_id="worker-second")
        ingest_processor.finish_purge(conn, track, admission_id=first_id)
    row = pg_admin.execute(
        "SELECT purge_admission_id FROM okf_ingest_jobs WHERE track_id=%s", (track,)
    ).fetchone()
    assert str(row["purge_admission_id"]) == second_id
    held = _hold(service)
    assert [i["admissionId"] for i in held["inFlightEffects"]] == [second_id]
