"""HQ document changes preserve exact pages without conferring rule authority."""

from __future__ import annotations

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.revision_impact import DocumentSpan, ItemGrounding, flag_affected_items


def test_equal_revised_text_on_two_pages_keeps_both_review_identities():
    groundings = tuple(
        ItemGrounding("template", 1, "item", DocumentSpan("original", page, "a" * 64))
        for page in (0, 1)
    )
    reviews = flag_affected_items(
        tenant_id="tenant",
        groundings=groundings,
        revised={("original", 0): "b" * 64, ("original", 1): "b" * 64},
    )
    assert len({review.review_id for review in reviews}) == 2


def test_manifest_normalizes_line_endings_but_preserves_changed_whitespace():
    from src.domain.entities.document_revision import DocumentManifest

    first = DocumentManifest.from_pages({0: "첫 기준\r\n두 번째 줄"})
    repeated = DocumentManifest.from_pages({0: "첫 기준\n두 번째 줄"})
    changed = DocumentManifest.from_pages({0: "첫  기준\n두 번째 줄"})
    assert first == repeated
    assert changed.digest != first.digest
    assert changed.pages[0].digest != first.pages[0].digest


def test_explicit_mapping_compares_original_page_to_selected_new_page():
    from src.domain.entities.document_revision import DocumentManifest, revision_hashes

    original = DocumentManifest.from_pages({0: "기준", 1: "그대로"})
    updated = DocumentManifest.from_pages({0: "새 표지", 1: "개정 기준", 2: "그대로"})
    result = revision_hashes("old-doc", original, updated, ((0, 1), (1, 2)))
    assert result == {
        ("old-doc", 0): updated.pages[1].digest,
        ("old-doc", 1): updated.pages[2].digest,
    }


@pytest.mark.parametrize("mapping", [((0, 99),), ((0, 0), (0, 1)), ((-1, 0),)])
def test_ambiguous_or_nonexistent_page_mappings_are_rejected(mapping):
    from src.domain.entities.document_revision import DocumentManifest, revision_hashes

    manifest = DocumentManifest.from_pages({0: "one", 1: "two"})
    with pytest.raises(InvalidValue):
        revision_hashes("old-doc", manifest, manifest, mapping)
