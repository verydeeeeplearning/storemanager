"""증빙 연결 철회·복원을 실제 PG 원장과 저장된 준비본에 대조합니다.

원본 스토리지와 인증 해석은 기존 합성 대역이며 외부 전달·모델 호출은 없습니다.
"""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A, DB_TENANT_B
from test.integration.test_tax_handoff_packets_pg import (
    BASE,
    _complete_packet,
    _configure,
    _document,
    _headers,
)
from test.integration.test_tax_handoff_packets_pg import packet_world as packet_world
from test.integration.test_tax_handoff_packets_pg import world as world

pytestmark = pytest.mark.integration


def link_original(packet_world):
    client, admin, storage = packet_world
    command = _configure(client)
    track, _, _ = _document(admin, storage)
    link = {
        "store_id": DB_STORE_A,
        "link_ref": str(uuid4()),
        "track_id": track,
        "kind_key": "sales",
        "period_start": command["period_start"],
        "period_end": command["period_end"],
    }
    response = client.post(BASE + "/evidence-links", headers=_headers("owner"), json=link)
    assert response.status_code == 200, response.text
    return command, link


def change_command(*, version=1, active=False):
    return {
        "store_id": DB_STORE_A,
        "change_ref": str(uuid4()),
        "expected_version": version - 1,
        "active": active,
        "reason": "  잘못 연결한 증빙 정정  ",
    }


def change(client, link_ref, command, token="owner"):
    return client.post(
        f"{BASE}/evidence-links/{link_ref}/changes", headers=_headers(token), json=command
    )


def workspace(client, command):
    response = client.get(
        BASE + "/workspace",
        headers=_headers("owner"),
        params={key: command[key] for key in ("store_id", "period_start", "period_end")},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_withdraw_restore_never_revives_the_old_packet_or_its_approval(packet_world, world):
    client, admin, storage = packet_world
    command, packet = _complete_packet(packet_world, world)
    before = workspace(client, command)
    [link] = before["links"]
    withdrawal = change_command()
    withdrawn = change(client, link["link_ref"], withdrawal)
    assert withdrawn.status_code == 200, withdrawn.text
    first = withdrawn.json()
    assert (first["version"], first["active"], first["changed_by"]) == (1, False, "tax-owner")
    assert first["reason"] == "잘못 연결한 증빙 정정"
    reads, blobs = list(storage.reads), dict(storage.blobs)
    old = f"{BASE}/packets/{command['packet_ref']}"
    assert (
        client.get(
            old + "/file", headers=_headers("owner"), params={"store_id": DB_STORE_A}
        ).status_code
        == 409
    )
    assert (
        client.post(BASE + "/packets", headers=_headers("owner"), json=command).status_code == 409
    )
    restricted = workspace(client, command)
    assert restricted["links"][0]["latest_change"] == first
    assert restricted["packets"][0]["restriction"] == "evidence_changed"
    assert storage.reads == reads and storage.blobs == blobs

    restored = change(client, link["link_ref"], change_command(version=2, active=True))
    assert restored.status_code == 200, restored.text
    # 같은 활성 증빙으로 돌아와도 예전 준비본과 승인은 다시 유효해지지 않습니다.
    assert (
        client.get(old, headers=_headers("owner"), params={"store_id": DB_STORE_A}).status_code
        == 409
    )
    approval = {
        "store_id": DB_STORE_A,
        "approval_ref": str(uuid4()),
        "expected_fingerprint": packet["fingerprint"],
    }
    assert (
        client.post(old + "/approvals", headers=_headers("owner"), json=approval).status_code == 409
    )
    assert change(client, link["link_ref"], withdrawal).json() == first
    assert workspace(client, command)["links"][0]["latest_change"] == restored.json()
    assert (
        admin.execute("SELECT count(*) AS n FROM tax_handoff_evidence_link_changes").fetchone()["n"]
        == 2
    )
    current_command = {**command, "packet_ref": str(uuid4())}
    prepared = client.post(BASE + "/packets", headers=_headers("owner"), json=current_command)
    assert prepared.status_code == 200, prepared.text
    current = prepared.json()
    assert current["evidence_revision"] != packet["evidence_revision"]
    assert current["missing_kinds"] == [] and current["fingerprint"] != packet["fingerprint"]
    assert (
        admin.execute("SELECT count(*) AS n FROM tax_handoff_packet_approvals").fetchone()["n"] == 1
    )
    assert admin.execute("SELECT count(*) AS n FROM tax_handoff_owner_reports").fetchone()["n"] == 1


def test_compare_and_swap_and_nonce_replay_preserve_one_immutable_change(packet_world):
    client, admin, _ = packet_world
    _, link = link_original(packet_world)
    commands = [change_command(), change_command()]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(lambda command: change(client, link["link_ref"], command), commands)
        )
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(
        command
        for command, response in zip(commands, responses, strict=True)
        if response.status_code == 200
    )
    original = change(client, link["link_ref"], winner)
    assert original.status_code == 200, original.text
    assert change(client, link["link_ref"], {**winner, "reason": "다른 사유"}).status_code == 409
    assert change(client, link["link_ref"], change_command(), "staff").status_code == 403
    assert change(client, link["link_ref"], change_command(), "other").status_code == 403
    assert (
        admin.execute("SELECT count(*) AS n FROM tax_handoff_evidence_link_changes").fetchone()["n"]
        == 1
    )


def test_bad_source_can_be_withdrawn_but_cannot_be_restored(packet_world, app_conn_factory):
    client, admin, _ = packet_world
    command, link = link_original(packet_world)
    admin.execute(
        "UPDATE okf_ingest_jobs SET status='failed' WHERE track_id=%s", (link["track_id"],)
    )
    assert change(client, link["link_ref"], change_command()).status_code == 200
    assert (
        change(client, link["link_ref"], change_command(version=2, active=True)).status_code == 409
    )
    partial = client.post(BASE + "/packets", headers=_headers("owner"), json=command)
    assert partial.status_code == 200, partial.text
    assert partial.json()["documents"] == [] and partial.json()["missing_kinds"] == ["sales"]
    assert workspace(client, command)["links"][0]["latest_change"]["version"] == 1
    with app_conn_factory() as conn:
        with conn.transaction():
            GucTenantScope(DB_TENANT_A, actor_id="tax-owner", actor_role="owner").apply(conn)
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute(
                    "INSERT INTO tax_handoff_evidence_link_changes "
                    "(tenant_id,store_id,change_ref,link_ref,version,active,reason,"
                    "changed_by,changed_at) "
                    "VALUES(%s,%s,%s,%s,2,true,'무효 원본 복원','tax-owner',CURRENT_TIMESTAMP)",
                    (DB_TENANT_A, DB_STORE_A, str(uuid4()), link["link_ref"]),
                )
    assert (
        admin.execute("SELECT count(*) AS n FROM tax_handoff_evidence_link_changes").fetchone()["n"]
        == 1
    )


def test_pending_bytes_cannot_be_rebound_after_withdrawal_or_restore(packet_world, monkeypatch):
    client, admin, storage = packet_world
    command, link = link_original(packet_world)
    put = storage.put

    def unavailable(*args, **kwargs):
        raise OSError("synthetic storage failure")

    monkeypatch.setattr(storage, "put", unavailable)
    pending = client.post(BASE + "/packets", headers=_headers("owner"), json=command)
    assert pending.status_code == 503, pending.text
    before = admin.execute("SELECT * FROM tax_handoff_packets").fetchone()
    assert before["state"] == "pending" and before["pending_content"]
    assert change(client, link["link_ref"], change_command()).status_code == 200
    monkeypatch.setattr(storage, "put", put)
    assert (
        client.post(BASE + "/packets", headers=_headers("owner"), json=command).status_code == 409
    )
    assert (
        change(client, link["link_ref"], change_command(version=2, active=True)).status_code == 200
    )
    assert (
        client.post(BASE + "/packets", headers=_headers("owner"), json=command).status_code == 409
    )
    after = admin.execute("SELECT * FROM tax_handoff_packets").fetchone()
    assert dict(after) == dict(before)
    assert before["blob_key"] not in storage.blobs
    fresh = client.post(
        BASE + "/packets", headers=_headers("owner"), json={**command, "packet_ref": str(uuid4())}
    )
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["evidence_revision"] != before["evidence_revision"]


def test_added_evidence_also_requires_a_new_packet_revision(packet_world):
    client, _, _ = packet_world
    command, link = link_original(packet_world)
    packet = client.post(BASE + "/packets", headers=_headers("owner"), json=command)
    assert packet.status_code == 200, packet.text
    extra = client.post(
        BASE + "/evidence-links",
        headers=_headers("owner"),
        json={**link, "link_ref": str(uuid4()), "kind_key": "purchase"},
    )
    assert extra.status_code == 200, extra.text
    old = client.get(
        f"{BASE}/packets/{command['packet_ref']}",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A},
    )
    assert old.status_code == 409, old.text
    assert workspace(client, command)["packets"][0]["restriction"] == "evidence_changed"
    fresh = client.post(
        BASE + "/packets", headers=_headers("owner"), json={**command, "packet_ref": str(uuid4())}
    )
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["documents"][0]["kind_keys"] == ["purchase", "sales"]


def test_database_rejects_skipped_versions_and_changes_are_tenant_isolated_and_append_only(
    packet_world, app_conn_factory
):
    client, admin, _ = packet_world
    _, link = link_original(packet_world)
    with app_conn_factory() as conn:
        with conn.transaction():
            GucTenantScope(DB_TENANT_A, actor_id="tax-owner", actor_role="owner").apply(conn)
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute(
                    "INSERT INTO tax_handoff_evidence_link_changes "
                    "(tenant_id,store_id,change_ref,link_ref,version,active,reason,"
                    "changed_by,changed_at) "
                    "VALUES(%s,%s,%s,%s,5,false,'위조 판 번호','tax-owner',CURRENT_TIMESTAMP)",
                    (DB_TENANT_A, DB_STORE_A, str(uuid4()), link["link_ref"]),
                )
    assert change(client, link["link_ref"], change_command()).status_code == 200
    with app_conn_factory() as conn:
        with conn.transaction():
            GucTenantScope(DB_TENANT_B).apply(conn)
            assert conn.execute("SELECT * FROM tax_handoff_evidence_link_changes").fetchall() == []
        with conn.transaction():
            GucTenantScope(DB_TENANT_A).apply(conn)
            for sql in (
                "UPDATE tax_handoff_evidence_link_changes SET reason='덮어쓰기'",
                "DELETE FROM tax_handoff_evidence_link_changes",
            ):
                with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
                    conn.execute(sql)
    assert (
        admin.execute("SELECT count(*) AS n FROM tax_handoff_evidence_link_changes").fetchone()["n"]
        == 1
    )
