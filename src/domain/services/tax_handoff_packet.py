"""원본 증빙과 기간별 CSV를 하나의 불변 세무 자료 묶음으로 만듭니다."""

from __future__ import annotations

import codecs
import io
import json
import re
import zipfile
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from hashlib import sha256

from src.domain.errors import InvalidValue
from src.domain.services.tax_handoff import HandoffInput, build_handoff, render_csv
from src.domain.value_objects.tax_handoff_packet import (
    DocumentEvidence,
    TaxHandoffPacket,
    prepare_packet,
)

# shortcut: 16MiB를 넘는 묶음은 거절하며, 큰 자료는 F060의 분할 반환과 함께 확장한다.
MAX_PACKET_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class OriginalDocument:
    evidence: DocumentEvidence
    content: bytes
    extension: str

    def __post_init__(self) -> None:
        if not isinstance(self.evidence, DocumentEvidence):
            raise InvalidValue("an original requires verified document evidence")
        if not isinstance(self.content, bytes) or not self.content:
            raise InvalidValue("original document content must be non-empty immutable bytes")
        if sha256(self.content).hexdigest() != self.evidence.original_sha256:
            raise InvalidValue("original bytes differ from their accepted digest")
        if not isinstance(self.extension, str) or not re.fullmatch(
            r"[a-z0-9]{1,10}", self.extension
        ):
            raise InvalidValue("original extension must not contain an archive path")


def build_packet(
    *,
    source: HandoffInput,
    packet_ref: str,
    tenant_id: str,
    recipient_ref: str,
    policy_ref: str,
    required_kinds: tuple[str, ...],
    documents: tuple[OriginalDocument, ...],
    now: datetime,
    evidence_revision: str | None = None,
) -> TaxHandoffPacket:
    if not isinstance(documents, tuple) or any(
        not isinstance(document, OriginalDocument) for document in documents
    ):
        raise InvalidValue("packet originals must be an immutable tuple")
    handoff = build_handoff(source)
    summary = codecs.BOM_UTF8 + render_csv(handoff).encode("utf8")
    context = prepare_packet(
        packet_ref=packet_ref,
        tenant_id=tenant_id,
        store_id=source.store_id,
        recipient_ref=recipient_ref,
        policy_ref=policy_ref,
        period_start=source.period_start,
        period_end=source.period_end,
        content=summary,
        required_kinds=required_kinds,
        documents=tuple(document.evidence for document in documents),
        source_gaps=tuple(sorted({gap.code for gap in handoff.gaps})),
        now=now,
        evidence_revision=evidence_revision,
    )
    ordered = sorted(documents, key=lambda document: document.evidence.document_ref)
    originals = [
        (
            f"documents/{index:04d}-{document.evidence.original_sha256}.{document.extension}",
            document,
        )
        for index, document in enumerate(ordered)
    ]
    manifest_data = {
        "format": "tax-handoff-bundle-v1",
        "packet_ref": context.packet_ref,
        "tenant_id": context.tenant_id,
        "store_id": context.store_id,
        "recipient_ref": context.recipient_ref,
        "policy_ref": context.policy_ref,
        "period_start": context.period_start.isoformat(),
        "period_end": context.period_end.isoformat(),
        "summary_sha256": sha256(summary).hexdigest(),
        "required_kinds": context.required_kinds,
        "missing_kinds": context.missing_kinds,
        "source_gaps": context.source_gaps,
        "documents": [
            {**asdict(document.evidence), "archive_path": name} for name, document in originals
        ],
    }
    if context.evidence_revision is not None:
        manifest_data["format"] = "tax-handoff-bundle-v2"
        manifest_data["evidence_revision"] = context.evidence_revision
    manifest = json.dumps(
        manifest_data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf8")
    if len(manifest) + len(summary) + sum(len(d.content) for d in documents) > MAX_PACKET_BYTES:
        raise InvalidValue("tax packet manifest exceeds the bounded byte limit")
    entries = [("manifest.json", manifest), ("summary.csv", summary)] + [
        (name, document.content) for name, document in originals
    ]
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, content in entries:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            info.compress_type = zipfile.ZIP_STORED
            archive.writestr(info, content)
    content = output.getvalue()
    if len(content) > MAX_PACKET_BYTES:
        raise InvalidValue("tax packet archive exceeds the bounded byte limit")
    return replace(context, content=content)
