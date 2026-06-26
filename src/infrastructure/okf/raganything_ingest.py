"""RAG-Anything 인입 배선 — 내장 LightRAG의 PG 4-store(kp-db) 구성 (PLAN_32 §1.2·§2.2 · D2/D3).

LightRAG는 RAG-Anything에 **편입**돼 있으므로 따로 조립·주입하지 않는다. RAGAnything이 관리하는
내장 LightRAG에 PG 스토리지 백엔드만 `lightrag_kwargs`로 지정한다 — KV/Vector/Graph(AGE)/
DocStatus 4스토어를 모두 kp-db(PG16+AGE+pgvector)에 둔다. 테넌트 격리는 LightRAG `workspace`
(빈값 거부=fail-closed, D3). parser=mineru·backend=pipeline(egress 0, D7), 임베딩=주입(1차 OpenAI).

raganything/lightrag/mineru는 **워커 컨테이너에만** 설치되므로 lazy import(호스트/CI 보호).
Clean Arch: 외부 의존은 infrastructure 한정. mypy는 ignore_missing_imports로 통과(openai 패턴).
운영은 Cloud Run Job(별도 컴퓨트, PLAN_34 D34-10).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

from src.domain.entities.ingest_artifacts import FurniturePartition
from src.domain.services.ingest_filter import partition_furniture

_log = logging.getLogger(__name__)


def apply_pg_env(kp_dsn: str) -> None:
    """KP_DATABASE_URL → LightRAG가 읽는 POSTGRES_* env로 분해(워커 프로세스 한정).

    LightRAG PG 스토리지는 연결을 env(POSTGRES_HOST/PORT/USER/PASSWORD/DATABASE)에서 읽는다.
    """
    u = urlparse(kp_dsn)
    os.environ["POSTGRES_HOST"] = u.hostname or "localhost"
    os.environ["POSTGRES_PORT"] = str(u.port or 5432)
    os.environ["POSTGRES_USER"] = u.username or "kp"
    os.environ["POSTGRES_PASSWORD"] = u.password or ""
    os.environ["POSTGRES_DATABASE"] = (u.path or "/kp").lstrip("/") or "kp"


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
    """RAGAnything(내장 LightRAG · PG 4-store=kp-db · workspace 격리) 조립.

    workspace 빈값은 거부한다(fail-closed 격리, D3). 모델/임베딩 콜백은 주입(ModelGateway·OpenAI).
    raganything는 호출 시점 lazy import(워커 전용 의존).
    """
    if not workspace:
        raise ValueError("workspace required — 빈 workspace는 cross-tenant 위험(fail-closed, D3)")

    apply_pg_env(kp_dsn)
    os.environ.setdefault("AGE_GRAPH_NAME", graph_name)

    from lightrag.utils import EmbeddingFunc
    from raganything import RAGAnything, RAGAnythingConfig

    config = RAGAnythingConfig(working_dir=working_dir, parser="mineru")
    return RAGAnything(
        config=config,
        llm_model_func=llm_model_func,
        vision_model_func=vision_model_func,
        embedding_func=EmbeddingFunc(
            embedding_dim=embedding_dim, max_token_size=max_token_size, func=embedding_func
        ),
        lightrag_kwargs={
            "workspace": workspace,  # 테넌트 격리(D3)
            "kv_storage": "PGKVStorage",
            "vector_storage": "PGVectorStorage",
            "graph_storage": "PGGraphStorage",  # Apache AGE
            "doc_status_storage": "PGDocStatusStorage",
        },
    )


async def ingest_parsed_document(
    rag: Any,
    *,
    file_path: str,
    doc_id: str | None = None,
    parse_method: str = "auto",
    **parse_kwargs: Any,
) -> FurniturePartition:
    """parse → L1a furniture 필터 → insert (PLAN_32A L1a 배선).

    process_document_complete의 일괄 parse+insert를 분리해, 색인 **전에** page-furniture
    (page_number·header·footer 등)를 구조 라벨로 제거한다(노이즈 색인 방지). 제거 라벨 카운트를
    로그로 남긴다(은닉 금지). egress-0(D7): 신규 외부콜 없음 — parse/insert는 주입된 rag 콜백 경유.

    실측 시그니처(raganything 1.3.1): parse_document(...)->(content_list, parsed_doc_id);
    insert_content_list(content_list, file_path, ..., doc_id, ...). 두 호출 모두 async.
    """
    content_list, parsed_doc_id = await rag.parse_document(
        file_path, parse_method=parse_method, **parse_kwargs
    )
    partition = partition_furniture(content_list)
    if partition.dropped_label_counts:
        _log.info(
            "L1a furniture 필터: 제거 %d블록 %s (file=%s)",
            len(partition.dropped),
            dict(partition.dropped_label_counts),
            file_path,
        )
    await rag.insert_content_list(
        list(partition.kept),
        file_path=file_path,
        doc_id=doc_id or parsed_doc_id,
    )
    return partition
