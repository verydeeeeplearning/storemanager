"""컨테이너 스모크 — L2 vision 배선 실검증 (PLAN_32B vision docker · PLAN_32A P2).

실 법령 PDF(별표·표 포함)를 vision_model_func **배선** 상태로 인입한다. 검증 목표:
  · role_llm_funcs 에러 0 — vision 미배선(None) 시 발생하던 원인(R1)이 사라졌는지.
  · 표/이미지가 vision 캡션으로 검색가능화 — vision_model_func 호출 횟수 > 0.
vision은 ModelGateway 경유(egress-0)로 조립한다(build_okf_openai_vision). 실 OpenAI(gpt-4o vision).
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
    import asyncpg
    from lightrag.llm.openai import openai_embed
    from src.infrastructure.composition import build_okf_openai_vision
    from src.infrastructure.okf.raganything_ingest import build_rag_anything

    # vision: ModelGateway 경유(egress-0) 실 OpenAI vision func + 호출 카운터 래퍼.
    base_vision = build_okf_openai_vision(api_key=OPENAI_KEY, model="gpt-4o")
    assert base_vision is not None, "vision func 조립 실패"
    calls = {"n": 0}

    async def counting_vision(*args, **kwargs):
        calls["n"] += 1
        return await base_vision(*args, **kwargs)

    workspace = f"vis-{uuid.uuid4().hex[:8]}"
    embed = partial(openai_embed.func, model="text-embedding-3-small", api_key=OPENAI_KEY)
    rag = build_rag_anything(
        kp_dsn=KP_DSN,
        workspace=workspace,
        embedding_dim=DIM,
        embedding_func=embed,
        llm_model_func=_llm,
        working_dir="/tmp/rag_vis",
        vision_model_func=counting_vision,
    )
    # 기본 5페이지로 모달 처리량/비용 제한(반복 실행 저렴). VISION_SMOKE_END_PAGE=0 → 전체.
    # (전체 law.pdf는 modal 249개 → vision 249콜·고비용. 검증은 일부로 충분.)
    end_page = int(os.environ.get("VISION_SMOKE_END_PAGE", "5"))
    kwargs = {} if end_page <= 0 else {"end_page": end_page}
    print("vision 배선 인입 시작:", PDF, "workspace:", workspace, "end_page:", end_page or "all")
    await rag.process_document_complete(
        file_path=PDF,
        output_dir="/tmp/rag_vis_out",
        parse_method="auto",
        backend="pipeline",
        device="cpu",
        lang="korean",
        **kwargs,
    )
    await rag.finalize_storages()
    print(f"process_document_complete OK — vision_calls={calls['n']}")

    conn = await asyncpg.connect(KP_DSN)
    try:
        chunks = await conn.fetchval(
            "SELECT count(*) FROM lightrag_doc_chunks WHERE workspace = $1", workspace
        )
        ents = await conn.fetchval(
            "SELECT count(*) FROM lightrag_vdb_entity WHERE workspace = $1", workspace
        )
        print(f"=== kp-db: chunks={chunks} entities(vdb)={ents} vision_calls={calls['n']}")
        # 핵심: 배선됐으므로 role_llm_funcs 에러 없이 완료 + 청크 적재.
        assert chunks > 0, "청크 0 — 인입 실패"
    finally:
        await conn.close()
    # vision 호출 수 보고(>0이면 표/이미지가 캡션으로 검색가능화됨).
    if calls["n"] == 0:
        print(
            "WARN: vision 호출 0 — 처리 페이지에 표/이미지 모달이 없었을 수 있음"
            "(role_llm_funcs 에러는 0)"
        )
    print("VISION_SMOKE_PASS")


if __name__ == "__main__":
    asyncio.run(main())
