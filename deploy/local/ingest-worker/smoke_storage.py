"""컨테이너 스모크 — LightRAG PG 4-store(kp-db) 인입 wiring 검증 (PLAN_32 Ph3).

워커 이미지 안에서 실행. **fake 모델/임베딩 콜백으로 OpenAI 비용 0·모델 다운로드 0**. 검증:
  1) build_rag_anything가 RAGAnything(내장 LightRAG)을 구성한다(예외 0).
  2) LightRAG PG 4-store(KV/Vector/Graph(AGE)/DocStatus)가 kp-db에 초기화된다.
  3) 텍스트 ainsert가 kp-db에 영속된다(workspace 격리).

실행(호스트):
  docker run --rm -v "$PWD":/app -w /app -e PYTHONPATH=/app \
    -e KP_DSN=postgresql://kp:kp@host.docker.internal:5432/kp \
    storeos/ingest-worker:dev python deploy/local/ingest-worker/smoke_storage.py
"""

import asyncio
import os

import numpy as np

KP_DSN = os.environ.get("KP_DSN", "postgresql://kp:kp@host.docker.internal:5432/kp")
WS = "smoke-tenant"
DIM = 1536


async def _fake_embed(texts):
    """결정론 토큰-백 벡터(네트워크 0)."""
    out = []
    for t in texts:
        v = np.zeros(DIM, dtype=np.float32)
        for tok in str(t).split():
            v[abs(hash(tok)) % DIM] += 1.0
        out.append(v)
    return np.array(out)


async def _fake_llm(prompt, system_prompt=None, history_messages=None, **kwargs):
    return ""  # 엔티티 0 — 스토리지 wiring만 검증(LLM 호출 0)


async def main() -> None:
    from lightrag import LightRAG
    from lightrag.kg.shared_storage import initialize_pipeline_status
    from lightrag.utils import EmbeddingFunc
    from src.infrastructure.okf.raganything_ingest import apply_pg_env, build_rag_anything

    # 1) build_rag_anything 구성(내장 LightRAG 경로) — 예외 없이 인스턴스 생성.
    rag = build_rag_anything(
        kp_dsn=KP_DSN,
        workspace=WS,
        embedding_dim=DIM,
        embedding_func=_fake_embed,
        llm_model_func=_fake_llm,
        working_dir="/tmp/rag_smoke",
    )
    print("RAGAnything 구성 OK:", type(rag).__name__)

    # 2) LightRAG PG 4-store 직접 init + ainsert(스토리지 layer 검증).
    apply_pg_env(KP_DSN)
    os.environ["AGE_GRAPH_NAME"] = "okf_lightrag"
    lrag = LightRAG(
        working_dir="/tmp/lrag_smoke",
        workspace=WS,
        llm_model_func=_fake_llm,
        embedding_func=EmbeddingFunc(embedding_dim=DIM, max_token_size=8192, func=_fake_embed),
        kv_storage="PGKVStorage",
        vector_storage="PGVectorStorage",
        graph_storage="PGGraphStorage",
        doc_status_storage="PGDocStatusStorage",
    )
    await lrag.initialize_storages()
    await initialize_pipeline_status()
    print("LightRAG PG 4-store init OK (kp-db)")

    # 3) 텍스트 인입 → kp-db 영속.
    await lrag.ainsert("환불 규정: 구매 후 14일 이내 영수증 지참 시 전액 환불 가능하다.")
    print("ainsert OK")
    await lrag.finalize_storages()
    print("SMOKE_PASS")


if __name__ == "__main__":
    asyncio.run(main())
