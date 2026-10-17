"""런타임 Decision 소비자용 얇은 포트 (P71-DM2).

OpenAI Decisions API(`POST /v1/decisions`)는 분류(choice), 이진 판정(predicate), 채점(score)에
쓰는 빠르고 싼 모델 호출입니다. 이 모듈은 **런타임 소비자(근거 대조, 점주 질문 분류)가 필요한
최소 표면**만 정의합니다.

## 이 포트의 위치

- 실제 어댑터(OpenAI SDK 호출, 예산, 감사, privacy)는 별도 흐름(dm1)이 소유합니다. 소비자는 이
  포트에만 의존하므로 어댑터가 바뀌어도 소비자 코드는 바뀌지 않습니다.
- 질문과 답의 모양은 공식 API 응답을 그대로 따릅니다. 질문마다 고유 `name`이 있고, predicate는
  `probability`, choice는 `choice`와 `probabilities`, score는 `score`와 `level_probabilities`,
  거절은 `refusal`을 돌려줍니다. 통합 때
  dm1의 도메인 타입으로 바꾸는 작업이 이름 대응만으로 끝나도록 같은 이름을 썼습니다.

## 소비자의 계약

- `decide`는 어떤 이유로든 답을 못 주면 **예외**를 냅니다(시간 초과 포함). 소비자는 예외를 기존
  경로로 내려가는 신호로만 읽고, 예외를 삼켜 '통과'로 바꾸지 않습니다.
- 답이 와도 `refusal`이 있거나 형식이 맞지 않으면 쓸 수 없는 답입니다(`decision_routing`이 판별).
- 이 포트는 **정책 판단**(승인, 권한, 격리, 위험 등급, 예산)에 쓰지 않습니다. 소비자 목록은
  `test/harness/test_decision_consumers_are_not_policy.py`가 닫아 둡니다.

## 켜는 방식과 그림자 기록 (P71-DMW)

- `DecisionMode`: `off`는 Decision을 쓰지 않고, `shadow`는 호출하되 결과를 행동에 쓰지 않고 관측만
  남기며, `on`은 확률 임계값으로 행동을 고릅니다. 소비자가 모드를 읽어 행동을 정합니다.
- `ShadowObservation`: 그림자 모드에서 소비자가 남기는 한 건의 관측입니다. `(확률, Decision이 고른
  구간, 기존 판단)`이며 질문과 근거 원문은 싣지 않습니다.
- `ShadowRecorder`: 관측을 받는 쪽입니다. 포트 구현이 함께 만족하면 소비자가 관측을 보냅니다.
  기록 실패는 소비자의 판단을 바꾸지 않아야 합니다.

## 이 모듈이 의도적으로 하지 않는 것

- score는 매니저의 동적 Decision 요청(`manager_decision_request`)만 씁니다. 근거 대조와 점수가 아닌
  기존 소비자는 predicate, choice만 묻습니다.
- 이미지 입력은 정의하지 않습니다(F016 사진 판정은 사람 판정 계약이 먼저입니다).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol, runtime_checkable

__all__ = [
    "DecisionAnswer",
    "DecisionChoice",
    "DecisionKind",
    "DecisionLevel",
    "DecisionMode",
    "DecisionQuestion",
    "RuntimeDecisionPort",
    "ShadowObservation",
    "ShadowRecorder",
]

DecisionKind = Literal["predicate", "choice", "score"]


class DecisionMode(StrEnum):
    """Decision을 어떻게 쓰는가. 환경 변수 한 가지(`STOREOS_DECISION_MODE`)로 정합니다."""

    OFF = "off"
    SHADOW = "shadow"
    ON = "on"


@dataclass(frozen=True, slots=True)
class DecisionChoice:
    """choice 질문의 선택지 하나. `description`이 모델이 읽는 판단 기준입니다."""

    value: str
    description: str


@dataclass(frozen=True, slots=True)
class DecisionLevel:
    """score 질문의 등급 하나. 등급은 낮은 것부터 높은 순서로 적습니다."""

    label: str
    description: str


@dataclass(frozen=True, slots=True)
class DecisionQuestion:
    """한 요청에 담는 질문 하나. 같은 요청 안에서 `name`은 고유해야 합니다."""

    kind: DecisionKind
    name: str
    instructions: str
    choices: tuple[DecisionChoice, ...] = ()
    levels: tuple[DecisionLevel, ...] = ()


@dataclass(frozen=True, slots=True)
class DecisionAnswer:
    """질문 하나에 대한 답. `refusal`이 있으면 다른 필드는 읽지 않습니다."""

    name: str
    refusal: str | None = None
    probability: float | None = None
    """predicate: 조건이 참일 확률(0~1)."""
    choice: str | None = None
    """choice: 고른 값."""
    probabilities: tuple[tuple[str, float], ...] = ()
    """choice: (값, 확률) 목록."""
    confidence: float | None = None
    """choice, score: 공식 응답의 신뢰도. 정의가 고정되지 않아 행동을 고르는 데 쓰지 않습니다."""
    score: float | None = None
    """score: 등급 인덱스(0부터)의 가중 평균."""
    level_probabilities: tuple[tuple[str, float], ...] = ()
    """score: (등급 이름, 확률) 목록."""


@runtime_checkable
class RuntimeDecisionPort(Protocol):
    """Decision 모델 호출 하나.

    `purpose`와 `request_id`는 어댑터가 예산 예약, 감사, privacy 판정에 씁니다.
    같은 `request_id`의 재시도는 같은 요청으로 취급되어야 합니다(멱등).
    `timeout_s`는 어댑터가 실제 클라이언트 시간 제한으로 적용합니다.
    """

    @property
    def model_name(self) -> str:
        """이 포트가 부르는 모델 이름. 판정 모델과의 독립성 검사에 씁니다."""
        ...

    def decide(
        self,
        *,
        input: str,  # noqa: A002 - 공식 API 필드 이름과 같다
        questions: Sequence[DecisionQuestion],
        purpose: str,
        request_id: str,
        timeout_s: float,
    ) -> tuple[DecisionAnswer, ...]: ...


@dataclass(frozen=True, slots=True)
class ShadowObservation:
    """그림자 모드의 관측 한 건. 임계값 조정에 쓰는 `(확률, 기존 판단)`입니다."""

    consumer: str
    """`grounding` 또는 `intent`."""
    request_id: str
    probability: float | None
    """Decision이 고른 값의 확률. 답을 쓸 수 없으면 `None`."""
    decision: str
    """Decision이 행동을 골랐다면 무엇을 골랐는가.

    근거 대조는 `accept`, `reject`, `defer`, 질문 분류는 고른 의도 값 또는 `defer`입니다.
    답을 쓸 수 없으면 `unavailable`입니다.
    """
    existing: str
    """기존 경로가 실제로 낸 판단. 근거 대조는 `grounded`, `ungrounded`, 질문 분류는 의도 값."""


@runtime_checkable
class ShadowRecorder(Protocol):
    """그림자 관측을 받는다. 실패해도 소비자의 판단은 바뀌지 않아야 합니다."""

    def record_shadow(self, observation: ShadowObservation) -> None: ...
