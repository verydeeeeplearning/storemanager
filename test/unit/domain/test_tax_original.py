"""세무 원본의 신원과 불변 정보는 문서 해석·저장 상태와 독립적입니다."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects.tax_original import TaxHandoffOriginal, tax_original_ref

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "aaaaaaaa-1111-1111-1111-111111111111"
HASH = "c" * 64
NOW = datetime(2026, 10, 18, tzinfo=UTC)


def original():
    return TaxHandoffOriginal(
        tax_original_ref(TENANT, STORE, HASH),
        TENANT,
        STORE,
        "receipt.txt",
        "text/plain",
        "txt",
        HASH,
        5,
        "synthetic-owner",
        NOW,
    )


def test_original_identity_is_scoped_and_header_does_not_claim_parsed_pages():
    value = original()
    assert value.original_ref != tax_original_ref(
        TENANT, "bbbbbbbb-2222-2222-2222-222222222222", HASH
    )
    assert value.original_ref != tax_original_ref(
        "22222222-2222-2222-2222-222222222222", STORE, HASH
    )
    assert value.original_ref == tax_original_ref(TENANT, STORE.upper(), HASH)
    assert value.manifest()["purpose"] == "tax_handoff"
    assert value.manifest()["data_class"] == "DCM-006"
    assert "pages" not in value.manifest() and "text" not in value.manifest()
    assert "/knowledge/" not in value.blob_key()
    assert f"/tax-originals/{value.original_ref}/" in value.blob_key()


def test_storage_confirmation_does_not_change_the_original_or_header_identity():
    pending = original()
    ready = replace(pending, storage_state="ready", stored_at=NOW + timedelta(seconds=1))
    assert (ready.original_ref, ready.original_sha256, ready.manifest_sha256, ready.blob_key()) == (
        pending.original_ref,
        pending.original_sha256,
        pending.manifest_sha256,
        pending.blob_key(),
    )
    assert ready.manifest() == pending.manifest()


@pytest.mark.parametrize(
    "change",
    [
        {"byte_size": True},
        {"byte_size": 0},
        {"byte_size": 20 * 1024 * 1024 + 1},
        {"filename": "\nreceipt.txt"},
        {"filename": " receipt.txt"},
        {"extension": "pdf"},
        {"content_type": "text/html"},
        {"original_sha256": "d" * 64},
        {"stored_at": NOW},
        {"storage_state": "ready"},
        {"storage_state": "ready", "stored_at": NOW - timedelta(seconds=1)},
        {"created_at": NOW.replace(tzinfo=None)},
    ],
)
def test_invalid_original_or_storage_claim_is_rejected(change):
    with pytest.raises(InvalidValue):
        replace(original(), **change)
