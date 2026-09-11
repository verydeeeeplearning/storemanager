"""RAG-Anything ingestion wiring for LightRAG PostgreSQL stores.

The worker container owns the heavy RAG-Anything/LightRAG dependencies, so all
imports stay lazy. LightRAG reads PostgreSQL settings from process environment;
this module snapshots and restores those variables around construction so a
single worker process cannot leak one job's database settings into the next.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

from src.domain.entities.ingest_artifacts import FurniturePartition
from src.domain.errors import InvalidValue
from src.domain.services.ingest_filter import partition_furniture

_log = logging.getLogger(__name__)
_PG_ENV_KEYS = (
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_DATABASE",
    "AGE_GRAPH_NAME",
)


def apply_pg_env(kp_dsn: str, *, graph_name: str | None = None) -> dict[str, str | None]:
    """Apply LightRAG PostgreSQL env vars and return the previous values."""
    previous = {key: os.environ.get(key) for key in _PG_ENV_KEYS}
    parsed = urlparse(kp_dsn)
    os.environ["POSTGRES_HOST"] = parsed.hostname or "localhost"
    os.environ["POSTGRES_PORT"] = str(parsed.port or 5432)
    os.environ["POSTGRES_USER"] = parsed.username or "kp"
    os.environ["POSTGRES_PASSWORD"] = parsed.password or ""
    os.environ["POSTGRES_DATABASE"] = (parsed.path or "/kp").lstrip("/") or "kp"
    if graph_name is not None:
        os.environ["AGE_GRAPH_NAME"] = graph_name
    return previous


def restore_pg_env(previous: dict[str, str | None]) -> None:
    """Restore a snapshot returned by ``apply_pg_env``."""
    for key, value in previous.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def build_rag_anything(
    *,
    kp_dsn: str,
    workspace: str,
    embedding_dim: int,
    embedding_func: Callable[..., Any],
    llm_model_func: Callable[..., Any],
    working_dir: str,
    vision_model_func: Callable[..., Any] | None = None,
    graph_name: str = "okf_lightrag",
    max_token_size: int = 8192,
) -> Any:
    """Build RAGAnything with PG KV/vector/graph/doc-status storage."""
    if not workspace:
        raise ValueError("workspace required: empty workspace risks cross-tenant writes")

    return _build_rag_anything_with_env(
        kp_dsn=kp_dsn,
        workspace=workspace,
        embedding_dim=embedding_dim,
        embedding_func=embedding_func,
        llm_model_func=llm_model_func,
        working_dir=working_dir,
        vision_model_func=vision_model_func,
        graph_name=graph_name,
        max_token_size=max_token_size,
    )


def _build_rag_anything_with_env(
    *,
    kp_dsn: str,
    workspace: str,
    embedding_dim: int,
    embedding_func: Callable[..., Any],
    llm_model_func: Callable[..., Any],
    working_dir: str,
    vision_model_func: Callable[..., Any] | None,
    graph_name: str,
    max_token_size: int,
) -> Any:
    previous = apply_pg_env(kp_dsn, graph_name=graph_name)
    try:
        from lightrag.utils import EmbeddingFunc
        from raganything import RAGAnything, RAGAnythingConfig

        config = RAGAnythingConfig(working_dir=working_dir, parser="mineru")
        return RAGAnything(
            config=config,
            llm_model_func=llm_model_func,
            vision_model_func=vision_model_func,
            embedding_func=EmbeddingFunc(
                embedding_dim=embedding_dim,
                max_token_size=max_token_size,
                func=embedding_func,
            ),
            lightrag_kwargs={
                "workspace": workspace,
                "kv_storage": "PGKVStorage",
                "vector_storage": "PGVectorStorage",
                "graph_storage": "PGGraphStorage",
                "doc_status_storage": "PGDocStatusStorage",
            },
        )
    finally:
        restore_pg_env(previous)


# 🔒 한 문서가 만들 수 있는 색인 블록 상한 (PLAN_32 §3 step1 — "페이지/엔티티 상한").
#
#    ## 왜 업로드가 아니라 여기인가
#    업로드 시점에는 PDF 페이지 수를 셀 수 없다 — 이 레포에 PDF 파서가 없고(`uv.lock` 은
#    frozen) 현대 PDF 는 객체 스트림이 압축돼 있어 바이트 훑기로는 못 센다.
#
#    그런데 **여기가 더 나은 자리**이기도 하다. 파싱(MinerU, 로컬 CPU)은 공짜에 가깝고
#    돈이 드는 것은 그 **뒤**의 임베딩·엔티티 추출이다. 파싱 결과를 보고 끊으면
#    비용이 발생하기 **전에** 막힌다 — 업로드에서 막는 것과 비용 차이가 거의 없다.
#
#    ⚠️ 10MB PDF 한 장이 수천 블록이 될 수 있다. 크기 상한은 이것을 대신하지 못한다.
# 사용자 결정 2026-08-19: 비용 상한 해제. 이 값은 예산이 아니라 **폭주 방어**로만 남는다
# (한 문서가 비정상적으로 많은 블록을 뱉는 경우). 정상 문서는 여기 닿지 않는다.
DEFAULT_MAX_INDEXED_BLOCKS = 200_000


async def ingest_parsed_document(
    rag: Any,
    *,
    file_path: str,
    doc_id: str | None = None,
    parse_method: str = "auto",
    # 🔴 **`PLAN_32 D7` 이 요구하는 핀인데 코드에 없었다** (실측 2026-08-19). MinerU 의
    #    기본 backend 는 `hybrid-engine` 이고, 그것은 `MinerU2.5-Pro-2605-1.2B`(VLM)을
    #    런타임에 받는다. 워커 Dockerfile 주석은 *"backend=pipeline 고정"* 이라고 적고
    #    있었지만 **아무도 그것을 설정하지 않았다** — 문서가 미구현을 정책처럼 적고 있었다.
    #    네트워크를 끊은 컨테이너에서 파싱을 돌려 보고서야 드러났다.
    backend: str = "pipeline",
    max_blocks: int = DEFAULT_MAX_INDEXED_BLOCKS,
    skip_index: bool = False,
    **parse_kwargs: Any,
) -> FurniturePartition:
    """Parse a document, drop page furniture, then insert only retained blocks."""
    content_list, parsed_doc_id = await rag.parse_document(
        file_path, parse_method=parse_method, backend=backend, **parse_kwargs
    )
    partition = partition_furniture(content_list)
    if len(partition.kept) > max_blocks:
        # 🔒 furniture 를 **뺀 뒤** 센다 — 머리말/쪽번호로 상한을 채우면 실제 콘텐츠가
        #    적은 문서가 거부된다. 그리고 insert **전**이라 임베딩이 한 번도 안 일어난다.
        raise InvalidValue(
            f"문서가 색인 상한을 넘었다: {len(partition.kept)}/{max_blocks} 블록 "
            f"({file_path}). 문서를 나눠서 올려라."
        )
    if partition.dropped_label_counts:
        _log.info(
            "L1a furniture filter: dropped %d blocks %s (file=%s)",
            len(partition.dropped),
            dict(partition.dropped_label_counts),
            file_path,
        )
    if not skip_index:
        await rag.insert_content_list(
            list(partition.kept),
            file_path=file_path,
            doc_id=doc_id or parsed_doc_id,
        )
    return partition
