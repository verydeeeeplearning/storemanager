"""Text-page provenance from the existing parser's retained content.

Visual-only blocks cannot be compared as text. Such documents retain their normal
ingestion behavior but are unavailable for page-based standard revision review.
"""

from __future__ import annotations

from src.domain.entities.document_revision import DocumentManifest
from src.domain.entities.ingest_artifacts import FurniturePartition


def parsed_manifest(partition: FurniturePartition | None) -> DocumentManifest | None:
    if partition is None:
        return None
    blocks = partition.kept + partition.dropped
    if not blocks or any(
        type(block.get("page_idx")) is not int or not 0 <= block["page_idx"] < 10000
        for block in blocks
    ):
        return None
    pages: dict[int, list[str]] = {i: [] for i in range(max(b["page_idx"] for b in blocks) + 1)}
    for block in partition.kept:
        if block.get("type") != "text" or not isinstance(block.get("text"), str):
            return None
        pages[block["page_idx"]].append(block["text"])
    return DocumentManifest.from_pages({i: "\n".join(parts) for i, parts in pages.items()})
