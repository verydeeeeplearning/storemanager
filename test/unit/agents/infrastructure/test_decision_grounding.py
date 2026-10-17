"""DecisionGrounding - 근거 대조를 Decision predicate로 먼저 묻는다 (P71-DM2).

원칙은 다음과 같습니다.

- 확신이 높으면 기존 review 모델 호출을 건너뜁니다(속도와 비용).
- 확신이 없거나 Decision이 거절, 오류, 시간 초과를 내면 기존 경로(`ModelGrounding`)가 판단합니다.
- 기존 경로까지 실패하면 예외가 그대로 올라갑니다(근거를 대조하지 못한 채 통과시키지 않는다).
- 판정 모델과 같은 모델이면 독립 검토가 아니므로 Decision을 쓰지 않습니다(설계서 7.1).
"""

from __future__ import annotations

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.decision_routing import DecisionThresholds
from src.infrastructure.agents.external.decision_grounding import (
    GROUNDING_QUESTION,
    DecisionGrounding,
)

from test.support.runtime_decision import (
    ScriptedDecisionPort,
    predicate_reply,
    refusal_reply,
)

CLAIM = "영업시간 게시 의무 대상이다"
QUOTES = ("영업소 내부에 영업시간을 게시하여야 한다", "위반 시 과태료를 부과한다")
THRESHOLDS = DecisionThresholds(grounding_accept_min=0.9, grounding_reject_max=0.1)


class _Fallback:
    """기존 review 모델 경로 대역. 호출 횟수와 결과를 정한다."""

    def __init__(self, result: bool | Exception) -> None:
        self._result = result
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool:
        self.calls.append((claim, quotes))
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


def _grounding(
    port: ScriptedDecisionPort,
    fallback: _Fallback,
    *,
    analyst_model: str | None = "deepseek:deepseek-v4-flash",
    run_id: str = "run-1",
) -> DecisionGrounding:
    return DecisionGrounding(
        port, fallback=fallback, thresholds=THRESHOLDS, analyst_model=analyst_model, run_id=run_id
    )


def test_high_probability_is_grounded_without_calling_the_review_model() -> None:
    port = ScriptedDecisionPort(predicate_reply(GROUNDING_QUESTION, 0.97))
    fallback = _Fallback(False)

    assert _grounding(port, fallback).is_grounded(CLAIM, QUOTES) is True
    assert len(port.calls) == 1
    assert fallback.calls == []


def test_low_probability_is_ungrounded_without_calling_the_review_model() -> None:
    port = ScriptedDecisionPort(predicate_reply(GROUNDING_QUESTION, 0.03))
    fallback = _Fallback(True)

    assert _grounding(port, fallback).is_grounded(CLAIM, QUOTES) is False
    assert fallback.calls == []


@pytest.mark.parametrize("probability", [0.11, 0.5, 0.89])
@pytest.mark.parametrize("fallback_result", [True, False])
def test_the_uncertain_band_is_decided_by_the_existing_review_model(
    probability: float, fallback_result: bool
) -> None:
    port = ScriptedDecisionPort(predicate_reply(GROUNDING_QUESTION, probability))
    fallback = _Fallback(fallback_result)

    assert _grounding(port, fallback).is_grounded(CLAIM, QUOTES) is fallback_result
    assert fallback.calls == [(CLAIM, QUOTES)]


def test_the_band_edges_follow_the_configured_thresholds() -> None:
    accept = ScriptedDecisionPort(predicate_reply(GROUNDING_QUESTION, 0.9))
    reject = ScriptedDecisionPort(predicate_reply(GROUNDING_QUESTION, 0.1))
    fallback = _Fallback(False)

    assert _grounding(accept, fallback).is_grounded(CLAIM, QUOTES) is True
    assert _grounding(reject, fallback).is_grounded(CLAIM, QUOTES) is False
    assert fallback.calls == []


@pytest.mark.parametrize(
    "reply",
    [
        refusal_reply(GROUNDING_QUESTION),
        (),
        predicate_reply("other_question", 0.99),
        predicate_reply(GROUNDING_QUESTION, 1.7),
        predicate_reply(GROUNDING_QUESTION, float("nan")),
        RuntimeError("decisions endpoint failed"),
        TimeoutError("decision call exceeded its deadline"),
        ConnectionError("network unreachable"),
    ],
    ids=[
        "refusal",
        "no-answers",
        "wrong-name",
        "probability-out-of-range",
        "probability-nan",
        "runtime-error",
        "timeout",
        "connection-error",
    ],
)
def test_unusable_decisions_fall_back_to_the_existing_review_model(reply: object) -> None:
    port = ScriptedDecisionPort(reply)  # type: ignore[arg-type]
    fallback = _Fallback(True)

    assert _grounding(port, fallback).is_grounded(CLAIM, QUOTES) is True
    assert fallback.calls == [(CLAIM, QUOTES)]


def test_a_failing_fallback_still_raises_instead_of_passing_the_claim() -> None:
    """근거를 대조하지 못한 채 통과시키느니 멈춘다(기존 계약)."""
    port = ScriptedDecisionPort(TimeoutError("late"))
    fallback = _Fallback(InvalidValue("review slot blocked"))

    with pytest.raises(InvalidValue):
        _grounding(port, fallback).is_grounded(CLAIM, QUOTES)


def test_without_quotes_nothing_is_called_and_the_claim_is_ungrounded() -> None:
    port = ScriptedDecisionPort(predicate_reply(GROUNDING_QUESTION, 0.99))
    fallback = _Fallback(True)

    assert _grounding(port, fallback).is_grounded(CLAIM, ()) is False
    assert port.calls == []
    assert fallback.calls == []


def test_the_same_model_as_the_analyst_is_not_an_independent_review() -> None:
    port = ScriptedDecisionPort(
        predicate_reply(GROUNDING_QUESTION, 0.99), model_name="deepseek:deepseek-v4-flash"
    )
    fallback = _Fallback(False)

    assert _grounding(port, fallback).is_grounded(CLAIM, QUOTES) is False
    assert port.calls == [], "판정 모델과 같은 모델에는 대조를 맡기지 않는다"
    assert fallback.calls == [(CLAIM, QUOTES)]


def test_only_the_claim_and_quotes_reach_the_decision_model() -> None:
    port = ScriptedDecisionPort(predicate_reply(GROUNDING_QUESTION, 0.99))
    _grounding(port, _Fallback(True)).is_grounded(CLAIM, QUOTES)

    call = port.calls[0]
    assert CLAIM in call.input
    assert all(quote in call.input for quote in QUOTES)
    assert [q.kind for q in call.questions] == ["predicate"]
    assert call.questions[0].name == GROUNDING_QUESTION
    assert call.purpose == "store_monitor"


def test_the_request_is_idempotent_per_run_and_distinct_per_claim() -> None:
    port = ScriptedDecisionPort(predicate_reply(GROUNDING_QUESTION, 0.99))
    grounding = _grounding(port, _Fallback(True))

    grounding.is_grounded(CLAIM, QUOTES)
    grounding.is_grounded(CLAIM, QUOTES)
    grounding.is_grounded("다른 주장이다", QUOTES)

    first, again, other = (call.request_id for call in port.calls)
    assert first == again
    assert first != other
    assert first.startswith("ground:run-1:")


def test_the_configured_timeout_is_handed_to_the_port() -> None:
    port = ScriptedDecisionPort(predicate_reply(GROUNDING_QUESTION, 0.99))
    _grounding(port, _Fallback(True)).is_grounded(CLAIM, QUOTES)

    assert port.calls[0].timeout_s == THRESHOLDS.grounding_timeout_s
