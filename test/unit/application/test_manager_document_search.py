"""업로드 문서 검색 use case: 기존 OKF 검색 게이트를 거쳐 인용을 만든다."""

from dataclasses import dataclass, replace

import pytest
from src.application.use_cases.manager_document_search import ManagerDocumentSearch
from src.application.use_cases.okf_retrieval import RetrieveKnowledgeUseCase
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.uploaded_document import UploadedDocumentHit
from src.domain.value_objects.document_citation import DocumentCitation

TRACK = "11111111-1111-1111-1111-111111111111"
DIGEST = "ab" * 32


@dataclass
class Scope:
    tenant_id: str = "tenant"


def hit(page: int, *, policy: str = "sanitize", score: float = 1.0) -> UploadedDocumentHit:
    citation = DocumentCitation(
        track_id=TRACK,
        doc_id="doc-a",
        manifest_digest=DIGEST,
        page_index=page,
        excerpt_hash="cd" * 32,
    )
    return UploadedDocumentHit(
        concept_id=f"{TRACK}#{page}",
        tenant_id="tenant",
        scope="tenant",
        title="위생 점검 매뉴얼",
        snippet=f"{page}쪽 본문",
        citation_ref=citation.ref,
        source_url=None,
        source_type="manual",
        trust_level="tenant_admin",
        review_status="approved",
        sensitivity="internal",
        injection_policy=policy,  # type: ignore[arg-type]
        ttl_days=None,
        stale=False,
        score=score,
        citation=citation,
    )


class Okf:
    def __init__(self, hits):
        self.hits = hits
        self.calls = []

    def search(self, query, type, tags, scope):
        self.calls.append((query, type, tags, scope.tenant_id))
        return list(self.hits)

    def view(self, concept_id, scope):
        raise AssertionError("document search must not read concepts")

    def propose_patch(self, concept_id, patch, rationale):
        raise AssertionError("document search is read only")


def service(hits, *, max_hits=5):
    okf = Okf(hits)
    return okf, ManagerDocumentSearch(RetrieveKnowledgeUseCase(okf), Scope(), max_hits=max_hits)


def test_hits_become_citations_with_document_version_and_page():
    okf, search = service([hit(0), hit(3, score=0.5)])
    outcome = search.search("냉장고 온도")
    assert outcome.status == "found"
    assert [c.citation.page_index for c in outcome.citations] == [0, 3]
    assert outcome.citations[0].citation.ref.startswith("doc:doc-a@")
    assert okf.calls == [("냉장고 온도", None, None, "tenant")]


def test_quarantined_pages_are_removed_by_the_existing_search_gate_and_counted():
    _, search = service([hit(0), hit(1, policy="quarantine"), hit(2, policy="block")])
    outcome = search.search("규칙")
    assert [c.citation.page_index for c in outcome.citations] == [0]
    assert outcome.blocked_count == 2


def test_no_hit_is_absent_not_found():
    _, search = service([])
    outcome = search.search("없는 내용")
    assert (outcome.status, outcome.citations) == ("absent", ())


def test_result_is_ordered_by_score_and_bounded():
    _, search = service([hit(i, score=i / 10) for i in range(8)], max_hits=3)
    assert [c.citation.page_index for c in search.search("규칙").citations] == [7, 6, 5]


def test_a_plain_okf_concept_is_never_turned_into_a_document_citation():
    plain = replace(hit(0), citation=None)
    _, search = service([plain])
    outcome = search.search("규칙")
    assert outcome.citations == () and outcome.blocked_count == 1


@pytest.mark.parametrize("query", ["", "   ", "x" * 501])
def test_query_is_bounded(query):
    _, search = service([hit(0)])
    with pytest.raises(InvalidValue):
        search.search(query)
