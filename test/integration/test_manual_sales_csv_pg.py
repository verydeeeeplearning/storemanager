"""Manual CSV uses real finance HTTP authorization, feature gates and PG idempotency."""

import httpx
import pytest
from scripts.ops.import_manual_sales_csv import apply_batch, preview

from test.conftest import DB_STORE_A, DB_STORE_B
from test.integration.test_margin_manual_entry_pg import entry_client as entry_client

pytestmark = pytest.mark.integration
HEADER = "business_date,menu_id,units_sold,source_row_id\n"


def _import_receipt(response):
    # Starlette uses httpx2; the production importer's client uses legacy httpx.
    httpx.Response(
        response.status_code,
        request=httpx.Request("POST", "http://testserver/v1/finance/sales-entries"),
    ).raise_for_status()
    return response.json()


def test_uncertain_commit_replay_and_overlapping_files_do_not_duplicate_sales(entry_client):
    client, db = entry_client
    raw = (HEADER + "2026-09-01,m1,2,a\n2026-09-01,m2,4,b\n").encode()
    plan = preview(raw, store_id=DB_STORE_A, source_name="synthetic-manual")
    uncertain = True

    def post(body):
        nonlocal uncertain
        response = client.post(
            "/v1/finance/sales-entries", headers={"Authorization": "Bearer owner"}, json=body
        )
        receipt = _import_receipt(response)
        if uncertain:
            uncertain = False
            raise httpx.ReadTimeout("response lost after actual database commit")
        return receipt

    first = apply_batch(plan, approved_digest=plan["approvalDigest"], post=post, batch_size=1)
    assert first["counts"]["failed"] == 1
    assert db.execute("SELECT count(*) AS n FROM sales").fetchone()["n"] == 1
    second = apply_batch(plan, approved_digest=plan["approvalDigest"], post=post, previous=first)
    assert second["counts"]["applied"] == 2
    assert second["rows"][0]["deduplicated"] is True
    overlap = preview(
        (HEADER + "2026-09-01,m2,4,b\n2026-09-01,m1,3,a\n").encode(),
        store_id=DB_STORE_A,
        source_name="synthetic-manual",
    )
    result = apply_batch(overlap, approved_digest=overlap["approvalDigest"], post=post)
    assert result["counts"]["applied"] == 1 and result["counts"]["failed"] == 1
    assert result["rows"][1]["error"] == "HTTPStatusError"
    rows = db.execute("SELECT menu_id,units_sold,source FROM sales ORDER BY menu_id").fetchall()
    assert [(r["menu_id"], r["units_sold"], r["source"]) for r in rows] == [
        ("m1", 2, "user_input"),
        ("m2", 4, "user_input"),
    ]


@pytest.mark.parametrize("token,store", [("staff", DB_STORE_A), ("owner", DB_STORE_B)])
def test_import_cannot_bypass_existing_identity_scope_or_staff_readonly(entry_client, token, store):
    client, db = entry_client
    plan = preview(
        (HEADER + "2026-09-01,m1,2,a\n").encode(), store_id=store, source_name="synthetic-manual"
    )

    def post(body):
        response = client.post(
            "/v1/finance/sales-entries", headers={"Authorization": f"Bearer {token}"}, json=body
        )
        return _import_receipt(response)

    result = apply_batch(plan, approved_digest=plan["approvalDigest"], post=post)
    assert result["counts"]["failed"] == 1
    assert result["rows"][0]["error"] == "HTTPStatusError"
    assert db.execute("SELECT count(*) AS n FROM sales").fetchone()["n"] == 0
