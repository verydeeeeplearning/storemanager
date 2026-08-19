"""인입 배선 테스트 — parse→L1a 필터→insert (PLAN_32A US-003).

FAKE rag(async parse_document/insert_content_list)로 배선을 검증한다: furniture가 색인 전
제거되고 kept만 insert_content_list로 전달되는지. raganything import는 lazy라 호스트에서
docker/ML 없이 import 가능 — 따라서 본 테스트는 마커 없이 상시 GREEN.
"""

from __future__ import annotations

import asyncio
import logging

import pytest
from src.infrastructure.okf.raganything_ingest import ingest_parsed_document

# 콘텐츠 4 + furniture 3 = 7블록(parse 결과 모사, 다형태 혼합).
_PARSED = [
    {"type": "header", "text": "머리말"},
    {"type": "title", "text": "제1조"},
    {"type": "text", "text": "본문"},
    {"type": "page_number", "text": "1"},
    {"type": "table", "table_body": "<table>x</table>"},
    {"type": "footer", "text": "꼬리말"},
    {"type": "image", "img_path": "a.jpg", "img_caption": ["그림"]},
]


class _FakeRag:
    """parse_document는 합성 content_list를 반환, insert_content_list 인자를 캡처."""

    def __init__(self, parsed):
        self._parsed = parsed
        self.inserted = None
        self.insert_kwargs = None
        self.parse_calls = 0

    async def parse_document(self, file_path, parse_method=None, **kwargs):
        self.parse_calls += 1
        return list(self._parsed), "parsed-doc-id"

    async def insert_content_list(self, content_list, file_path="unknown_document", **kwargs):
        self.inserted = list(content_list)
        self.insert_kwargs = {"file_path": file_path, **kwargs}


def _labels(blocks):
    return [b.get("type") for b in blocks]


def test_furniture_removed_before_insert():
    """insert로 전달되는 블록에 furniture(header/footer/page_number)가 없다."""
    rag = _FakeRag(_PARSED)
    asyncio.run(ingest_parsed_document(rag, file_path="law.pdf", doc_id="doc-1"))
    assert _labels(rag.inserted) == ["title", "text", "table", "image"]
    assert rag.parse_calls == 1


def test_partition_returned_observable():
    """반환 FurniturePartition으로 제거 내역을 관측할 수 있다."""
    rag = _FakeRag(_PARSED)
    part = asyncio.run(ingest_parsed_document(rag, file_path="law.pdf"))
    assert len(part.kept) == 4
    assert part.dropped_label_counts == {"header": 1, "page_number": 1, "footer": 1}


def test_doc_id_forwarded():
    """caller doc_id가 insert_content_list로 전달된다(없으면 parse 결과 사용)."""
    rag = _FakeRag(_PARSED)
    asyncio.run(ingest_parsed_document(rag, file_path="law.pdf", doc_id="doc-1"))
    assert rag.insert_kwargs["doc_id"] == "doc-1"

    rag2 = _FakeRag(_PARSED)
    asyncio.run(ingest_parsed_document(rag2, file_path="law.pdf"))
    assert rag2.insert_kwargs["doc_id"] == "parsed-doc-id"  # fallback


def test_dropped_labels_logged():
    """제거 라벨 카운트가 로그로 남는다(은닉 금지)."""
    rag = _FakeRag(_PARSED)
    logger = logging.getLogger("src.infrastructure.okf.raganything_ingest")
    records = []
    handler = logging.Handler()
    handler.emit = records.append  # type: ignore[method-assign]
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        asyncio.run(ingest_parsed_document(rag, file_path="law.pdf"))
    finally:
        logger.removeHandler(handler)
    assert any("furniture" in r.getMessage() for r in records)


def test_no_furniture_no_log_clean_passthrough():
    """furniture 없으면 모든 블록 통과(필터가 콘텐츠를 깎지 않음)."""
    clean = [{"type": "text", "text": "a"}, {"type": "table", "table_body": "<t>b</t>"}]
    rag = _FakeRag(clean)
    part = asyncio.run(ingest_parsed_document(rag, file_path="x.pdf"))
    assert _labels(rag.inserted) == ["text", "table"]
    assert part.dropped == ()


def test_a_document_over_the_block_cap_is_refused_before_any_embedding():
    """🔒 **파싱과 색인 사이에서 끊는다** (PLAN_32 §3 — 페이지/엔티티 상한).

    파싱(MinerU, 로컬 CPU)은 공짜에 가깝고 돈이 드는 것은 그 **뒤**의 임베딩·추출이다.
    그래서 여기서 막으면 비용이 한 푼도 안 든다 — `insert_content_list` 가 호출되지
    않았다는 것이 그 증거다.

    ⚠️ 크기 상한(10MB)은 이것을 대신하지 못한다. 10MB PDF 한 장이 수천 블록이 된다.
    """
    from src.domain.errors import InvalidValue

    big = [{"type": "text", "text": f"본문 {i}"} for i in range(12)]
    rag = _FakeRag(big)

    with pytest.raises(InvalidValue, match="색인 상한"):
        asyncio.run(ingest_parsed_document(rag, file_path="big.pdf", max_blocks=10))

    assert rag.parse_calls == 1, "파싱은 일어난다 — 세려면 파싱해야 한다"
    assert rag.inserted is None, "상한을 넘겼는데 색인이 실행됐다 — 비용이 이미 들었다"


def test_the_cap_counts_content_not_furniture():
    """🔒 furniture 를 **뺀 뒤** 센다 — 머리말·쪽번호로 상한을 채우면 실제 콘텐츠가
    적은 문서가 거부된다."""
    blocks = [{"type": "page_number", "text": str(i)} for i in range(20)]
    blocks += [{"type": "text", "text": "본문"}]
    rag = _FakeRag(blocks)

    part = asyncio.run(ingest_parsed_document(rag, file_path="mostly_furniture.pdf", max_blocks=2))

    assert len(part.kept) == 1
    assert rag.inserted is not None, "furniture 20개가 상한을 잡아먹었다"


def test_the_default_cap_lets_a_normal_document_through():
    """양성 대조 — 기본값이 평범한 문서를 막으면 상한이 아니라 고장이다."""
    from src.infrastructure.okf.raganything_ingest import DEFAULT_MAX_INDEXED_BLOCKS

    assert DEFAULT_MAX_INDEXED_BLOCKS >= 1000

    rag = _FakeRag(_PARSED)
    asyncio.run(ingest_parsed_document(rag, file_path="law.pdf"))
    assert rag.inserted is not None
