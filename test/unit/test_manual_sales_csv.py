"""Explicit manual input: bounded validation, stable source IDs and recoverable effects."""

import hashlib
from uuid import uuid4

import httpx
import pytest
from scripts.ops.import_manual_sales_csv import apply_batch, preview

STORE = "aaaaaaaa-1111-1111-1111-111111111111"
HEADER = "business_date,menu_id,units_sold,source_row_id\n"


def plan(text):
    return preview((HEADER + text).encode(), store_id=STORE, source_name="opening-sales")


def test_preview_exposes_invalid_and_duplicate_rows_without_guessing_values():
    p = plan("2026-09-01,m1,2,a\n2026-09-02,m1,-1,b\n2026-09-03,m1,4,a\n")
    assert p["counts"] == {"total": 3, "valid": 0, "invalid": 3}
    assert (
        p["sourceSha256"]
        == hashlib.sha256(
            (HEADER + "2026-09-01,m1,2,a\n2026-09-02,m1,-1,b\n2026-09-03,m1,4,a\n").encode()
        ).hexdigest()
    )


def test_source_row_key_survives_file_reordering_but_approval_does_not():
    a = plan("2026-09-01,m1,2,a\n2026-09-01,m2,4,b\n")
    b = plan("2026-09-01,m2,4,b\n2026-09-01,m1,2,a\n")
    assert a["rows"][0]["body"]["idempotency_key"] == b["rows"][1]["body"]["idempotency_key"]
    assert a["approvalDigest"] != b["approvalDigest"]


@pytest.mark.parametrize(
    "raw", [b"bad,header\na,b\n", b"\xff", (HEADER + "2026-09-01,m1,2,a,extra\n").encode()]
)
def test_malformed_csv_fails_before_any_request(raw):
    with pytest.raises(ValueError):
        preview(raw, store_id=STORE, source_name="opening-sales")


def test_retry_only_failed_or_pending_and_never_trusts_wrong_receipts():
    p = plan("2026-09-01,m1,2,a\n2026-09-01,m2,4,b\n2026-09-01,m3,1,c\n")
    calls = []

    def post(body):
        calls.append(body["menu_id"])
        if body["menu_id"] == "m2" and calls.count("m2") == 1:
            raise httpx.ReadTimeout("synthetic interrupted response")
        return {**body, "id": str(uuid4()), "source": "user_input", "deduplicated": False}

    first = apply_batch(p, approved_digest=p["approvalDigest"], post=post, batch_size=2)
    assert first["counts"] == {"total": 3, "applied": 1, "failed": 1, "invalid": 0, "pending": 1}
    second = apply_batch(p, approved_digest=p["approvalDigest"], post=post, previous=first)
    assert calls == ["m1", "m2", "m2", "m3"]
    assert second["counts"]["applied"] == 3
    wrong = apply_batch(
        p, approved_digest=p["approvalDigest"], post=lambda b: {**post(b), "store_id": str(uuid4())}
    )
    assert wrong["counts"]["applied"] == 0


def test_approval_digest_change_never_sends_and_cancel_preserves_pending():
    p = plan("2026-09-01,m1,2,a\n")
    with pytest.raises(ValueError):
        apply_batch(p, approved_digest="0" * 64, post=lambda _: pytest.fail("sent"))
    r = apply_batch(
        p,
        approved_digest=p["approvalDigest"],
        post=lambda _: pytest.fail("sent"),
        cancelled=lambda: True,
    )
    assert r["counts"]["pending"] == 1
