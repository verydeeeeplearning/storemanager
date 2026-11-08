"""정상 업로드의 매장 신원·기존 원본·상한을 실제 PG와 HTTP로 확인합니다.

저장소·신원 해석·문서 파서는 합성 대역입니다. 실제 모델·LightRAG·공급자는 실행하지 않습니다.
"""

import base64
import hashlib
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from time import monotonic, sleep
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.document_revision import DocumentManifest
from src.domain.services.knowledge_upload_policy import document_identity_for, storage_key_for
from src.domain.value_objects.knowledge import DocumentRef
from src.infrastructure.api.knowledge import PostgresKnowledgeUploadService
from src.infrastructure.api.main import create_app
from src.infrastructure.composition import tax_handoff as composition
from src.infrastructure.okf.ingest_queue import PostgresKnowledgeIngestion
from src.infrastructure.okf.ingest_worker import drain_ingest_jobs

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.fakes import InMemoryPhotoStorage
from test.integration.test_tax_handoff_packets_pg import BASE, _configure
from test.integration.test_tax_handoff_pg import _END, _START, _STORE_C, _headers
from test.integration.test_tax_handoff_pg import world as world

pytestmark = pytest.mark.integration
CONTENT = b"same synthetic September sales evidence\n"


def _body(store=DB_STORE_A, *, markdown=False, data=CONTENT):
    return {
        "storeId": store,
        "filename": "evidence.md" if markdown else "evidence.txt",
        "contentType": "text/markdown" if markdown else "text/plain",
        "contentBase64": base64.b64encode(data).decode("ascii"),
    }


@pytest.fixture
def upload_world(world, app_conn_factory):
    _, admin = world
    storage = InMemoryPhotoStorage({})
    identity = ProductIdentity(DB_TENANT_A, "tax-owner", "owner")

    def client(*, actor=identity, **limits):
        return TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda token: actor,
                knowledge_upload_service=PostgresKnowledgeUploadService(
                    app_conn_factory,
                    storage=storage,
                    ingestion=PostgresKnowledgeIngestion(app_conn_factory),
                    **limits,
                ),
                tax_handoff_service=composition.build_tax_handoff_service(
                    app_conn_factory,
                    clock=lambda: datetime.now(UTC),
                ),
                tax_handoff_packet_service=composition.build_tax_handoff_packet_service(
                    app_conn_factory,
                    storage=storage,
                    clock=lambda: datetime.now(UTC),
                ),
            )
        )

    return client, admin, storage


def _upload(client, body):
    response = client.post("/v1/knowledge/documents", headers=_headers("owner"), json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _processed(admin):
    seen = []

    def parse(job):
        seen.append((str(job["track_id"]), job["doc_id"], job["store_id"]))
        return DocumentManifest.from_pages({0: CONTENT.decode("utf8")})

    result = drain_ingest_jobs(admin, ingest=parse, worker_id="synthetic-tax-scope-parser")
    assert result.processed == len(seen) and result.failed == result.retryable == 0
    return seen


def test_two_store_uploads_reach_distinct_worker_jobs_and_only_the_selected_tax_original(
    upload_world,
):
    clients, admin, storage = upload_world
    client = clients()
    first = _upload(client, _body())
    second = _upload(client, _body(_STORE_C))
    assert first["contentHash"] == second["contentHash"]
    assert first["trackId"] != second["trackId"]
    assert first["docId"] != second["docId"]
    seen = _processed(admin)
    assert set(seen) == {
        (first["trackId"], first["docId"], DB_STORE_A),
        (second["trackId"], second["docId"], _STORE_C),
    }
    command = _configure(client)
    link = {
        "store_id": DB_STORE_A,
        "kind_key": "sales",
        "period_start": command["period_start"],
        "period_end": command["period_end"],
    }
    foreign = client.post(
        BASE + "/evidence-links",
        headers=_headers("owner"),
        json={**link, "link_ref": str(uuid4()), "track_id": second["trackId"]},
    )
    assert foreign.status_code == 409, foreign.text
    linked = client.post(
        BASE + "/evidence-links",
        headers=_headers("owner"),
        json={**link, "link_ref": str(uuid4()), "track_id": first["trackId"]},
    )
    assert linked.status_code == 200, linked.text
    packet = client.post(BASE + "/packets", headers=_headers("owner"), json=command)
    assert packet.status_code == 200, packet.text
    assert [doc["revision_ref"] for doc in packet.json()["documents"]] == [first["trackId"]]
    assert not packet.json()["professional_review_done"]
    downloaded = client.get(
        BASE + f"/packets/{command['packet_ref']}/file",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A},
    )
    assert downloaded.status_code == 200, downloaded.text
    with ZipFile(io.BytesIO(downloaded.content)) as archive:
        originals = [name for name in archive.namelist() if name.startswith("documents/")]
        assert len(originals) == 1 and archive.read(originals[0]) == CONTENT
    assert storage.get(second["storageKey"]) == CONTENT
    purged = client.delete("/v1/knowledge/documents/" + first["docId"], headers=_headers("owner"))
    assert purged.status_code == 202, purged.text
    assert (
        admin.execute(
            "SELECT status FROM okf_ingest_jobs WHERE track_id=%s", (second["trackId"],)
        ).fetchone()["status"]
        == "processed"
    )


@pytest.mark.parametrize("same_store", [True, False])
def test_legacy_original_is_reused_only_in_its_original_store(
    upload_world,
    app_conn_factory,
    same_store,
):
    clients, admin, storage = upload_world
    client = clients()
    digest = hashlib.sha256(CONTENT).hexdigest()
    key = storage_key_for(
        tenant_id=DB_TENANT_A, store_id=DB_STORE_A, content_hash=digest, extension="txt"
    )
    storage.put(key, CONTENT, content_type="text/plain")
    # 이전 릴리스가 사용한 포트 입력으로 원본을 심으며 기존 행을 다시 쓰지 않습니다.
    legacy = DocumentRef(
        tenant_id=DB_TENANT_A,
        scope="tenant",
        doc_id=digest,
        storage_key=key,
        content_type="text/plain",
        content_hash=digest,
        source_type="manual",
        trust_level="tenant_admin",
        review_status="approved",
        sensitivity="internal",
        uploader_actor_id="tax-owner",
        uploader_role="owner",
        store_id=DB_STORE_A,
        size_bytes=len(CONTENT),
    )
    track = PostgresKnowledgeIngestion(app_conn_factory).enqueue(legacy, idempotency_key=digest)
    first = {"trackId": track, "contentHash": digest}
    store = DB_STORE_A if same_store else _STORE_C
    again = _upload(client, _body(store))
    assert (again["trackId"] == first["trackId"]) is same_store
    assert again["docId"] == (
        first["contentHash"]
        if same_store
        else document_identity_for(
            tenant_id=DB_TENANT_A,
            store_id=store,
            content_hash=first["contentHash"],
        )
    )
    assert (
        admin.execute(
            "SELECT doc_id FROM okf_ingest_jobs WHERE track_id=%s", (first["trackId"],)
        ).fetchone()["doc_id"]
        == first["contentHash"]
    )


def test_tenant_wide_upload_and_store_upload_do_not_share_the_same_track(upload_world):
    clients, _, _ = upload_world
    client = clients()
    shared = _upload(client, _body(None))
    store = _upload(client, _body())
    assert shared["contentHash"] == store["contentHash"]
    assert shared["trackId"] != store["trackId"]


def test_replay_keeps_original_metadata_and_reports_the_actual_worker_result(upload_world):
    clients, admin, storage = upload_world
    client = clients()
    first = _upload(client, _body())
    assert len(_processed(admin)) == 1
    again = _upload(client, _body(markdown=True))
    assert again["trackId"] == first["trackId"]
    assert again["storageKey"] == first["storageKey"]
    assert again["ingestStatus"] == "processed"
    assert len(storage.blobs) == 1
    row = admin.execute(
        "SELECT content_type,idempotency_key FROM okf_ingest_jobs WHERE track_id=%s",
        (first["trackId"],),
    ).fetchone()
    assert row["content_type"] == "text/plain" and row["idempotency_key"] == first["docId"]


def test_revoked_tenant_owner_cannot_replay_or_create_a_global_upload(upload_world):
    clients, admin, storage = upload_world
    client = clients()
    _upload(client, _body(None))
    before = dict(storage.blobs)
    admin.execute("UPDATE tenant_memberships SET role='staff' WHERE user_id='tax-owner'")
    for body in (_body(None), _body(None, data=CONTENT + b"new")):
        response = client.post("/v1/knowledge/documents", headers=_headers("owner"), json=body)
        assert response.status_code == 403, response.text
    assert storage.blobs == before
    assert admin.execute("SELECT count(*) AS n FROM okf_upload_events").fetchone()["n"] == 1


def test_job_status_checks_current_membership_and_the_original_store(upload_world):
    clients, admin, _ = upload_world
    owner = clients()
    own = _upload(owner, _body())
    foreign = _upload(owner, _body(_STORE_C))
    shared = _upload(owner, _body(None))
    manager = clients(
        actor=ProductIdentity(DB_TENANT_A, "tax-manager", "store_manager", DB_STORE_A)
    )
    path = "/v1/knowledge/ingest-jobs/"
    readable = manager.get(path + own["trackId"], headers=_headers("owner"))
    assert readable.status_code == 200, readable.text
    assert readable.json()["storeId"] == DB_STORE_A
    assert readable.json()["ingestStatus"] == "pending"
    for item in (foreign, shared):
        response = manager.get(path + item["trackId"], headers=_headers("owner"))
        assert response.status_code == 404, response.text
    assert owner.get(path + foreign["trackId"], headers=_headers("owner")).status_code == 200
    admin.execute("UPDATE tenant_memberships SET role='staff' WHERE user_id='tax-owner'")
    response = owner.get(path + own["trackId"], headers=_headers("owner"))
    assert response.status_code == 404, response.text


def test_workspace_reloads_pending_and_failed_jobs_without_admitting_unprocessed_evidence(
    upload_world,
):
    clients, admin, _ = upload_world
    client = clients()
    own = _upload(client, _body())
    foreign = _upload(client, _body(_STORE_C))
    shared = _upload(client, _body(None))
    other = clients(actor=ProductIdentity(DB_TENANT_B, "tax-other", "owner", DB_STORE_B))
    outside = _upload(other, _body(DB_STORE_B))
    query = {
        "store_id": DB_STORE_A,
        "period_start": _START.isoformat(),
        "period_end": _END.isoformat(),
    }
    loaded = client.get(BASE + "/workspace", headers=_headers("owner"), params=query)
    assert loaded.status_code == 200, loaded.text
    jobs = {job["track_id"]: job for job in loaded.json()["uploads"]}
    assert set(jobs) == {own["trackId"], shared["trackId"]}
    assert foreign["trackId"] not in jobs and outside["trackId"] not in jobs
    assert all(job["ingest_status"] == "pending" for job in jobs.values())
    assert loaded.json()["documents"] == []

    def failed(job):
        assert str(job["track_id"]) == own["trackId"]
        raise RuntimeError("synthetic parser outage")

    drained = drain_ingest_jobs(
        admin, ingest=failed, worker_id="synthetic-failed-tax-parser", max_jobs=1, max_attempts=1
    )
    assert drained.failed == drained.claimed == 1 and drained.processed == 0
    reloaded = clients().get(BASE + "/workspace", headers=_headers("owner"), params=query)
    assert reloaded.status_code == 200, reloaded.text
    jobs = {job["track_id"]: job for job in reloaded.json()["uploads"]}
    assert jobs[own["trackId"]]["ingest_status"] == "failed"
    assert jobs[shared["trackId"]]["ingest_status"] == "pending"
    assert all(
        set(job) == {"track_id", "store_id", "title", "uploaded_at", "ingest_status"}
        for job in jobs.values()
    )
    assert reloaded.json()["documents"] == []
    linked = client.post(
        BASE + "/evidence-links",
        headers=_headers("owner"),
        json={
            **query,
            "link_ref": str(uuid4()),
            "track_id": own["trackId"],
            "kind_key": "sales",
        },
    )
    assert linked.status_code == 409, linked.text


@pytest.mark.parametrize("mode", ["same", "quota", "rate"])
def test_concurrent_uploads_check_the_committed_original_and_tenant_limits(upload_world, mode):
    clients, admin, storage = upload_world
    caps = (
        {"max_documents": 1}
        if mode == "quota"
        else ({"max_uploads_per_hour": 1} if mode == "rate" else {})
    )
    client = clients(**caps)
    lock = f"knowledge-upload:{DB_TENANT_A}"
    admin.execute("SELECT pg_advisory_lock(hashtextextended(%s,0))", (lock,))
    second = _body(markdown=True) if mode == "same" else _body(_STORE_C)
    with client, ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(
                client.post, "/v1/knowledge/documents", headers=_headers("owner"), json=body
            )
            for body in (_body(), second)
        ]
        try:
            waiting = 0
            deadline = monotonic() + 8
            while monotonic() < deadline:
                waiting = admin.execute(
                    "SELECT count(*) AS n FROM pg_stat_activity "
                    "WHERE datname=current_database() AND usename='app' AND wait_event='advisory' "
                    "AND query LIKE 'SELECT pg_advisory_lock%'"
                ).fetchone()["n"]
                if waiting == 2:
                    break
                sleep(0.02)
            assert waiting == 2, "both requests must wait before upload admission"
        finally:
            admin.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))", (lock,))
        responses = [future.result(timeout=15) for future in futures]
    codes = sorted(response.status_code for response in responses)
    assert codes == ([201, 201] if mode == "same" else [201, 422 if mode == "quota" else 429])
    if mode == "same":
        assert responses[0].json()["trackId"] == responses[1].json()["trackId"]
        assert responses[0].json()["storageKey"] == responses[1].json()["storageKey"]
    assert admin.execute("SELECT count(*) AS n FROM okf_ingest_jobs").fetchone()["n"] == 1
    assert len(storage.blobs) == 1
    assert list(storage.blobs.values()) == [CONTENT]
