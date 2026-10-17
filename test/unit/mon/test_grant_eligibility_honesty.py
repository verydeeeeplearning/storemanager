"""`pass` 가 실제로 뜻하는 것 — 화면 문구의 근거 (PLAN_54 C9 Phase 2).

## 🔴 무엇이 있었나 (실측 2026-08-23)

F06 목록은 `eligibility_status == "pass"` 를 **'요건 충족' + 초록 완료 배지**로 그렸다.
그런데 **같은 봉투가** `forbidden_claims` 에 `eligibility_confirmed` 를 실어 보낸다 —
*"적격이 확인됐다고 말하지 말라"* 는 뜻이다. 화면이 백엔드가 막아 둔 주장을 하고 있었다.

`pass` 가 그 주장을 뒷받침하지 못하는 이유는 두 가지이고, 둘 다 **분기의 성질**이지
데이터 품질 문제가 아니다:

1. `explain_eligibility` 는 공고에 조건이 **적혀 있지 않으면** 그 항목을 `pass` 로 센다
   (`if not allowed: status = "pass"`). 조건이 하나도 기재되지 않은 공고는 매장 정보를
   하나도 몰라도 전 항목 `pass` 다.
2. 판정 대상은 **네 가지**(업종·지역·매출·직원 수)뿐이다. 실 공고의 요건은 그보다 많다.

🔒 이 파일은 그 두 사실을 고정한다. 문구를 지키는 센서가 아니라 **문구의 근거**를 지키는
   센서다 — 이 성질이 바뀌면(예: 미기재를 `unknown` 으로 세게 되면) 화면 문구를 다시
   판단해야 하고, 그때 이 테스트가 먼저 빨개진다.
"""

from __future__ import annotations

from dataclasses import replace

from src.domain.entities.grant import ELIGIBILITY_AXES, Grant
from src.domain.services.grant_match import GrantProfileFacts, explain_eligibility

_NOTHING_KNOWN = GrantProfileFacts(
    biz_type=None, region=None, annual_revenue_krw=None, employee_count=None
)


def _unrestricted() -> Grant:
    """네 가지 조건을 모두 읽었고 제한이 없다고 **확인된** 공고.

    🔒 `extracted_axes` 를 비워 두면 '읽지 못한 공고'가 된다(아래 새 시험). 이 시험들이
       말하는 대상은 '제한이 없다고 확인된' 쪽이다.
    """
    return Grant(
        external_id="PBLN-2026-0001",
        title="소상공인 경영개선 지원",
        eligible_biz_types=(),
        eligible_regions=(),
        max_revenue_krw=None,
        apply_end="2026-08-28",
        source_url="https://www.bizinfo.go.kr/x",
        confidence=0.9,
        extracted_axes=frozenset(ELIGIBILITY_AXES),
    )


def _unread() -> Grant:
    """공고에서 자격 요건을 읽지 못한 공고 — 수집 행의 실제 모양이다.

    조건 값이 하나도 없는데, 그것이 '제한 없음'인지 '읽지 못함'인지는 값만으로 알 수 없다.
    """
    return replace(_unrestricted(), extracted_axes=frozenset())


def test_pass_survives_knowing_nothing_about_the_store() -> None:
    """🔴 **매장 정보를 하나도 모르는데 `pass`** 다 — '요건 충족' 이라 말할 수 없는 이유.

    단, 이것은 공고가 '제한 없음'이라고 **확인된** 경우에만 성립한다.
    """
    assessment = explain_eligibility(_NOTHING_KNOWN, _unrestricted())
    assert assessment.status == "pass"
    assert {rule.source_value for rule in assessment.rules} == {"missing"}, (
        "이 판정은 매장 사실을 **하나도** 쓰지 않았다 — 그런데도 pass 다."
    )


def test_the_judgement_covers_only_four_fields() -> None:
    """🔒 판정 범위가 넓어지면 화면 문구를 다시 판단해야 한다.

    지금 문구('걸리는 조건 없음')는 *"우리가 볼 수 있는 것만 봤다"* 를 전제한다.
    """
    assessment = explain_eligibility(_NOTHING_KNOWN, _unrestricted())
    assert {rule.field for rule in assessment.rules} == {
        "biz_type",
        "region",
        "annual_revenue_krw",
        "employee_count",
    }


def test_missing_store_facts_are_unknown_not_fail() -> None:
    """🔒 반대편도 고정한다 — 모르는 것을 **불합격으로 세지 않는다**.

    이것이 무너지면 화면의 '조건에 맞지 않음'(빨강)이 *"정보가 없다"* 인 공고에 붙는다.
    """
    restricted = Grant(
        external_id="PBLN-2026-0002",
        title="청년창업 지원",
        eligible_biz_types=("음식점",),
        eligible_regions=("서울",),
        max_revenue_krw=100_000_000,
        apply_end="2026-08-28",
        source_url="https://www.bizinfo.go.kr/y",
        confidence=0.9,
    )
    assessment = explain_eligibility(_NOTHING_KNOWN, restricted)
    assert assessment.status == "unknown"
    assert [rule.status for rule in assessment.rules].count("fail") == 0


def test_a_notice_whose_requirements_were_never_read_is_not_pass() -> None:
    """🔴 F030 결함: 요건 정보가 없는 공고가 4축 모두 `pass` 였다.

    매장 정보가 충분해도(아래) 공고 쪽을 읽지 못했으면 '맞는지 모른다' 가 정직한 답이다.
    """
    store = GrantProfileFacts(
        biz_type="음식점", region="서울", annual_revenue_krw=50_000_000, employee_count=4
    )
    assessment = explain_eligibility(store, _unread())
    assert assessment.status == "unknown"
    assert [(rule.field, rule.status) for rule in assessment.rules] == [
        ("biz_type", "unknown"),
        ("region", "unknown"),
        ("annual_revenue_krw", "unknown"),
        ("employee_count", "unknown"),
    ]
    assert not any(rule.requirement_known for rule in assessment.rules)


def test_unread_requirements_are_not_a_store_fact_problem() -> None:
    """매장 정보가 있어도 unknown 이므로, 원인이 매장 쪽이 아님을 규칙이 스스로 말한다."""
    store = GrantProfileFacts(
        biz_type="음식점", region="서울", annual_revenue_krw=1, employee_count=1
    )
    rules = explain_eligibility(store, _unread()).rules
    assert {rule.source_value for rule in rules} != {"missing"}
    assert all(rule.requirement_known is False for rule in rules)


def test_partially_read_requirements_only_judge_what_was_read() -> None:
    """지역만 읽은 공고: 지역은 판정하고 나머지는 `unknown` 으로 남는다. 전체는 `pass` 가 아니다."""
    partial = replace(
        _unread(),
        eligible_regions=("서울",),
        extracted_axes=frozenset({"region"}),
    )
    store = GrantProfileFacts(
        biz_type="음식점", region="서울", annual_revenue_krw=1, employee_count=1
    )
    assessment = explain_eligibility(store, partial)
    by_field = {rule.field: rule for rule in assessment.rules}
    assert by_field["region"].status == "pass"
    assert by_field["region"].requirement_known is True
    for field in ("biz_type", "annual_revenue_krw", "employee_count"):
        assert by_field[field].status == "unknown"
        assert by_field[field].requirement_known is False
    assert assessment.status == "unknown"


def test_a_stated_requirement_counts_even_when_the_axis_was_not_declared_read() -> None:
    """값이 적혀 있으면 공고가 말한 제한이다. 불일치는 `fail` 이고 unknown 에 묻히지 않는다."""
    stated = replace(_unread(), eligible_regions=("부산",))
    store = GrantProfileFacts(
        biz_type="음식점", region="서울", annual_revenue_krw=1, employee_count=1
    )
    assessment = explain_eligibility(store, stated)
    assert {rule.field: rule.status for rule in assessment.rules}["region"] == "fail"
    assert assessment.status == "fail"


def test_a_revenue_or_headcount_limit_is_a_stated_requirement() -> None:
    stated = replace(_unread(), max_revenue_krw=100, min_employee_count=5)
    store = GrantProfileFacts(
        biz_type="음식점", region="서울", annual_revenue_krw=1_000, employee_count=1
    )
    statuses = {rule.field: rule.status for rule in explain_eligibility(store, stated).rules}
    assert statuses["annual_revenue_krw"] == "fail"
    assert statuses["employee_count"] == "fail"


def test_a_known_failure_outranks_an_unread_axis() -> None:
    """읽은 축에서 맞지 않으면 나머지가 unknown 이어도 `fail` 이다."""
    partial = replace(_unread(), eligible_regions=("부산",), extracted_axes=frozenset({"region"}))
    store = GrantProfileFacts(
        biz_type="음식점", region="서울", annual_revenue_krw=1, employee_count=1
    )
    assert explain_eligibility(store, partial).status == "fail"
