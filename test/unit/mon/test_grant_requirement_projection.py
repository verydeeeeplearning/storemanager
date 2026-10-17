"""카탈로그 행 -> 공고 도메인 뷰 투영이 '읽지 못한 요건'을 `pass` 로 만들지 않는다 (P71-F030).

## 무엇이 있었나

수집 행(`ingest_grants`)에는 지역·매출 상한·직원 수 요건 필드가 없다. 그런데 투영 `_grant()` 는
없는 값을 '제한 없음'으로 읽었고, `explain_eligibility` 는 그 위에서 4축 모두 `pass` 를 냈다.
그 판정이 서류 준비(dossier) 허용 조건까지 이어졌다.

## 이 시험이 고정하는 것

· 요건을 읽었다는 표시(`requirement_axes_extracted`)가 없는 행은 해당 축이 `unknown` 이다.
· 표시가 있고 값이 비어 있는 축은 '제한 없음'이다 - `pass` 는 이 경우에만 나온다.
· 표시가 없어도 값이 적혀 있으면 그 값은 공고가 말한 제한이다.
· 서류 준비 차단 사유에 '요건 미확인' 이 실린다.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from src.domain.entities.grant import ELIGIBILITY_AXES
from src.domain.services.grant_match import GrantProfileFacts, explain_eligibility
from src.infrastructure.api.grants import _grant, _preparation_block_reasons, _version

_STORE = GrantProfileFacts(
    biz_type="음식점", region="서울", annual_revenue_krw=50_000_000, employee_count=4
)


def _ingested_row(**override: Any) -> dict[str, Any]:
    """`ingest_grants` 가 실제로 만드는 행의 모양 - 요건 필드가 없다."""
    row: dict[str, Any] = {
        "id": "g-1",
        "external_id": "X1",
        "title": "소상공인 지원",
        "biz_type": None,
        "region": None,
        "apply_end": "2026-12-31",
        "source_url": "https://www.bizinfo.go.kr/x",
        "confidence": 0.95,
    }
    row.update(override)
    return row


def test_an_ingested_row_with_no_requirement_information_is_unknown_on_every_axis() -> None:
    assessment = explain_eligibility(_STORE, _grant(_ingested_row()))

    assert assessment.status == "unknown"
    assert [(rule.field, rule.status) for rule in assessment.rules] == [
        (field, "unknown") for field in ELIGIBILITY_AXES
    ]


def test_a_null_or_empty_extraction_marker_means_nothing_was_read() -> None:
    for marker in (None, [], ()):
        row = _ingested_row(requirement_axes_extracted=marker)
        assert explain_eligibility(_STORE, _grant(row)).status == "unknown"


def test_every_axis_declared_read_and_empty_is_an_open_notice() -> None:
    row = _ingested_row(requirement_axes_extracted=list(ELIGIBILITY_AXES))

    assessment = explain_eligibility(_STORE, _grant(row))

    assert assessment.status == "pass"
    assert all(rule.requirement_known for rule in assessment.rules)


def test_a_missing_store_fact_still_reads_unknown_when_the_notice_is_open() -> None:
    row = _ingested_row(requirement_axes_extracted=list(ELIGIBILITY_AXES))
    no_revenue = GrantProfileFacts(
        biz_type="음식점", region="서울", annual_revenue_krw=None, employee_count=4
    )
    row["max_revenue_krw"] = 100_000_000

    assessment = explain_eligibility(no_revenue, _grant(row))

    revenue = {rule.field: rule for rule in assessment.rules}["annual_revenue_krw"]
    assert revenue.status == "unknown"
    assert revenue.requirement_known is True  # 원인은 매장 쪽이다


def test_requirement_values_on_the_row_reach_the_domain_view() -> None:
    row = _ingested_row(
        requirement_axes_extracted=["region", "annual_revenue_krw", "employee_count"],
        region="부산",
        max_revenue_krw=10_000_000,
        min_employee_count=10,
        max_employee_count=20,
    )

    grant = _grant(row)
    assert grant.eligible_regions == ("부산",)
    assert grant.max_revenue_krw == 10_000_000
    assert (grant.min_employee_count, grant.max_employee_count) == (10, 20)
    statuses = {rule.field: rule.status for rule in explain_eligibility(_STORE, grant).rules}
    assert statuses["region"] == "fail"
    assert statuses["annual_revenue_krw"] == "fail"
    assert statuses["employee_count"] == "fail"


def test_a_stated_value_counts_without_a_marker() -> None:
    grant = _grant(_ingested_row(region="부산"))
    statuses = {rule.field: rule.status for rule in explain_eligibility(_STORE, grant).rules}
    assert statuses["region"] == "fail"
    assert statuses["annual_revenue_krw"] == "unknown"


def test_unconfirmed_requirements_are_a_named_preparation_block_reason() -> None:
    grant = _grant(_ingested_row())
    reasons = _preparation_block_reasons(
        grant,
        assessment=explain_eligibility(_STORE, grant),
        deadline=date(2026, 12, 31),
        stale=False,
        freshness_missing=(),
        expired=False,
    )

    assert "eligibility_unknown" in reasons
    assert "grant_requirements_unconfirmed" in reasons


def test_a_fully_read_open_notice_has_no_requirement_block_reason() -> None:
    grant = _grant(_ingested_row(requirement_axes_extracted=list(ELIGIBILITY_AXES)))
    reasons = _preparation_block_reasons(
        grant,
        assessment=explain_eligibility(_STORE, grant),
        deadline=date(2026, 12, 31),
        stale=False,
        freshness_missing=(),
        expired=False,
    )
    assert "grant_requirements_unconfirmed" not in reasons
    assert "eligibility_unknown" not in reasons


def test_the_source_version_is_unchanged_for_rows_without_requirement_information() -> None:
    """🔒 이미 만들어진 dossier 의 `source_version` 을 이 수리가 깨뜨리지 않는다."""
    legacy = _ingested_row()
    with_empty_marker = _ingested_row(
        requirement_axes_extracted=[], max_revenue_krw=None, min_employee_count=None
    )
    assert _version(legacy) == _version(with_empty_marker)


def test_reading_the_requirements_changes_the_source_version() -> None:
    """요건을 읽은 결과가 달라지면 자격 판정이 달라진다 - 그러면 점주가 보던 버전이 낡은 것이다."""
    before = _version(_ingested_row())
    after = _version(_ingested_row(requirement_axes_extracted=list(ELIGIBILITY_AXES)))
    assert before != after
    assert _version(_ingested_row(max_revenue_krw=10)) != before
