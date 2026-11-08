"""문서 신원은 매장 범위와 원본 바이트를 함께 묶고 기존 신원도 읽습니다."""

import pytest
from src.domain.errors import InvalidValue
from src.domain.services import knowledge_upload_policy as policy

DIGEST = "a" * 64


def identity(**values):
    return policy.document_identity_for(
        **({"tenant_id": "tenant-1", "store_id": "store-1", "content_hash": DIGEST} | values)
    )


def matches(doc_id, **values):
    return policy.document_identity_matches(
        doc_id,
        **({"tenant_id": "tenant-1", "store_id": "store-1", "content_hash": DIGEST} | values),
    )


def test_same_scope_reuses_its_id_without_merging_other_stores_or_tenant_documents():
    value = identity()
    assert identity() == value
    assert value.startswith("doc-v2-") and len(value) == 71
    assert len({value, identity(store_id="store-2"), identity(store_id=None)}) == 3
    assert identity(tenant_id="tenant-2") != value
    assert identity(content_hash="b" * 64) != value


def test_source_validation_accepts_legacy_ids_and_only_the_matching_scoped_id():
    assert matches(DIGEST)
    assert matches(identity())
    assert not matches(identity(store_id="store-2"))
    assert not matches(identity(tenant_id="tenant-2"))
    assert not matches(identity(store_id=None))
    assert not matches("random-document-id")
    assert not matches(None)


def test_equivalent_uuid_text_keeps_the_same_persisted_scope():
    tenant = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    store = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    original = identity(tenant_id=tenant, store_id=store)
    assert identity(tenant_id=tenant.upper(), store_id=store.upper()) == original
    assert matches(original, tenant_id=tenant.upper(), store_id=store.upper())


@pytest.mark.parametrize(
    "values",
    [
        {"tenant_id": "../tenant"},
        {"store_id": "../../store"},
        {"content_hash": "a" * 63},
        {"content_hash": "Z" * 64},
    ],
)
def test_invalid_source_scope_does_not_create_an_identity(values):
    with pytest.raises(InvalidValue):
        identity(**values)
    assert not matches(DIGEST, **values)
