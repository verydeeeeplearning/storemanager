"""수신자·필요 증빙 입력부터 준비본 재조회까지 실제 PG에서 연결한다.

문서 스토리지는 엄격한 메모리 대역이며 신원 해석도 합성이다. 멤버십·자료·메타데이터는 PG다.
"""

import base64
import hashlib
import io
import json
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.tax_handoff_packets import TaxHandoffPacketService
from src.domain.entities.document_revision import DocumentManifest
from src.domain.services.knowledge_upload_policy import storage_key_for
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.main import create_app
from src.infrastructure.composition import tax_handoff as composition
from src.infrastructure.governance.store import PostgresGovernanceService
from src.infrastructure.persistence.document_revisions import capture_document_manifest
from src.infrastructure.persistence.tax_handoff_packets import PostgresTaxHandoffPackets
from src.infrastructure.persistence.tax_handoff_repository import PostgresTaxHandoffSource
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.fakes import InMemoryPhotoStorage
from test.integration.test_tax_handoff_pg import (
    _END,
    _NOW,
    _START,
    _STORE_C,
    _headers,
    _sale,
    _seed_period,
    _variable_cost,
)
from test.integration.test_tax_handoff_pg import world as world

pytestmark = pytest.mark.integration
BASE = "/v1/finance/tax-handoff"


@pytest.fixture
def packet_world(world, app_conn_factory):
    _, admin = world
    _seed_period(admin)
    storage = InMemoryPhotoStorage({})
    builder = getattr(composition, "build_tax_handoff_packet_service", None)
    packet_service = (
        builder(app_conn_factory, storage=storage, clock=lambda: _NOW) if builder else None
    )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, "tax-owner", "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, "tax-staff", "staff", DB_STORE_A),
        "other": ProductIdentity(DB_TENANT_B, "tax-other", "owner", DB_STORE_B),
    }
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        tax_handoff_service=composition.build_tax_handoff_service(
            app_conn_factory, clock=lambda: _NOW
        ),
        tax_handoff_packet_service=packet_service,
    )
    return TestClient(app), admin, storage


def _configure(client):
    recipient, policy = str(uuid4()), str(uuid4())
    response = client.post(
        f"{BASE}/recipients",
        headers=_headers("owner"),
        json={
            "store_id": DB_STORE_A,
            "recipient_ref": recipient,
            "display_name": "합성 세무 담당자",
        },
    )
    assert response.status_code == 200, response.text
    response = client.post(
        f"{BASE}/evidence-policies",
        headers=_headers("owner"),
        json={
            "store_id": DB_STORE_A,
            "policy_ref": policy,
            "period_start": _START.isoformat(),
            "period_end": _END.isoformat(),
            "required_kinds": ["sales"],
            "approval_valid_for_seconds": 86400,
        },
    )
    assert response.status_code == 200, response.text
    return {
        "store_id": DB_STORE_A,
        "packet_ref": str(uuid4()),
        "recipient_ref": recipient,
        "period_start": _START.isoformat(),
        "period_end": _END.isoformat(),
    }


def test_normal_inputs_reach_a_persisted_partial_packet_without_false_approval(packet_world):
    client, admin, storage = packet_world
    command = _configure(client)
    response = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert response.status_code == 200, response.text
    packet = response.json()
    assert packet["missing_kinds"] == ["sales"]
    assert packet["source_gaps"]
    assert not packet["professional_review_done"]
    assert admin.execute("SELECT count(*) AS n FROM tax_handoff_packets").fetchone()["n"] == 1
    path = f"{BASE}/packets/{command['packet_ref']}"
    download = client.get(
        path + "/file", headers=_headers("owner"), params={"store_id": DB_STORE_A}
    )
    assert download.status_code == 200, download.text
    assert hashlib.sha256(download.content).hexdigest() == packet["content_sha256"]
    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        assert "summary.csv" in archive.namelist()
    assert storage.blobs and len(storage.blobs) == 1
    _sale(admin, _START, "latte", 1, "user_input", amount=5000)
    replay = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert replay.status_code == 200, replay.text
    assert replay.json() == packet
    current = client.get(
        BASE + "/file",
        headers=_headers("owner"),
        params={
            "store_id": DB_STORE_A,
            "period_start": _START.isoformat(),
            "period_end": _END.isoformat(),
        },
    )
    assert current.status_code == 200, current.text
    assert hashlib.sha256(current.content).hexdigest() != packet["content_sha256"]
    approval = client.post(
        path + "/approvals",
        headers=_headers("owner"),
        json={
            "store_id": DB_STORE_A,
            "approval_ref": str(uuid4()),
            "expected_fingerprint": packet["fingerprint"],
        },
    )
    assert approval.status_code == 409, approval.text


def test_packet_access_uses_current_membership_instead_of_the_resolvers_old_role(packet_world):
    client, admin, _ = packet_world
    command = _configure(client)
    prepared = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert prepared.status_code == 200, prepared.text
    path = f"{BASE}/packets/{command['packet_ref']}"
    denied = client.post(f"{BASE}/packets", headers=_headers("staff"), json=command)
    assert denied.status_code == 403, denied.text
    denied = client.get(path, headers=_headers("other"), params={"store_id": DB_STORE_A})
    assert denied.status_code == 403, denied.text
    admin.execute("UPDATE tenant_memberships SET role='staff' WHERE user_id='tax-owner'")
    denied = client.get(path + "/file", headers=_headers("owner"), params={"store_id": DB_STORE_A})
    assert denied.status_code == 403, denied.text


def _stored(admin, reference):
    return admin.execute(
        "SELECT * FROM tax_handoff_packets WHERE packet_ref=%s", (reference,)
    ).fetchone()


def test_storage_failure_keeps_original_pending_bytes_for_the_same_request(
    packet_world, monkeypatch
):
    client, admin, storage = packet_world
    command = _configure(client)
    put = storage.put

    def failed(*args, **kwargs):
        raise OSError("synthetic storage outage")

    monkeypatch.setattr(storage, "put", failed)
    response = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert response.status_code == 503, response.text
    before = _stored(admin, command["packet_ref"])
    assert before["state"] == "pending" and before["stored_at"] is None
    expected = bytes(before["pending_content"])
    assert hashlib.sha256(expected).hexdigest() == before["content_sha256"]
    assert not storage.blobs
    download = client.get(
        f"{BASE}/packets/{command['packet_ref']}/file",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A},
    )
    assert download.status_code == 503
    _sale(admin, _START, "latte", 9, "user_input", amount=45000)
    monkeypatch.setattr(storage, "put", put)
    retried = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert retried.status_code == 200, retried.text
    after = _stored(admin, command["packet_ref"])
    assert after["state"] == "ready" and after["pending_content"] is None
    assert after["fingerprint"] == before["fingerprint"]
    assert storage.blobs == {before["blob_key"]: expected}


def test_lost_storage_ack_is_confirmed_from_the_same_bytes(packet_world, monkeypatch):
    client, admin, storage = packet_world
    command = _configure(client)
    put = storage.put
    writes = []

    def lost_ack(key, data, *, content_type):
        writes.append(key)
        put(key, data, content_type=content_type)
        raise OSError("synthetic response loss after successful write")

    monkeypatch.setattr(storage, "put", lost_ack)
    prepared = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert prepared.status_code == 200, prepared.text
    replay = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert replay.status_code == 200 and replay.json() == prepared.json()
    assert len(writes) == 1 and len(storage.blobs) == 1
    assert _stored(admin, command["packet_ref"])["state"] == "ready"


def test_unverified_storage_write_cannot_mark_the_packet_ready(packet_world, monkeypatch):
    client, admin, storage = packet_world
    command = _configure(client)
    put = storage.put

    def corrupt_write(key, data, *, content_type):
        return put(key, b"synthetic wrong storage bytes", content_type=content_type)

    monkeypatch.setattr(storage, "put", corrupt_write)
    response = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert response.status_code == 503, response.text
    row = _stored(admin, command["packet_ref"])
    assert row["state"] == "pending" and row["pending_content"] is not None
    assert row["stored_at"] is None


def test_financial_source_is_one_snapshot_even_if_later_days_change(packet_world, monkeypatch):
    client, admin, _ = packet_world
    command = _configure(client)
    expected = client.get(
        BASE + "/file",
        headers=_headers("owner"),
        params={
            "store_id": DB_STORE_A,
            "period_start": command["period_start"],
            "period_end": command["period_end"],
        },
    )
    assert expected.status_code == 200, expected.text
    original_day = PostgresTaxHandoffSource._day
    changed = []

    def with_concurrent_input(source, cur, identity, store, day):
        value = original_day(source, cur, identity, store, day)
        if day == _START and not changed:
            _sale(admin, _START + timedelta(days=1), "latte", 9, "user_input", amount=45000)
            changed.append(True)
        return value

    monkeypatch.setattr(PostgresTaxHandoffSource, "_day", with_concurrent_input)
    response = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert response.status_code == 200, response.text
    download = client.get(
        f"{BASE}/packets/{command['packet_ref']}/file",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A},
    )
    assert download.status_code == 200 and changed
    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        assert archive.read("summary.csv") == expected.content


def test_missing_blob_is_rebuilt_from_frozen_financial_source(packet_world):
    client, admin, storage = packet_world
    command = _configure(client)
    prepared = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert prepared.status_code == 200, prepared.text
    original = dict(storage.blobs)
    storage.blobs.clear()
    _sale(admin, _START, "latte", 9, "user_input", amount=45000)
    replay = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert replay.status_code == 200, replay.text
    assert replay.json() == prepared.json() and storage.blobs == original


def test_corrupt_stored_bytes_are_not_served_or_overwritten(packet_world):
    client, _, storage = packet_world
    command = _configure(client)
    prepared = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert prepared.status_code == 200, prepared.text
    key = next(iter(storage.blobs))
    storage.blobs[key] = b"synthetic tampered archive"
    download = client.get(
        f"{BASE}/packets/{command['packet_ref']}/file",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A},
    )
    assert download.status_code == 503, download.text
    replay = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert replay.status_code == 503, replay.text
    assert storage.blobs[key] == b"synthetic tampered archive"


@pytest.mark.parametrize("change", ["recipient", "policy", "billing"])
def test_current_recipient_policy_and_paid_access_are_rechecked(packet_world, change):
    client, admin, storage = packet_world
    command = _configure(client)
    prepared = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert prepared.status_code == 200, prepared.text
    if change == "recipient":
        changed = client.post(
            f"{BASE}/recipients/{command['recipient_ref']}/revoke",
            headers=_headers("owner"),
            params={"store_id": DB_STORE_A},
        )
        assert changed.status_code == 200, changed.text
    elif change == "policy":
        changed = client.post(
            f"{BASE}/evidence-policies",
            headers=_headers("owner"),
            json={
                "store_id": DB_STORE_A,
                "policy_ref": str(uuid4()),
                "period_start": command["period_start"],
                "period_end": command["period_end"],
                "required_kinds": ["sales", "purchase"],
                "approval_valid_for_seconds": 3600,
            },
        )
        assert changed.status_code == 200, changed.text
    else:
        admin.execute(
            "UPDATE billing_subscriptions SET state='PAST_DUE' WHERE tenant_id=%s", (DB_TENANT_A,)
        )
    reads = len(storage.reads)
    download = client.get(
        f"{BASE}/packets/{command['packet_ref']}/file",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A},
    )
    assert download.status_code == (403 if change == "billing" else 409), download.text
    assert len(storage.reads) == reads


def _document(admin, storage, *, store=DB_STORE_A, tenant=DB_TENANT_A):
    track = str(uuid4())
    content = b"synthetic September sales evidence"
    digest = hashlib.sha256(content).hexdigest()
    manifest = DocumentManifest.from_pages({0: "합성 9월 매출 증빙입니다."})
    key = storage_key_for(tenant_id=tenant, store_id=store, content_hash=digest, extension="txt")
    admin.execute(
        "INSERT INTO okf_ingest_jobs(track_id,tenant_id,doc_id,workspace,scope,storage_key,"
        "content_type,content_hash,source_type,trust_level,review_status,sensitivity,"
        "idempotency_key,status,store_id,size_bytes) "
        "VALUES(%s,%s,%s,%s,'tenant',%s,'text/plain',%s,'manual','tenant_admin','approved',"
        "'internal',%s,'processed',%s,%s)",
        (track, tenant, digest, tenant, key, digest, track, store, len(content)),
    )
    capture_document_manifest(admin, track_id=track, manifest=manifest)
    storage.put(key, content, content_type="text/plain")
    return track, key, content


def test_processed_original_is_linked_by_normal_input_and_keeps_source_gaps(packet_world):
    client, admin, storage = packet_world
    command = _configure(client)
    track, _, content = _document(admin, storage)
    linked = client.post(
        f"{BASE}/evidence-links",
        headers=_headers("owner"),
        json={
            "store_id": DB_STORE_A,
            "link_ref": str(uuid4()),
            "track_id": track,
            "kind_key": "sales",
            "period_start": command["period_start"],
            "period_end": command["period_end"],
        },
    )
    assert linked.status_code == 200, linked.text
    prepared = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert prepared.status_code == 200, prepared.text
    packet = prepared.json()
    assert not packet["missing_kinds"] and packet["source_gaps"]
    assert packet["documents"][0]["revision_ref"] == track
    download = client.get(
        f"{BASE}/packets/{command['packet_ref']}/file",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A},
    )
    assert download.status_code == 200, download.text
    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        originals = [name for name in archive.namelist() if name.startswith("documents/")]
        assert len(originals) == 1 and archive.read(originals[0]) == content


def test_simultaneous_same_request_converges_to_one_original_packet(packet_world):
    client, admin, storage = packet_world
    command = _configure(client)
    lock = f"tax-handoff:{DB_TENANT_A}"
    admin.execute("SELECT pg_advisory_lock(hashtextextended(%s,0))", (lock,))
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(client.post, f"{BASE}/packets", headers=_headers("owner"), json=command)
            for _ in range(2)
        ]
        try:
            deadline = monotonic() + 8
            while monotonic() < deadline:
                waiting = admin.execute(
                    "SELECT count(*) AS n FROM pg_stat_activity "
                    "WHERE datname=current_database() AND usename='app' AND wait_event='advisory' "
                    "AND query LIKE 'SELECT pg_advisory%'"
                ).fetchone()["n"]
                if waiting == 2:
                    break
                sleep(0.02)
            assert waiting == 2, "both requests must wait before the lock is released"
        finally:
            admin.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))", (lock,))
        results = [future.result(timeout=15) for future in futures]
    assert [response.status_code for response in results] == [200, 200]
    assert results[0].json() == results[1].json()
    assert admin.execute("SELECT count(*) AS n FROM tax_handoff_packets").fetchone()["n"] == 1
    assert len(storage.blobs) == 1


@pytest.mark.parametrize("store,tenant", [(_STORE_C, DB_TENANT_A), (DB_STORE_B, DB_TENANT_B)])
def test_original_link_cannot_read_another_store_or_tenant(packet_world, store, tenant):
    client, admin, storage = packet_world
    command = _configure(client)
    track, _, _ = _document(admin, storage, store=store, tenant=tenant)
    reads = len(storage.reads)
    linked = client.post(
        f"{BASE}/evidence-links",
        headers=_headers("owner"),
        json={
            "store_id": DB_STORE_A,
            "link_ref": str(uuid4()),
            "track_id": track,
            "kind_key": "sales",
            "period_start": command["period_start"],
            "period_end": command["period_end"],
        },
    )
    assert linked.status_code == 409, linked.text
    assert len(storage.reads) == reads
    assert (
        admin.execute("SELECT count(*) AS n FROM tax_handoff_evidence_links").fetchone()["n"] == 0
    )


@pytest.mark.parametrize("change", ["manifest", "missing_bytes", "wrong_bytes"])
def test_unavailable_or_changed_original_never_becomes_a_ready_packet(packet_world, change):
    client, admin, storage = packet_world
    command = _configure(client)
    track, key, _ = _document(admin, storage)
    linked = client.post(
        f"{BASE}/evidence-links",
        headers=_headers("owner"),
        json={
            "store_id": DB_STORE_A,
            "link_ref": str(uuid4()),
            "track_id": track,
            "kind_key": "sales",
            "period_start": command["period_start"],
            "period_end": command["period_end"],
        },
    )
    assert linked.status_code == 200, linked.text
    if change == "manifest":
        admin.execute(
            "UPDATE document_page_manifests SET digest=%s WHERE track_id=%s", ("0" * 64, track)
        )
    elif change == "missing_bytes":
        del storage.blobs[key]
    else:
        storage.blobs[key] = b"changed synthetic source"
    prepared = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert prepared.status_code == (409 if change == "manifest" else 503), prepared.text
    assert admin.execute("SELECT count(*) AS n FROM tax_handoff_packets").fetchone()["n"] == 0


def _record_purchase(client):
    response = client.put(
        "/v1/inventory/policies/beans",
        headers=_headers("owner"),
        json={
            "storeId": DB_STORE_A,
            "expectedVersion": 0,
            "unit": "kg",
            "targetCoverDays": 3,
            "safetyStockUnits": 1,
            "leadTimeDays": 2,
            "packSize": 4,
            "minOrderQty": 6,
            "supplierId": "supplier-a",
            "idempotencyKey": "packet:policy",
        },
    )
    assert response.status_code == 200, response.text
    response = client.post(
        "/v1/ops/order-recommendations",
        headers=_headers("manager"),
        json={
            "storeId": DB_STORE_A,
            "sku": "beans",
            "name": "원두",
            "onHandUnits": 4,
            "dailyUsageUnits": 2,
            "unitCostKrw": 1000,
            "leadTimeDays": 2,
            "targetCoverDays": 3,
            "asOf": "2026-09-01",
            "idempotencyKey": "packet:proposal",
        },
    )
    assert response.status_code == 201, response.text
    reference = response.json()["item"]["proposal_id"]
    response = client.post(
        f"/v1/order-proposals/{reference}/manual-order-attestations",
        headers=_headers("owner"),
        json={
            "proposalVersion": 1,
            "orderedAt": "2026-09-01T10:00:00+09:00",
            "reference": "synthetic-phone-order",
            "editedLines": [],
            "idempotencyKey": "packet:attestation",
        },
    )
    assert response.status_code == 201, response.text
    response = client.post(
        f"/v1/order-proposals/{reference}/arrival-events",
        headers=_headers("manager"),
        json={
            "proposalVersion": 1,
            "arrivedAt": "2026-09-04T09:00:00+09:00",
            "eventType": "received",
            "evidenceRef": "synthetic:delivery-note",
            "receivedLines": [{"sku": "beans", "unit": "kg", "quantity": 8}],
            "idempotencyKey": "packet:arrival",
        },
    )
    assert response.status_code == 201, response.text


def _complete_packet(packet_world, world):
    client, admin, storage = packet_world
    original_client, _ = world
    _record_purchase(original_client)
    day = _END + timedelta(days=1)
    _sale(admin, day, "americano", 2, "user_input", amount=9000)
    _variable_cost(admin, "americano", 0, 0, 0)
    command = _configure(client)
    command["period_start"] = command["period_end"] = day.isoformat()
    policy = client.post(
        f"{BASE}/evidence-policies",
        headers=_headers("owner"),
        json={
            "store_id": DB_STORE_A,
            "policy_ref": str(uuid4()),
            "period_start": day.isoformat(),
            "period_end": day.isoformat(),
            "required_kinds": ["sales"],
            "approval_valid_for_seconds": 86400,
        },
    )
    assert policy.status_code == 200, policy.text
    track, _, _ = _document(admin, storage)
    linked = client.post(
        f"{BASE}/evidence-links",
        headers=_headers("owner"),
        json={
            "store_id": DB_STORE_A,
            "link_ref": str(uuid4()),
            "track_id": track,
            "kind_key": "sales",
            "period_start": day.isoformat(),
            "period_end": day.isoformat(),
        },
    )
    assert linked.status_code == 200, linked.text
    prepared = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert prepared.status_code == 200, prepared.text
    packet = prepared.json()
    assert packet["missing_kinds"] == [] and packet["source_gaps"] == [], packet
    path = f"{BASE}/packets/{command['packet_ref']}"
    approval_command = {
        "store_id": DB_STORE_A,
        "approval_ref": str(uuid4()),
        "expected_fingerprint": packet["fingerprint"],
    }
    approved = client.post(path + "/approvals", headers=_headers("owner"), json=approval_command)
    assert approved.status_code == 200, approved.text
    replay = client.post(path + "/approvals", headers=_headers("owner"), json=approval_command)
    assert replay.status_code == 200 and replay.json() == approved.json()
    report_command = {
        **approval_command,
        "report_ref": str(uuid4()),
        "handed_over_at": _NOW.isoformat(),
    }
    report = client.post(
        path + "/owner-handover-reports", headers=_headers("owner"), json=report_command
    )
    assert report.status_code == 200, report.text
    replay = client.post(
        path + "/owner-handover-reports", headers=_headers("owner"), json=report_command
    )
    assert replay.status_code == 200 and replay.json() == report.json()
    assert not report.json()["provider_receipt"] and not report.json()["recipient_acknowledged"]
    assert (
        not report.json()["professional_review_done"]
        and report.json()["external_effect_count"] == 0
    )
    assert (
        admin.execute("SELECT count(*) AS n FROM tax_handoff_packet_approvals").fetchone()["n"] == 1
    )
    assert admin.execute("SELECT count(*) AS n FROM tax_handoff_owner_reports").fetchone()["n"] == 1
    return command, packet


def test_complete_sources_support_approval_and_owner_report_without_recipient_or_expert_claims(
    packet_world, world
):
    _complete_packet(packet_world, world)


def test_packet_governance_returns_exact_bytes_and_holds_unimplemented_physical_purge(
    packet_world, world, app_conn_factory, admin_conn_factory
):
    client, admin, storage = packet_world
    command, packet = _complete_packet(packet_world, world)
    link_ref = admin.execute("SELECT link_ref::text FROM tax_handoff_evidence_links").fetchone()[
        "link_ref"
    ]
    changed = client.post(
        f"{BASE}/evidence-links/{link_ref}/changes",
        headers=_headers("owner"),
        json={
            "store_id": DB_STORE_A,
            "change_ref": str(uuid4()),
            "expected_version": 0,
            "active": False,
            "reason": "반환 자료에도 정정 이력을 보존합니다",
        },
    )
    assert changed.status_code == 200, changed.text
    revoked = client.post(
        f"{BASE}/recipients/{command['recipient_ref']}/revoke",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A},
    )
    assert revoked.status_code == 200, revoked.text
    kinds = (
        "tax_handoff_recipients",
        "tax_handoff_recipient_revocations",
        "tax_handoff_evidence_policies",
        "tax_handoff_evidence_links",
        "tax_handoff_evidence_link_changes",
        "tax_handoff_packets",
        "tax_handoff_packet_approvals",
        "tax_handoff_owner_reports",
    )
    counts = {
        kind: admin.execute(f"SELECT count(*) AS n FROM {kind}").fetchone()["n"] for kind in kinds
    }
    service = PostgresGovernanceService(app_conn_factory, admin_conn_factory, storage=storage)
    owner = ProductIdentity(DB_TENANT_A, "tax-owner", "owner", DB_STORE_A)
    purge = service.plan_purge(
        owner,
        scope_kind="store",
        store_id=DB_STORE_A,
        legal_hold_state="clear",
        legal_hold_ref="synthetic://hold-clear",
        resource_kinds=kinds,
        authority_ref="synthetic://purge",
    )
    service.approve_purge(
        owner,
        purge["requestId"],
        manifest_digest=purge["manifestDigest"],
        approval_ref="synthetic://purge-approval",
    )
    result = service.execute_purge(owner, purge["requestId"])
    assert result["counts"]["completed"] == 0 and result["counts"]["held"] == sum(counts.values())
    assert len(storage.blobs) == 2
    cutoff = datetime.now(UTC) - timedelta(seconds=1)
    request = service.request_store_offboarding(
        owner,
        store_id=DB_STORE_A,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=kinds,
        authority_ref="synthetic://offboarding",
    )
    included = {row["resourceKind"]: row for row in request["items"] if row["included"]}
    assert set(included) == set(kinds)
    service.approve_store_offboarding(owner, request["requestId"])
    service.activate_store_offboarding(owner, request["requestId"])
    key = _stored(admin, command["packet_ref"])["blob_key"]
    original = storage.blobs[key]
    storage.blobs[key] = b"synthetic corrupt packet before return"
    from src.domain.services.governance import GovernanceConflict

    with pytest.raises(GovernanceConflict, match="bytes differ"):
        service.prepare_return_artifact(
            owner, request["requestId"], idempotency_key="tax-packet-return"
        )
    storage.blobs[key] = original
    artifact = service.prepare_return_artifact(
        owner, request["requestId"], idempotency_key="tax-packet-return"
    )
    data = service.download_return_artifact(owner, request["requestId"], artifact["artifactId"])
    resources = json.loads(data)["resources"]
    assert artifact["rowCounts"] == counts
    [correction] = resources["tax_handoff_evidence_link_changes"]["rows"]
    assert correction["reason"] == "반환 자료에도 정정 이력을 보존합니다"
    assert correction["version"] == 1 and correction["active"] is False
    rows = resources["tax_handoff_packets"]["rows"]
    assert len(rows) == 1 and str(rows[0]["packet_ref"]) == command["packet_ref"]
    content = base64.b64decode(rows[0]["contentBase64"], validate=True)
    assert hashlib.sha256(content).hexdigest() == packet["content_sha256"]
    assert content == storage.blobs[_stored(admin, command["packet_ref"])["blob_key"]]
    assert "blob_key" not in data.decode() and "pending_content" not in data.decode()
    with pytest.raises(psycopg.Error, match="offboarding or closed"):
        admin.execute(
            "INSERT INTO tax_handoff_recipients "
            "(tenant_id,store_id,recipient_ref,display_name,created_by,"
            "created_at) VALUES(%s,%s,%s,'blocked','tax-owner',%s)",
            (DB_TENANT_A, DB_STORE_A, str(uuid4()), _NOW),
        )


@pytest.mark.parametrize(
    "limits,status",
    [({"max_packets": 0}, 422), ({"max_bytes": 1}, 422), ({"max_per_hour": 0}, 429)],
)
def test_creation_limits_reject_before_any_packet_or_object_is_saved(
    packet_world, app_conn_factory, limits, status
):
    _, admin, storage = packet_world
    source = PostgresTaxHandoffSource(
        app_conn_factory, finance=PostgresFinanceService(app_conn_factory, clock=lambda: _NOW)
    )
    repository = PostgresTaxHandoffPackets(
        app_conn_factory, source=source, storage=storage, clock=lambda: _NOW, **limits
    )
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _: ProductIdentity(
                DB_TENANT_A, "tax-owner", "owner", DB_STORE_A
            ),
            tax_handoff_packet_service=TaxHandoffPacketService(repository, clock=lambda: _NOW),
        )
    )
    command = _configure(client)
    response = client.post(f"{BASE}/packets", headers=_headers("owner"), json=command)
    assert response.status_code == status, response.text
    assert admin.execute("SELECT count(*) AS n FROM tax_handoff_packets").fetchone()["n"] == 0
    assert not storage.blobs


def test_row_lock_privilege_does_not_allow_modifying_recipient_history(
    packet_world, app_conn_factory
):
    client, _, _ = packet_world
    command = _configure(client)
    with app_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, actor_id="tax-owner", actor_role="owner").apply(conn)
        with pytest.raises(psycopg.errors.RestrictViolation, match="append-only"):
            conn.execute(
                "UPDATE tax_handoff_recipients SET created_at=created_at WHERE recipient_ref=%s",
                (command["recipient_ref"],),
            )


def test_first_visit_workspace_is_empty_instead_of_not_found(packet_world):
    client, _, storage = packet_world
    response = client.get(
        BASE + "/workspace",
        headers=_headers("owner"),
        params={
            "store_id": DB_STORE_A,
            "period_start": _START.isoformat(),
            "period_end": _END.isoformat(),
        },
    )
    assert response.status_code == 200, response.text
    state = response.json()
    assert state["store_id"] == DB_STORE_A and state["policy"] is None
    assert state["recipients"] == state["documents"] == state["links"] == state["packets"] == []
    assert not storage.reads and response.headers["cache-control"] == "no-store"


def test_revisit_restores_the_exact_saved_approval_and_handover_without_blob_reads(
    packet_world, world, app_conn_factory
):
    client, _, storage = packet_world
    command, packet = _complete_packet(packet_world, world)
    params = {name: command[name] for name in ("store_id", "period_start", "period_end")}
    reads = len(storage.reads)
    response = client.get(BASE + "/workspace", headers=_headers("owner"), params=params)
    assert response.status_code == 200, response.text
    state = response.json()
    assert state["policy"]["policy_ref"] == packet["policy_ref"]
    assert state["recipients"][0]["display_name"] == "합성 세무 담당자"
    assert len(state["links"]) == len(state["documents"]) == len(state["packets"]) == 1
    saved = state["packets"][0]
    assert saved["packet_ref"] == command["packet_ref"] and saved["storage_state"] == "ready"
    assert saved["fingerprint"] == packet["fingerprint"] and saved["restriction"] is None
    assert saved["latest_approval"]["packet_fingerprint"] == packet["fingerprint"]
    assert saved["latest_owner_report"]["approval_ref"] == saved["latest_approval"]["approval_ref"]
    assert not saved["latest_owner_report"]["recipient_acknowledged"]
    restarted = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _: ProductIdentity(
                DB_TENANT_A, "tax-owner", "owner", DB_STORE_A
            ),
            tax_handoff_packet_service=composition.build_tax_handoff_packet_service(
                app_conn_factory, storage=storage, clock=lambda: _NOW
            ),
        )
    )
    again = restarted.get(BASE + "/workspace", headers=_headers("owner"), params=params)
    assert again.status_code == 200 and again.json() == state, again.text
    assert len(storage.reads) == reads


def test_workspace_rechecks_current_membership_and_preserves_withdrawn_history(packet_world):
    client, admin, _ = packet_world
    command = _configure(client)
    prepared = client.post(BASE + "/packets", headers=_headers("owner"), json=command)
    assert prepared.status_code == 200, prepared.text
    revoked = client.post(
        f"{BASE}/recipients/{command['recipient_ref']}/revoke",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A},
    )
    assert revoked.status_code == 200, revoked.text
    params = {name: command[name] for name in ("store_id", "period_start", "period_end")}
    response = client.get(BASE + "/workspace", headers=_headers("owner"), params=params)
    assert response.status_code == 200, response.text
    assert response.json()["packets"][0]["restriction"] == "recipient_revoked"
    assert response.json()["recipients"][0]["revoked_at"]
    for token in ("staff", "other"):
        denied = client.get(BASE + "/workspace", headers=_headers(token), params=params)
        assert denied.status_code == 403, denied.text
    admin.execute("UPDATE tenant_memberships SET role='staff' WHERE user_id='tax-owner'")
    denied = client.get(BASE + "/workspace", headers=_headers("owner"), params=params)
    assert denied.status_code == 403, denied.text


@pytest.mark.parametrize("change", ["store", "purge", "manifest"])
def test_returned_packet_cannot_restore_originals_after_source_access_changes(
    packet_world, world, app_conn_factory, change
):
    from psycopg.rows import dict_row
    from src.domain.services.governance import GovernanceConflict
    from src.infrastructure.governance.return_artifact import capture_tax_packets

    _, admin, storage = packet_world
    _complete_packet(packet_world, world)
    track = admin.execute("SELECT track_id::text FROM tax_handoff_evidence_links").fetchone()[
        "track_id"
    ]
    if change == "store":
        admin.execute("UPDATE okf_ingest_jobs SET store_id=%s WHERE track_id=%s", (_STORE_C, track))
    elif change == "purge":
        admin.execute(
            "UPDATE okf_ingest_jobs SET status='purge_pending' WHERE track_id=%s", (track,)
        )
    else:
        admin.execute(
            "UPDATE document_page_manifests SET digest=%s WHERE track_id=%s", ("f" * 64, track)
        )
    reads = len(storage.reads)
    with app_conn_factory() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(DB_TENANT_A, actor_id="tax-owner", actor_role="owner").apply(conn)
        with pytest.raises(GovernanceConflict, match="original source"):
            capture_tax_packets(
                cur,
                {
                    "tenant_id": DB_TENANT_A,
                    "store_id": DB_STORE_A,
                    "return_cutoff_at": datetime.now(UTC),
                },
                storage,
            )
    assert len(storage.reads) == reads, (
        "withdrawn source must be denied before reading its copied ZIP"
    )
