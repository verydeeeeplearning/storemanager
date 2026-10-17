"""Submission attachments must be read through current authority and immutable pins."""

from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.document_revision import DocumentManifest
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import DocumentFilePin, DocumentReadAccess
from src.infrastructure.okf.document_file_reader import PostgresDocumentFileReader
from src.infrastructure.persistence.document_revisions import capture_document_manifest
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_dossier_transition_currency_pg import env as env  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.security]


def attachment(env, *, body=b"approved source file", store=None):
    track = str(uuid4())
    digest = sha256(body).hexdigest()
    manifest = DocumentManifest.from_pages({0: "직원 수는 4명입니다."})
    key = f"{env.identity.tenant_id}/uploads/{track}.txt"
    env.admin.execute(
        "INSERT INTO okf_ingest_jobs(track_id,tenant_id,doc_id,workspace,scope,storage_key,"
        "content_type,content_hash,source_type,trust_level,review_status,sensitivity,"
        "idempotency_key,status,store_id,size_bytes) "
        "VALUES(%s,%s,%s,%s,'tenant',%s,'text/plain',%s,'manual','tenant_admin','approved',"
        "'internal',%s,'processed',%s,%s)",
        (
            track,
            env.identity.tenant_id,
            digest,
            env.identity.tenant_id,
            key,
            digest,
            track,
            store or env.identity.store_id,
            len(body),
        ),
    )
    capture_document_manifest(env.admin, track_id=track, manifest=manifest)
    return DocumentFilePin(track, digest, manifest.digest), key, body


def reader(env, get):
    access = DocumentReadAccess(
        env.identity.tenant_id,
        env.identity.actor_id,
        frozenset({env.identity.store_id}),
        env.identity.role,
    )
    return PostgresDocumentFileReader(
        env.factory, access=access, store_id=env.identity.store_id, storage=SimpleNamespace(get=get)
    )


def test_file_metadata_and_bytes_preserve_the_original_and_hide_storage_keys(env):
    pin, key, body = attachment(env)
    reads = []
    files = reader(env, lambda requested: reads.append(requested) or body)
    scope = GucTenantScope(env.identity.tenant_id)
    meta = files.metadata(pin, scope)
    assert meta.pin == pin and meta.size_bytes == len(body) and meta.content_type == "text/plain"
    assert meta.extension == "txt" and not hasattr(meta, "storage_key")
    assert reads == []
    assert files.read(pin, scope) == body and reads == [key]


@pytest.mark.parametrize(
    "change",
    [
        "withdrawn",
        "restricted",
        "unapproved",
        "creator",
        "hash",
        "size",
        "unknown_size",
        "manifest",
        "foreign_key",
    ],
)
def test_withheld_source_never_reads_storage(env, change):
    pin, key, body = attachment(env)
    changes = {
        "withdrawn": ("status", "purge_pending"),
        "restricted": ("sensitivity", "restricted"),
        "unapproved": ("review_status", "pending"),
        "hash": ("content_hash", "0" * 64),
        "size": ("size_bytes", 30 * 1024 * 1024),
        "unknown_size": ("size_bytes", None),
        "foreign_key": ("storage_key", "foreign-tenant/uploads/file.txt"),
    }
    if change == "creator":
        env.admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env.identity.actor_id,),
        )
    elif change == "manifest":
        env.admin.execute(
            "UPDATE document_page_manifests SET digest=%s WHERE track_id=%s",
            ("0" * 64, pin.track_id),
        )
    else:
        column, value = changes[change]
        env.admin.execute(
            f"UPDATE okf_ingest_jobs SET {column}=%s WHERE track_id=%s", (value, pin.track_id)
        )
    reads = []
    files = reader(env, lambda requested: reads.append(requested) or body)
    scope = GucTenantScope(env.identity.tenant_id)
    assert files.metadata(pin, scope) is None
    with pytest.raises(PermissionDenied):
        files.read(pin, scope)
    assert reads == []


def test_withdrawal_during_storage_read_and_corrupt_bytes_are_not_returned(env):
    pin, key, body = attachment(env)
    scope = GucTenantScope(env.identity.tenant_id)

    def get(_key):
        env.admin.execute(
            "UPDATE okf_ingest_jobs SET status='purge_pending' WHERE track_id=%s", (pin.track_id,)
        )
        return body

    with pytest.raises(PermissionDenied):
        reader(env, get).read(pin, scope)
    env.admin.execute(
        "UPDATE okf_ingest_jobs SET status='processed' WHERE track_id=%s", (pin.track_id,)
    )
    with pytest.raises(PermissionDenied):
        reader(env, lambda _key: body + b" ").read(pin, scope)


def test_other_store_and_other_tenant_pins_never_reach_storage(env):
    from src.domain.errors import CrossTenantAccess

    other_store = str(uuid4())
    env.admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'other')",
        (other_store, env.identity.tenant_id),
    )
    pin, key, body = attachment(env, store=other_store)
    reads = []
    files = reader(env, lambda requested: reads.append(requested) or body)
    scope = GucTenantScope(env.identity.tenant_id)
    assert files.metadata(pin, scope) is None
    with pytest.raises(PermissionDenied):
        files.read(pin, scope)
    with pytest.raises(CrossTenantAccess):
        files.metadata(pin, GucTenantScope(str(uuid4())))
    assert reads == []


def test_common_document_and_storage_outage_keep_the_current_authority_boundary(env):
    pin, key, body = attachment(env)
    env.admin.execute("UPDATE okf_ingest_jobs SET store_id=NULL WHERE track_id=%s", (pin.track_id,))
    scope = GucTenantScope(env.identity.tenant_id)
    assert reader(env, lambda _key: body).read(pin, scope) == body

    def unavailable(_key):
        raise LookupError("temporary object outage")

    with pytest.raises(LookupError):
        reader(env, unavailable).read(pin, scope)


def test_a_processed_revision_blocks_its_predecessor_file(env):
    from test.integration.test_manager_document_search_pg import _REVISION_SQL

    old, key, body = attachment(env)
    new, _, _ = attachment(env, body=b"changed original")
    env.admin.execute(
        _REVISION_SQL,
        (
            env.identity.tenant_id,
            str(uuid4()),
            old.track_id,
            new.track_id,
            old.manifest_digest,
            new.manifest_digest,
            "0" * 64,
            env.identity.actor_id,
            "processed",
        ),
    )
    reads = []
    files = reader(env, lambda requested: reads.append(requested) or body)
    scope = GucTenantScope(env.identity.tenant_id)
    assert files.metadata(old, scope) is None
    with pytest.raises(PermissionDenied):
        files.read(old, scope)
    assert reads == []
