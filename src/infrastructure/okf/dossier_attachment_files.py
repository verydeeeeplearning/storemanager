"""Resolve only document originals already bound to this dossier's latest artifact."""

import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from src.domain.interfaces.ports import (
    DocumentFileMetadata,
    DocumentFilePin,
    DocumentFileReaderPort,
    TenantScope,
)
from src.domain.services.knowledge_upload_policy import document_identity_matches
from src.infrastructure.okf.dossier_documents import _REF


@dataclass(frozen=True)
class AttachmentGroup:
    document_refs: tuple[str, ...]
    fields: tuple[str, ...]
    pin: DocumentFilePin | None
    metadata: DocumentFileMetadata | None


def dossier_attachment_groups(
    cur: Any,
    row: Mapping[str, Any],
    artifact: Mapping[str, Any],
    reader: DocumentFileReaderPort,
    scope: TenantScope,
) -> tuple[AttachmentGroup, ...]:
    groups: dict[str, dict[str, Any]] = {}
    cur.execute(
        "SELECT context_projection FROM deep_agent_jobs WHERE tenant_id=%s AND job_id=%s",
        (row["tenant_id"], row["deep_agent_job_id"]),
    )
    job = cur.fetchone()
    admitted = (
        set()
        if job is None
        else {
            fact.get("fact_ref")
            for fact in job["context_projection"].get("facts", ())
            if isinstance(fact, Mapping)
        }
    )
    for field, ref in artifact["field_evidence_map"].items():
        if not ref.startswith("document:"):
            continue
        binding = _REF.fullmatch(ref)
        track = ref if binding is None else binding.group(1)
        entry = groups.setdefault(
            track,
            {
                "refs": [],
                "fields": [],
                "pin": None,
                "metadata": None,
                "invalid": False,
            },
        )
        entry["refs"].append(ref)
        entry["fields"].append(field)
        if binding is None or ref not in admitted:
            entry["invalid"] = True
            continue
        cur.execute(
            "SELECT doc_id,content_hash,store_id FROM okf_ingest_jobs "
            "WHERE tenant_id=%s AND track_id=%s",
            (row["tenant_id"], track),
        )
        source = cur.fetchone()
        if (
            source is None
            or not document_identity_matches(
                source["doc_id"],
                tenant_id=str(row["tenant_id"]),
                store_id=source.get("store_id"),
                content_hash=source["content_hash"],
            )
            or sha256(source["doc_id"].encode()).hexdigest() != binding.group(2)
        ):
            entry["invalid"] = True
            continue
        pin = DocumentFilePin(track, source["content_hash"], binding.group(3))
        if entry["pin"] is not None and entry["pin"] != pin:
            entry["invalid"] = True
            entry["metadata"] = None
            continue
        entry["pin"] = pin
        entry["metadata"] = reader.metadata(pin, scope)
    return tuple(
        AttachmentGroup(
            tuple(dict.fromkeys(g["refs"])),
            tuple(g["fields"]),
            g["pin"],
            None if g["invalid"] else g["metadata"],
        )
        for g in groups.values()
    )


def attachment_archive(case_id: str, files: Sequence[tuple[DocumentFileMetadata, bytes]]) -> bytes:
    """Current source files only; a file archive never confirms an official form or submission."""
    output = io.BytesIO()
    manifest: dict[str, Any] = {
        "case_id": case_id,
        "automatic_submission": False,
        "official_form_completed": False,
        "files": [],
    }
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for index, (meta, body) in enumerate(files, 1):
            name = f"attachment-{index}.{meta.extension}"
            archive.writestr(name, body)
            manifest["files"].append({"filename": name, **asdict(meta)})
        archive.writestr("attachments.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return output.getvalue()
