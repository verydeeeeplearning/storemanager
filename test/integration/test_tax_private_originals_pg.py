"""세무 원본은 일반 지식 잡 없이 저장하고 서버 바이트로 재개해야 합니다.

실제 PG·HTTP와 엄격한 저장소 대역을 사용합니다. 실제 모델·공급자를 실행하지 않습니다.
"""

import base64
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4
from zipfile import ZipFile

import psycopg
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.tax_handoff_packets import TaxHandoffPacketService
from src.domain.services.governance import GovernanceConflict
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.main import create_app
from src.infrastructure.governance.store import PostgresGovernanceService
from src.infrastructure.okf.ingest_queue import PostgresKnowledgeIngestion
from src.infrastructure.persistence.tax_handoff_packets import PostgresTaxHandoffPackets
from src.infrastructure.persistence.tax_handoff_repository import PostgresTaxHandoffSource
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_tax_evidence_upload_scope_pg import CONTENT, _body
from test.integration.test_tax_evidence_upload_scope_pg import upload_world as upload_world
from test.integration.test_tax_handoff_packets_pg import BASE, _configure
from test.integration.test_tax_handoff_pg import _END, _START, _STORE_C, _headers
from test.integration.test_tax_handoff_pg import world as world

pytestmark = pytest.mark.integration
PATH = "/v1/finance/tax-handoff/originals"


def no_knowledge_ingestion(*args, **kwargs):
    raise AssertionError("a private tax original must not enter general knowledge ingestion")


def test_private_tax_original_is_stored_without_a_general_knowledge_job(upload_world, monkeypatch):
    clients, admin, storage = upload_world
    client = clients()
    monkeypatch.setattr(PostgresKnowledgeIngestion, "enqueue", no_knowledge_ingestion)
    response = client.post(PATH, headers=_headers("owner"), json=_body())
    assert response.status_code == 201, response.text
    original = response.json()
    assert original["storage_state"] == "ready"
    assert original["original_sha256"] == hashlib.sha256(CONTENT).hexdigest()
    assert original["byte_size"] == len(CONTENT)
    assert admin.execute("SELECT count(*) AS n FROM okf_ingest_jobs").fetchone()["n"] == 0
    assert len(storage.blobs) == 1 and list(storage.blobs.values()) == [CONTENT]


def test_pending_tax_original_retries_from_the_same_server_bytes(upload_world, monkeypatch):
    clients, admin, storage = upload_world
    client = clients()
    monkeypatch.setattr(PostgresKnowledgeIngestion, "enqueue", no_knowledge_ingestion)
    put = storage.put

    def outage(*args, **kwargs):
        raise OSError("synthetic object storage outage")

    monkeypatch.setattr(storage, "put", outage)
    response = client.post(PATH, headers=_headers("owner"), json=_body())
    assert response.status_code == 201, response.text
    before = response.json()
    assert before["storage_state"] == "pending"
    assert not storage.blobs
    monkeypatch.setattr(storage, "put", put)
    retried = clients().post(
        PATH + f"/{before['original_ref']}/retry",
        headers=_headers("owner"),
        json={"store_id": before["store_id"]},
    )
    assert retried.status_code == 200, retried.text
    after = retried.json()
    assert after["original_ref"] == before["original_ref"]
    assert after["original_sha256"] == before["original_sha256"]
    assert after["storage_state"] == "ready"
    assert len(storage.blobs) == 1 and list(storage.blobs.values()) == [CONTENT]
    assert admin.execute("SELECT count(*) AS n FROM okf_ingest_jobs").fetchone()["n"] == 0


def test_private_original_reaches_workspace_link_and_exact_packet_bytes(upload_world):
    clients, admin, _ = upload_world
    client = clients()
    uploaded = client.post(PATH, headers=_headers("owner"), json=_body())
    assert uploaded.status_code == 201, uploaded.text
    original = uploaded.json()
    command = _configure(client)
    loaded = client.get(
        BASE + "/workspace",
        headers=_headers("owner"),
        params={
            "store_id": DB_STORE_A,
            "period_start": _START.isoformat(),
            "period_end": _END.isoformat(),
        },
    )
    assert loaded.status_code == 200, loaded.text
    assert [item["original_ref"] for item in loaded.json()["originals"]] == [
        original["original_ref"]
    ]
    assert [item["track_id"] for item in loaded.json()["documents"]] == [original["original_ref"]]
    linked = client.post(
        BASE + "/evidence-links",
        headers=_headers("owner"),
        json={
            "store_id": DB_STORE_A,
            "link_ref": str(uuid4()),
            "track_id": original["original_ref"],
            "period_start": command["period_start"],
            "period_end": command["period_end"],
            "kind_key": "sales",
        },
    )
    assert linked.status_code == 200, linked.text
    packet = client.post(BASE + "/packets", headers=_headers("owner"), json=command)
    assert packet.status_code == 200, packet.text
    downloaded = client.get(
        BASE + f"/packets/{command['packet_ref']}/file",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A},
    )
    assert downloaded.status_code == 200, downloaded.text
    with ZipFile(io.BytesIO(downloaded.content)) as archive:
        originals = [name for name in archive.namelist() if name.startswith("documents/")]
        assert len(originals) == 1 and archive.read(originals[0]) == CONTENT
    source = admin.execute("SELECT * FROM tax_handoff_document_sources").fetchone()
    assert source["legacy_track_id"] is None
    assert str(source["private_original_ref"]) == original["original_ref"]
    assert not packet.json()["professional_review_done"]


def test_private_replay_keeps_first_metadata_and_different_stores_get_distinct_ids(upload_world):
    clients, admin, storage = upload_world
    client = clients()
    first = client.post(PATH, headers=_headers("owner"), json=_body()).json()
    replay = client.post(PATH, headers=_headers("owner"), json=_body(markdown=True))
    assert replay.status_code == 201, replay.text
    assert replay.json() == first
    second = client.post(PATH, headers=_headers("owner"), json=_body(_STORE_C))
    assert second.status_code == 201, second.text
    assert second.json()["original_ref"] != first["original_ref"]
    assert admin.execute("SELECT count(*) n FROM tax_handoff_originals").fetchone()["n"] == 2
    assert len(storage.blobs) == 2


def test_lost_storage_ack_verifies_the_same_object_without_duplicate_writes(
    upload_world, monkeypatch
):
    clients, admin, storage = upload_world
    put = storage.put
    writes = []

    def lost(key, data, **kwargs):
        writes.append(key)
        put(key, data, **kwargs)
        raise OSError("synthetic lost upload acknowledgement")

    monkeypatch.setattr(storage, "put", lost)
    client = clients()
    first = client.post(PATH, headers=_headers("owner"), json=_body())
    assert first.status_code == 201 and first.json()["storage_state"] == "ready", first.text
    second = client.post(PATH, headers=_headers("owner"), json=_body())
    assert second.json() == first.json() and len(writes) == 1
    assert (
        admin.execute("SELECT count(*) n FROM tax_handoff_original_storage_attempts").fetchone()[
            "n"
        ]
        == 1
    )


def test_corrupt_object_never_becomes_ready_and_pending_input_remains(upload_world, monkeypatch):
    clients, admin, storage = upload_world
    put = storage.put
    monkeypatch.setattr(storage, "put", lambda key, data, **kwargs: put(key, b"corrupt", **kwargs))
    response = clients().post(PATH, headers=_headers("owner"), json=_body())
    assert response.status_code == 201 and response.json()["storage_state"] == "pending", (
        response.text
    )
    row = admin.execute(
        "SELECT pending_content,storage_state FROM tax_handoff_originals"
    ).fetchone()
    assert row["storage_state"] == "pending" and bytes(row["pending_content"]) == CONTENT


def test_private_status_and_retry_recheck_current_membership_before_reading_bytes(
    upload_world, monkeypatch
):
    clients, admin, storage = upload_world
    monkeypatch.setattr(storage, "put", lambda *args, **kwargs: (_ for _ in ()).throw(OSError()))
    client = clients()
    original = client.post(PATH, headers=_headers("owner"), json=_body()).json()
    before = len(storage.reads)
    admin.execute("UPDATE tenant_memberships SET role='staff' WHERE user_id='tax-owner'")
    for suffix, body in (("", None), ("/retry", {"store_id": DB_STORE_A})):
        url = PATH + "/" + original["original_ref"] + suffix
        response = (
            client.get(url, headers=_headers("owner"), params={"store_id": DB_STORE_A})
            if body is None
            else client.post(url, headers=_headers("owner"), json=body)
        )
        assert response.status_code == 403, response.text
    assert len(storage.reads) == before


@pytest.mark.parametrize("storage_pending", [False, True])
def test_private_original_and_attempts_return_verified_bytes_and_remain_held_for_purge(
    upload_world,
    app_conn_factory,
    admin_conn_factory,
    monkeypatch,
    storage_pending,
):
    clients, _, storage = upload_world
    if storage_pending:
        monkeypatch.setattr(
            storage, "put", lambda *args, **kwargs: (_ for _ in ()).throw(OSError())
        )
    client = clients()
    response = client.post(PATH, headers=_headers("owner"), json=_body())
    assert response.status_code == 201, response.text
    original = response.json()
    service = PostgresGovernanceService(app_conn_factory, admin_conn_factory, storage=storage)
    owner = ProductIdentity(DB_TENANT_A, "tax-owner", "owner", DB_STORE_A)
    kinds = ("tax_handoff_originals", "tax_handoff_original_storage_attempts")
    purge = service.plan_purge(
        owner,
        scope_kind="store",
        store_id=DB_STORE_A,
        legal_hold_state="clear",
        legal_hold_ref="synthetic://clear",
        resource_kinds=kinds,
        authority_ref="synthetic://private-tax-purge",
    )
    service.approve_purge(
        owner,
        purge["requestId"],
        manifest_digest=purge["manifestDigest"],
        approval_ref="synthetic://private-tax-purge-approved",
    )
    result = service.execute_purge(owner, purge["requestId"])
    assert result["counts"]["completed"] == 0 and result["counts"]["held"] == 2
    cutoff = datetime.now(UTC)
    request = service.request_store_offboarding(
        owner,
        store_id=DB_STORE_A,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=kinds,
        authority_ref="synthetic://private-tax-return",
    )
    service.approve_store_offboarding(owner, request["requestId"])
    service.activate_store_offboarding(owner, request["requestId"])
    if not storage_pending:
        key = next(iter(storage.blobs))
        storage.blobs[key] = b"synthetic corrupt private original"
        with pytest.raises(GovernanceConflict, match="bytes differ"):
            service.prepare_return_artifact(
                owner, request["requestId"], idempotency_key="private-original-return"
            )
        storage.blobs[key] = CONTENT
    # 반환 준비는 승인된 범위와 현재 신원으로 실행하며 원본 전체 바이트를 검증합니다.
    artifact = service.prepare_return_artifact(
        owner, request["requestId"], idempotency_key="private-original-return"
    )
    returned = json.loads(
        service.download_return_artifact(owner, request["requestId"], artifact["artifactId"])
    )
    rows = returned["resources"]["tax_handoff_originals"]["rows"]
    assert len(rows) == 1 and rows[0]["original_ref"] == original["original_ref"]
    assert base64.b64decode(rows[0]["contentBase64"], validate=True) == CONTENT
    attempts = returned["resources"]["tax_handoff_original_storage_attempts"]["rows"]
    assert len(attempts) == 1
    assert attempts[0]["outcome"] == ("unconfirmed" if storage_pending else "confirmed")
    assert list(storage.blobs.values()) == ([] if storage_pending else [CONTENT])


def test_private_evidence_withdraw_restore_keeps_old_packet_invalid(upload_world):
    from test.integration.test_tax_evidence_changes_pg import change, change_command, workspace

    clients, _, _ = upload_world
    client = clients()
    original = client.post(PATH, headers=_headers("owner"), json=_body()).json()
    command = _configure(client)
    link_ref = str(uuid4())
    linked = client.post(
        BASE + "/evidence-links",
        headers=_headers("owner"),
        json={
            **{key: command[key] for key in ("store_id", "period_start", "period_end")},
            "link_ref": link_ref,
            "track_id": original["original_ref"],
            "kind_key": "sales",
        },
    )
    assert linked.status_code == 200, linked.text
    first = client.post(BASE + "/packets", headers=_headers("owner"), json=command)
    assert first.status_code == 200, first.text
    assert change(client, link_ref, change_command()).status_code == 200
    assert workspace(client, command)["packets"][0]["restriction"] == "evidence_changed"
    assert change(client, link_ref, change_command(version=2, active=True)).status_code == 200
    assert (
        client.get(
            BASE + f"/packets/{command['packet_ref']}/file",
            headers=_headers("owner"),
            params={"store_id": DB_STORE_A},
        ).status_code
        == 409
    )
    fresh = client.post(
        BASE + "/packets", headers=_headers("owner"), json={**command, "packet_ref": str(uuid4())}
    )
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["evidence_revision"] != first.json()["evidence_revision"]
    assert fresh.json()["missing_kinds"] == []


def test_pending_private_original_is_not_linkable_through_http_or_direct_sql(
    upload_world, app_conn_factory, monkeypatch
):
    clients, admin, storage = upload_world
    monkeypatch.setattr(storage, "put", lambda *args, **kwargs: (_ for _ in ()).throw(OSError()))
    client = clients()
    original = client.post(PATH, headers=_headers("owner"), json=_body()).json()
    assert original["storage_state"] == "pending"
    command = _configure(client)
    body = {
        **{key: command[key] for key in ("store_id", "period_start", "period_end")},
        "link_ref": str(uuid4()),
        "track_id": original["original_ref"],
        "kind_key": "sales",
    }
    response = client.post(BASE + "/evidence-links", headers=_headers("owner"), json=body)
    assert response.status_code == 409, response.text
    with app_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, actor_id="tax-owner", actor_role="owner").apply(conn)
        conn.execute(
            "INSERT INTO tax_handoff_document_sources "
            "(tenant_id,store_id,document_ref,private_original_ref,created_by,created_at) "
            "VALUES(%s,%s,%s,%s,'tax-owner',statement_timestamp())",
            (DB_TENANT_A, DB_STORE_A, original["original_ref"], original["original_ref"]),
        )
        with pytest.raises(psycopg.errors.ForeignKeyViolation, match="available original"):
            conn.execute(
                "INSERT INTO tax_handoff_evidence_links "
                "(tenant_id,store_id,link_ref,track_id,period_start,period_end,kind_key,"
                "created_by,created_at) VALUES(%s,%s,%s,%s,%s,%s,'sales','tax-owner',now())",
                (DB_TENANT_A, DB_STORE_A, body["link_ref"], original["original_ref"], _START, _END),
            )
    assert admin.execute("SELECT count(*) n FROM tax_handoff_evidence_links").fetchone()["n"] == 0


@pytest.mark.parametrize("role", ["store_manager", "staff", "auditor"])
def test_private_original_http_denies_non_owner_before_storage(upload_world, role):
    clients, admin, storage = upload_world
    actor_id = {"store_manager": "tax-manager", "staff": "tax-staff", "auditor": "tax-auditor"}[
        role
    ]
    client = clients(actor=ProductIdentity(DB_TENANT_A, actor_id, role, DB_STORE_A))
    response = client.post(PATH, headers=_headers("owner"), json=_body())
    assert response.status_code == 403, response.text
    assert not storage.blobs and not storage.reads
    assert admin.execute("SELECT count(*) n FROM tax_handoff_originals").fetchone()["n"] == 0


@pytest.mark.parametrize(
    "extra",
    [
        {"created_by": "forged"},
        {"storage_state": "ready"},
        {"original_ref": str(uuid4())},
        {"manifest_sha256": "a" * 64},
        {"pending_content": "forged"},
    ],
)
def test_private_original_http_rejects_caller_authority_fields(upload_world, extra):
    clients, admin, storage = upload_world
    response = clients().post(PATH, headers=_headers("owner"), json={**_body(), **extra})
    assert response.status_code == 422, response.text
    assert not storage.blobs
    assert admin.execute("SELECT count(*) n FROM tax_handoff_originals").fetchone()["n"] == 0


def test_private_original_status_and_retry_cannot_cross_store_or_tenant(upload_world):
    clients, _, storage = upload_world
    original = clients().post(PATH, headers=_headers("owner"), json=_body()).json()
    before = list(storage.reads)
    for actor, store, status in (
        (ProductIdentity(DB_TENANT_A, "tax-owner", "owner"), _STORE_C, 404),
        (ProductIdentity(DB_TENANT_B, "tax-other", "owner"), DB_STORE_B, 404),
        (ProductIdentity(DB_TENANT_A, "tax-owner", "owner", _STORE_C), DB_STORE_A, 403),
    ):
        client = clients(actor=actor)
        url = PATH + "/" + original["original_ref"]
        assert (
            client.get(url, headers=_headers("owner"), params={"store_id": store}).status_code
            == status
        )
        assert (
            client.post(
                url + "/retry", headers=_headers("owner"), json={"store_id": store}
            ).status_code
            == status
        )
    assert storage.reads == before


def limited_client(app_conn_factory, storage, **limits):
    def clock():
        return datetime.now(UTC)

    source = PostgresTaxHandoffSource(
        app_conn_factory, finance=PostgresFinanceService(app_conn_factory, clock=clock)
    )
    repository = PostgresTaxHandoffPackets(
        app_conn_factory, source=source, storage=storage, clock=clock, **limits
    )
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _: ProductIdentity(DB_TENANT_A, "tax-owner", "owner"),
            tax_handoff_packet_service=TaxHandoffPacketService(repository, clock=clock),
        )
    )


@pytest.mark.parametrize(
    "limits,status,pending",
    [
        ({"max_packets": 0}, 422, 0),
        ({"max_bytes": 1}, 422, 0),
        ({"max_per_hour": 0}, 429, 1),
    ],
)
def test_private_original_limits_precede_storage_and_keep_committed_retry_input(
    upload_world, app_conn_factory, limits, status, pending
):
    _, admin, storage = upload_world
    client = limited_client(app_conn_factory, storage, **limits)
    response = client.post(PATH, headers=_headers("owner"), json=_body())
    assert response.status_code == status, response.text
    assert not storage.blobs and not storage.reads
    assert admin.execute("SELECT count(*) n FROM tax_handoff_originals").fetchone()["n"] == pending
    assert (
        admin.execute("SELECT count(*) n FROM tax_handoff_original_storage_attempts").fetchone()[
            "n"
        ]
        == 0
    )


def test_concurrent_private_originals_share_the_tenant_holding_limit(
    upload_world, app_conn_factory
):
    _, admin, storage = upload_world
    client = limited_client(app_conn_factory, storage, max_packets=1)
    with client, ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda data: client.post(PATH, headers=_headers("owner"), json=_body(data=data)),
                (CONTENT, b"different synthetic private original"),
            )
        )
    assert sorted(result.status_code for result in results) == [201, 422]
    assert admin.execute("SELECT count(*) n FROM tax_handoff_originals").fetchone()["n"] == 1
    assert len(storage.blobs) == 1


def test_private_original_rls_and_immutable_storage_confirmation(upload_world, app_conn_factory):
    clients, _, _ = upload_world
    original = clients().post(PATH, headers=_headers("owner"), json=_body()).json()
    for tenant, actor_id, role, expected in (
        (DB_TENANT_A, "tax-owner", "owner", 1),
        (DB_TENANT_A, "tax-manager", "store_manager", 0),
        (DB_TENANT_B, "tax-other", "owner", 0),
        (DB_TENANT_A, "absent-owner", "owner", 0),
    ):
        with app_conn_factory() as conn:
            GucTenantScope(tenant, actor_id=actor_id, actor_role=role).apply(conn)
            for table in ("tax_handoff_originals", "tax_handoff_original_storage_attempts"):
                assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == expected
    for query in (
        "UPDATE tax_handoff_originals SET filename='forged'",
        "DELETE FROM tax_handoff_originals",
        "UPDATE tax_handoff_originals SET stored_at=stored_at",
        "UPDATE tax_handoff_original_storage_attempts SET outcome='unconfirmed'",
    ):
        with app_conn_factory() as conn:
            GucTenantScope(DB_TENANT_A, actor_id="tax-owner", actor_role="owner").apply(conn)
            with pytest.raises(
                (psycopg.errors.InsufficientPrivilege, psycopg.errors.RestrictViolation)
            ):
                conn.execute(query)
    with app_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, actor_id="tax-owner", actor_role="owner").apply(conn)
        with pytest.raises(psycopg.errors.CheckViolation, match="creator"):
            conn.execute(
                "INSERT INTO tax_handoff_original_storage_attempts "
                "(tenant_id,store_id,attempt_ref,original_ref,created_by,created_at,outcome) "
                "VALUES(%s,%s,%s,%s,'forged',statement_timestamp(),'started')",
                (DB_TENANT_A, DB_STORE_A, str(uuid4()), original["original_ref"]),
            )
