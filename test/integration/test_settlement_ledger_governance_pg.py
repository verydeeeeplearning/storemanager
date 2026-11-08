"""P71-F024: 정산 예정·입금 원장이 매장 이용 종료의 반환·파기·쓰기 차단을 실제로 지난다.

원장 행은 합성 값으로 직접 심는다. 입력 API는 `test_settlement_ledger_pg.py`가 확인한다.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_governance_lifecycle_pg import _identity
from test.integration.test_governance_lifecycle_pg import governance as governance

pytestmark = pytest.mark.integration

_KIND = "settlement_ledger_entries"


def _seed_deposit(admin, tenant_id: str, store_id: str, created_at: datetime, entry_id=None) -> str:
    entry_id = entry_id or str(uuid4())
    admin.execute(
        "INSERT INTO settlement_ledger_entries(id,tenant_id,store_id,entry_kind,source_label,"
        "source_label_key,source_ref,currency,amount_minor,content_hash,deposited_at,"
        "deposited_on,created_by,created_at) "
        "VALUES (%s,%s,%s,'deposit','합성 은행','합성 은행',%s,'KRW',10000,%s,"
        "'2026-10-03T00:30:00+00','2026-10-03','synthetic',%s)",
        (
            entry_id,
            tenant_id,
            store_id,
            f"ref-{entry_id}",
            hashlib.sha256(entry_id.encode()).hexdigest(),
            created_at,
        ),
    )
    return entry_id


def test_return_file_lists_the_store_entries_and_blocks_new_writes(governance, pg_admin):
    cutoff = datetime.now(UTC) - timedelta(hours=1)
    mine = _seed_deposit(pg_admin, DB_TENANT_A, DB_STORE_A, cutoff - timedelta(hours=1))
    late = _seed_deposit(pg_admin, DB_TENANT_A, DB_STORE_A, cutoff + timedelta(minutes=5))
    foreign = _seed_deposit(pg_admin, DB_TENANT_B, DB_STORE_B, cutoff - timedelta(hours=1))

    item = governance.request_store_offboarding(
        _identity(),
        store_id=DB_STORE_A,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=(_KIND,),
        authority_ref="synthetic://return-contract",
    )
    manifest = {row["resourceKind"]: row for row in item["items"]}
    assert manifest[_KIND]["included"] is True
    assert manifest["sales"]["included"] is False

    governance.approve_store_offboarding(_identity(), item["requestId"])
    governance.activate_store_offboarding(_identity(), item["requestId"])
    artifact = governance.prepare_return_artifact(
        _identity(), item["requestId"], idempotency_key="settlement-ledger-return"
    )
    data = governance.download_return_artifact(
        _identity(), item["requestId"], artifact["artifactId"]
    )
    text = data.decode()
    resource = json.loads(data)["resources"][_KIND]
    assert [row["id"] for row in resource["rows"]] == [mine]
    assert mine in text and late not in text and foreign not in text
    assert "content_hash" not in text
    assert artifact["rowCounts"][_KIND] == len(resource["rows"])

    # 이용 종료가 시작된 매장에는 새 정산·입금 행을 쓸 수 없다.
    with pytest.raises(psycopg.Error):
        _seed_deposit(pg_admin, DB_TENANT_A, DB_STORE_A, datetime.now(UTC))


def test_purge_removes_the_entries_and_blocks_restoring_a_purged_entry(governance, pg_admin):
    created = datetime.now(UTC) - timedelta(days=1)
    mine = _seed_deposit(pg_admin, DB_TENANT_A, DB_STORE_A, created)
    foreign = _seed_deposit(pg_admin, DB_TENANT_B, DB_STORE_B, created)

    plan = governance.plan_purge(
        _identity(),
        scope_kind="store",
        store_id=DB_STORE_A,
        legal_hold_state="clear",
        legal_hold_ref="review://hold-clear-1",
        resource_kinds=[_KIND],
        authority_ref="contract://purge-1",
    )
    assert [(i["resourceKind"], i["resourceRef"]) for i in plan["items"]] == [(_KIND, mine)]
    governance.approve_purge(
        _identity(),
        plan["requestId"],
        manifest_digest=plan["manifestDigest"],
        approval_ref="approval://reviewed-exact-manifest",
    )
    result = governance.execute_purge(_identity(), plan["requestId"])
    assert result["counts"]["completed"] == 1, result["counts"]

    assert (
        pg_admin.execute("SELECT 1 FROM settlement_ledger_entries WHERE id=%s", (mine,)).fetchone()
        is None
    )
    assert (
        pg_admin.execute(
            "SELECT 1 FROM settlement_ledger_entries WHERE id=%s", (foreign,)
        ).fetchone()
        is not None
    )
    with pytest.raises(psycopg.Error, match="previously purged"):
        _seed_deposit(pg_admin, DB_TENANT_A, DB_STORE_A, created, entry_id=mine)


def test_correction_evidence_is_returned_and_dependency_purge_recovers(governance, pg_admin):
    created = datetime.now(UTC) - timedelta(days=1)
    original = _seed_deposit(
        pg_admin, DB_TENANT_A, DB_STORE_A, created, entry_id="00000000-0000-4000-8000-000000000001"
    )
    correction = "ffffffff-ffff-4fff-8fff-ffffffffffff"
    pg_admin.execute(
        "INSERT INTO settlement_ledger_entries(id,tenant_id,store_id,entry_kind,source_label,"
        "source_label_key,source_ref,currency,amount_minor,content_hash,deposited_at,"
        "deposited_on,created_by,created_at,replaces_entry_id,correction_reason) "
        "SELECT %s,tenant_id,store_id,entry_kind,source_label,source_label_key,source_ref,"
        "currency,12000,content_hash,deposited_at,deposited_on,created_by,created_at,"
        "%s,'증빙 정정' "
        "FROM settlement_ledger_entries WHERE id=%s",
        (correction, original, original),
    )
    cutoff = datetime.now(UTC)
    item = governance.request_store_offboarding(
        _identity(),
        store_id=DB_STORE_A,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=(_KIND,),
        authority_ref="synthetic://corrected-ledger-return",
    )
    governance.approve_store_offboarding(_identity(), item["requestId"])
    governance.activate_store_offboarding(_identity(), item["requestId"])
    artifact = governance.prepare_return_artifact(
        _identity(),
        item["requestId"],
        idempotency_key="corrected-ledger-return",
    )
    data = governance.download_return_artifact(
        _identity(), item["requestId"], artifact["artifactId"]
    )
    rows = json.loads(data)["resources"][_KIND]["rows"]
    assert {row["id"] for row in rows} == {original, correction}
    current = next(row for row in rows if row["id"] == correction)
    assert current["replaces_entry_id"] == original
    assert current["correction_reason"] == "증빙 정정"
    plan = governance.plan_purge(
        _identity(),
        scope_kind="store",
        store_id=DB_STORE_A,
        legal_hold_state="clear",
        legal_hold_ref="review://clear",
        resource_kinds=[_KIND],
        authority_ref="contract://purge",
    )
    governance.approve_purge(
        _identity(),
        plan["requestId"],
        manifest_digest=plan["manifestDigest"],
        approval_ref="approval://exact-manifest",
    )
    first = governance.execute_purge(_identity(), plan["requestId"])
    assert first["counts"]["failed"] == 1 and first["counts"]["completed"] == 1
    recovered = governance.execute_purge(_identity(), plan["requestId"])
    assert recovered["counts"]["failed"] == 0 and recovered["counts"]["completed"] == 2
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM settlement_ledger_entries").fetchone()["n"] == 0
    )
