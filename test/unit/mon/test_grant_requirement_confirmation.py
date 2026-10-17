"""점주의 '요건 확인' 이 적격 판정에 반영되는 규칙 (PLAN_71 P71-F030 후보 3).

## 배경

후보 1 이 요건을 읽지 못한 공고를 `unknown`('확인 필요')으로 바꿨고, 그 결과 수집된 공고
전부가 서류 준비 단계로 넘어가지 못한다. 요건 자동 추출이 생기기 전에, 점주가 공고 원문을
읽고 '확인했다' 를 기록하는 경로를 먼저 만든다. 이 파일은 그 기록이 판정에 들어가는
**도메인 규칙**만 본다.

## 고정하는 것

1. 공고 쪽 요건을 읽지 못한 축만 점주의 확인으로 해소된다. 충족과 해당 없음은 `pass`,
   불충족은 `fail` 이다.
2. 시스템이 이미 읽은 축은 점주의 확인이 바꾸지 못한다. 읽은 요건에서 나온 `fail` 이 확인으로
   `pass` 가 되면 안 된다.
3. 확인은 자기가 덮은 축에만 적용된다.
4. 확인이 없으면 이전과 똑같이 `unknown` 이다(안전한 기본값).
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from src.domain.entities.grant import (
    ELIGIBILITY_AXES,
    Grant,
    RequirementConfirmation,
    RequirementOutcome,
)
from src.domain.services.grant_match import GrantProfileFacts, explain_eligibility

_STORE = GrantProfileFacts(
    biz_type="음식점", region="서울", annual_revenue_krw=50_000_000, employee_count=4
)


def _unread() -> Grant:
    """요건을 하나도 읽지 못한 수집 공고."""
    return Grant(
        external_id="PBLN-1",
        title="소상공인 지원",
        eligible_biz_types=(),
        eligible_regions=(),
        max_revenue_krw=None,
        apply_end="2026-12-31",
        source_url="https://www.bizinfo.go.kr/x",
        confidence=0.9,
        extracted_axes=frozenset(),
    )


def _confirmation(
    outcome: RequirementOutcome, axes: tuple[str, ...] = ELIGIBILITY_AXES
) -> RequirementConfirmation:
    return RequirementConfirmation(outcome=outcome, covered_axes=frozenset(axes))


def test_without_a_confirmation_an_unread_notice_stays_unknown() -> None:
    assessment = explain_eligibility(_STORE, _unread())
    assert assessment.status == "unknown"
    assert all(not rule.owner_confirmed for rule in assessment.rules)
    assert all(not rule.requirement_known for rule in assessment.rules)


@pytest.mark.parametrize("outcome", [RequirementOutcome.MET, RequirementOutcome.NOT_APPLICABLE])
def test_met_and_not_applicable_open_every_unread_axis(outcome: RequirementOutcome) -> None:
    assessment = explain_eligibility(_STORE, _unread(), _confirmation(outcome))
    assert assessment.status == "pass"
    for rule in assessment.rules:
        assert rule.status == "pass", rule
        assert rule.requirement_known is True
        assert rule.owner_confirmed is True


def test_not_met_reads_as_fail() -> None:
    assessment = explain_eligibility(_STORE, _unread(), _confirmation(RequirementOutcome.NOT_MET))
    assert assessment.status == "fail"
    assert {rule.status for rule in assessment.rules} == {"fail"}
    assert all(rule.owner_confirmed for rule in assessment.rules)


def test_the_confirmation_stands_in_for_missing_store_facts() -> None:
    """점주가 '이 매장이 충족한다' 고 확인했으므로 매장 정보 결측이 판정을 막지 않는다."""
    nothing = GrantProfileFacts(
        biz_type=None, region=None, annual_revenue_krw=None, employee_count=None
    )
    assessment = explain_eligibility(nothing, _unread(), _confirmation(RequirementOutcome.MET))
    assert assessment.status == "pass"
    assert {rule.source_value for rule in assessment.rules} == {"missing"}


def test_a_confirmation_does_not_override_a_requirement_the_system_read() -> None:
    """🔒 지역 요건을 읽었고 매장이 거기에 들지 않으면, 다른 축을 확인해도 전체는 fail 이다."""
    grant = replace(
        _unread(),
        eligible_regions=("부산",),
        extracted_axes=frozenset({"region"}),
    )
    others = tuple(axis for axis in ELIGIBILITY_AXES if axis != "region")
    assessment = explain_eligibility(_STORE, grant, _confirmation(RequirementOutcome.MET, others))
    by_field = {rule.field: rule for rule in assessment.rules}
    assert by_field["region"].status == "fail"
    assert by_field["region"].owner_confirmed is False
    assert assessment.status == "fail"


def test_a_confirmation_covering_a_read_axis_leaves_that_axis_to_the_notice() -> None:
    """읽은 축을 덮는다고 적혀 있어도 그 축은 공고가 말한 값으로 판정한다."""
    grant = replace(
        _unread(),
        eligible_regions=("부산",),
        extracted_axes=frozenset({"region"}),
    )
    assessment = explain_eligibility(_STORE, grant, _confirmation(RequirementOutcome.MET))
    by_field = {rule.field: rule for rule in assessment.rules}
    assert by_field["region"].status == "fail"
    assert by_field["region"].owner_confirmed is False
    assert by_field["biz_type"].owner_confirmed is True


def test_a_confirmation_only_applies_to_the_axes_it_covers() -> None:
    assessment = explain_eligibility(
        _STORE, _unread(), _confirmation(RequirementOutcome.MET, ("biz_type", "region"))
    )
    by_field = {rule.field: rule for rule in assessment.rules}
    assert by_field["biz_type"].status == "pass"
    assert by_field["region"].status == "pass"
    assert by_field["annual_revenue_krw"].status == "unknown"
    assert by_field["annual_revenue_krw"].requirement_known is False
    assert by_field["employee_count"].status == "unknown"
    assert assessment.status == "unknown"


def test_a_confirmation_needs_at_least_one_known_axis() -> None:
    with pytest.raises(ValueError):
        RequirementConfirmation(outcome=RequirementOutcome.MET, covered_axes=frozenset())
    with pytest.raises(ValueError):
        RequirementConfirmation(
            outcome=RequirementOutcome.MET, covered_axes=frozenset({"tax_status"})
        )


def test_the_outcome_set_is_exactly_three() -> None:
    """🔒 '판단 불가' 같은 네 번째 결과를 만들지 않는다. 기록이 없는 상태가 곧 판단 불가다."""
    assert {item.value for item in RequirementOutcome} == {"met", "not_met", "not_applicable"}
