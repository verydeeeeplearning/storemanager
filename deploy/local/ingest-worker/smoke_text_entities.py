"""컨테이너 스모크 — 실 한국어 텍스트 직접 인입 → 엔티티/관계 추출 검증 (PLAN_32 Ph4a 보강).

PDF 텍스트추출 아티팩트(reportlab CID 폰트 → ToUnicode 없음 → MinerU가 한국어 못 읽음)와 분리해,
**실 한국어 콘텐츠**가 LightRAG 엔티티 추출(graph RAG)을 거쳐 kp-db에 적재되는지 확인한다.
ainsert(텍스트) 경로라 MinerU 불요. 실 OpenAI(gpt-4o-mini 추출 + 임베딩).
"""

import asyncio
import os
import sys
import uuid
from functools import partial

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

KP_DSN = os.environ.get("KP_DSN", "postgresql://kp:kp@host.docker.internal:5432/kp")
OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
DIM = 1536

TEXT = (
    "청춘로 커피는 서울 강남에 위치한 카페다. "
    "환불 규정에 따르면 고객은 구매 후 14일 이내에 영수증을 지참하면 전액 환불을 받을 수 있다. "
    "개봉한 원두는 환불이 불가하고 교환만 가능하다. "
    "매장 매니저인 김태환은 환불 사유를 확인한 뒤 승인한다."
)


def _llm(prompt, system_prompt=None, history_messages=None, **kwargs):
    from lightrag.llm.openai import openai_complete_if_cache

    return openai_complete_if_cache(
        "gpt-4o-mini",
        prompt,
        system_prompt=system_prompt,
        history_messages=history_messages or [],
        api_key=OPENAI_KEY,
        **kwargs,
    )


async def main() -> None:
    assert OPENAI_KEY, "OPENAI_API_KEY 필요"
    from lightrag import LightRAG
    from lightrag.kg.shared_storage import initialize_pipeline_status
    from lightrag.llm.openai import openai_embed
    from lightrag.utils import EmbeddingFunc
    from src.infrastructure.okf.raganything_ingest import apply_pg_env

    workspace = f"text-ent-{uuid.uuid4().hex[:8]}"
    apply_pg_env(KP_DSN)
    os.environ["AGE_GRAPH_NAME"] = "okf_lightrag"
    embed = partial(openai_embed.func, model="text-embedding-3-small", api_key=OPENAI_KEY)

    lrag = LightRAG(
        working_dir="/tmp/lrag_text",
        workspace=workspace,
        llm_model_func=_llm,
        embedding_func=EmbeddingFunc(embedding_dim=DIM, max_token_size=8192, func=embed),
        kv_storage="PGKVStorage",
        vector_storage="PGVectorStorage",
        graph_storage="PGGraphStorage",
        doc_status_storage="PGDocStatusStorage",
    )
    await lrag.initialize_storages()
    await initialize_pipeline_status()
    print("LightRAG init OK — workspace:", workspace)

    await lrag.ainsert(TEXT)
    await lrag.finalize_storages()
    print("ainsert OK")

    import asyncpg

    conn = await asyncpg.connect(KP_DSN)
    try:
        ent = await conn.fetchval(
            "SELECT count(*) FROM lightrag_full_entities WHERE workspace = $1", workspace
        )
        rel = await conn.fetchval(
            "SELECT count(*) FROM lightrag_full_relations WHERE workspace = $1", workspace
        )
        vent = await conn.fetchval(
            "SELECT count(*) FROM lightrag_vdb_entity WHERE workspace = $1", workspace
        )
        print(
            f"=== 한국어 엔티티 추출: entities={ent} relations={rel} vdb_entity={vent}", flush=True
        )
        # entity_names는 배열 컬럼(이 LightRAG 버전은 동명 엔티티를 집계).
        rows = await conn.fetch(
            "SELECT entity_names FROM lightrag_full_entities WHERE workspace = $1 LIMIT 8",
            workspace,
        )
        sample: list[str] = []
        for r in rows:
            sample.extend(r["entity_names"] or [])
        print("entity 샘플:", sample, flush=True)
        assert ent > 0 and sample, "엔티티 추출 0 — graph RAG 미작동"
    finally:
        await conn.close()
    print("TEXT_ENTITIES_PASS")


if __name__ == "__main__":
    asyncio.run(main())
