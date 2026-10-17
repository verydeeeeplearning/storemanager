"""매니저 매장 조회 use case (P71-Q87): 질문 패널과 같은 계산을 열거된 조회 종류로 부른다.

범위는 서버가 정한 `scope` 공급 함수에서만 오고, 모델 인자(`store_ids`)는 그 범위를 넓히지 못한다.
"""

from datetime import date

import pytest
from src.application.use_cases.answer_store_query import AnswerStoreQueryUseCase
from src.application.use_cases.manager_store_query import (
    MAX_STORE_IDS,
    STORE_QUERY_KINDS,
    ManagerStoreQuery,
)
from src.domain.entities.assistant import AnswerKind, ObservationStatus, QueryScope, RefusalReason
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ClassifiedIntent, QueryIntent, ReadResult

from test.unit.application.test_answer_store_query import (
    _RATES,
    _SCOPE,
    _STORES,
    FakeClassifier,
    FakeReader,
    _data_calls,
)

DAY = date(2026, 8, 24)


def make(reader=None, scope=_SCOPE):
    reader = reader or FakeReader()
    return ManagerStoreQuery(reader, lambda: scope), reader


def test_the_kinds_are_exactly_the_five_panel_reads():
    assert dict(STORE_QUERY_KINDS) == {
        "store_list": QueryIntent.STORE_LIST,
        "store_margin": QueryIntent.STORE_MARGIN,
        "margin_ranking": QueryIntent.MARGIN_RANKING,
        "margin_cause": QueryIntent.MARGIN_CAUSE,
        "open_cases": QueryIntent.OPEN_CASES,
    }


@pytest.mark.parametrize(
    ("kind", "store_ids", "intent"),
    [
        ("store_list", (), QueryIntent.STORE_LIST),
        ("store_margin", ("s-chilgok",), QueryIntent.STORE_MARGIN),
        ("margin_ranking", (), QueryIntent.MARGIN_RANKING),
        ("margin_cause", ("s-namcheon",), QueryIntent.MARGIN_CAUSE),
        ("open_cases", (), QueryIntent.OPEN_CASES),
    ],
)
def test_each_kind_returns_exactly_what_the_panel_use_case_answers(kind, store_ids, intent):
    """같은 시드에서 질문 패널 use case와 매니저 조회가 같은 QueryAnswer를 낸다."""
    use_case, _ = make()
    outcome = use_case.run(kind=kind, store_ids=store_ids, business_date=DAY)
    panel = AnswerStoreQueryUseCase(
        reader=FakeReader(), classifier=FakeClassifier(ClassifiedIntent(intent, store_ids))
    ).execute(question="질문", scope=_SCOPE, business_date=DAY)
    assert outcome.answer == panel


def test_store_list_also_carries_the_ids_the_model_needs_for_later_calls():
    use_case, _ = make()
    outcome = use_case.run(kind="store_list", store_ids=(), business_date=None)
    assert [(s.store_id, s.name) for s in outcome.stores] == [(s.store_id, s.name) for s in _STORES]


def test_other_kinds_do_not_return_a_store_list():
    use_case, _ = make()
    assert use_case.run(kind="open_cases", store_ids=(), business_date=None).stores == ()


def test_a_store_outside_the_server_scope_is_refused_and_nothing_is_read():
    """모델이 범위 밖 매장을 지정해도 축소하지 않고 거절한다. 데이터 조회는 0건이다."""
    use_case, reader = make()
    outcome = use_case.run(kind="store_margin", store_ids=("s-other-store",), business_date=DAY)
    assert outcome.answer.kind is AnswerKind.REFUSAL
    assert outcome.answer.refusal_reason is RefusalReason.FOREIGN_STORE
    assert outcome.answer.evidence is None
    assert "s-other-store" not in outcome.answer.text
    assert _data_calls(reader) == []


def test_one_foreign_id_among_permitted_ones_refuses_the_whole_call():
    use_case, reader = make()
    outcome = use_case.run(
        kind="open_cases", store_ids=("s-chilgok", "s-foreign"), business_date=None
    )
    assert outcome.answer.kind is AnswerKind.REFUSAL
    assert _data_calls(reader) == []


def test_the_scope_is_resolved_on_every_call_not_cached_at_construction():
    seen = []

    def scope():
        seen.append(1)
        return QueryScope("t1", ("s-chilgok",))

    use_case = ManagerStoreQuery(FakeReader(), scope)
    use_case.run(kind="store_list", store_ids=(), business_date=None)
    use_case.run(kind="store_list", store_ids=(), business_date=None)
    assert len(seen) >= 2


def test_a_narrower_server_scope_narrows_every_answer():
    """store_manager처럼 범위가 한 매장이면 순위는 비교 대상이 하나라 확인 불가로 답한다."""
    scope = QueryScope("t1", ("s-chilgok",))
    reader = FakeReader(margin_rates=ReadResult(ObservationStatus.FOUND, _RATES[:1]))
    use_case, _ = make(reader, scope)
    outcome = use_case.run(kind="margin_ranking", store_ids=(), business_date=DAY)
    assert outcome.answer.kind is AnswerKind.UNKNOWN
    assert dict(reader.calls)["margin_rates"] == ("s-chilgok",)


@pytest.mark.parametrize("kind", ["store_margin", "margin_ranking", "margin_cause"])
def test_margin_kinds_without_an_explicit_date_are_unknown_and_read_nothing(kind):
    """날짜를 오늘로 추정하지 않는다."""
    use_case, reader = make()
    outcome = use_case.run(kind=kind, store_ids=("s-chilgok",), business_date=None)
    assert outcome.answer.kind is AnswerKind.UNKNOWN
    assert "business_date" in outcome.answer.text
    assert _data_calls(reader) == []


@pytest.mark.parametrize("kind", ["store_list", "open_cases"])
def test_kinds_that_do_not_depend_on_a_day_do_not_require_one(kind):
    use_case, _ = make()
    assert use_case.run(kind=kind, store_ids=(), business_date=None).answer.kind is (
        AnswerKind.ANSWER
    )


def test_an_unlisted_kind_is_an_invalid_value():
    use_case, _ = make()
    with pytest.raises(InvalidValue):
        use_case.run(kind="run_sql", store_ids=(), business_date=None)


@pytest.mark.parametrize(
    "store_ids",
    [
        ("",),
        ("s-chilgok", "s-chilgok"),
        tuple(f"s-{i}" for i in range(MAX_STORE_IDS + 1)),
        ("x" * 65,),
    ],
)
def test_malformed_store_id_lists_are_rejected_before_any_read(store_ids):
    use_case, reader = make()
    with pytest.raises(InvalidValue):
        use_case.run(kind="open_cases", store_ids=store_ids, business_date=None)
    assert reader.calls == []


def test_empty_scope_is_unknown_without_reading():
    use_case, reader = make(scope=QueryScope("t1", ()))
    outcome = use_case.run(kind="store_list", store_ids=(), business_date=None)
    assert outcome.answer.kind is AnswerKind.UNKNOWN
    assert reader.calls == []
