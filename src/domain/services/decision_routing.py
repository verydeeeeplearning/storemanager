"""Decision 결과를 행동으로 옮기는 순수 규칙과 임계값 (P71-DM2).

## 임계값은 이 파일의 `DecisionThresholds` 한 곳에 있습니다

소비자(근거 대조, 점주 질문 분류)는 임계값 숫자를 비교식에 직접 쓰지 않고 이 객체에서 읽습니다.
`test/harness/test_decision_consumers_are_not_policy.py`가 이를 강제합니다. 운영에서 값을 바꾸는
길은 환경 변수 한 가지(`src/infrastructure/composition/decision_routing.py`)이며 코드 수정이 필요
없습니다.

## 기본값은 라벨 없이 정한 보수적 시작점입니다

지금은 이 앱의 라벨 예시가 없으므로 아래 값은 근거 있는 측정값이 아닙니다. 통과 방향(근거 있음으로
인정, 의도 확정)은 높게, 거절 방향은 낮게 시작했고, 사이 구간은 기존 경로가 판단하므로 값이
틀려도 비용이 늘 뿐 결과가 틀어지지는 않습니다.

### 라벨 예시 기반 조정 계획

1. 근거 대조: 최근 판정 후보 200건 이상에 사람이 `근거 있음/없음`을 붙인 라벨 집합을 만듭니다
   (기존 review 모델의 판단과 점주가 기각한 알림 이력이 출발점).
2. 같은 입력을 Decision에 보내 확률을 모읍니다. 기록 형식은
   `(확률, 사람 라벨, 기존 review 모델 판단)`입니다.
3. `grounding_accept_min`은 '확률이 이 값 이상인 후보 중 사람 라벨이 근거 없음인 비율(거짓 통과)'이
   1% 이하가 되는 가장 낮은 값으로 정합니다. 거짓 통과의 비용이 거짓 기각보다 크므로 거짓 통과를
   먼저 제한합니다.
4. `grounding_reject_max`는 '확률이 이 값 이하인 후보 중 사람 라벨이 근거 있음인 비율(거짓 기각)'이
   5% 이하가 되는 가장 높은 값으로 정합니다.
5. 점주 질문 분류는 질문 100건 이상에 의도 라벨을 붙입니다. 선택된 값의 확률이
   `intent_accept_min` 이상인 구간의 정확도가 기존 모델 분류기와 같거나 높아지는 가장 낮은 값을
   고릅니다.
6. 라벨이 늘면 같은 절차를 다시 실행하고 값을 환경 변수로만 바꿉니다. 값 변경은 보고서에 날짜와
   근거 건수를 남깁니다.

## 이 모듈이 하지 않는 것

행동 자체(알림 통과, 거절 문구 등)는 정하지 않습니다. 확률을 '수락 / 거절 / 위임' 구간으로 나누고
답의 형식을 검증할 뿐입니다. 정책 판단(승인, 권한, 격리, 위험 등급, 예산)은 이 모듈을 쓰지 않습니다.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from enum import StrEnum

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.runtime_decision import DecisionAnswer

__all__ = [
    "DEFAULT_DECISION_THRESHOLDS",
    "DecisionThresholds",
    "PredicateRoute",
    "choice_with_probability",
    "predicate_probability",
    "route_predicate",
]


def _probability(value: float, field: str) -> None:
    if isinstance(value, bool) or not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise InvalidValue(f"{field} must be a probability between 0 and 1")


@dataclass(frozen=True, slots=True)
class DecisionThresholds:
    """Decision 소비자의 임계값과 시간 제한. 이 클래스가 유일한 정의입니다."""

    grounding_accept_min: float = 0.95
    """근거 대조: 이 확률 이상이면 '근거 있음'으로 인정하고 기존 review 모델을 건너뜁니다."""

    grounding_reject_max: float = 0.20
    """근거 대조: 이 확률 이하이면 '근거 없음'으로 기각하고 기존 review 모델을 건너뜁니다."""

    grounding_timeout_s: float = 8.0
    """근거 대조 호출 시간 제한(초). 넘기면 기존 review 모델이 판단합니다."""

    intent_accept_min: float = 0.85
    """점주 질문 분류: 고른 의도의 확률이 이 값 이상일 때만 확정합니다. 미만이면 기존 분류기."""

    intent_timeout_s: float = 3.0
    """점주 질문 분류 호출 시간 제한(초). 점주가 기다리는 대화 요청이라 짧게 둡니다."""

    dynamic_timeout_s: float = 8.0
    """매니저가 구성한 동적 질문의 호출 시간 제한(초).

    넘기면 쓸 수 없음으로 기록하고 판단 없이 진행합니다.
    """

    workflow_yes_min: float = 0.7
    """업무 흐름 Decision 분기: 이 확률 이상이면 '예' 경로로 갑니다(PLAN_72)."""

    workflow_no_max: float = 0.3
    """업무 흐름 Decision 분기: 이 확률 이하이면 '아니요' 경로로 갑니다.

    두 값 사이는 확실하지 않은 답으로 보고 결과를 보류합니다. 경로는 앱 안의 다음 단계만 고릅니다.
    """

    workflow_timeout_s: float = 10.0
    """업무 흐름 Decision 호출 시간 제한(초).

    넘기면 답을 받지 못한 것으로 보고 결과를 보류합니다.
    """

    def __post_init__(self) -> None:
        _probability(self.grounding_accept_min, "grounding_accept_min")
        _probability(self.grounding_reject_max, "grounding_reject_max")
        _probability(self.intent_accept_min, "intent_accept_min")
        _probability(self.workflow_yes_min, "workflow_yes_min")
        _probability(self.workflow_no_max, "workflow_no_max")
        if self.grounding_reject_max >= self.grounding_accept_min:
            raise InvalidValue("grounding_reject_max must be below grounding_accept_min")
        if self.workflow_no_max >= self.workflow_yes_min:
            raise InvalidValue("workflow_no_max must be below workflow_yes_min")
        if self.intent_accept_min <= 0.5:
            # 0.5 이하이면 둘 이상의 값이 동시에 기준을 넘을 수 있어 선택이 모호해집니다.
            raise InvalidValue("intent_accept_min must be above 0.5")
        for value, field in (
            (self.grounding_timeout_s, "grounding_timeout_s"),
            (self.intent_timeout_s, "intent_timeout_s"),
            (self.dynamic_timeout_s, "dynamic_timeout_s"),
            (self.workflow_timeout_s, "workflow_timeout_s"),
        ):
            if not math.isfinite(value) or value <= 0:
                raise InvalidValue(f"{field} must be a positive number of seconds")


DEFAULT_DECISION_THRESHOLDS = DecisionThresholds()


class PredicateRoute(StrEnum):
    ACCEPT = "accept"
    REJECT = "reject"
    DEFER = "defer"
    """기존 경로가 판단합니다."""


def route_predicate(probability: float, *, accept_min: float, reject_max: float) -> PredicateRoute:
    """확률을 수락, 거절, 위임 세 구간 중 하나로 나눕니다. 경계값은 수락과 거절에 포함됩니다."""
    if probability >= accept_min:
        return PredicateRoute.ACCEPT
    if probability <= reject_max:
        return PredicateRoute.REJECT
    return PredicateRoute.DEFER


def _single(answers: Sequence[DecisionAnswer], name: str) -> DecisionAnswer | None:
    matching = [answer for answer in answers if answer.name == name]
    if len(matching) != 1:
        return None
    answer = matching[0]
    return None if answer.refusal else answer


def _valid_probability(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0.0 <= value <= 1.0
    )


def predicate_probability(answers: Sequence[DecisionAnswer], name: str) -> float | None:
    """predicate 질문의 확률. 답이 없거나 거절이거나 형식이 틀리면 `None`(행동 근거 없음)."""
    answer = _single(answers, name)
    if answer is None or not _valid_probability(answer.probability):
        return None
    return float(answer.probability)  # type: ignore[arg-type]


def choice_with_probability(
    answers: Sequence[DecisionAnswer], name: str, *, allowed: Collection[str]
) -> tuple[str, float] | None:
    """choice 질문에서 고른 값과 그 값의 확률. 형식이 틀리면 `None`(행동 근거 없음).

    모르는 값, 확률 목록에 없는 값, 중복된 값, 범위 밖 확률은 모두 쓸 수 없는 답입니다.
    `confidence`는 정의가 고정되지 않아 읽지 않습니다.
    """
    answer = _single(answers, name)
    if answer is None or answer.choice is None or answer.choice not in allowed:
        return None
    matches = [p for value, p in answer.probabilities if value == answer.choice]
    if len(matches) != 1 or not _valid_probability(matches[0]):
        return None
    return answer.choice, float(matches[0])
