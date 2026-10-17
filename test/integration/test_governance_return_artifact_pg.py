"""Return artifacts contain scoped data; a caller-supplied URI is not export evidence."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.governance.store import GovernanceConflict

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_governance_lifecycle_pg import _identity
from test.integration.test_governance_lifecycle_pg import governance as governance
from test.integration.test_manager_agent_followups_pg import ask_owner
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def request(governance, *, store=DB_STORE_A, identity=None, cutoff=None, kinds=("sales",)):
    cutoff = cutoff or datetime.now(UTC) - timedelta(seconds=1)
    return governance.request_store_offboarding(
        identity or _identity(),
        store_id=store,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=kinds,
        authority_ref="synthetic://return-contract",
    )


def effective(governance, item):
    governance.approve_store_offboarding(_identity(), item["requestId"])
    governance.activate_store_offboarding(_identity(), item["requestId"])


def test_arbitrary_artifact_reference_cannot_claim_a_completed_export(governance):
    item = request(governance)
    effective(governance, item)
    with pytest.raises(GovernanceConflict):
        governance.mark_offboarding_exported(
            _identity(), item["requestId"], artifact_ref="https://unverified.invalid/not-a-file"
        )


def test_return_file_filters_source_time_and_store_and_verifies_digest(governance, pg_admin):
    cutoff = datetime.now(UTC) - timedelta(hours=1)
    pg_admin.execute(
        "UPDATE sales SET sold_at=%s WHERE tenant_id=%s", (cutoff - timedelta(hours=1), DB_TENANT_A)
    )
    late, foreign = str(uuid4()), str(uuid4())
    pg_admin.execute(
        "INSERT INTO sales(id,tenant_id,store_id,amount,sold_at) VALUES(%s,%s,%s,200,%s)",
        (late, DB_TENANT_A, DB_STORE_A, cutoff + timedelta(minutes=5)),
    )
    pg_admin.execute(
        "INSERT INTO sales(id,tenant_id,store_id,amount,sold_at) VALUES(%s,%s,%s,900,%s)",
        (foreign, DB_TENANT_B, DB_STORE_B, cutoff - timedelta(hours=1)),
    )
    item = request(governance, cutoff=cutoff)
    effective(governance, item)
    artifact = governance.prepare_return_artifact(
        _identity(), item["requestId"], idempotency_key="return-first"
    )
    assert (
        governance.prepare_return_artifact(
            _identity(), item["requestId"], idempotency_key="return-first"
        )
        == artifact
    )
    data = governance.download_return_artifact(
        _identity(), item["requestId"], artifact["artifactId"]
    )
    assert hashlib.sha256(data).hexdigest() == artifact["contentSha256"]
    payload = json.loads(data)
    rows = payload["resources"]["sales"]["rows"]
    assert len(rows) == 1
    assert late not in data.decode() and foreign not in data.decode()
    assert artifact["rowCounts"]["sales"] == len(rows)
    exported = governance.mark_offboarding_exported(
        _identity(), item["requestId"], artifact_ref=artifact["artifactRef"]
    )
    assert exported["status"] == "exported"


def test_source_drift_after_preparation_is_not_returned_as_the_original_file(governance, pg_admin):
    run_id = str(uuid4())
    inserted = pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status,created_at) "
        "VALUES(%s,%s,%s,'MON-01','running',now()-interval '1 hour') RETURNING created_at",
        (run_id, DB_TENANT_A, DB_STORE_A),
    ).fetchone()
    # Select the actual stored event at the inclusive boundary, using one DB
    # time authority. Its past timestamp makes offboarding already effective;
    # the mutable status is still observed at artifact preparation/download.
    item = request(governance, cutoff=inserted["created_at"], kinds=("runtime_runs",))
    effective(governance, item)
    artifact = governance.prepare_return_artifact(
        _identity(), item["requestId"], idempotency_key="return-drift"
    )
    selected = next(value for value in item["items"] if value["resourceKind"] == "runtime_runs")
    assert selected["included"] and selected["rowCount"] == 1
    assert artifact["rowCounts"]["runtime_runs"] == 1
    prepared = json.loads(
        governance.download_return_artifact(_identity(), item["requestId"], artifact["artifactId"])
    )
    assert [
        (row["run_id"], row["status"]) for row in prepared["resources"]["runtime_runs"]["rows"]
    ] == [(run_id, "running")]
    changed = pg_admin.execute(
        "UPDATE graph_runs SET status='cancelling' WHERE run_id=%s RETURNING status",
        (run_id,),
    ).fetchone()
    assert changed["status"] == "cancelling"
    with pytest.raises(GovernanceConflict, match="return sources changed"):
        governance.download_return_artifact(_identity(), item["requestId"], artifact["artifactId"])
    corrected = governance.prepare_return_artifact(
        _identity(), item["requestId"], idempotency_key="return-corrected"
    )
    assert corrected["version"] == artifact["version"] + 1
    assert corrected["contentSha256"] != artifact["contentSha256"]
    corrected_payload = json.loads(
        governance.download_return_artifact(_identity(), item["requestId"], corrected["artifactId"])
    )
    assert [
        (row["run_id"], row["status"])
        for row in corrected_payload["resources"]["runtime_runs"]["rows"]
    ] == [(run_id, "cancelling")]


@pytest.mark.parametrize("replace_existing", [False, True])
def test_approved_return_selection_cannot_silently_change_before_preparation(
    governance, pg_admin, replace_existing
):
    first = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status,created_at) "
        "VALUES(%s,%s,%s,'MON-01','running',now()-interval '2 hours')",
        (first, DB_TENANT_A, DB_STORE_A),
    )
    item = request(governance, kinds=("runtime_runs",))
    if replace_existing:
        pg_admin.execute("DELETE FROM graph_runs WHERE run_id=%s", (first,))
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status,created_at) "
        "VALUES(%s,%s,%s,'MON-01','running',now()-interval '2 hours')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A),
    )
    governance.approve_store_offboarding(_identity(), item["requestId"])
    governance.activate_store_offboarding(_identity(), item["requestId"])
    with pytest.raises(GovernanceConflict, match="approved return selection"):
        governance.prepare_return_artifact(
            _identity(), item["requestId"], idempotency_key="stale-approved-selection"
        )


@pytest.mark.parametrize("scope_kind", ["store", "tenant"])
@pytest.mark.parametrize(
    "operation", ["get", "approve", "execute", "reconcile", "retry", "outcome"]
)
def test_purge_commands_recheck_verified_store_scope(governance, pg_admin, scope_kind, operation):
    other = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'Other')", (other, DB_TENANT_A)
    )
    unbound = replace(_identity(), store_id=None)
    item = governance.plan_purge(
        unbound,
        scope_kind=scope_kind,
        store_id=other if scope_kind == "store" else None,
        legal_hold_state="clear",
        legal_hold_ref="synthetic://clear",
        resource_kinds=("sales",),
        authority_ref="synthetic://purge-authority",
    )
    bound = _identity("hq_admin")
    call = {
        "get": lambda: governance.get_purge(bound, item["requestId"]),
        "approve": lambda: governance.approve_purge(
            bound,
            item["requestId"],
            manifest_digest=item["manifestDigest"],
            approval_ref="synthetic://approval",
        ),
        "execute": lambda: governance.execute_purge(bound, item["requestId"]),
        "reconcile": lambda: governance.reconcile_purge(bound, item["requestId"]),
        "retry": lambda: governance.retry_purge(bound, item["requestId"]),
        "outcome": lambda: governance.record_purge_outcome(
            bound, item["requestId"], item["items"][0]["itemId"], status="held"
        ),
    }[operation]
    with pytest.raises(PermissionDenied):
        call()


def test_store_bound_identity_cannot_plan_tenant_purge(governance):
    with pytest.raises(PermissionDenied):
        governance.plan_purge(
            _identity("hq_admin"),
            scope_kind="tenant",
            store_id=None,
            legal_hold_state="clear",
            legal_hold_ref="synthetic://clear",
            resource_kinds=("sales",),
            authority_ref="synthetic://purge-authority",
        )


def test_bound_admin_cannot_read_or_activate_another_stores_offboarding(governance, pg_admin):
    other = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'Other')", (other, DB_TENANT_A)
    )
    unbound = replace(_identity(), store_id=None)
    item = request(governance, store=other, identity=unbound)
    # Owners remain tenant-wide. This HQ membership is actually limited to A1.
    pg_admin.execute(
        "UPDATE tenant_memberships SET store_id=%s WHERE tenant_id=%s AND user_id='gov-hq'",
        (DB_STORE_A, DB_TENANT_A),
    )
    bound = _identity("hq_admin")
    with pytest.raises(PermissionDenied):
        governance.get_store_offboarding(bound, item["requestId"])
    with pytest.raises(PermissionDenied):
        governance.approve_store_offboarding(bound, item["requestId"])


def test_each_store_offboarding_keeps_its_own_requested_event(governance, pg_admin):
    other = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'Other')", (other, DB_TENANT_A)
    )
    unbound = replace(_identity(), store_id=None)
    first = request(governance, identity=unbound)
    second = request(governance, identity=unbound, store=other)
    rows = pg_admin.execute(
        "SELECT request_id::text FROM store_offboarding_events WHERE event_type='requested'"
    ).fetchall()
    assert {row["request_id"] for row in rows} == {first["requestId"], second["requestId"]}


@pytest.mark.parametrize("foreign_key", [False, True])
def test_uploaded_original_is_returned_only_from_its_verified_store_key(
    governance,
    pg_admin,
    app_conn_factory,
    admin_conn_factory,
    tmp_path,
    foreign_key,
):
    import base64

    from src.domain.services.knowledge_upload_policy import storage_key_for
    from src.infrastructure.governance.store import PostgresGovernanceService
    from src.infrastructure.storage.local_file_storage import LocalFileStorage

    raw = "반환할 원본 문서".encode()
    digest = hashlib.sha256(raw).hexdigest()
    key = storage_key_for(
        tenant_id=DB_TENANT_A, store_id=DB_STORE_A, content_hash=digest, extension="txt"
    )
    if foreign_key:
        key = storage_key_for(
            tenant_id=DB_TENANT_B, store_id=DB_STORE_B, content_hash=digest, extension="txt"
        )
    storage = LocalFileStorage(tmp_path)
    storage.put(key, raw, content_type="text/plain")
    track = str(uuid4())
    pg_admin.execute(
        "INSERT INTO okf_ingest_jobs(track_id,tenant_id,doc_id,workspace,scope,storage_key,"
        "content_type,content_hash,source_type,trust_level,review_status,sensitivity,"
        "idempotency_key,status,store_id,created_at) VALUES(%s,%s,%s,%s,'tenant',%s,"
        "'text/plain',%s,'manual','L1','pending','internal',%s,'processed',%s,"
        "now()-interval '1 hour')",
        (track, DB_TENANT_A, digest, DB_TENANT_A, key, digest, track, DB_STORE_A),
    )
    service = PostgresGovernanceService(app_conn_factory, admin_conn_factory, storage=storage)
    item = request(service, kinds=("knowledge_original",))
    effective(service, item)
    if foreign_key:
        with pytest.raises(GovernanceConflict):
            service.prepare_return_artifact(
                _identity(), item["requestId"], idempotency_key="original"
            )
        return
    artifact = service.prepare_return_artifact(
        _identity(), item["requestId"], idempotency_key="original"
    )
    data = json.loads(
        service.download_return_artifact(_identity(), item["requestId"], artifact["artifactId"])
    )
    original = data["resources"]["knowledge_original"]["rows"][0]
    assert base64.b64decode(original["contentBase64"]) == raw
    assert original["contentSha256"] == digest
    assert "storage_key" not in json.dumps(data)


# ── Manager records (PLAN_68 R68-16): conversation, memory, workspace and case records ─────────


def _prepare_return(service, identity, store, cutoff, kinds, *, key="manager-return"):
    item = service.request_store_offboarding(
        identity,
        store_id=store,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=kinds,
        authority_ref="synthetic://return-contract",
    )
    service.approve_store_offboarding(identity, item["requestId"])
    service.activate_store_offboarding(identity, item["requestId"])
    artifact = service.prepare_return_artifact(identity, item["requestId"], idempotency_key=key)
    data = service.download_return_artifact(identity, item["requestId"], artifact["artifactId"])
    return item, artifact, data, json.loads(data)


def _prepare_manager_return(service, records, kinds, *, key="manager-return"):
    return _prepare_return(service, records.identity(), DB_STORE_A, records.cutoff, kinds, key=key)


def _rows_by_table(resource):
    grouped: dict[str, list[dict]] = {}
    for row in resource["rows"]:
        grouped.setdefault(row["sourceTable"], []).append(row)
    return grouped


def test_manager_conversation_memory_and_workspace_are_returned_for_this_store_only(
    governance, pg_admin, app_conn_factory
):
    from test.integration.governance_manager_data import seed_manager_records

    records = seed_manager_records(pg_admin, app_conn_factory)
    kinds = ("manager_conversations", "manager_memory", "agent_workspace")
    item, artifact, data, payload = _prepare_manager_return(governance, records, kinds)
    text = data.decode()
    assert hashlib.sha256(data).hexdigest() == artifact["contentSha256"]
    manifest = {value["resourceKind"]: value for value in item["items"]}
    for kind in kinds:
        rows = payload["resources"][kind]["rows"]
        assert manifest[kind]["included"] is True
        assert manifest[kind]["rowCount"] == len(rows) == artifact["rowCounts"][kind] > 0
    conversations = _rows_by_table(payload["resources"]["manager_conversations"])
    assert [row["conversation_id"] for row in conversations["agent_conversations"]] == [
        records.conversation_a
    ]
    assert len(conversations["agent_conversation_messages"]) == 1
    assert [row["body"] for row in conversations["agent_conversation_contents"]] == [
        "A 매장 오늘 원가를 확인해 주세요."
    ]
    memory = _rows_by_table(payload["resources"]["manager_memory"])
    assert {row["key"] for row in memory["agent_store"]} == {
        records.memory_a,
        records.memory_a_rule,
    }
    assert len(memory["pending_writes"]) == 1
    workspace = _rows_by_table(payload["resources"]["agent_workspace"])
    assert [row["key"] for row in workspace["agent_store"]] == ["profile.json"]
    # Other stores, other owners' private conversations, multi-store conversations and
    # another tenant never enter this store's file.
    for foreign in (
        records.conversation_a2,
        records.conversation_multi,
        records.conversation_other_owner_a,
        records.conversation_foreign,
        records.memory_a2,
        records.memory_foreign,
    ):
        assert foreign not in text
    assert "cccc 프로필" not in text
    exported = governance.mark_offboarding_exported(
        records.identity(), item["requestId"], artifact_ref=artifact["artifactRef"]
    )
    assert exported["status"] == "exported"


def _native_identity(value):
    from src.application.use_cases.product_actions import ProductIdentity

    access = value["env"]["access"]
    return ProductIdentity(
        access.tenant_id, access.actor_id, access.role, value["context"].identity.store_id
    )


def _count(pg_admin, query, *params):
    return pg_admin.execute(query, params).fetchone()["n"]


_SINGLE_STORE_CONVERSATIONS = (
    "SELECT conversation_id FROM agent_conversation_stores s WHERE s.tenant_id=%s "
    "AND s.store_id=%s AND NOT EXISTS(SELECT 1 FROM agent_conversation_stores o "
    "WHERE o.tenant_id=s.tenant_id AND o.conversation_id=s.conversation_id AND o.store_id<>%s)"
)


def test_native_case_question_intent_and_goal_records_match_database_truth(
    followup_env, governance, pg_admin
):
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
        idempotency_key="return-question-answer",
    )
    identity, store = _native_identity(value), value["context"].identity.store_id
    tenant = identity.tenant_id
    kinds = ("manager_conversations", "manager_intents", "manager_cases")
    item, artifact, _, payload = _prepare_return(
        governance, identity, store, datetime.now(UTC), kinds, key="native-cases"
    )
    tables = {kind: _rows_by_table(payload["resources"][kind]) for kind in kinds}
    scope = _SINGLE_STORE_CONVERSATIONS
    truth = {
        ("manager_cases", "manager_cases"): _count(
            pg_admin,
            "SELECT count(*) AS n FROM manager_cases WHERE tenant_id=%s AND store_id=%s",
            tenant,
            store,
        ),
        ("manager_cases", "agent_manager_case_notes"): _count(
            pg_admin,
            "SELECT count(*) AS n FROM agent_manager_case_notes WHERE tenant_id=%s AND store_id=%s",
            tenant,
            store,
        ),
        ("manager_intents", "agent_accepted_intent_snapshots"): _count(
            pg_admin,
            "SELECT count(*) AS n FROM agent_accepted_intent_snapshots "
            "WHERE tenant_id=%s AND store_id=%s",
            tenant,
            store,
        ),
        ("manager_intents", "agent_intent_drafts"): _count(
            pg_admin,
            "SELECT count(*) AS n FROM agent_intent_drafts WHERE tenant_id=%s "
            f"AND conversation_id IN ({scope})",
            tenant,
            tenant,
            store,
            store,
        ),
        ("manager_intents", "agent_intent_revisions"): _count(
            pg_admin,
            "SELECT count(*) AS n FROM agent_intent_revisions r WHERE r.tenant_id=%s "
            "AND r.intent_id IN (SELECT intent_id FROM agent_intent_drafts WHERE tenant_id=%s "
            f"AND conversation_id IN ({scope}))",
            tenant,
            tenant,
            tenant,
            store,
            store,
        ),
        ("manager_conversations", "agent_conversations"): _count(
            pg_admin,
            "SELECT count(*) AS n FROM agent_conversations WHERE tenant_id=%s "
            f"AND conversation_id IN ({scope})",
            tenant,
            tenant,
            store,
            store,
        ),
    }
    for (kind, table), expected in truth.items():
        assert len(tables[kind].get(table, [])) == expected, (kind, table)
    # The native path really produced these rows, so the equalities above are not 0 == 0.
    for key in (
        ("manager_cases", "manager_cases"),
        ("manager_cases", "agent_manager_case_notes"),
        ("manager_intents", "agent_accepted_intent_snapshots"),
        ("manager_intents", "agent_intent_drafts"),
        ("manager_intents", "agent_intent_revisions"),
        ("manager_conversations", "agent_conversations"),
    ):
        assert truth[key] > 0, key
    [question] = tables["manager_cases"]["agent_manager_case_notes"]
    assert question["kind"] == "question" and "어느 지시를 먼저" in question["body"]
    [reply] = tables["manager_cases"]["agent_manager_question_replies"]
    assert reply["note_id"] == question["note_id"] and reply["body"] == "기존 기준을 적용해 주세요."
    assert "idempotency_key" not in reply
    for kind in kinds:
        assert (
            {i["resourceKind"]: i for i in item["items"]}[kind]["rowCount"]
            == artifact["rowCounts"][kind]
            == len(payload["resources"][kind]["rows"])
        )


def test_native_operational_output_is_returned_with_its_case(followup_env, governance, pg_admin):
    from src.infrastructure.persistence.manager_agent_operational_output import (
        PostgresManagerAgentOperationalOutput,
    )

    value = followup_env
    PostgresManagerAgentOperationalOutput(
        value["env"]["app"], sources=value["sources"]
    ).publish_final(value["context"], "기록된 첫 결과입니다.", "return-output")
    identity, store = _native_identity(value), value["context"].identity.store_id
    _, _, _, payload = _prepare_return(
        governance, identity, store, datetime.now(UTC), ("manager_cases",), key="native-output"
    )
    outputs = _rows_by_table(payload["resources"]["manager_cases"])[
        "agent_manager_operational_outputs"
    ]
    assert [row["body"] for row in outputs] == ["기록된 첫 결과입니다."]
    assert _count(
        pg_admin,
        "SELECT count(*) AS n FROM agent_manager_operational_outputs WHERE store_id=%s",
        store,
    ) == len(outputs)


def test_native_responsibility_parent_is_returned_and_listed_as_held_for_purge(
    proposed_env, governance, pg_admin
):
    """PLAN_70 Phase 7 parents are accepted work: return them, and keep them out of deletion."""
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.governance.manager_data import enumerate_refs

    from test.integration.test_manager_native_responsibilities_pg import (
        accept_responsibility,
        adapters,
        install_hook,
    )

    _, responsibilities = adapters(proposed_env)
    install_hook(proposed_env, responsibilities)
    accept_responsibility(proposed_env, key="governance-native-parent")
    parents = pg_admin.execute(
        "SELECT responsibility_id::text AS id,tenant_id::text AS tenant,store_id::text AS store "
        "FROM agent_manager_native_responsibilities"
    ).fetchall()
    # The real acceptance hook produced the parent, so the comparisons below are not 0 == 0.
    assert len(parents) == 1
    parent = parents[0]
    access = proposed_env[2]["access"]
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, parent["store"])
    _, _, _, payload = _prepare_return(
        governance,
        identity,
        parent["store"],
        datetime.now(UTC),
        ("manager_intents",),
        key="native-parent",
    )
    returned = _rows_by_table(payload["resources"]["manager_intents"]).get(
        "agent_manager_native_responsibilities", []
    )
    assert [row["responsibility_id"] for row in returned] == [parent["id"]]
    with pg_admin.cursor() as cur:
        refs = enumerate_refs(
            cur, "manager_intent", tenant_id=parent["tenant"], store_id=parent["store"]
        )
    assert f"native_responsibility/{parent['id']}" in refs


def test_another_administrator_cannot_prepare_a_file_from_someone_elses_private_selection(
    governance, pg_admin, app_conn_factory
):
    from src.application.use_cases.product_actions import ProductIdentity

    from test.integration.governance_manager_data import seed_manager_records

    records = seed_manager_records(pg_admin, app_conn_factory)
    owner = records.identity()
    item = governance.request_store_offboarding(
        owner,
        store_id=DB_STORE_A,
        effective_at=records.cutoff,
        return_cutoff_at=records.cutoff,
        return_kinds=("manager_conversations",),
        authority_ref="synthetic://return-contract",
    )
    governance.approve_store_offboarding(owner, item["requestId"])
    governance.activate_store_offboarding(owner, item["requestId"])
    other = ProductIdentity(DB_TENANT_A, records.other_owner, "owner", DB_STORE_A)
    # The other administrator reads a different private selection, so the approved digest no
    # longer matches. The request fails closed instead of handing over the first owner's text.
    with pytest.raises(GovernanceConflict, match="approved return selection"):
        governance.prepare_return_artifact(other, item["requestId"], idempotency_key="other-admin")
    prepared = governance.prepare_return_artifact(
        owner, item["requestId"], idempotency_key="owner-admin"
    )
    assert prepared["rowCounts"]["manager_conversations"] == 3
