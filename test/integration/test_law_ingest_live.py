"""법령 코퍼스 라이브 적재 스모크 — 근로기준법 end-to-end (PLAN_32B US-003).

LAW_OC + OPENAI_API_KEY + KP_DATABASE_URL 모두 present일 때만 실행(아니면 skip, CI/포크 보호).
실 법제처 fetch → LawText→concept → 실 kp-db(law_common) 적재(실 OpenAI 임베딩, richness-first) →
전역 법령 검색 회수까지 전 경로를 입증. 반복 실행해도 멱등(결정론 concept_id).
"""

import os

import pytest
from src.infrastructure.composition import build_okf_ingest_adapter, ingest_law

from test.fakes import FakeTenantScope

pytestmark = pytest.mark.integration

_TENANT = "11111111-1111-1111-1111-111111111111"

_LIVE = bool(
    os.environ.get("LAW_OC")
    and os.environ.get("OPENAI_API_KEY")
    and os.environ.get("KP_DATABASE_URL")
)


@pytest.mark.skipif(not _LIVE, reason="LAW_OC/OPENAI_API_KEY/KP_DATABASE_URL 미설정 — 라이브 skip")
def test_law_ingest_live_geunrobeop():
    adapter = build_okf_ingest_adapter()
    assert adapter is not None, (
        "OKF 어댑터가 조립되지 않았습니다. ⚠️ env 문제가 아닐 가능성이 높습니다 — "
        "`_build_okf_adapter`는 `run_context`/`state_conn_factory`가 없으면 조용히 None을 "
        "돌려줍니다(임베딩이 ModelGateway 예산 회계를 거쳐야 하기 때문). 그 run context를 "
        "만드는 것은 **PLAN_32 A10 인입 워커**의 몫이고 아직 없습니다. "
        "즉 LAW_OC를 채워도 이 테스트는 A10 전까지 열리지 않습니다(실측 2026-08-16)."
    )

    # 실 법제처 → 조문 적재(앞 8조문, 소액 임베딩).
    count = ingest_law(
        okf_adapter=adapter,
        scope=FakeTenantScope(""),  # 전역 law_common
        law_name="근로기준법",
        max_articles=8,
    )
    assert count > 0, "조문 적재 0 — 라이브 fetch/map 경로 실패"

    # 테넌트가 전역 법령을 검색·회수.
    hits = adapter.search("근로시간", None, None, FakeTenantScope(_TENANT), workspace="law_common")
    assert any("근로기준법" in h.title for h in hits), "전역 법령 검색 회수 실패"
    law = next(h for h in hits if "근로기준법" in h.title)
    assert law.source_type == "law_ref" and law.scope == "global"
    print(f"LAW_INGEST_LIVE_PASS count={count} top={law.title!r}")
