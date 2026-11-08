"""Every reference in a grouped original must match the frozen dossier input."""

from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.services.knowledge_upload_policy import document_identity_for
from src.infrastructure.okf.dossier_attachment_files import dossier_attachment_groups


def test_one_changed_reference_withholds_the_whole_group():
    track = str(uuid4())
    content_hash = "a" * 64
    doc_hash = sha256(content_hash.encode()).hexdigest()
    manifest = "b" * 64
    prefix = f"document:approved:{track}:{doc_hash}:{manifest}:p0:{'c' * 64}:"
    refs = [prefix + "employee_count", prefix + "annual_revenue_krw"]
    rows = iter(
        [
            {"context_projection": {"facts": [{"fact_ref": ref} for ref in refs]}},
            {"doc_id": content_hash, "content_hash": content_hash},
            {"doc_id": "d" * 64, "content_hash": "d" * 64},
        ]
    )
    cursor = SimpleNamespace(execute=lambda *args: None, fetchone=lambda: next(rows))
    groups = dossier_attachment_groups(
        cursor,
        {"tenant_id": str(uuid4()), "deep_agent_job_id": str(uuid4())},
        {
            "field_evidence_map": dict(
                zip(["employee_count", "annual_revenue_krw"], refs, strict=True)
            )
        },
        SimpleNamespace(metadata=lambda *args: object()),
        SimpleNamespace(tenant_id=str(uuid4())),
    )
    assert len(groups) == 1 and groups[0].metadata is None


@pytest.mark.parametrize("version", ["legacy", "scoped"])
def test_current_scope_can_resolve_both_legacy_and_scoped_originals(version):
    tenant, store, track = (str(uuid4()) for _ in range(3))
    digest, manifest = "a" * 64, "b" * 64
    doc_id = (
        digest
        if version == "legacy"
        else document_identity_for(tenant_id=tenant, store_id=store, content_hash=digest)
    )
    ref = (
        f"document:approved:{track}:{sha256(doc_id.encode()).hexdigest()}:"
        f"{manifest}:p0:{'c' * 64}:employee_count"
    )
    rows = iter(
        [
            {"context_projection": {"facts": [{"fact_ref": ref}]}},
            {"doc_id": doc_id, "content_hash": digest, "store_id": store},
        ]
    )
    metadata = object()
    cursor = SimpleNamespace(execute=lambda *args: None, fetchone=lambda: next(rows))
    groups = dossier_attachment_groups(
        cursor,
        {"tenant_id": tenant, "deep_agent_job_id": str(uuid4())},
        {"field_evidence_map": {"employee_count": ref}},
        SimpleNamespace(metadata=lambda *args: metadata),
        SimpleNamespace(tenant_id=tenant),
    )
    assert len(groups) == 1 and groups[0].metadata is metadata


@pytest.mark.parametrize("changed", ["store", "tenant"])
def test_scoped_id_cannot_be_reparented_even_if_the_frozen_reference_keeps_its_hash(changed):
    tenant, store, track = (str(uuid4()) for _ in range(3))
    digest = "a" * 64
    doc_id = document_identity_for(tenant_id=tenant, store_id=store, content_hash=digest)
    ref = (
        f"document:approved:{track}:{sha256(doc_id.encode()).hexdigest()}:"
        f"{'b' * 64}:p0:{'c' * 64}:employee_count"
    )
    rows = iter(
        [
            {"context_projection": {"facts": [{"fact_ref": ref}]}},
            {
                "doc_id": doc_id,
                "content_hash": digest,
                "store_id": str(uuid4()) if changed == "store" else store,
            },
        ]
    )
    cursor = SimpleNamespace(execute=lambda *args: None, fetchone=lambda: next(rows))
    groups = dossier_attachment_groups(
        cursor,
        {
            "tenant_id": str(uuid4()) if changed == "tenant" else tenant,
            "deep_agent_job_id": str(uuid4()),
        },
        {"field_evidence_map": {"employee_count": ref}},
        SimpleNamespace(metadata=lambda *args: object()),
        SimpleNamespace(tenant_id=tenant),
    )
    assert len(groups) == 1 and groups[0].metadata is None
