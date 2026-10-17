"""런타임 Decision 소비자 시험용 대역 (P71-DM2).

실제 Decisions API는 부르지 않습니다. 대역은 호출 인자를 그대로 기록하므로, 시험이
'몇 번 불렀는가', '무엇을 보냈는가', '시간 제한을 넘겼는가'를 직접 단언할 수 있습니다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from src.domain.interfaces.ports.runtime_decision import (
    DecisionAnswer,
    DecisionQuestion,
    ShadowObservation,
)

Reply = Sequence[DecisionAnswer] | Exception | Callable[[str, Sequence[DecisionQuestion]], Any]


@dataclass(frozen=True)
class DecisionCall:
    input: str
    questions: tuple[DecisionQuestion, ...]
    purpose: str
    request_id: str
    timeout_s: float


class ScriptedDecisionPort:
    """미리 정한 답이나 예외를 돌려주는 `RuntimeDecisionPort` 대역."""

    def __init__(self, reply: Reply, *, model_name: str = "gpt-6-luna") -> None:
        self._reply = reply
        self._model_name = model_name
        self.calls: list[DecisionCall] = []

    @property
    def model_name(self) -> str:
        return self._model_name

    def decide(
        self,
        *,
        input: str,  # noqa: A002 - 포트 시그니처와 같은 이름
        questions: Sequence[DecisionQuestion],
        purpose: str,
        request_id: str,
        timeout_s: float,
    ) -> tuple[DecisionAnswer, ...]:
        self.calls.append(DecisionCall(input, tuple(questions), purpose, request_id, timeout_s))
        reply = self._reply
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            return tuple(reply(input, questions))
        return tuple(reply)


class RecordingShadowPort(ScriptedDecisionPort):
    """그림자 관측을 모으는 대역. `ShadowRecorder`도 함께 만족한다."""

    def __init__(
        self, reply: Reply, *, model_name: str = "gpt-6-luna", fail_recording: bool = False
    ) -> None:
        super().__init__(reply, model_name=model_name)
        self.observations: list[ShadowObservation] = []
        self._fail_recording = fail_recording

    def record_shadow(self, observation: ShadowObservation) -> None:
        if self._fail_recording:
            raise RuntimeError("recorder down")
        self.observations.append(observation)


def predicate_reply(name: str, probability: float) -> tuple[DecisionAnswer, ...]:
    return (DecisionAnswer(name=name, probability=probability),)


def choice_reply(name: str, value: str, probability: float) -> tuple[DecisionAnswer, ...]:
    rest = round(1.0 - probability, 6)
    return (
        DecisionAnswer(
            name=name,
            choice=value,
            probabilities=((value, probability), ("__rest__", rest)),
            confidence=probability,
        ),
    )


def refusal_reply(name: str) -> tuple[DecisionAnswer, ...]:
    return (DecisionAnswer(name=name, refusal="content_policy"),)
