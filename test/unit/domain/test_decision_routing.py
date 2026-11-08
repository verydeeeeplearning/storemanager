"""Decision 결과를 행동으로 옮기는 순수 규칙 (P71-DM2).

이 파일이 고정하는 것은 세 가지입니다.

1. 임계값은 `DecisionThresholds` 한 곳에 있고, 값이 잘못되면 만들어지지 않습니다.
2. 확률은 '수락 / 거절 / 기존 경로로 위임' 세 갈래로만 나뉩니다.
3. 형식이 맞지 않는 답(거절, 누락, 범위 밖 확률, 모르는 선택값)은 행동 근거가 되지 못합니다.
"""

from __future__ import annotations

import math

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.runtime_decision import DecisionAnswer
from src.domain.services.decision_routing import (
    DEFAULT_DECISION_THRESHOLDS,
    DecisionThresholds,
    PredicateRoute,
    choice_with_probability,
    predicate_probability,
    route_predicate,
)


def test_defaults_are_conservative_and_valid() -> None:
    t = DEFAULT_DECISION_THRESHOLDS
    assert 0.0 <= t.grounding_reject_max < t.grounding_accept_min <= 1.0
    assert t.grounding_accept_min >= 0.9, "통과 방향 임계값은 높게 시작한다"
    assert 0.5 < t.intent_accept_min <= 1.0
    assert t.grounding_timeout_s > 0 and t.intent_timeout_s > 0


@pytest.mark.parametrize(
    "overrides",
    [
        {"grounding_accept_min": 1.2},
        {"grounding_reject_max": -0.1},
        {"grounding_accept_min": 0.3, "grounding_reject_max": 0.3},
        {"grounding_accept_min": 0.2, "grounding_reject_max": 0.6},
        {"intent_accept_min": 0.5},
        {"intent_accept_min": float("nan")},
        {"grounding_timeout_s": 0.0},
        {"intent_timeout_s": -1.0},
        {"workflow_yes_min": 0.5, "workflow_no_max": 0.5},
        {"workflow_yes_min": 1.1},
        {"workflow_timeout_s": 0.0},
    ],
)
def test_invalid_thresholds_are_rejected(overrides: dict[str, float]) -> None:
    with pytest.raises(InvalidValue):
        DecisionThresholds(**overrides)


def test_route_predicate_has_three_exclusive_outcomes() -> None:
    t = DecisionThresholds(grounding_accept_min=0.9, grounding_reject_max=0.1)
    assert (
        route_predicate(0.95, accept_min=t.grounding_accept_min, reject_max=t.grounding_reject_max)
        is PredicateRoute.ACCEPT
    )
    assert (
        route_predicate(0.9, accept_min=t.grounding_accept_min, reject_max=t.grounding_reject_max)
        is PredicateRoute.ACCEPT
    )
    assert (
        route_predicate(0.1, accept_min=t.grounding_accept_min, reject_max=t.grounding_reject_max)
        is PredicateRoute.REJECT
    )
    assert (
        route_predicate(0.0, accept_min=t.grounding_accept_min, reject_max=t.grounding_reject_max)
        is PredicateRoute.REJECT
    )
    assert (
        route_predicate(0.5, accept_min=t.grounding_accept_min, reject_max=t.grounding_reject_max)
        is PredicateRoute.DEFER
    )


def _answer(**kw: object) -> DecisionAnswer:
    base: dict[str, object] = {"name": "q"}
    base.update(kw)
    return DecisionAnswer(**base)  # type: ignore[arg-type]


def test_predicate_probability_reads_a_wellformed_answer() -> None:
    assert predicate_probability((_answer(probability=0.97),), "q") == 0.97


@pytest.mark.parametrize(
    "answers",
    [
        (),
        (_answer(name="other", probability=0.9),),
        (_answer(refusal="policy"),),
        (_answer(refusal="policy", probability=0.99),),
        (_answer(probability=None),),
        (_answer(probability=1.2),),
        (_answer(probability=-0.01),),
        (_answer(probability=math.nan),),
        (_answer(probability=0.9), _answer(probability=0.1)),
    ],
)
def test_predicate_probability_returns_none_for_unusable_answers(
    answers: tuple[DecisionAnswer, ...],
) -> None:
    assert predicate_probability(answers, "q") is None


def test_choice_with_probability_reads_the_chosen_values_probability() -> None:
    answer = _answer(
        choice="store_margin",
        probabilities=(("store_margin", 0.91), ("unclear", 0.09)),
    )
    assert choice_with_probability((answer,), "q", allowed={"store_margin", "unclear"}) == (
        "store_margin",
        0.91,
    )


@pytest.mark.parametrize(
    "answer",
    [
        _answer(choice="not_a_value", probabilities=(("not_a_value", 0.99),)),
        _answer(choice="store_margin", probabilities=()),
        _answer(choice="store_margin", probabilities=(("unclear", 0.9),)),
        _answer(choice="store_margin", probabilities=(("store_margin", 1.5),)),
        _answer(choice="store_margin", probabilities=(("store_margin", math.nan),)),
        _answer(choice=None, probabilities=(("store_margin", 0.9),)),
        _answer(refusal="policy", choice="store_margin", probabilities=(("store_margin", 0.9),)),
        _answer(
            choice="store_margin",
            probabilities=(("store_margin", 0.9), ("store_margin", 0.8)),
        ),
    ],
)
def test_choice_with_probability_returns_none_for_unusable_answers(
    answer: DecisionAnswer,
) -> None:
    assert choice_with_probability((answer,), "q", allowed={"store_margin", "unclear"}) is None
