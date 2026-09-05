"""컨테이너 e2e — enqueue → processor claim+인입 → status processed + kp-db (PLAN_32 §3).

전 경로: PostgresKnowledgeIngestion.enqueue(okf_ingest_jobs) → claim_pending_job(SKIP LOCKED) →
ingest_text_job(D12 prepend·D10 격리·D9 cleanup, LightRAG→kp-db) → mark_status(processed).
검증: status=processed + kp-db에 workspace 격리로 chunk/entity 적재. 실 OpenAI(소액).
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

STORE_DSN = os.environ.get(
    "STORE_DSN", "postgresql://postgres:postgres@host.docker.internal:5433/storeos"
)
KP_DSN = os.environ.get("KP_DSN", "postgresql://kp:kp@host.docker.internal:5432/kp")
OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
DIM = 1536
TEXT = (
    "청춘로 커피 환불 규정: 구매 후 14일 이내에 영수증을 지참하면 전액 환불이 가능하다. "
    "매장 매니저 김태환이 환불 사유를 확인한 뒤 승인한다."
)


def _llm(prompt, system_prompt=None, history_messages=None, **kw):
    from lightrag.llm.openai import openai_complete_if_cache

    return openai_complete_if_cache(
        "gpt-4o-mini",
        prompt,
        system_prompt=system_prompt,
        history_messages=history_messages or [],
        api_key=OPENAI_KEY,
        **kw,
    )


async def main() -> None:
    assert OPENAI_KEY, "OPENAI_API_KEY 필요"
    import psycopg
    from lightrag.llm.openai import openai_embed
    from src.domain.value_objects.knowledge import DocumentRef
    from src.infrastructure.okf.ingest_processor import (
        claim_pending_job,
        ingest_text_job,
        mark_status,
    )
    from src.infrastructure.okf.ingest_queue import PostgresKnowledgeIngestion, workspace_for

    tenant = str(uuid.uuid4())
    doc_id = f"doc-{uuid.uuid4().hex[:8]}"
    admin = psycopg.connect(STORE_DSN, autocommit=True)
    admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'e2e') ON CONFLICT DO NOTHING", (tenant,)
    )

    ref = DocumentRef(
        tenant_id=tenant,
        scope="tenant",
        doc_id=doc_id,
        storage_key=f"local/{doc_id}.txt",
        content_type="text/plain",
        content_hash=f"h-{doc_id}",
        source_type="manual",
        trust_level="tenant_admin",
        review_status="approved",
        sensitivity="internal",
        uploader_actor_id="mgr-1",
        uploader_role="store_mgr",
        uploader_context="카페 환불 규정 매뉴얼. 핵심: 매장명·금액·기간·담당자.",
    )
    q = PostgresKnowledgeIngestion(lambda: psycopg.connect(STORE_DSN))
    track_id = q.enqueue(ref, idempotency_key=f"idem-{doc_id}")
    print("enqueue OK track_id:", track_id)

    # 워커: claim → 인입 → status
    work = psycopg.connect(STORE_DSN)
    job = claim_pending_job(work, "e2e-worker")
    assert job and str(job["track_id"]) == track_id, f"claim 실패: {job}"
    print("claim OK workspace:", job["workspace"])
    embed = partial(openai_embed.func, model="text-embedding-3-small", api_key=OPENAI_KEY)
    try:
        await ingest_text_job(
            job,
            kp_dsn=KP_DSN,
            text=TEXT,
            llm_model_func=_llm,
            embedding_func=embed,
            embedding_dim=DIM,
        )
        mark_status(work, track_id, "processed")
    except Exception as e:
        mark_status(work, track_id, "failed", error=str(e))
        raise
    print("ingest + mark processed OK")

    # 검증: status=processed + kp-db workspace 적재
    status = work.execute(
        "SELECT status FROM okf_ingest_jobs WHERE track_id = %s", (track_id,)
    ).fetchone()[0]
    print("최종 status:", status)
    assert status == "processed"

    import asyncpg

    ws = workspace_for(ref)
    conn = await asyncpg.connect(KP_DSN)
    try:
        chunks = await conn.fetchval(
            "SELECT count(*) FROM lightrag_doc_chunks WHERE workspace = $1", ws
        )
        ents = await conn.fetchval(
            "SELECT count(*) FROM lightrag_full_entities WHERE workspace = $1", ws
        )
        print(f"kp-db: chunks={chunks} entities={ents} (workspace={ws})")
        assert chunks > 0
    finally:
        await conn.close()
    print("E2E_INGEST_PASS")


if __name__ == "__main__":
    asyncio.run(main())
