"""업로드 문서 인용 값 객체: 문서 id, 버전(digest), 쪽을 고정된 형식으로 만든다."""

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects.document_citation import DocumentCitation

TRACK = "11111111-1111-1111-1111-111111111111"
DIGEST = "ab" * 32
PAGE_DIGEST = "cd" * 32


def make(**changes):
    values = dict(
        track_id=TRACK,
        doc_id="doc-a",
        manifest_digest=DIGEST,
        page_index=2,
        excerpt_hash=PAGE_DIGEST,
    )
    values.update(changes)
    return DocumentCitation(**values)


def test_reference_has_document_version_and_page_in_one_fixed_format():
    citation = make()
    assert citation.ref == f"doc:doc-a@{DIGEST[:12]}#p2"
    assert citation.page_number == 3


@pytest.mark.parametrize(
    "changes",
    [
        {"track_id": "not-a-uuid"},
        {"doc_id": ""},
        {"doc_id": "a#b"},
        {"manifest_digest": "short"},
        {"excerpt_hash": "Z" * 64},
        {"page_index": -1},
        {"page_index": 10000},
        {"page_index": True},
    ],
)
def test_malformed_citation_is_rejected(changes):
    with pytest.raises(InvalidValue):
        make(**changes)
