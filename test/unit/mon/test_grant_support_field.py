"""기업마당 '지원분야'는 업종 제한이 아니다 (P71-F030 후보 2, 과제 2).

수집기는 기업마당 응답의 지원분야(금융, 기술, 인력 같은 지원 형태)를 `GrantCatalog.field` 에 담는다.
예전 수집은 이 값을 `grants_catalog.biz_type` 에 넣었고, 읽기 경로는 값이 적힌 업종 축을 '공고가
말한 제한'으로 읽어서 지원분야가 금융인 공고를 음식점 매장에 `fail` 로 판정했다. 지원 형태와
매장 업종은 서로 다른 질문이다. 이 파일은 (1) 지원분야가 업종 제한 열로 들어가지 않고 별도
열에 보존되는지, (2) 그래서 다른 업종 매장이 `fail` 이 되지 않는지, (3) 업종 제한을 실제로 읽은
공고는 계속 제한으로 작동하는지 확인한다.
"""

from __future__ import annotations

from typing import Any

from src.application.use_cases.ingest_grants import ingest_grants
from src.domain.services.grant_match import GrantProfileFacts, explain_eligibility
from src.domain.value_objects.driver_data import GrantCatalog, GrantRequirements
from src.infrastructure.api.grants import _grant, _version

from test.fakes import FakeTenantScope, InMemoryStateRepository

_AT = "2026-10-10T00:00:00Z"


def _catalog(**kw: Any) -> GrantCatalog:
    base: dict[str, Any] = dict(
        external_id="PBLN-1",
        title="소상공인 정책자금",
        field="금융",
        apply_start="2026-10-01",
        apply_end="2026-12-31",
        supervising_inst=None,
        operating_inst=None,
        receiving_inst=None,
        registered_at=None,
        detail_url=None,
        source_url="https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do",
    )
    base.update(kw)
    return GrantCatalog(**base)


def _row(**kw: Any) -> dict[str, Any]:
    return dict(
        ingest_grants(
            catalogs=[_catalog(**kw)],
            source="bizinfo",
            repo=InMemoryStateRepository(),
            scope=FakeTenantScope("11111111-1111-1111-1111-111111111111"),
            extracted_at=_AT,
        ).rows[0]
    )


def _store(biz_type: str = "음식점") -> GrantProfileFacts:
    return GrantProfileFacts(
        biz_type=biz_type, region="서울", annual_revenue_krw=50_000_000, employee_count=4
    )


def test_the_support_field_is_kept_in_its_own_column_not_as_a_trade_restriction() -> None:
    row = _row(field="금융")

    assert row["support_field"] == "금융"
    assert row["biz_type"] is None


def test_a_missing_support_field_is_stored_as_none() -> None:
    row = _row(field="")

    assert row["support_field"] is None
    assert row["biz_type"] is None


def test_a_store_of_another_trade_is_not_failed_by_the_support_field() -> None:
    row = _row(field="금융")

    assessment = explain_eligibility(_store("음식점"), _grant(row))

    assert assessment.status == "unknown"
    biz_rule = next(rule for rule in assessment.rules if rule.field == "biz_type")
    assert (biz_rule.status, biz_rule.requirement_known) == ("unknown", False)


def test_every_support_field_value_leaves_every_trade_undecided_not_failed() -> None:
    for support_field in ("금융", "기술", "인력", "수출", "내수", "창업", "경영", "기타"):
        for trade in ("음식점", "제조업", "소매업"):
            assessment = explain_eligibility(_store(trade), _grant(_row(field=support_field)))
            assert assessment.status != "fail", (support_field, trade)


def test_a_trade_restriction_that_was_actually_read_still_restricts() -> None:
    requirements = GrantRequirements(extracted_axes=("biz_type",), biz_type="음식점")
    row = _row(field="금융", requirements=requirements)

    assert row["biz_type"] == "음식점"
    assert row["support_field"] == "금융"
    grant = _grant(row)
    biz = {rule.field: rule.status for rule in explain_eligibility(_store("음식점"), grant).rules}
    assert biz["biz_type"] == "pass"
    other = {rule.field: rule.status for rule in explain_eligibility(_store("제조업"), grant).rules}
    assert other["biz_type"] == "fail"


def test_a_trade_read_as_open_is_not_confused_with_the_support_field() -> None:
    """업종을 읽었고 제한이 없다고 표시된 공고는 지원분야와 무관하게 업종 축이 통과한다."""
    requirements = GrantRequirements(extracted_axes=("biz_type",))
    row = _row(field="금융", requirements=requirements)

    rules = {r.field: r.status for r in explain_eligibility(_store("제조업"), _grant(row)).rules}
    assert rules["biz_type"] == "pass"


def test_the_version_changes_when_the_support_field_changes() -> None:
    """지원분야도 공고 내용이다. 바뀌었는데 버전이 같으면 열린 준비실이 모르고 지나간다."""
    before = {**_row(field="금융"), "id": "r1"}
    after = {**before, "support_field": "기술"}

    assert _version(before) != _version(after)


def test_a_row_without_a_support_field_keeps_its_previous_version() -> None:
    """지원분야 열이 없는 옛 행의 버전은 이 변경으로 바뀌지 않는다."""
    legacy = {**_row(field=""), "id": "r1"}
    without_key = {key: value for key, value in legacy.items() if key != "support_field"}

    assert _version(legacy) == _version(without_key)


def test_a_revised_notice_never_returns_to_an_earlier_version() -> None:
    """공고가 개정됐다가 옛 내용으로 되돌아와도 개정 번호가 달라서 버전이 같아지지 않는다."""
    first = {**_row(field="금융"), "id": "r1"}
    revised_back = {**first, "revision": 3}

    assert _version(first) != _version(revised_back)
    assert _version({**first, "revision": 1}) == _version(first)
    assert _version({**first, "revision": None}) == _version(first)
