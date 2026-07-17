"""sec-okf-corpus(PLAN_38 9B): RetrieveKnowledgeUseCase가 검색측 injection 게이트를 강제.

quarantine/block 정책 concept은 에이전트 컨텍스트에서 제외(blocked_count 관측)하고 allow/sanitize만
반환한다. 노드는 이 use case에 위임(adapter.search 직접호출 금지) — 검색측 방어 단일 경로. DB 불요.
"""

import pytest
from src.application.use_cases.okf_retrieval import RetrieveKnowledgeUseCase
from src.domain.interfaces.ports import OKFSearchResult

pytestmark = [pytest.mark.security]


def _r(cid: str, policy: str) -> OKFSearchResult:
    return OKFSearchResult(
        concept_id=cid,
        tenant_id="t",
        scope="tenant",
        title=cid,
        snippet="",
        citation_ref=cid,
        source_url=None,
        source_type="manual",
        trust_level="tenant_admin",
        review_status="approved",
        sensitivity="internal",
        injection_policy=policy,  # type: ignore[arg-type]
        ttl_days=None,
        stale=False,
        score=1.0,
    )


class _FakeOKF:
    def __init__(self, results):
        self._results = results
        self.calls = 0

    def search(self, query, type, tags, scope):
        self.calls += 1
        return list(self._results)

    def view(self, concept_id, scope):
        return None

    def propose_patch(self, concept_id, patch, rationale):
        return "pw"


def test_quarantine_and_block_excluded_from_agent_context():
    fake = _FakeOKF(
        [_r("a", "allow"), _r("b", "sanitize"), _r("c", "quarantine"), _r("d", "block")]
    )
    out = RetrieveKnowledgeUseCase(fake).retrieve("q", object())
    assert {r.concept_id for r in out.results} == {"a", "b"}  # allow/sanitize만 주입
    assert out.blocked_count == 2  # quarantine+block 차단(관측)


def test_all_safe_zero_blocked():
    fake = _FakeOKF([_r("a", "allow"), _r("b", "sanitize")])
    out = RetrieveKnowledgeUseCase(fake).retrieve("q", object())
    assert out.blocked_count == 0
    assert len(out.results) == 2


def test_delegates_to_port_search_once():
    fake = _FakeOKF([])
    RetrieveKnowledgeUseCase(fake).retrieve("q", object(), type="manual")
    assert fake.calls == 1  # adapter.search 직접호출이 아닌 use case 위임
