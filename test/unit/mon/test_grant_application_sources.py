"""Public application source context is preserved, revised and never guessed into a portal."""

import json
from dataclasses import replace
from hashlib import sha256

import pytest
from src.domain.services.grant_revision import (
    catalog_content,
    changed_content_fields,
    content_fingerprint,
)
from src.infrastructure.api.grants import _version

from test.unit.mon.test_grant_requirements_ingest import _catalog


def test_detail_or_receiving_institution_changes_are_real_catalog_revisions():
    original = _catalog(detail_url="https://www.bizinfo.go.kr/detail/1", receiving_inst="기관 A")
    changed = replace(
        original, detail_url="https://www.bizinfo.go.kr/detail/2", receiving_inst="기관 B"
    )
    before, after = catalog_content(original), catalog_content(changed)
    assert changed_content_fields(before, after) == ("detail_url", "receiving_inst")
    assert content_fingerprint(before) != content_fingerprint(after)


def test_new_context_changes_dossier_source_version_but_absent_context_keeps_old_version():
    old = {"title": "지원사업", "source_url": "https://www.bizinfo.go.kr/api"}
    assert _version(old) == _version({**old, "detail_url": None, "receiving_inst": None})
    assert _version(old) != _version({**old, "detail_url": "https://www.bizinfo.go.kr/detail/1"})
    assert _version(old) != _version({**old, "receiving_inst": "기관 A"})


def test_empty_source_context_is_not_inferred_from_the_collection_api():
    content = catalog_content(_catalog(detail_url=None, receiving_inst=None))
    assert content.get("detail_url") is None and content.get("receiving_inst") is None


def test_absent_new_metadata_preserves_historical_watch_fingerprints():
    content = catalog_content(_catalog())
    legacy = {
        key: value for key, value in content.items() if key not in {"detail_url", "receiving_inst"}
    }
    expected = sha256(
        json.dumps(
            legacy, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=list
        ).encode()
    ).hexdigest()
    assert content_fingerprint(content) == expected


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "https://user:password@example.com/1",
        "https://example.com:bad/1",
        "https://",
    ],
)
def test_unsafe_announcement_urls_remain_unknown(url):
    assert catalog_content(_catalog(detail_url=url))["detail_url"] is None


@pytest.mark.parametrize("institution", ["", "x" * 501, 42])
def test_invalid_listing_institution_remains_unknown(institution):
    assert catalog_content(_catalog(receiving_inst=institution))["receiving_inst"] is None


def test_valid_case_variant_and_short_http_urls_are_not_lost():
    assert (
        catalog_content(_catalog(detail_url="HTTPS://www.bizinfo.go.kr/1"))["detail_url"]
        == "HTTPS://www.bizinfo.go.kr/1"
    )
    assert catalog_content(_catalog(detail_url="http://a"))["detail_url"] == "http://a"
