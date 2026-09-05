"""컨테이너 스모크 — 실제 법령 PDF(산업안전보건법 시행규칙) MinerU 인입 (PLAN_32 Ph4a 실문서).

정상 텍스트 레이어가 있는 실 법령 PDF를 MinerU(backend=pipeline·CPU)로 파싱→OpenAI 추출/임베딩→
kp-db 인입. reportlab CID 아티팩트와 달리 텍스트가 정상 추출되고 엔티티가 나오는지 검증한다.
비용/시간 절감 위해 앞 2페이지만(end_page). 실 OpenAI(소액).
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
PDF = "/app/deploy/local/ingest-worker/testdocs/law.pdf"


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
    from lightrag.llm.openai import openai_embed
    from src.infrastructure.okf.raganything_ingest import build_rag_anything

    workspace = f"law-{uuid.uuid4().hex[:8]}"
    embed = partial(openai_embed.func, model="text-embedding-3-small", api_key=OPENAI_KEY)
    rag = build_rag_anything(
        kp_dsn=KP_DSN,
        workspace=workspace,
        embedding_dim=DIM,
        embedding_func=embed,
        llm_model_func=_llm,
        working_dir="/tmp/rag_law",
    )
    print("실 법령 PDF 파싱 시작:", PDF, "workspace:", workspace)
    await rag.process_document_complete(
        file_path=PDF,
        output_dir="/tmp/rag_law_out",
        parse_method="auto",
        backend="pipeline",
        device="cpu",
        lang="korean",
        end_page=2,
    )
    await rag.finalize_storages()
    print("process_document_complete OK")

    import asyncpg

    conn = await asyncpg.connect(KP_DSN)
    try:
        chunks = await conn.fetchval(
            "SELECT count(*) FROM lightrag_doc_chunks WHERE workspace = $1", workspace
        )
        # 실제 추출 엔티티 수는 vdb_entity(개별 엔티티). full_entities는 동명 집계라 행수가 적다.
        ents = await conn.fetchval(
            "SELECT count(*) FROM lightrag_vdb_entity WHERE workspace = $1", workspace
        )
        sample = await conn.fetchval(
            "SELECT left(content, 220) FROM lightrag_doc_chunks WHERE workspace = $1 "
            "AND content NOT LIKE '%Content Analysis%' LIMIT 1",
            workspace,
        )
        print(f"=== kp-db: chunks={chunks} entities(vdb)={ents} (workspace={workspace})")
        print("=== 추출 법령 텍스트 샘플 ===")
        print(sample)
        # 실 PDF는 정상 텍스트 추출 → 청크 + 엔티티 > 0이어야(reportlab 아티팩트와 대조).
        assert chunks > 0, "청크 0 — 텍스트 추출 실패"
        assert ents > 0, "엔티티 0 — 실 법령에서 추출 실패(예상 밖)"
    finally:
        await conn.close()
    print("REAL_PDF_PASS")


if __name__ == "__main__":
    asyncio.run(main())
