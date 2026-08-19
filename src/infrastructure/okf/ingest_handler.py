"""인입 잡 하나를 실제로 처리한다 — 업로드가 만든 잡의 **소비자** (PLAN_32 A10).

`drain_ingest_jobs` 는 claim 과 상태 전이만 안다. 잡 하나를 *무엇으로* 만드는지는 여기다:

    storage_key → 원본 바이트 → (텍스트 | 바이너리) → LightRAG 4-store

## 🔒 `content_type` 은 **MIME 문자열**이다 (실측 2026-08-18)

`accept_document` 가 돌려주는 `content_type` 은 선언된 MIME 그대로이고
(`text/plain`·`application/pdf`·…), 그 값이 잡 행에 저장된다. 도메인 정책 내부의 짧은 이름
(`text`·`pdf`)이 아니다 — 짧은 이름으로 분기하면 **모든 텍스트 문서가 MinerU 경로로 가서**
파서를 통과하지 못하고 실패한다. 확인하지 않았으면 그렇게 썼을 자리다.

## 왜 두 갈래인가

- **텍스트**(`text/plain`·`text/markdown`) — 파싱할 것이 없다. 바로 `ingest_text_job`.
  D12 신뢰 헤더 prepend·D10 격리·D9 임시파일 정리는 그 함수가 소유한다.
- **그 밖**(pdf·docx·이미지) — MinerU 가 파일 경로를 요구하므로 임시 파일로 떨어뜨린 뒤
  `ingest_parsed_document`(furniture 필터 포함)로 넘긴다.

⚠️ `lightrag`·`raganything`·`mineru` 는 **워커 이미지에만** 있다. 그래서 이 모듈은 그것들을
import 하지 않고, 실제 호출 두 개(`ingest_text_job`·`build_rag_anything`)를 **주입 가능한
인자**로 둔다 — 그래야 배선(바이트 가져오기·분기·임시파일)을 로컬 스위트로 검증할 수 있다.
"""

from __future__ import annotations

import asyncio
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from src.domain.interfaces.ports import StoragePort
from src.infrastructure.okf.raganything_ingest import DEFAULT_MAX_INDEXED_BLOCKS

# 파싱이 필요 없는 형식. 나머지는 전부 MinerU 를 거친다.
TEXT_CONTENT_TYPES = frozenset({"text/plain", "text/markdown"})


def _suffix_for(storage_key: str) -> str:
    """임시 파일 확장자 — 저장 키가 내용주소+확장자라 거기서 그대로 딴다.

    MinerU 는 확장자로 파서를 고른다. 확장자를 잃으면 PDF 가 알 수 없는 바이너리가 된다.
    """
    suffix = PurePosixPath(storage_key).suffix
    if not suffix:
        raise ValueError(f"저장 키에 확장자가 없다: {storage_key!r}")
    return suffix


def build_ingest_handler(
    *,
    storage: StoragePort,
    kp_dsn: str,
    embedding_func: Any,
    llm_model_func: Any,
    vision_model_func: Any,
    embedding_dim: int,
    max_blocks: int = DEFAULT_MAX_INDEXED_BLOCKS,
    ingest_text: Callable[..., Any] | None = None,
    build_rag: Callable[..., Any] | None = None,
    ingest_parsed: Callable[..., Any] | None = None,
) -> Callable[[Mapping[str, Any]], None]:
    """잡 하나를 처리하는 동기 콜러블을 만든다 — `drain_ingest_jobs(ingest=...)` 에 넣는다.

    주입 인자 셋(`ingest_text`·`build_rag`·`ingest_parsed`)은 기본값이 **워커 이미지 전용**
    함수다. 로컬 테스트는 이것을 대역으로 바꿔 배선만 검증한다.

    🔒 예외를 삼키지 않는다. 실패는 drain 이 재시도/종단으로 판정해야 하고, 여기서 접으면
    잡이 `processed` 로 끝나면서 색인은 비어 있는 상태가 된다.
    """

    def handle(job: Mapping[str, Any]) -> None:
        storage_key = str(job["storage_key"])
        data = storage.get(storage_key)
        content_type = str(job.get("content_type") or "")

        if content_type in TEXT_CONTENT_TYPES:
            text_fn = ingest_text
            if text_fn is None:
                from src.infrastructure.okf.ingest_processor import ingest_text_job

                text_fn = ingest_text_job
            asyncio.run(
                text_fn(
                    dict(job),
                    kp_dsn=kp_dsn,
                    # 업로드가 UTF-8 로 읽히는지 이미 확인했다(`accept_document`).
                    text=data.decode("utf-8"),
                    llm_model_func=llm_model_func,
                    embedding_func=embedding_func,
                    embedding_dim=embedding_dim,
                )
            )
            return

        builder = build_rag
        if builder is None:
            from src.infrastructure.okf.raganything_ingest import build_rag_anything

            builder = build_rag_anything
        parser = ingest_parsed
        if parser is None:
            from src.infrastructure.okf.raganything_ingest import ingest_parsed_document

            parser = ingest_parsed_document

        # D9 — 파싱 산출물은 ephemeral. 원본도 여기서만 존재하고 블록과 함께 사라진다.
        with tempfile.TemporaryDirectory(prefix="okf_ingest_") as tmp:
            source = Path(tmp) / f"{job['doc_id']}{_suffix_for(storage_key)}"
            source.write_bytes(data)
            rag = builder(
                kp_dsn=kp_dsn,
                workspace=str(job["workspace"]),
                embedding_dim=embedding_dim,
                embedding_func=embedding_func,
                llm_model_func=llm_model_func,
                vision_model_func=vision_model_func,
                working_dir=str(Path(tmp) / "work"),
            )
            # 🔒 **명시적으로 넘긴다.** 기본값에만 맡기면 이 이음매가 무검증으로 남는다 —
            #    테스트가 파서를 대역으로 갈기 때문에, 여기서 인자를 빠뜨려도 아무도 못 본다.
            asyncio.run(
                parser(
                    rag,
                    file_path=str(source),
                    doc_id=str(job["doc_id"]),
                    max_blocks=max_blocks,
                )
            )

    return handle
