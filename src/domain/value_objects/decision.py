"""Decision 모델 질문·답 계약 (사용자 결정 D2-2, 2026-10-10).

OpenAI Decisions API는 한 입력(근거)에 여러 질문을 묻고 질문별 확률 답을 돌려준다. 이 모듈은
그 질문과 답의 모양을 도메인 값으로 고정한다. SDK 타입을 쓰지 않으므로 전송 계층을 바꿔도
이 계약은 그대로다.

## 질문 3종과 답 4종

| 질문 | 필요한 것 | 답 |
|---|---|---|
| predicate | 이름, 지시문 | 조건이 참일 확률 `probability` |
| choice | 이름, 지시문, 선택지 2개 이상 | 고른 값 `choice`, 선택지별 확률, `confidence` |
| score | 이름, 지시문, 레벨 2개 이상 | 레벨 인덱스 가중 평균 `score`, 레벨별 확률, `confidence` |
| (모두) | | 모델이 질문 하나를 거절하면 `refusal`(이름만) |

## 🔒 이 계약이 막는 것

- 질문 이름이 겹치거나 모양이 이상하면 질문이 만들어지지 않는다. 답은 이름으로 짝지으므로
  이름이 겹치면 어느 답이 어느 질문의 것인지 알 수 없다.
- choice 값은 문자열과 불리언이 서로 다른 값이다(`"true"` 와 `True`). 중복 검사도 타입을
  포함한다.
- 답은 만들어지는 순간 확률이 0~1의 유한한 값인지 확인한다. 질문 집합에 대한 일치(개수, 순서,
  이름, 종류, 선택지 소속, 점수 범위)는 `validate_answers` 가 한다. 모델이 지어낸 선택지나
  범위 밖 점수는 이 함수에서 걸린다.

## 한계로 정한 값

`MAX_QUESTIONS_PER_REQUEST` 는 **이 저장소가 정한 값**이며 OpenAI 문서의 한도가 아니다.
한 요청이 무한히 커지지 않게 하는 방어선이다(사용자 결정 D2-4).

도메인 규칙이므로 외부 라이브러리를 import 하지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from typing import Final, Literal

from src.domain.errors import InvalidValue

#: Decisions API(public beta)가 지원하는 모델은 이것 하나다(문서, 2026-10-10).
DECISION_MODEL: Final = "gpt-6-luna"
DECISION_PROVIDER: Final = "openai"
DECISION_MODELS: Final = frozenset({DECISION_MODEL})

#: 이 저장소의 방어선이다. OpenAI 문서의 한도가 아니다.
MAX_QUESTIONS_PER_REQUEST: Final = 16

QuestionType = Literal["predicate", "choice", "score"]
ChoiceValue = str | bool

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,63}")


def _require_name(value: object, what: str) -> None:
    if not isinstance(value, str) or _NAME.fullmatch(value) is None:
        raise InvalidValue(f"{what} must be a short identifier")


def _require_text(value: object, what: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InvalidValue(f"{what} must not be blank")


def _require_unit(value: object, what: str) -> None:
    ok = (
        isinstance(value, float | int)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0.0 <= value <= 1.0
    )
    if not ok:
        raise InvalidValue(f"{what} must be a finite number between 0 and 1")


def _require_choice_value(value: object, what: str) -> None:
    if type(value) not in (str, bool) or value == "":
        raise InvalidValue(f"{what} must be a nonempty string or a boolean")


def _typed(value: ChoiceValue) -> tuple[str, ChoiceValue]:
    return ("bool" if isinstance(value, bool) else "str", value)


# --- 질문 -----------------------------------------------------------------


@dataclass(frozen=True)
class PredicateQuestion:
    name: str
    instructions: str

    type: QuestionType = field(default="predicate", init=False)

    def __post_init__(self) -> None:
        _require_name(self.name, "question name")
        _require_text(self.instructions, "instructions")


@dataclass(frozen=True)
class DecisionChoice:
    value: ChoiceValue
    description: str = ""

    def __post_init__(self) -> None:
        _require_choice_value(self.value, "choice value")
        if not isinstance(self.description, str):
            raise InvalidValue("choice description must be text")


@dataclass(frozen=True)
class ChoiceQuestion:
    name: str
    instructions: str
    choices: tuple[DecisionChoice, ...]

    type: QuestionType = field(default="choice", init=False)

    def __post_init__(self) -> None:
        _require_name(self.name, "question name")
        _require_text(self.instructions, "instructions")
        if (
            not isinstance(self.choices, tuple)
            or len(self.choices) < 2
            or any(not isinstance(c, DecisionChoice) for c in self.choices)
        ):
            raise InvalidValue("a choice question needs a tuple of at least two choices")
        if len({_typed(c.value) for c in self.choices}) != len(self.choices):
            raise InvalidValue("choice values must be unique (typed)")


@dataclass(frozen=True)
class ScoreLevel:
    label: str
    description: str = ""

    def __post_init__(self) -> None:
        _require_text(self.label, "level label")
        if not isinstance(self.description, str):
            raise InvalidValue("level description must be text")


@dataclass(frozen=True)
class ScoreQuestion:
    """레벨은 낮은 것부터 높은 순서로 적는다. 점수는 레벨 인덱스(0부터)로 돌아온다."""

    name: str
    instructions: str
    levels: tuple[ScoreLevel, ...]

    type: QuestionType = field(default="score", init=False)

    def __post_init__(self) -> None:
        _require_name(self.name, "question name")
        _require_text(self.instructions, "instructions")
        if (
            not isinstance(self.levels, tuple)
            or len(self.levels) < 2
            or any(not isinstance(level, ScoreLevel) for level in self.levels)
        ):
            raise InvalidValue("a score question needs a tuple of at least two levels")
        if len({level.label for level in self.levels}) != len(self.levels):
            raise InvalidValue("score level labels must be unique")


DecisionQuestion = PredicateQuestion | ChoiceQuestion | ScoreQuestion


def _question_record(question: DecisionQuestion) -> dict[str, object]:
    record: dict[str, object] = {
        "type": question.type,
        "name": question.name,
        "instructions": question.instructions,
    }
    if isinstance(question, ChoiceQuestion):
        record["choices"] = [
            {"kind": _typed(c.value)[0], "value": c.value, "description": c.description}
            for c in question.choices
        ]
    elif isinstance(question, ScoreQuestion):
        record["levels"] = [
            {"label": level.label, "description": level.description} for level in question.levels
        ]
    return record


@dataclass(frozen=True)
class DecisionQuestionSet:
    """한 요청이 묻는 질문 전체. 이름은 고유하고 순서가 의미를 가진다."""

    questions: tuple[DecisionQuestion, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.questions, tuple) or not self.questions:
            raise InvalidValue("a decision request needs at least one question")
        if len(self.questions) > MAX_QUESTIONS_PER_REQUEST:
            raise InvalidValue(
                f"a decision request carries at most {MAX_QUESTIONS_PER_REQUEST} questions"
            )
        if any(
            not isinstance(q, PredicateQuestion | ChoiceQuestion | ScoreQuestion)
            for q in self.questions
        ):
            raise InvalidValue("unsupported question type")
        if len({q.name for q in self.questions}) != len(self.questions):
            raise InvalidValue("question names must be unique")

    def __len__(self) -> int:
        return len(self.questions)

    def by_name(self, name: str) -> DecisionQuestion:
        for question in self.questions:
            if question.name == name:
                return question
        raise KeyError(name)

    @property
    def digest(self) -> str:
        """질문 문구, 선택지, 레벨, 순서를 모두 덮는 SHA256. 평가 고정 항목이 쓴다."""
        canonical = json.dumps(
            [_question_record(q) for q in self.questions],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# --- 답 -------------------------------------------------------------------


@dataclass(frozen=True)
class PredicateAnswer:
    name: str
    probability: float

    type: QuestionType = field(default="predicate", init=False)

    def __post_init__(self) -> None:
        _require_unit(self.probability, "probability")


@dataclass(frozen=True)
class ChoiceProbability:
    value: ChoiceValue
    probability: float

    def __post_init__(self) -> None:
        _require_choice_value(self.value, "choice value")
        _require_unit(self.probability, "probability")


@dataclass(frozen=True)
class ChoiceAnswer:
    name: str
    choice: ChoiceValue
    confidence: float
    probabilities: tuple[ChoiceProbability, ...]

    type: QuestionType = field(default="choice", init=False)

    def __post_init__(self) -> None:
        _require_choice_value(self.choice, "choice")
        _require_unit(self.confidence, "confidence")
        if not isinstance(self.probabilities, tuple):
            raise InvalidValue("probabilities must be an immutable tuple")


@dataclass(frozen=True)
class ScoreProbability:
    value: int
    label: str
    probability: float

    def __post_init__(self) -> None:
        if type(self.value) is not int or self.value < 0:
            raise InvalidValue("level index must be a nonnegative integer")
        _require_unit(self.probability, "probability")


@dataclass(frozen=True)
class ScoreAnswer:
    name: str
    score: float
    confidence: float
    probabilities: tuple[ScoreProbability, ...]

    type: QuestionType = field(default="score", init=False)

    def __post_init__(self) -> None:
        if (
            not isinstance(self.score, float | int)
            or isinstance(self.score, bool)
            or not math.isfinite(self.score)
            or self.score < 0
        ):
            raise InvalidValue("score must be a finite nonnegative number")
        _require_unit(self.confidence, "confidence")
        if not isinstance(self.probabilities, tuple):
            raise InvalidValue("probabilities must be an immutable tuple")


@dataclass(frozen=True)
class RefusalAnswer:
    """모델이 질문 하나에 답하기를 거절했다. 다른 질문의 답은 그대로 쓸 수 있다."""

    name: str

    type: Literal["refusal"] = field(default="refusal", init=False)


DecisionAnswer = PredicateAnswer | ChoiceAnswer | ScoreAnswer | RefusalAnswer


def validate_answers(questions: DecisionQuestionSet, answers: tuple[DecisionAnswer, ...]) -> None:
    """답이 질문 집합과 일치하는지 확인한다. 어긋나면 `InvalidValue`."""
    if not isinstance(answers, tuple) or len(answers) != len(questions):
        raise InvalidValue("answer count differs from the question count")
    for question, answer in zip(questions.questions, answers, strict=True):
        if answer.name != question.name:
            raise InvalidValue("answer name or order differs from the questions")
        if isinstance(answer, RefusalAnswer):
            continue
        if answer.type != question.type:
            raise InvalidValue("answer type differs from the question type")
        if isinstance(question, ChoiceQuestion) and isinstance(answer, ChoiceAnswer):
            declared = {_typed(c.value) for c in question.choices}
            if _typed(answer.choice) not in declared:
                raise InvalidValue("answer choice is not one of the declared choices")
            if any(_typed(p.value) not in declared for p in answer.probabilities):
                raise InvalidValue("answer probability names an undeclared choice")
        elif isinstance(question, ScoreQuestion) and isinstance(answer, ScoreAnswer):
            if answer.score > len(question.levels) - 1:
                raise InvalidValue("answer score lies outside the declared levels")
            for entry in answer.probabilities:
                if (
                    entry.value >= len(question.levels)
                    or question.levels[entry.value].label != entry.label
                ):
                    raise InvalidValue("answer probability names an undeclared level")
