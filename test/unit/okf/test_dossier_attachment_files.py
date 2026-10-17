"""Every reference in a grouped original must match the frozen dossier input."""

from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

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
