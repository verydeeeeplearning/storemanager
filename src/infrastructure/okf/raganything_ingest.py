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


async def ingest_parsed_document(
    rag: Any,
    *,
    file_path: str,
    doc_id: str | None = None,
    parse_method: str = "auto",
    **parse_kwargs: Any,
) -> FurniturePartition:
    """Parse a document, drop page furniture, then insert only retained blocks."""
    content_list, parsed_doc_id = await rag.parse_document(
        file_path, parse_method=parse_method, **parse_kwargs
    )
    partition = partition_furniture(content_list)
    if partition.dropped_label_counts:
        _log.info(
            "L1a furniture filter: dropped %d blocks %s (file=%s)",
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
