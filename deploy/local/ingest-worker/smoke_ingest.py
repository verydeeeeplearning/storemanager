"""컨테이너 스모크 — 실 MinerU+OpenAI로 한국어 문서 end-to-end 인입 (PLAN_32 Ph4a).

합성 한국어 PDF를 만들고 RAG-Anything(내장 LightRAG)으로 process_document_complete:
  MinerU(backend=pipeline·CPU) 파싱 → OpenAI 엔티티추출·임베딩 → kp-db 4-store write → aquery 검색.
⚠ 실 OpenAI 호출(소액) + MinerU 모델 최초 다운로드(HF 캐시 볼륨 영속). 합성 데이터=국외이전 안전.

실행(호스트):
  docker run --rm -v "$PWD":/app -w /app -e PYTHONPATH=/app \
    --env-file .env.local -e KP_DSN=postgresql://kp:kp@host.docker.internal:5432/kp \
    -v mineru_models:/root/.cache storeos/ingest-worker:dev \
    python deploy/local/ingest-worker/smoke_ingest.py
"""

import asyncio
import os
import sys
import uuid
from functools import partial

# slim 베이스 C locale에서 LightRAG가 한국어 로그를 ascii 스트림에 쓰면 UnicodeEncodeError →
# stdout/stderr를 UTF-8로 강제(기존 logging 핸들러도 in-place 적용).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

KP_DSN = os.environ.get("KP_DSN", "postgresql://kp:kp@host.docker.internal:5432/kp")
OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
WS = "ingest-smoke"
DIM = 1536
DOC_PATH = "/tmp/refund_policy.pdf"
OUT_DIR = "/tmp/rag_ingest_out"


def _make_korean_pdf(path: str) -> None:
    """reportlab CID 폰트로 한국어 PDF 생성(매장 매뉴얼 모사)."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont("HYSMyeongJo-Medium"))
    c = canvas.Canvas(path)
    c.setFont("HYSMyeongJo-Medium", 15)
    lines = [
        "청춘로 커피 환불 규정",
        "",
        "1. 구매 후 14일 이내에 영수증을 지참하면 전액 환불이 가능하다.",
        "2. 개봉한 원두는 환불이 불가하며 교환만 가능하다.",
        "3. 환불은 결제한 카드로만 처리하며 현금 환불은 하지 않는다.",
        "4. 매장 매니저가 환불 사유를 확인한 뒤 승인한다.",
    ]
    y = 800
    for ln in lines:
        c.drawString(50, y, ln)
        y -= 28
    c.save()


def _openai_llm(prompt, system_prompt=None, history_messages=None, **kwargs):
    from lightrag.llm.openai import openai_complete_if_cache

    return openai_complete_if_cache(
        "gpt-4o-mini",
        prompt,
        system_prompt=system_prompt,
        history_messages=history_messages or [],
        api_key=OPENAI_KEY,
        **kwargs,
    )


def _openai_vision(
    prompt, system_prompt=None, history_messages=None, image_data=None, messages=None, **kwargs
):
    from lightrag.llm.openai import openai_complete_if_cache

    if messages:
        return openai_complete_if_cache(
            "gpt-4o", "", messages=messages, api_key=OPENAI_KEY, **kwargs
        )
    if image_data:
        return openai_complete_if_cache(
            "gpt-4o",
            "",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{image_data}"},
                        },
                    ],
                },
            ],
            api_key=OPENAI_KEY,
            **kwargs,
        )
    return _openai_llm(prompt, system_prompt, history_messages, **kwargs)


async def main() -> None:
    assert OPENAI_KEY, "OPENAI_API_KEY 필요(--env-file .env.local)"
    from lightrag.llm.openai import openai_embed
    from src.infrastructure.okf.raganything_ingest import build_rag_anything

    _make_korean_pdf(DOC_PATH)
    print("한국어 PDF 생성 OK:", DOC_PATH)

    embed_func = partial(openai_embed.func, model="text-embedding-3-small", api_key=OPENAI_KEY)
    workspace = f"{WS}-{uuid.uuid4().hex[:8]}"  # 매 run 신규 workspace → dedup 회피, 실 추출 강제
    # vision_model_func 제공 시 aquery가 VLM-enhanced 경로(raganything None-prompt 버그)로 라우팅됨.
    # 텍스트 문서 스모크라 vision 생략 — 이미지 캡션·VLM 질의는 Ph5 실어댑터에서 다룬다.
    rag = build_rag_anything(
        kp_dsn=KP_DSN,
        workspace=workspace,
        embedding_dim=DIM,
        embedding_func=embed_func,
        llm_model_func=_openai_llm,
        working_dir="/tmp/rag_ingest",
    )
    print("RAGAnything 구성 OK — MinerU 파싱 시작...  workspace:", workspace)

    # parser는 RAGAnythingConfig(parser="mineru")에 지정됨 — 호출엔 MinerU kwargs만 전달.
    await rag.process_document_complete(
        file_path=DOC_PATH,
        output_dir=OUT_DIR,
        parse_method="auto",
        backend="pipeline",
        device="cpu",
        lang="korean",
    )
    await rag.finalize_storages()  # 루프 종료 전 명시 flush(teardown race 방지)
    print("process_document_complete OK — 4-store 인입 완료")

    # 견고한 검증: aquery 합성 대신 kp-db 영속 데이터를 직접 확인(asyncpg=이미지 내장).
    await _verify_kp_db(workspace)
    print("SMOKE_INGEST_PASS")


async def _verify_kp_db(workspace: str) -> None:
    """kp-db에 LightRAG 4-store 데이터가 workspace 격리로 영속됐는지 직접 검증(asyncpg)."""
    import asyncpg

    conn = await asyncpg.connect(KP_DSN)
    try:
        tables = [
            r["tablename"]
            for r in await conn.fetch(
                "SELECT tablename FROM pg_tables WHERE tablename ILIKE 'lightrag%'"
            )
        ]
        counts: dict[str, int] = {}
        for t in tables:
            has_ws = await conn.fetchval(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name = $1 AND column_name = 'workspace'",
                t,
            )
            if has_ws:
                counts[t] = await conn.fetchval(
                    # 🔒 `noqa` 는 진단이 보고되는 **그 줄**에 있어야 한다. 포맷이 줄을
                    #    나누면서 아래 인자 줄로 밀려나 억제가 대상을 잃었다(2026-09-04).
                    f"SELECT count(*) FROM {t} WHERE workspace = $1",  # noqa: S608
                    workspace,
                )
        print("=== kp-db LightRAG 적재(workspace 격리) ===")
        for t, n in sorted(counts.items()):
            print(f"  {t}: {n}")
        chunk_total = sum(n for t, n in counts.items() if "chunk" in t.lower())
        assert chunk_total > 0, f"청크 적재 0 — 인입 실패 (counts={counts})"
        graph = await conn.fetchval(
            "SELECT count(*) FROM ag_catalog.ag_graph WHERE name LIKE $1",
            f"%{workspace.replace('-', '_')}%",
        )
        print(f"  AGE graph(workspace): {graph}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
