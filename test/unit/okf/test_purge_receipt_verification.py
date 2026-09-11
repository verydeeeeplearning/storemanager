"""A returned SDK failure or remaining data must never produce a receipt."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from src.infrastructure.okf.ingest_processor import _delete_and_verify_index


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["fail", "not_allowed", None])
async def test_non_success_return_is_failure(status):
    rag = SimpleNamespace(
        adelete_by_doc_id=AsyncMock(return_value=SimpleNamespace(status=status, doc_id="d")),
        doc_status=SimpleNamespace(get_by_id=AsyncMock(return_value=None)),
    )
    with pytest.raises(RuntimeError, match="not confirm"):
        await _delete_and_verify_index(rag, "d")


@pytest.mark.asyncio
@pytest.mark.parametrize("remaining", ["document", "status", "chunks"])
async def test_reported_success_with_remaining_data_is_failure(remaining):
    rag = SimpleNamespace(
        adelete_by_doc_id=AsyncMock(return_value=SimpleNamespace(status="success", doc_id="d")),
        doc_status=SimpleNamespace(
            get_by_id=AsyncMock(
                side_effect=[{"chunks_list": ["c"]}, {} if remaining == "status" else None]
            )
        ),
        full_docs=SimpleNamespace(
            get_by_id=AsyncMock(return_value={} if remaining == "document" else None)
        ),
        text_chunks=SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[{}] if remaining == "chunks" else [None])
        ),
    )
    with pytest.raises(RuntimeError, match="remain"):
        await _delete_and_verify_index(rag, "d")


@pytest.mark.asyncio
async def test_verified_deletion_includes_cache_and_actual_absence():
    rag = SimpleNamespace(
        adelete_by_doc_id=AsyncMock(return_value=SimpleNamespace(status="success", doc_id="d")),
        doc_status=SimpleNamespace(get_by_id=AsyncMock(side_effect=[{"chunks_list": ["c"]}, None])),
        full_docs=SimpleNamespace(get_by_id=AsyncMock(return_value=None)),
        text_chunks=SimpleNamespace(get_by_ids=AsyncMock(return_value=[None])),
    )
    await _delete_and_verify_index(rag, "d")
    rag.adelete_by_doc_id.assert_awaited_once_with("d", delete_llm_cache=True)
