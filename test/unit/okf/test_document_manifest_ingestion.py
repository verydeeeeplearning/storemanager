"""Parser evidence comes from actual worker output, after KP success."""

from __future__ import annotations

from src.domain.entities.document_revision import DocumentManifest
from src.domain.entities.ingest_artifacts import FurniturePartition

from test.integration.test_okf_ingest_handler import _handler, _job, _Storage


def test_text_handler_returns_verified_page_evidence():
    calls = {}
    handler = _handler(_Storage({"t-1/knowledge/_tenant/abc.txt": "실제 본문".encode()}), calls)
    assert handler(_job()) == DocumentManifest.from_pages({0: "실제 본문"})


def test_retry_with_kp_processed_does_not_repeat_provider_ingestion():
    calls = {}
    handler = _handler(_Storage({"t-1/knowledge/_tenant/abc.txt": b"already indexed"}), calls)
    manifest = handler(_job(attempts=2))
    assert manifest == DocumentManifest.from_pages({0: "already indexed"})
    assert "text" not in calls


def test_parsed_manifest_uses_all_page_indexes_including_furniture_only_pages():
    from src.infrastructure.okf.document_manifest import parsed_manifest

    result = parsed_manifest(
        FurniturePartition(
            kept=({"type": "text", "text": "rule", "page_idx": 1},),
            dropped=({"type": "header", "text": "heading", "page_idx": 0},),
        )
    )
    assert result == DocumentManifest.from_pages({0: "", 1: "rule"})


def test_unsupported_visual_content_does_not_masquerade_as_unchanged_text():
    from src.infrastructure.okf.document_manifest import parsed_manifest

    result = parsed_manifest(
        FurniturePartition(
            kept=({"type": "image", "img_path": "/tmp/image.png", "page_idx": 0},),
            dropped=(),
        )
    )
    assert result is None


def test_changed_storage_bytes_cannot_supply_verified_source_evidence():
    import pytest
    from src.domain.errors import InvalidValue

    handler = _handler(_Storage({"t-1/knowledge/_tenant/abc.txt": b"changed bytes"}), {})
    with pytest.raises(InvalidValue):
        handler(_job(content_hash="a" * 64))
