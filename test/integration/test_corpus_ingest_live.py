"""법령 코퍼스 라이브 적재 — Tier1 핵심 노무법령 (PLAN_32B US-003).

LAW_OC+OPENAI_API_KEY+KP_DATABASE_URL present 시 ingest_corpus로 핵심 노무 법령(근로기준법·
최저임금법·기간제법)을 실 kp-db law_common에 전체 조문 적재(richness-first)하고 법령별 count>0·
검색 회수를 입증. build_law_egress_policy로 egress allowlist도 라이브 검증. 멱등(결정론 cid).
"""

import os

import pytest
from src.infrastructure.composition import (
    build_law_egress_policy,
    build_okf_adapter,
    ingest_corpus,
)
from src.infrastructure.okf.law_corpus import CorpusLaw

from test.fakes import FakeTenantScope

pytestmark = pytest.mark.integration

_TENANT = "11111111-1111-1111-1111-111111111111"
_LIVE = bool(
    os.environ.get("LAW_OC")
    and os.environ.get("OPENAI_API_KEY")
    and os.environ.get("KP_DATABASE_URL")
    and os.environ.get("KP_APP_DATABASE_URL")
)
_CORE = [
    CorpusLaw("근로기준법", "1"),
    CorpusLaw("최저임금법", "1"),
    CorpusLaw("기간제 및 단시간근로자 보호 등에 관한 법률", "1"),
]


@pytest.mark.skipif(not _LIVE, reason="LAW_OC/OPENAI_API_KEY/KP_DATABASE_URL 미설정 — 라이브 skip")
def test_corpus_ingest_live_core_labor():
    adapter = build_okf_adapter()
    assert adapter is not None

    counts = ingest_corpus(
        okf_adapter=adapter,
        scope=FakeTenantScope(""),  # 전역 law_common
        laws=_CORE,
        policy=build_law_egress_policy(),  # egress allowlist 라이브
    )
    print(f"CORPUS_LIVE_PASS counts={counts}")
    assert all(c > 0 for c in counts.values()), f"적재 0 법령 존재: {counts}"

    hits = adapter.search(
        "최저임금", None, None, FakeTenantScope(_TENANT), workspace="law_common"
    )
    assert any("최저임금법" in h.title for h in hits), "전역 법령 검색 회수 실패"
