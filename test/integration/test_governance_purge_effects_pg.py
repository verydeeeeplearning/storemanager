"""GOV-03 verifies deletion effects, not caller-supplied success labels."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.governance.store import (
    GovernanceExecutionUnavailable,
    PostgresGovernanceService,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_governance_lifecycle_pg import _identity, _member

pytestmark = pytest.mark.integration


@pytest.fixture
def service(seed_tenants, pg_admin, app_conn_factory, admin_conn_factory):
    _member(pg_admin, DB_TENANT_A, "gov-owner", "owner", None)
    return PostgresGovernanceService(app_conn_factory, admin_conn_factory)


def _plan(service, kinds=None, hold="clear"):
    return service.plan_purge(
        _identity(),
        scope_kind="store",
        store_id=DB_STORE_A,
        legal_hold_state=hold,
        legal_hold_ref="review://hold-clear-1",
        resource_kinds=kinds or ["sales"],
        authority_ref="contract://purge-1",
    )


def _approve(service, plan):
    return service.approve_purge(
        _identity(),
        plan["requestId"],
        manifest_digest=plan["manifestDigest"],
        approval_ref="approval://reviewed-exact-manifest",
    )


def test_client_cannot_claim_success_and_unapproved_execution_writes_nothing(service, pg_admin):
    plan = _plan(service)
    with pytest.raises(InvalidValue, match="server"):
        service.record_purge_outcome(
            _identity(), plan["requestId"], plan["items"][0]["itemId"], status="completed"
        )
    with pytest.raises(IllegalTransition, match="approved"):
        service.execute_purge(_identity(), plan["requestId"])
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM sales WHERE tenant_id=%s", (DB_TENANT_A,)
        ).fetchone()["n"]
        == 1
    )
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM governance_purge_tombstones").fetchone()["n"]
        == 0
    )


def test_missing_service_connection_fails_before_any_effect(service, app_conn_factory, pg_admin):
    plan = _plan(service)
    _approve(service, plan)
    unconfigured = PostgresGovernanceService(app_conn_factory)
    with pytest.raises(GovernanceExecutionUnavailable):
        unconfigured.execute_purge(_identity(), plan["requestId"])
    assert pg_admin.execute("SELECT 1 FROM sales WHERE tenant_id=%s", (DB_TENANT_A,)).fetchone()
    assert unconfigured.get_purge(_identity(), plan["requestId"])["effects"] == []


def test_approved_execution_deletes_only_manifest_rows_and_restore_hits_precise_fence(
    service, pg_admin, app_conn_factory
):
    plan = _plan(service, ["sales", "trace", "backup", "runtime_run"])
    sales = next(item for item in plan["items"] if item["resourceKind"] == "sales")
    _approve(service, plan)
    fresh_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO sales(id,tenant_id,store_id,amount) VALUES (%s,%s,%s,44)",
        (fresh_id, DB_TENANT_A, DB_STORE_A),
    )
    result = service.execute_purge(_identity(), plan["requestId"])
    assert (
        pg_admin.execute("SELECT 1 FROM sales WHERE id=%s", (sales["resourceRef"],)).fetchone()
        is None
    )
    assert pg_admin.execute("SELECT 1 FROM sales WHERE id=%s", (fresh_id,)).fetchone() is not None
    assert (
        pg_admin.execute(
            "SELECT 1 FROM sales WHERE tenant_id=%s AND store_id=%s", (DB_TENANT_B, DB_STORE_B)
        ).fetchone()
        is not None
    )
    assert next(i for i in result["items"] if i["resourceKind"] == "trace")["status"] == "pending"
    assert result["counts"]["pending"] >= 2
    again = service.execute_purge(_identity(), plan["requestId"])
    assert again["counts"] == result["counts"]
    with pytest.raises(psycopg.errors.RestrictViolation, match="previously purged") as exc:
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A).apply(conn)
            conn.execute(
                "INSERT INTO sales(id,tenant_id,store_id,amount) VALUES (%s,%s,%s,30)",
                (sales["resourceRef"], DB_TENANT_A, DB_STORE_A),
            )
    assert exc.value.sqlstate == "23001"
    assert (
        pg_admin.execute("SELECT 1 FROM sales WHERE id=%s", (sales["resourceRef"],)).fetchone()
        is None
    )
    report = service.reconcile_purge(_identity(), plan["requestId"])
    assert report["status"] == "partial"
    assert (
        sum(report["counts"][k] for k in ("completed", "held", "failed", "pending"))
        == report["counts"]["total"]
    )


def test_hold_and_operator_membership_checked_before_deletion(service, pg_admin):
    plan = _plan(service, hold="held")
    with pytest.raises(IllegalTransition, match="hold"):
        _approve(service, plan)
    plan = _plan(service)
    _approve(service, plan)
    pg_admin.execute("UPDATE tenant_memberships SET status='ended' WHERE user_id='gov-owner'")
    with pytest.raises(PermissionDenied):
        service.execute_purge(_identity(), plan["requestId"])


def test_new_overlapping_legal_hold_stops_already_approved_purge(service, pg_admin):
    plan = _plan(service)
    _approve(service, plan)
    _plan(service, hold="held")
    result = service.execute_purge(_identity(), plan["requestId"])
    assert result["counts"]["held"] == 1
    assert pg_admin.execute("SELECT 1 FROM sales WHERE tenant_id=%s", (DB_TENANT_A,)).fetchone()
    with pytest.raises(psycopg.errors.RestrictViolation, match="immutable"):
        pg_admin.execute(
            "UPDATE governance_purge_items SET resource_ref=%s WHERE request_id=%s",
            (str(uuid4()), plan["requestId"]),
        )


def test_offboarding_allows_existing_reconciliation_but_blocks_new_dispatch(service, pg_admin):
    run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status) "
        "VALUES (%s,%s,%s,'MON-01','running')",
        (run_id, DB_TENANT_A, DB_STORE_A),
    )
    now = datetime.now(UTC)
    plan = service.request_store_offboarding(
        _identity(),
        store_id=DB_STORE_A,
        effective_at=now - timedelta(seconds=1),
        return_cutoff_at=now - timedelta(seconds=2),
        return_kinds=["sales"],
        authority_ref="contract://end",
    )
    # Merely requesting offboarding does not apply an unapproved cutoff.
    pg_admin.execute("UPDATE graph_runs SET status='dispatching' WHERE run_id=%s", (run_id,))
    service.approve_store_offboarding(_identity(), plan["requestId"])
    service.activate_store_offboarding(_identity(), plan["requestId"])
    pg_admin.execute("UPDATE graph_runs SET status='cancelling' WHERE run_id=%s", (run_id,))
    pg_admin.execute("UPDATE graph_runs SET status='cancelled' WHERE run_id=%s", (run_id,))
    with pytest.raises(psycopg.errors.RestrictViolation, match="offboarding"):
        pg_admin.execute("UPDATE graph_runs SET status='dispatching' WHERE run_id=%s", (run_id,))


def test_failed_delete_rolls_back_effect_and_retry_verifies_absence(service, pg_admin):
    plan = _plan(service)
    _approve(service, plan)
    pg_admin.execute(
        "CREATE FUNCTION public.test_purge_failure() RETURNS trigger LANGUAGE plpgsql AS $$ "
        "BEGIN RAISE EXCEPTION 'failure' USING ERRCODE='40001'; END $$"
    )
    pg_admin.execute(
        "CREATE TRIGGER test_purge_failure BEFORE DELETE ON sales "
        "FOR EACH ROW EXECUTE FUNCTION public.test_purge_failure()"
    )
    try:
        failed = service.execute_purge(_identity(), plan["requestId"])
        assert failed["counts"]["failed"] == 1
        assert pg_admin.execute("SELECT 1 FROM sales WHERE tenant_id=%s", (DB_TENANT_A,)).fetchone()
        assert pg_admin.execute("SELECT 1 FROM governance_purge_tombstones").fetchone() is None
    finally:
        pg_admin.execute("DROP TRIGGER test_purge_failure ON sales")
        pg_admin.execute("DROP FUNCTION public.test_purge_failure()")
    service.reconcile_purge(_identity(), plan["requestId"])
    service.retry_purge(_identity(), plan["requestId"])
    assert service.execute_purge(_identity(), plan["requestId"])["counts"]["completed"] == 1
    report = service.reconcile_purge(_identity(), plan["requestId"])
    assert report["status"] == "completed"
    rows = pg_admin.execute(
        "SELECT outcome FROM governance_purge_effects ORDER BY attempt_no"
    ).fetchall()
    assert [r["outcome"] for r in rows] == ["failed", "completed"]


def test_restored_source_stays_hidden_until_privileged_reconciliation_and_redelete(
    service, pg_admin, app_conn_factory
):
    plan = _plan(service)
    ref = plan["items"][0]["resourceRef"]
    _approve(service, plan)
    service.execute_purge(_identity(), plan["requestId"])
    pg_admin.execute("ALTER TABLE sales DISABLE TRIGGER purged_resource_restore_fence")
    try:
        pg_admin.execute(
            "INSERT INTO sales(id,tenant_id,store_id,amount) VALUES (%s,%s,%s,30)",
            (ref, DB_TENANT_A, DB_STORE_A),
        )
    finally:
        pg_admin.execute("ALTER TABLE sales ENABLE TRIGGER purged_resource_restore_fence")
    assert pg_admin.execute("SELECT 1 FROM sales WHERE id=%s", (ref,)).fetchone()
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        assert conn.execute("SELECT 1 FROM sales WHERE id=%s", (ref,)).fetchone() is None
    report = service.reconcile_purge(_identity(), plan["requestId"])
    assert report["counts"]["pending"] == 1
    service.execute_purge(_identity(), plan["requestId"])
    assert pg_admin.execute("SELECT 1 FROM sales WHERE id=%s", (ref,)).fetchone() is None
    assert service.reconcile_purge(_identity(), plan["requestId"])["status"] == "completed"


def test_okf_queue_worker_receipt_and_original_object_remain_distinct(
    service, pg_admin, app_conn_factory, admin_conn_factory
):
    from src.domain.value_objects.knowledge import DocumentRef
    from src.infrastructure.okf.ingest_queue import PostgresKnowledgeIngestion
    from src.infrastructure.okf.ingest_worker import drain_purge_jobs

    queue = PostgresKnowledgeIngestion(app_conn_factory)
    document = DocumentRef(
        tenant_id=DB_TENANT_A,
        store_id=DB_STORE_A,
        scope="tenant",
        doc_id="gov-doc",
        storage_key="synthetic/gov-doc.pdf",
        content_type="application/pdf",
        content_hash="gov-doc",
        source_type="manual",
        trust_level="tenant_admin",
        review_status="approved",
        sensitivity="internal",
    )
    track = queue.enqueue(document, idempotency_key="gov-doc")
    plan = _plan(service, ["knowledge_original", "knowledge_derived", "knowledge_index"])
    _approve(service, plan)
    queued = service.execute_purge(_identity(), plan["requestId"])
    assert queued["counts"]["pending"] == 3
    assert (
        pg_admin.execute(
            "SELECT status FROM okf_ingest_jobs WHERE track_id=%s", (track,)
        ).fetchone()["status"]
        == "purge_pending"
    )
    # An API DB role cannot manufacture the worker's receipt.
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A).apply(conn)
            conn.execute(
                "INSERT INTO okf_purge_receipts(track_id,tenant_id,doc_id,workspace) "
                "VALUES (%s,%s,'gov-doc','fake')",
                (track, DB_TENANT_A),
            )
    # The injected handler is a boundary test, not evidence of live KP deletion.
    seen = []
    with admin_conn_factory() as conn:
        drained = drain_purge_jobs(
            conn, purge=lambda job: seen.append(job["doc_id"]), worker_id="gov-test"
        )
    assert seen == ["gov-doc"] and drained.purged == 1
    assert (
        pg_admin.execute("SELECT 1 FROM okf_ingest_jobs WHERE track_id=%s", (track,)).fetchone()
        is None
    )
    done = service.execute_purge(_identity(), plan["requestId"])
    by_kind = {item["resourceKind"]: item for item in done["items"]}
    assert by_kind["knowledge_index"]["status"] == "completed"
    assert by_kind["knowledge_derived"]["status"] == "completed"
    assert by_kind["knowledge_original"]["status"] == "pending"
    with pytest.raises(psycopg.errors.RestrictViolation, match="previously purged"):
        queue.enqueue(document, idempotency_key="gov-doc-restored")
