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
from test.integration.test_governance_lifecycle_pg import _identity
from test.integration.test_governance_lifecycle_pg import governance as governance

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
