"""GOV-03 verifies deletion effects, not caller-supplied success labels."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.governance.store import (
    GovernanceExecutionUnavailable,
    PostgresGovernanceService,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_governance_lifecycle_pg import _identity, _member
from test.integration.test_manager_agent_followups_pg import ask_owner
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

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


# ── Manager records (PLAN_68 R68-16) ─────────────────────────────────────────────────────

_CONVERSATION_TABLES = (
    "agent_message_processing",
    "agent_conversation_commands",
    "agent_conversation_messages",
    "agent_conversation_contents",
    "agent_conversation_stores",
    "agent_conversations",
)


def _manager_plan(service, identity, kinds, *, scope="store", store=DB_STORE_A):
    return service.plan_purge(
        identity,
        scope_kind=scope,
        store_id=store if scope == "store" else None,
        legal_hold_state="clear",
        legal_hold_ref="review://hold-clear-1",
        resource_kinds=kinds,
        authority_ref="contract://purge-1",
    )


def _manager_run(service, identity, plan):
    service.approve_purge(
        identity,
        plan["requestId"],
        manifest_digest=plan["manifestDigest"],
        approval_ref="approval://reviewed-exact-manifest",
    )
    return service.execute_purge(identity, plan["requestId"])


def _by_ref(result):
    return {item["resourceRef"]: item for item in result["items"]}


def _conversation_rows(pg_admin, conversation_id):
    return sum(
        pg_admin.execute(
            f"SELECT count(*) AS n FROM {table} WHERE conversation_id=%s", (conversation_id,)
        ).fetchone()["n"]
        for table in _CONVERSATION_TABLES
    )


def _insert_conversation(conn, conversation_id, owner, stores):
    conn.execute(
        "INSERT INTO agent_conversations(tenant_id,conversation_id,owner_actor_id,scope_count,"
        "version,last_sequence,status,created_at,updated_at,expires_at,retention_policy_ref) "
        "VALUES (%s,%s,%s,%s,1,0,'active',now(),now(),now()+interval '1 hour','retention:test')",
        (DB_TENANT_A, conversation_id, owner, len(stores)),
    )
    for store in stores:
        conn.execute(
            "INSERT INTO agent_conversation_stores(tenant_id,conversation_id,store_id) "
            "VALUES (%s,%s,%s)",
            (DB_TENANT_A, conversation_id, store),
        )


def test_unprocessed_private_conversations_are_deleted_and_cannot_be_restored(
    service, pg_admin, app_conn_factory
):
    from test.integration.governance_manager_data import seed_manager_records

    records = seed_manager_records(pg_admin, app_conn_factory)
    identity = records.identity()
    plan = _manager_plan(service, identity, ["manager_conversation"])
    # The purge sees every private conversation of this store, not only the requester's own,
    # and never a multi-store conversation, another store or another tenant.
    assert set(_by_ref(plan)) == {records.conversation_a, records.conversation_other_owner_a}
    result = _manager_run(service, identity, plan)
    assert result["counts"]["completed"] == 2 and result["counts"]["held"] == 0
    for gone in (records.conversation_a, records.conversation_other_owner_a):
        assert _conversation_rows(pg_admin, gone) == 0
    for kept in (records.conversation_a2, records.conversation_multi, records.conversation_foreign):
        assert _conversation_rows(pg_admin, kept) > 0
    effects = pg_admin.execute(
        "SELECT verifier,outcome FROM governance_purge_effects WHERE request_id=%s",
        (plan["requestId"],),
    ).fetchall()
    assert {(row["verifier"], row["outcome"]) for row in effects} == {
        ("postgres_delete", "completed")
    }
    tombstones = pg_admin.execute(
        "SELECT count(*) AS n FROM governance_purge_tombstones "
        "WHERE resource_kind='manager_conversation'"
    ).fetchone()["n"]
    assert tombstones == 2
    with pytest.raises(psycopg.errors.RestrictViolation, match="previously purged"):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, records.owner, "owner").apply(conn)
            _insert_conversation(conn, records.conversation_a, records.owner, [DB_STORE_A])
    assert service.reconcile_purge(identity, plan["requestId"])["status"] == "completed"


def test_restored_conversation_stays_hidden_until_reconciliation_deletes_it_again(
    service, pg_admin, app_conn_factory
):
    from test.integration.governance_manager_data import seed_manager_records

    records = seed_manager_records(pg_admin, app_conn_factory)
    identity = records.identity()
    plan = _manager_plan(service, identity, ["manager_conversation"])
    _manager_run(service, identity, plan)
    # A data-only restore bypasses insert triggers.
    pg_admin.execute(
        "ALTER TABLE agent_conversations DISABLE TRIGGER purged_resource_restore_fence"
    )
    try:
        with pg_admin.transaction():
            _insert_conversation(pg_admin, records.conversation_a, records.owner, [DB_STORE_A])
    finally:
        pg_admin.execute(
            "ALTER TABLE agent_conversations ENABLE TRIGGER purged_resource_restore_fence"
        )
    assert pg_admin.execute(
        "SELECT 1 FROM agent_conversations WHERE conversation_id=%s", (records.conversation_a,)
    ).fetchone()
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, records.owner, "owner").apply(conn)
        hidden = conn.execute(
            "SELECT 1 FROM agent_conversations WHERE conversation_id=%s", (records.conversation_a,)
        ).fetchone()
        assert hidden is None
    assert service.reconcile_purge(identity, plan["requestId"])["counts"]["pending"] == 1
    service.execute_purge(identity, plan["requestId"])
    assert _conversation_rows(pg_admin, records.conversation_a) == 0
    assert service.reconcile_purge(identity, plan["requestId"])["status"] == "completed"


def test_tenant_scope_purge_covers_multi_store_conversations_but_not_other_tenants(
    service, pg_admin, app_conn_factory
):
    from test.integration.governance_manager_data import seed_manager_records

    records = seed_manager_records(pg_admin, app_conn_factory)
    identity = records.identity(store=None)
    plan = _manager_plan(service, identity, ["manager_conversation"], scope="tenant")
    assert set(_by_ref(plan)) == {
        records.conversation_a,
        records.conversation_a2,
        records.conversation_multi,
        records.conversation_other_owner_a,
    }
    result = _manager_run(service, identity, plan)
    assert result["counts"]["completed"] == 4
    assert _conversation_rows(pg_admin, records.conversation_foreign) > 0


def test_manager_memory_and_workspace_are_deleted_per_store_and_cannot_be_restored(
    service, pg_admin, app_conn_factory
):
    from test.integration.governance_manager_data import STORE_A2, seed_manager_records

    records = seed_manager_records(pg_admin, app_conn_factory)
    identity = records.identity()
    before = pg_admin.execute(
        "SELECT namespace,key FROM agent_store WHERE tenant_id=%s AND namespace[2]=%s",
        (DB_TENANT_A, DB_STORE_A),
    ).fetchall()
    # Two memories and their two idempotency receipts, plus one workspace document.
    assert len(before) == 5
    plan = _manager_plan(service, identity, ["manager_memory", "agent_workspace"])
    refs = set(_by_ref(plan))
    assert f"agent_store/manager_memory/{DB_STORE_A}/{records.memory_a}" in refs
    assert f"agent_store/store/{DB_STORE_A}/profile.json" in refs
    assert len([ref for ref in refs if ref.startswith("pending_writes/")]) == 1
    result = _manager_run(service, identity, plan)
    assert result["counts"]["completed"] == len(refs) and result["counts"]["held"] == 0
    remaining = pg_admin.execute(
        "SELECT count(*) AS n FROM agent_store WHERE tenant_id=%s AND namespace[2]=%s",
        (DB_TENANT_A, DB_STORE_A),
    ).fetchone()["n"]
    assert remaining == 0
    proposals = pg_admin.execute(
        "SELECT count(*) AS n FROM pending_writes WHERE target='manager_memory' AND store_id=%s",
        (DB_STORE_A,),
    ).fetchone()["n"]
    assert proposals == 0
    # Another store and another tenant keep theirs.
    for kept in (STORE_A2, DB_STORE_B):
        assert (
            pg_admin.execute(
                "SELECT count(*) AS n FROM agent_store WHERE namespace[2]=%s", (kept,)
            ).fetchone()["n"]
            > 0
        )
    with pytest.raises(psycopg.errors.RestrictViolation, match="previously purged"):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A).apply(conn)
            conn.execute(
                "INSERT INTO agent_store(tenant_id,namespace,key,value) VALUES (%s,%s,%s,%s)",
                (
                    DB_TENANT_A,
                    ["manager_memory", DB_STORE_A],
                    records.memory_a,
                    Jsonb({"text": "restored"}),
                ),
            )
    assert service.reconcile_purge(identity, plan["requestId"])["status"] == "completed"


def test_restored_memory_stays_hidden_until_reconciliation_deletes_it_again(
    service, pg_admin, app_conn_factory
):
    from test.integration.governance_manager_data import seed_manager_records

    records = seed_manager_records(pg_admin, app_conn_factory)
    identity = records.identity()
    plan = _manager_plan(service, identity, ["manager_memory"])
    _manager_run(service, identity, plan)
    pg_admin.execute("ALTER TABLE agent_store DISABLE TRIGGER purged_resource_restore_fence")
    try:
        pg_admin.execute(
            "INSERT INTO agent_store(tenant_id,namespace,key,value) VALUES (%s,%s,%s,%s)",
            (DB_TENANT_A, ["manager_memory", DB_STORE_A], records.memory_a, Jsonb({"text": "x"})),
        )
    finally:
        pg_admin.execute("ALTER TABLE agent_store ENABLE TRIGGER purged_resource_restore_fence")
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        hidden = conn.execute(
            "SELECT 1 FROM agent_store WHERE key=%s", (records.memory_a,)
        ).fetchone()
        assert hidden is None
    assert service.reconcile_purge(identity, plan["requestId"])["counts"]["pending"] == 1
    service.execute_purge(identity, plan["requestId"])
    assert not pg_admin.execute(
        "SELECT 1 FROM agent_store WHERE key=%s", (records.memory_a,)
    ).fetchone()
    assert service.reconcile_purge(identity, plan["requestId"])["status"] == "completed"


def test_native_case_records_split_into_deleted_notes_and_held_ledgers(
    followup_env, service, pg_admin
):
    from src.application.use_cases.product_actions import ProductIdentity

    value = followup_env
    ask_owner(value)
    from src.infrastructure.persistence.manager_agent_case_notes import (
        PostgresManagerAgentCaseNotes,
    )

    access = value["env"]["access"]
    note_id = value["tools"].terminal_receipt(value["context"]).result_ref.rsplit(":", 1)[-1]
    pg_admin.execute(
        "UPDATE graph_runs SET status='cancelled' WHERE run_id=%s",
        (value["context"].identity.run_id,),
    )
    PostgresManagerAgentCaseNotes(value["env"]["app"]).reply(
        note_id,
        access,
        store_id=value["context"].identity.store_id,
        body="기존 기준을 적용해 주세요.",
        idempotency_key="purge-question-answer",
    )
    access, store = value["env"]["access"], value["context"].identity.store_id
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, store)
    kinds = [
        "manager_conversation",
        "manager_case_note",
        "manager_operational_output",
        "manager_case",
        "manager_intent",
    ]
    receipts_before = pg_admin.execute(
        "SELECT count(*) AS n FROM agent_manager_case_tool_receipts WHERE store_id=%s", (store,)
    ).fetchone()["n"]
    cases_before = pg_admin.execute(
        "SELECT count(*) AS n FROM manager_cases WHERE store_id=%s", (store,)
    ).fetchone()["n"]
    assert receipts_before > 0 and cases_before > 0
    # The worker is done with the message (access-revoked retirement is a real terminal path);
    # its derived records remain and must keep the conversation under retention review.
    pg_admin.execute(
        "UPDATE agent_message_processing SET status='failed',error_code='retention_expired',"
        "claim_generation=claim_generation+1,lease_owner=NULL,lease_until=NULL "
        "WHERE status='processing'"
    )
    plan = _manager_plan(service, identity, kinds, store=store)
    result = _manager_run(service, identity, plan)
    by_kind: dict[str, list[dict]] = {}
    for item in result["items"]:
        by_kind.setdefault(item["resourceKind"], []).append(item)
    # The private question is erased; the tool receipt (audit ledger) that recorded it is not.
    assert [i["status"] for i in by_kind["manager_case_note"]] == ["completed", "completed"]
    assert (
        pg_admin.execute("SELECT count(*) n FROM agent_manager_question_replies").fetchone()["n"]
        == 0
    )
    notes = pg_admin.execute("SELECT count(*) AS n FROM agent_manager_case_notes").fetchone()["n"]
    assert notes == 0
    receipts = pg_admin.execute(
        "SELECT count(*) AS n FROM agent_manager_case_tool_receipts WHERE store_id=%s", (store,)
    ).fetchone()["n"]
    assert receipts == receipts_before
    # No output exists, and an empty kind is verified as absent rather than assumed.
    assert [i["status"] for i in by_kind["manager_operational_output"]] == ["completed"]
    # Cases, accepted work and the processed conversation are held, never silently deleted.
    for kind in ("manager_case", "manager_intent", "manager_conversation"):
        assert by_kind[kind] and {i["status"] for i in by_kind[kind]} == {"held"}, kind
    cases = pg_admin.execute(
        "SELECT count(*) AS n FROM manager_cases WHERE store_id=%s", (store,)
    ).fetchone()["n"]
    assert cases == cases_before
    held = pg_admin.execute(
        "SELECT evidence FROM governance_purge_effects WHERE request_id=%s AND outcome='held'",
        (plan["requestId"],),
    ).fetchall()
    conversation_hold = next(
        row["evidence"]
        for row in held
        if row["evidence"]["reason"] == "derived_manager_records_retained"
    )
    assert conversation_hold["tables"]
    report = service.reconcile_purge(identity, plan["requestId"])
    assert report["status"] == "partial" and report["counts"]["held"] >= 3


def test_conversation_with_a_live_processing_lease_is_not_deleted(env, service, pg_admin):
    from src.application.use_cases.product_actions import ProductIdentity

    from test.integration.test_manager_message_processing_pg import claim

    claim(env)
    access = env["access"]
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, DB_STORE_A)
    plan = _manager_plan(service, identity, ["manager_conversation"])
    result = _manager_run(service, identity, plan)
    assert result["counts"]["pending"] == 1 and result["counts"]["completed"] == 0
    assert _conversation_rows(pg_admin, env["conversation"].conversation_id) > 0
    assert service.reconcile_purge(identity, plan["requestId"])["status"] == "partial"


@pytest.mark.security
def test_private_question_reply_restore_is_blocked_and_forced_restore_stays_hidden(
    followup_env, service, pg_admin, app_conn_factory
):
    from psycopg import sql
    from src.application.use_cases.product_actions import ProductIdentity

    from test.integration.test_manager_question_reply_pg import answer, question

    notes, case, note_id = question(followup_env)
    access = followup_env["env"]["access"]
    answer(notes, case, note_id, access)
    saved = pg_admin.execute(
        "SELECT * FROM agent_manager_question_replies WHERE note_id=%s", (note_id,)
    ).fetchone()
    columns = list(saved)
    insert = sql.SQL("INSERT INTO agent_manager_question_replies ({}) VALUES ({})").format(
        sql.SQL(",").join(map(sql.Identifier, columns)),
        sql.SQL(",").join(sql.Placeholder() for _ in columns),
    )
    values = tuple(saved[name] for name in columns)
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
        assert conn.execute(
            "SELECT 1 FROM agent_manager_question_replies WHERE note_id=%s", (note_id,)
        ).fetchone()
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, case.store_id)
    plan = _manager_plan(service, identity, ["manager_case_note"], store=case.store_id)
    result = _manager_run(service, identity, plan)
    assert result["counts"]["completed"] == 2
    # Isolate the restoration fence from the separate current-question binding guard.
    pg_admin.execute(
        "ALTER TABLE agent_manager_question_replies DISABLE TRIGGER manager_question_reply_binding"
    )
    try:
        with pytest.raises(psycopg.errors.RestrictViolation, match="previously purged"):
            pg_admin.execute(insert, values)
    finally:
        pg_admin.execute(
            "ALTER TABLE agent_manager_question_replies "
            "ENABLE TRIGGER manager_question_reply_binding"
        )
    # A privileged backup restore can bypass triggers; its row must remain unreadable to app.
    pg_admin.execute("ALTER TABLE agent_manager_question_replies DISABLE TRIGGER ALL")
    try:
        pg_admin.execute(insert, values)
    finally:
        pg_admin.execute("ALTER TABLE agent_manager_question_replies ENABLE TRIGGER ALL")
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
        assert (
            conn.execute(
                "SELECT 1 FROM agent_manager_question_replies WHERE note_id=%s", (note_id,)
            ).fetchone()
            is None
        )
    assert service.reconcile_purge(identity, plan["requestId"])["counts"]["pending"] == 1
    service.execute_purge(identity, plan["requestId"])
    assert not pg_admin.execute(
        "SELECT 1 FROM agent_manager_question_replies WHERE note_id=%s", (note_id,)
    ).fetchone()
