"""인입 handler 배선 — 잡 하나가 실제로 무엇이 되는가 (PLAN_32 A10).

`lightrag`·`raganything` 없이 검증 가능한 전부를 고정한다: 바이트를 어디서 가져오는가,
어느 갈래로 가는가, 임시 파일이 어떤 모양인가. 실제 LightRAG 호출은 워커 컨테이너가 본다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from src.infrastructure.okf.ingest_handler import TEXT_CONTENT_TYPES, build_ingest_handler
from src.infrastructure.okf.raganything_ingest import DEFAULT_MAX_INDEXED_BLOCKS

pytestmark = [pytest.mark.integration]


class _Storage:
    def __init__(self, blobs: dict[str, bytes]) -> None:
        self._blobs = blobs
        self.reads: list[str] = []

    def get(self, key: str) -> bytes:
        self.reads.append(key)
        if key not in self._blobs:
            raise LookupError(key)
        return self._blobs[key]

    def put(self, key: str, data: bytes, *, content_type: str) -> str:  # pragma: no cover
        raise AssertionError("handler 는 쓰지 않는다")

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:  # pragma: no cover
        raise AssertionError("handler 는 URL 을 신뢰하지 않는다 — 자기 자격증명으로 읽는다")

    def exists(self, key: str) -> bool:  # pragma: no cover
        return key in self._blobs


def _job(**over: Any) -> dict[str, Any]:
    job = {
        "track_id": "trk-1",
        "tenant_id": "t-1",
        "doc_id": "doc-1",
        "workspace": "ws-1",
        "storage_key": "t-1/knowledge/_tenant/abc.txt",
        "content_type": "text/plain",
        "uploader_context": "매뉴얼",
    }
    job.update(over)
    return job


class _ProcessedStatus:
    """LightRAG 가 `processed` 를 적어 둔 상태의 kp 커넥션 대역."""

    def __enter__(self) -> _ProcessedStatus:
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False

    def execute(self, sql: str, params: Any = None) -> _ProcessedStatus:
        return self

    def fetchone(self) -> tuple[str]:
        return ("processed",)


def _handler(storage: _Storage, calls: dict[str, Any]):
    async def fake_text(job, **kw):
        calls["text"] = (job, kw)

    def fake_build_rag(**kw):
        calls["build"] = kw
        # working_dir 는 아직 만들어지지 않아도 되지만 파일은 이미 있어야 한다.
        calls["source_exists_at_build"] = None
        return {"rag": True}

    async def fake_parsed(rag, *, file_path, doc_id, max_blocks=None):
        calls["parsed"] = {
            "rag": rag,
            "file_path": file_path,
            "doc_id": doc_id,
            "max_blocks": max_blocks,
            "bytes": Path(file_path).read_bytes(),
            "suffix": Path(file_path).suffix,
        }

    return build_ingest_handler(
        storage=storage,
        # PLAN_52 Phase 1 — 인입 뒤 LightRAG 상태를 회수한다. 이 파일은 **배선**을 보므로
        # 성공을 적어 둔 대역을 준다. 확인 자체의 센서는 `test_okf_ingest_status_mirror`.
        kp_conn_factory=_ProcessedStatus,
        kp_dsn="postgresql://kp:kp@kp-db:5432/kp",
        embedding_func=object(),
        llm_model_func=object(),
        vision_model_func=object(),
        embedding_dim=1536,
        ingest_text=fake_text,
        build_rag=fake_build_rag,
        ingest_parsed=fake_parsed,
    )


def test_text_documents_skip_the_parser_entirely() -> None:
    storage = _Storage({"t-1/knowledge/_tenant/abc.txt": "안녕 매뉴얼".encode()})
    calls: dict[str, Any] = {}

    _handler(storage, calls)(_job())

    assert storage.reads == ["t-1/knowledge/_tenant/abc.txt"]
    assert "text" in calls and "parsed" not in calls
    assert calls["text"][1]["text"] == "안녕 매뉴얼"
    assert calls["text"][1]["embedding_dim"] == 1536


def test_binary_documents_land_on_disk_with_their_extension() -> None:
    """🔒 MinerU 는 **확장자로 파서를 고른다** — 잃으면 PDF 가 알 수 없는 바이너리가 된다."""
    storage = _Storage({"t-1/knowledge/s-1/deadbeef.pdf": b"%PDF-1.7 body"})
    calls: dict[str, Any] = {}

    _handler(storage, calls)(
        _job(storage_key="t-1/knowledge/s-1/deadbeef.pdf", content_type="application/pdf")
    )

    assert "text" not in calls
    assert calls["parsed"]["bytes"] == b"%PDF-1.7 body"
    assert calls["parsed"]["suffix"] == ".pdf"
    assert calls["parsed"]["doc_id"] == "doc-1"
    assert calls["build"]["workspace"] == "ws-1"
    assert calls["build"]["vision_model_func"] is not None
    # 🔒 색인 블록 상한이 실제로 넘어간다 — 기본값에 맡기면 이 이음매가 무검증이다.
    assert calls["parsed"]["max_blocks"] == DEFAULT_MAX_INDEXED_BLOCKS


def test_the_temp_file_is_gone_after_the_job() -> None:
    """D9 — 파기 대상이 될 원본이 디스크에 남지 않는다."""
    storage = _Storage({"t-1/knowledge/s-1/deadbeef.pdf": b"%PDF-1.7 body"})
    calls: dict[str, Any] = {}

    _handler(storage, calls)(
        _job(storage_key="t-1/knowledge/s-1/deadbeef.pdf", content_type="application/pdf")
    )

    assert not Path(calls["parsed"]["file_path"]).exists()


def test_the_branch_reads_the_mime_type_not_the_short_domain_name() -> None:
    """🔴 **여기서 한 번 틀릴 뻔했다.**

    도메인 정책(`knowledge_upload_policy`)은 내부적으로 `text`·`pdf` 같은 짧은 이름을 쓰지만,
    `accept_document` 가 잡 행에 넣는 것은 **선언된 MIME 문자열**이다. 짧은 이름으로 분기하면
    모든 텍스트 문서가 MinerU 로 가서 파서를 통과하지 못한다.
    """
    assert TEXT_CONTENT_TYPES == {"text/plain", "text/markdown"}
    assert "text" not in TEXT_CONTENT_TYPES  # 짧은 이름은 텍스트 갈래가 아니다

    storage = _Storage({"t-1/knowledge/_tenant/abc.txt": b"x"})
    calls: dict[str, Any] = {}
    _handler(storage, calls)(_job(content_type="text"))

    assert "text" not in calls, "짧은 이름이 텍스트 갈래로 들어갔다 — 분기가 MIME 를 안 본다"


def test_a_key_without_an_extension_fails_loudly() -> None:
    storage = _Storage({"t-1/knowledge/s-1/noext": b"%PDF-1.7"})
    with pytest.raises(ValueError, match="확장자"):
        _handler(storage, {})(
            _job(storage_key="t-1/knowledge/s-1/noext", content_type="application/pdf")
        )


def test_a_missing_object_propagates_so_the_drain_can_judge_it() -> None:
    """🔒 삼키면 잡이 `processed` 로 끝나고 색인은 빈 채로 남는다."""
    with pytest.raises(LookupError):
        _handler(_Storage({}), {})(_job())
