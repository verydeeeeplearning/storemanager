"""DecisionGrounding 그림자 모드 - Decision을 부르되 결과를 쓰지 않는다 (P71-DMW).

임계값은 라벨 없이 정한 시작점이므로, 처음에는 Decision의 판단이 행동을 바꾸지 못하게 하고
`(확률, 기존 판단)`만 모읍니다. 그림자 모드의 계약은 다음과 같습니다.

- 반환값은 언제나 기존 review 모델의 판단입니다. Decision이 수락 구간이어도 바뀌지 않습니다.
- Decision은 호출하고, 결과는 관측으로만 기록합니다. 기록이 실패해도 판정은 영향받지 않습니다.
- 독립성 검사(분석가와 같은 모델), 발췌 없음 가드는 그대로입니다. 이 경우 Decision을
  부르지 않습니다.
"""

from __future__ import annotations

from src.domain.interfaces.ports.runtime_decision import DecisionMode
from src.domain.services.decision_routing import DecisionThresholds
from src.infrastructure.agents.external.decision_grounding import (
    GROUNDING_QUESTION,
    DecisionGrounding,
)

from test.support.runtime_decision import RecordingShadowPort, predicate_reply

CLAIM = "영업시간 게시 의무 대상이다"
QUOTES = ("영업소 내부에 영업시간을 게시하여야 한다",)
THRESHOLDS = DecisionThresholds(grounding_accept_min=0.9, grounding_reject_max=0.1)


class _Fallback:
    def __init__(self, result: bool | Exception) -> None:
        self._result = result
        self.calls = 0

    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool:
        self.calls += 1
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


def _shadow(
    port: RecordingShadowPort,
    fallback: _Fallback,
    *,
    analyst_model: str | None = "deepseek:deepseek-v4-flash",
    mode: DecisionMode = DecisionMode.SHADOW,
    with_recorder: bool = True,
) -> DecisionGrounding:
    return DecisionGrounding(
        port,
        fallback=fallback,
        thresholds=THRESHOLDS,
        analyst_model=analyst_model,
        run_id="run-1",
        mode=mode,
        shadow=port if with_recorder else None,
    )


def test_an_accepting_decision_does_not_override_the_existing_judgment() -> None:
    port = RecordingShadowPort(predicate_reply(GROUNDING_QUESTION, 0.99))
    fallback = _Fallback(False)

    result = _shadow(port, fallback).is_grounded(CLAIM, QUOTES)

    assert result is False, "그림자 모드의 반환값은 기존 판단이다"
    assert fallback.calls == 1
    assert len(port.calls) == 1, "그래도 Decision은 호출한다"


def test_a_rejecting_decision_does_not_override_the_existing_judgment() -> None:
    port = RecordingShadowPort(predicate_reply(GROUNDING_QUESTION, 0.02))
    fallback = _Fallback(True)

    assert _shadow(port, fallback).is_grounded(CLAIM, QUOTES) is True


def test_the_probability_and_both_judgments_are_recorded() -> None:
    port = RecordingShadowPort(predicate_reply(GROUNDING_QUESTION, 0.99))

    _shadow(port, _Fallback(False)).is_grounded(CLAIM, QUOTES)

    (observation,) = port.observations
    assert observation.consumer == "grounding"
    assert observation.probability == 0.99
    assert observation.decision == "accept"
    assert observation.existing == "ungrounded"
    assert observation.request_id.startswith("ground:run-1:")
    assert observation.request_id == port.calls[0].request_id


def test_each_decision_route_is_named_in_the_observation() -> None:
    cases = [(0.99, "accept"), (0.02, "reject"), (0.5, "defer")]
    for probability, route in cases:
        port = RecordingShadowPort(predicate_reply(GROUNDING_QUESTION, probability))
        _shadow(port, _Fallback(True)).is_grounded(CLAIM, QUOTES)
        assert [o.decision for o in port.observations] == [route]


def test_an_unavailable_decision_is_recorded_as_unavailable_and_the_judgment_is_unchanged() -> None:
    port = RecordingShadowPort(TimeoutError("slow"))

    result = _shadow(port, _Fallback(True)).is_grounded(CLAIM, QUOTES)

    assert result is True
    (observation,) = port.observations
    assert observation.decision == "unavailable"
    assert observation.probability is None
    assert observation.existing == "grounded"


def test_a_failing_recorder_does_not_change_the_judgment() -> None:
    port = RecordingShadowPort(predicate_reply(GROUNDING_QUESTION, 0.99), fail_recording=True)

    assert _shadow(port, _Fallback(False)).is_grounded(CLAIM, QUOTES) is False


def test_a_port_without_a_recorder_still_returns_the_existing_judgment() -> None:
    port = RecordingShadowPort(predicate_reply(GROUNDING_QUESTION, 0.99))

    result = _shadow(port, _Fallback(False), with_recorder=False).is_grounded(CLAIM, QUOTES)

    assert result is False
    assert port.observations == []


def test_the_existing_path_failing_still_raises_in_shadow_mode() -> None:
    """근거를 대조하지 못한 채 통과시키지 않는다. 그림자 기록이 이 규칙을 풀지 못한다."""
    port = RecordingShadowPort(predicate_reply(GROUNDING_QUESTION, 0.99))

    try:
        _shadow(port, _Fallback(RuntimeError("review down"))).is_grounded(CLAIM, QUOTES)
    except RuntimeError:
        pass
    else:  # pragma: no cover - 실패해야 하는 자리
        raise AssertionError("기존 경로의 실패가 삼켜졌다")
    assert port.observations == []


def test_the_independence_rule_still_skips_the_decision_in_shadow_mode() -> None:
    port = RecordingShadowPort(predicate_reply(GROUNDING_QUESTION, 0.99))

    result = _shadow(port, _Fallback(True), analyst_model="gpt-6-luna").is_grounded(CLAIM, QUOTES)

    assert result is True
    assert port.calls == [] and port.observations == []


def test_no_quotes_are_still_ungrounded_without_any_call_in_shadow_mode() -> None:
    port = RecordingShadowPort(predicate_reply(GROUNDING_QUESTION, 0.99))
    fallback = _Fallback(True)

    assert _shadow(port, fallback).is_grounded(CLAIM, ()) is False
    assert port.calls == [] and fallback.calls == 0


def test_mode_on_keeps_the_decision_authoritative() -> None:
    port = RecordingShadowPort(predicate_reply(GROUNDING_QUESTION, 0.99))
    fallback = _Fallback(False)

    result = _shadow(port, fallback, mode=DecisionMode.ON).is_grounded(CLAIM, QUOTES)

    assert result is True
    assert fallback.calls == 0
    assert port.observations == [], "on 모드는 그림자 관측을 만들지 않는다"
