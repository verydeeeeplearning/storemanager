"""P71-F050: 가져온 원본 파일 배치가 매장 이용 종료의 반환·파기·쓰기 차단을 실제로 지난다.

배치와 행은 합성 값으로 직접 심는다. 가져오기 API 자체는 `test_sales_import_pg.py`가 확인한다.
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

_KIND = "sales_file_import_batches"
_ORIGINAL = b"business_date,menu_id,units_sold,source_row_id\n2026-09-01,americano,3,r1\n"


def _seed_batch(admin, tenant_id: str, store_id: str, created_at: datetime, batch_id=None) -> str:
    batch_id = batch_id or str(uuid4())
    admin.execute(
        "INSERT INTO sales_file_import_batches("
        "id,tenant_id,store_id,source_label,source_label_key,format_key,format_status,basis,"
        "column_mapping,identity_basis,encoding,file_sha256,byte_size,original_file,"
        "approval_digest,row_total,row_applied,row_skipped_existing,row_invalid,"
        "accepted_invalid_rows,created_by,created_at) "
        "VALUES (%s,%s,%s,'합성-파일','합성-파일','storeos-sales-csv-v1','verified','sale',"
        "'{}'::jsonb,'source_row_id','utf-8',%s,%s,%s,%s,1,1,0,0,false,'synthetic',%s)",
        (
            batch_id,
            tenant_id,
            store_id,
            hashlib.sha256(batch_id.encode()).hexdigest(),
            len(_ORIGINAL),
            _ORIGINAL,
            hashlib.sha256(b"digest" + batch_id.encode()).hexdigest(),
            created_at,
        ),
    )
    admin.execute(
        "INSERT INTO sales_file_import_rows(tenant_id,store_id,batch_id,row_no,source_row_id,"
        "business_date,menu_id,units_sold,idempotency_key,status,sale_id,created_at) "
        "VALUES (%s,%s,%s,2,'r1','2026-09-01','americano',3,%s,'applied',%s,%s)",
        (tenant_id, store_id, batch_id, f"file-import:{batch_id}", str(uuid4()), created_at),
    )
    return batch_id


def _count(admin, table: str) -> int:
    return admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]


def test_return_file_lists_the_store_batches_without_the_original_bytes(governance, pg_admin):
    cutoff = datetime.now(UTC) - timedelta(hours=1)
    mine = _seed_batch(pg_admin, DB_TENANT_A, DB_STORE_A, cutoff - timedelta(hours=1))
    late = _seed_batch(pg_admin, DB_TENANT_A, DB_STORE_A, cutoff + timedelta(minutes=5))
    foreign = _seed_batch(pg_admin, DB_TENANT_B, DB_STORE_B, cutoff - timedelta(hours=1))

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
        _identity(), item["requestId"], idempotency_key="sales-import-return"
    )
    data = governance.download_return_artifact(
        _identity(), item["requestId"], artifact["artifactId"]
    )
    text = data.decode()
    payload = json.loads(data)
    resource = payload["resources"][_KIND]
    assert [row["id"] for row in resource["rows"] if "file_sha256" in row] == [mine]
    assert mine in text and late not in text and foreign not in text
    assert "original_file" not in text and "business_date,menu_id" not in text
    assert artifact["rowCounts"][_KIND] == len(resource["rows"])

    # 이용 종료가 시작된 매장에는 새 가져오기 배치를 쓸 수 없다.
    with pytest.raises(psycopg.Error):
        _seed_batch(pg_admin, DB_TENANT_A, DB_STORE_A, datetime.now(UTC))


def test_purge_removes_batches_and_rows_and_blocks_restoring_a_purged_batch(
    governance, pg_admin, app_conn_factory
):
    created = datetime.now(UTC) - timedelta(days=1)
    mine = _seed_batch(pg_admin, DB_TENANT_A, DB_STORE_A, created)
    foreign = _seed_batch(pg_admin, DB_TENANT_B, DB_STORE_B, created)

    plan = governance.plan_purge(
        _identity(),
        scope_kind="store",
        store_id=DB_STORE_A,
        legal_hold_state="clear",
        legal_hold_ref="review://hold-clear-1",
        resource_kinds=[_KIND],
        authority_ref="contract://purge-1",
    )
    refs = [(i["resourceKind"], i["resourceRef"]) for i in plan["items"]]
    assert refs == [(_KIND, mine)]
    governance.approve_purge(
        _identity(),
        plan["requestId"],
        manifest_digest=plan["manifestDigest"],
        approval_ref="approval://reviewed-exact-manifest",
    )
    result = governance.execute_purge(_identity(), plan["requestId"])
    assert result["counts"]["completed"] == 1, result["counts"]

    assert (
        pg_admin.execute("SELECT 1 FROM sales_file_import_batches WHERE id=%s", (mine,)).fetchone()
        is None
    )
    assert (
        pg_admin.execute(
            "SELECT 1 FROM sales_file_import_rows WHERE batch_id=%s", (mine,)
        ).fetchone()
        is None
    ), "배치를 파기하면 행 결과도 남지 않아야 한다"
    assert (
        pg_admin.execute(
            "SELECT 1 FROM sales_file_import_batches WHERE id=%s", (foreign,)
        ).fetchone()
        is not None
    )
    assert _count(pg_admin, "sales_file_import_rows") == 1

    with pytest.raises(psycopg.Error, match="previously purged"):
        _seed_batch(pg_admin, DB_TENANT_A, DB_STORE_A, created, batch_id=mine)
