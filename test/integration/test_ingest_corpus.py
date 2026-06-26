"""법령 코퍼스 일괄 적재 — ingest_corpus + egress 정책 (PLAN_32B US-001).

fake driver/adapter로 ingest_corpus가 여러 법령 순회·법령별 카운트·부분 실패 격리함을 검증.
build_law_egress_policy가 www.law.go.kr를 allowlist에 포함함을 확인. 네트워크/kp-db 0.
"""

import pytest
from src.domain.value_objects.driver_data import LawText
from src.infrastructure.composition import build_law_egress_policy, ingest_corpus
from src.infrastructure.drivers.law import LAW_HOST
from src.infrastructure.okf.law_corpus import CorpusLaw

from test.fakes import FakeTenantScope

pytestmark = pytest.mark.integration


class _FakeDriver:
    """법령명→조문 매핑. search는 name을 mst로 에코, fetch_law는 mst로 조문 반환."""

    def __init__(self, by_name: dict[str, list[LawText]], fail: set[str] | None = None):
        self._by_name = by_name
        self._fail = fail or set()

    def search(self, *, law_name, credential_ref, policy=None):
        if law_name in self._fail:
            raise RuntimeError(f"search 실패: {law_name}")
        return [{"name": law_name, "mst": law_name, "law_id": law_name}]

    def fetch_law(self, *, credential_ref, law_id=None, mst=None, policy=None):
        return self._by_name.get(mst, [])


class _FakeAdapter:
    def __init__(self):
        self.upserts: list[tuple[str, str]] = []

    def upsert(self, concept, scope, *, workspace="default"):
        self.upserts.append((concept["concept_id"], workspace))
        return concept["concept_id"]


def _lt(law_id, no, body="본문"):
    return LawText(law_id=law_id, article_no=no, title="", body=body, source_url="u")


def test_ingest_corpus_iterates_and_counts():
    driver = _FakeDriver(
        {
            "근로기준법": [_lt("근로기준법", "1"), _lt("근로기준법", "2")],
            "최저임금법": [_lt("최저임금법", "1")],
        }
    )
    adapter = _FakeAdapter()
    counts = ingest_corpus(
        okf_adapter=adapter,
        scope=FakeTenantScope(""),
        laws=[CorpusLaw("근로기준법", "1"), CorpusLaw("최저임금법", "1")],
        driver=driver,
    )
    assert counts == {"근로기준법": 2, "최저임금법": 1}
    assert all(ws == "law_common" for _, ws in adapter.upserts)  # 전역 workspace
    assert len(adapter.upserts) == 3


def test_ingest_corpus_isolates_partial_failure():
    driver = _FakeDriver(
        {"최저임금법": [_lt("최저임금법", "1")]},
        fail={"근로기준법"},  # 한 법령만 실패
    )
    adapter = _FakeAdapter()
    counts = ingest_corpus(
        okf_adapter=adapter,
        scope=FakeTenantScope(""),
        laws=[CorpusLaw("근로기준법", "1"), CorpusLaw("최저임금법", "1")],
        driver=driver,
    )
    assert counts["근로기준법"] == 0  # 실패 격리(0)
    assert counts["최저임금법"] == 1  # 나머지는 계속 적재


def test_egress_policy_allowlists_law_host():
    policy = build_law_egress_policy()
    assert LAW_HOST in policy.provider_allowlist
