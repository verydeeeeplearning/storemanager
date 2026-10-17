"""공고 내용 비교 규칙 (P71-F030 후보 2, 과제 1).

수집과 감시는 같은 공고가 '바뀌었는가'를 각자 판단한다. 두 판단이 어긋나면 감시는 개정
이벤트를 쌓는데 카탈로그는 그대로이거나, 반대로 카탈로그만 바뀐다. 그래서 비교 규칙은 도메인
한 곳에 두고 수집(저장한 행과 비교)과 감시(수집한 공고의 지문)가 같은 정규화를 쓴다. 이 파일은
그 규칙을 확인한다.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from src.domain.services.grant_revision import (
    catalog_content,
    catalog_row_values,
    changed_content_fields,
    content_fingerprint,
    row_content,
)
from src.domain.value_objects.driver_data import GrantCatalog, GrantRequirements


def _catalog(**kw: Any) -> GrantCatalog:
    base: dict[str, Any] = dict(
        external_id="PBLN-1",
        title="소상공인 정책자금",
        field="금융",
        apply_start="2026-10-01",
        apply_end="2026-12-31",
        supervising_inst="중소벤처기업부",
        operating_inst="소상공인시장진흥공단",
        receiving_inst=None,
        registered_at="2026-09-30 09:00:00",
        detail_url="https://www.bizinfo.go.kr/detail/1",
        source_url="https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do",
    )
    base.update(kw)
    return GrantCatalog(**base)


def _fingerprint(catalog: GrantCatalog) -> str:
    return content_fingerprint(catalog_content(catalog))


def test_the_same_catalog_has_the_same_fingerprint() -> None:
    assert _fingerprint(_catalog()) == _fingerprint(_catalog())


@pytest.mark.parametrize(
    "change",
    [
        {"apply_end": "2027-01-31"},
        {"apply_start": "2026-10-05"},
        {"title": "소상공인 정책자금 (연장)"},
        {"field": "기술"},
        {"requirements": GrantRequirements(extracted_axes=("region",), region="서울")},
        {"requirements": GrantRequirements(extracted_axes=("biz_type",))},
        {"detail_url": None},
        {"receiving_inst": "접수기관"},
    ],
)
def test_a_change_to_what_the_screens_show_changes_the_fingerprint(change: dict[str, Any]) -> None:
    assert _fingerprint(_catalog(**change)) != _fingerprint(_catalog())


@pytest.mark.parametrize(
    "change",
    [
        {"supervising_inst": "다른 부처"},
        {"registered_at": "2026-10-02 10:00:00"},
    ],
)
def test_fields_the_catalog_does_not_store_do_not_make_a_revision(change: dict[str, Any]) -> None:
    """저장하지 않는 값이 바뀌었다고 개정으로 세면 카탈로그는 그대로인데 이벤트만 쌓인다."""
    assert _fingerprint(_catalog(**change)) == _fingerprint(_catalog())


def test_a_date_in_another_format_is_not_a_revision() -> None:
    assert _fingerprint(_catalog(apply_end="20261231")) == _fingerprint(
        _catalog(apply_end="2026-12-31")
    )


def test_blank_and_missing_values_are_the_same_value() -> None:
    assert _fingerprint(_catalog(field="  ")) == _fingerprint(_catalog(field=""))
    assert _fingerprint(_catalog(apply_start=None)) == _fingerprint(_catalog(apply_start=" "))
    assert _fingerprint(_catalog(title=" 소상공인 정책자금 ")) == _fingerprint(_catalog())


def test_the_order_of_the_read_axes_does_not_matter() -> None:
    first = GrantRequirements(extracted_axes=("region", "biz_type"))
    second = GrantRequirements(extracted_axes=("biz_type", "region"))

    assert _fingerprint(_catalog(requirements=first)) == _fingerprint(_catalog(requirements=second))


def _stored_row(catalog: GrantCatalog) -> dict[str, Any]:
    """수집이 저장하는 행의 내용 열. 실제 저장은 `ingest_grants` 가 이 값을 그대로 쓴다."""
    return catalog_row_values(catalog)


def test_a_stored_row_and_the_catalog_it_came_from_have_the_same_fingerprint() -> None:
    """수집과 감시가 같은 공고를 같은 지문으로 본다 - 저장 형식(JSON 배열, 날짜 문자열)을 거쳐도."""
    catalog = _catalog(
        requirements=GrantRequirements(
            extracted_axes=("region", "annual_revenue_krw"), region="서울", max_revenue_krw=1000
        )
    )

    assert content_fingerprint(row_content(_stored_row(catalog))) == _fingerprint(catalog)


def test_a_row_without_the_newer_columns_reads_as_empty_values() -> None:
    """옛 행(요건·지원분야 열이 비어 있거나 없는 행)은 '값 없음'으로 읽는다."""
    legacy = {"title": "t", "apply_start": None, "apply_end": "20261231"}

    content = row_content(legacy)

    assert content["support_field"] is None
    assert content["requirement_axes_extracted"] == ()
    assert content["biz_type"] is None


def test_changed_fields_names_exactly_what_differs() -> None:
    stored = _stored_row(_catalog())
    incoming = catalog_content(_catalog(apply_end="2027-01-31", title="새 제목"))

    assert changed_content_fields(stored, incoming) == ("title", "apply_end")


def test_changed_fields_is_empty_for_the_same_content() -> None:
    catalog = _catalog()

    assert changed_content_fields(_stored_row(catalog), catalog_content(catalog)) == ()
    assert (
        changed_content_fields(
            _stored_row(catalog), catalog_content(replace(catalog, apply_end="20261231"))
        )
        == ()
    )
