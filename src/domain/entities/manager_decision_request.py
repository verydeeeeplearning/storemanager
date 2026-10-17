"""매니저가 필요한 지점에서 runtime에 구성하는 Decision 요청 (PLAN71 R2, DEC-11~18).

매니저는 업장마다 다른 상황에서 새 판단 지점을 만난다. 예를 들어 같은 결원 사건도 대체 인력이 있는
매장과 없는 매장에서 묻는 질문이 다르다. 따라서 질문 이름을 개발자가 미리 등록하지 않고, 매니저가
판단 지점, 근거, 질문, 후보를 요청 데이터로 구성한다. 이 모듈은 그 요청의 모양과 검사 규칙, 그리고
답을 질문에 대조해 읽는 규칙을 정한다.

## 서버가 지키는 규칙

1. 모델에 보내는 입력은 서버가 만든다. 입력은 판단 지점, 출처가 붙은 확인된 근거, 사실이 아닌
   가정으로 나뉜다. 매니저가 적은 가정은 사실 구역에 들어가지 않는다.
2. 근거마다 출처 참조와 발췌가 있어야 한다. 발췌가 실제 출처에 있는지는 호출 쪽이 출처 조회로
   확인한다. 이 모듈은 모양만 검사한다.
3. 후보가 있는 질문에는 서버가 '어느 후보도 근거로 뒷받침되지 않음' 후보(`unknown_or_other`)를
   항상 더한다. 매니저가 주요 후보를 빠뜨려도 모델이 틀린 후보를 억지로 고르지 않는다.
4. 답은 질문과 대조해 읽는다. 선언하지 않은 후보, 범위 밖 점수, 형식이 틀린 확률은
   쓸 수 없는 답이다.
5. 이 결과는 참고 자료이다. 승인, 권한, 예산, 완료 판정을 바꾸지 않고, 사용처 선언(`DecisionUse`)은
   그 사실을 바꾸지 못한다. 확률에 업무 기준 임계값을 붙이지 않는다. 라벨로 보정한 임계값이 없는
   질문이기 때문이다.

이 모듈은 외부 라이브러리와 저장소를 쓰지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final
from uuid import UUID, uuid5

from src.domain.entities.operating_instruction import quote_in_source
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.runtime_decision import DecisionAnswer

__all__ = [
    "MAX_ASSUMPTIONS",
    "MAX_FACTS",
    "MAX_OPTIONS",
    "MAX_QUESTIONS",
    "MIN_OPTIONS",
    "RESERVED_CHOICE",
    "RESERVED_DESCRIPTION",
    "AnswerState",
    "DecisionFact",
    "DecisionOptionSpec",
    "DecisionOutcome",
    "DecisionQuestionSpec",
    "DecisionRequestSpec",
    "DecisionUse",
    "QuestionResult",
    "decision_call_id",
    "interpret_answers",
    "unverified_facts",
]

#: 아래 한도는 이 저장소가 정한 값이다. 요청 하나가 무한히 커지지 않게 하는 방어선이다.
MAX_FACTS: Final = 8
MAX_ASSUMPTIONS: Final = 4
MAX_QUESTIONS: Final = 4
MIN_OPTIONS: Final = 2
MAX_OPTIONS: Final = 6
POINT_MAX_LENGTH: Final = 200
EXCERPT_MAX_LENGTH: Final = 400
#: 너무 짧은 발췌는 어느 출처에나 들어 있어 대조가 의미가 없다.
EXCERPT_MIN_LENGTH: Final = 6
ASSUMPTION_MAX_LENGTH: Final = 200
INSTRUCTIONS_MAX_LENGTH: Final = 300
DESCRIPTION_MAX_LENGTH: Final = 120
SOURCE_REF_MAX_LENGTH: Final = 120
TOOL_CALL_ID_MAX_LENGTH: Final = 200

#: 서버가 모든 후보 질문에 더하는 후보. 매니저는 같은 값을 쓸 수 없다.
RESERVED_CHOICE: Final = "unknown_or_other"
RESERVED_DESCRIPTION: Final = "위 후보 중 어느 것도 확인된 근거로 뒷받침되지 않는다."

_SOURCE_REF = re.compile(r"[a-z][a-z_]{1,23}:[A-Za-z0-9_.:\-]{1,96}")
_QUESTION_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
_KINDS: Final = ("predicate", "choice", "score")
_NAMESPACE = UUID("6e1c8f0e-3c4a-4d3b-9a55-0b8e6f1d7c21")


class DecisionUse(StrEnum):
    """이 판단 결과를 어디에 참고할지에 대한 선언. 권한이나 완료 판정은 선택지에 없다."""

    NEXT_STEP = "next_step"
    PRIORITIZE = "prioritize"
    INFORMATION_SUFFICIENCY = "information_sufficiency"
    DRAFT_REVIEW = "draft_review"


def _text(value: object, what: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidValue(f"{what} must not be blank")
    text = value.strip()
    if len(text) > limit:
        raise InvalidValue(f"{what} is longer than {limit} characters")
    return text


@dataclass(frozen=True, slots=True)
class DecisionFact:
    """확인된 근거 하나. `source_ref`가 가리키는 출처의 발췌여야 한다."""

    source_ref: str
    excerpt: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.source_ref, str)
            or len(self.source_ref) > SOURCE_REF_MAX_LENGTH
            or _SOURCE_REF.fullmatch(self.source_ref) is None
        ):
            raise InvalidValue("fact source_ref must look like kind:identifier")
        excerpt = _text(self.excerpt, "fact excerpt", EXCERPT_MAX_LENGTH)
        if len(excerpt) < EXCERPT_MIN_LENGTH:
            raise InvalidValue(f"fact excerpt needs at least {EXCERPT_MIN_LENGTH} characters")
        object.__setattr__(self, "excerpt", excerpt)


@dataclass(frozen=True, slots=True)
class DecisionOptionSpec:
    """후보 하나(choice) 또는 등급 하나(score)."""

    label: str
    description: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "label", _text(self.label, "option label", 60))
        object.__setattr__(
            self,
            "description",
            _text(self.description, "option description", DESCRIPTION_MAX_LENGTH),
        )


@dataclass(frozen=True, slots=True)
class DecisionQuestionSpec:
    """질문 하나. `options`는 choice의 후보 또는 score의 등급(낮은 것부터)이다."""

    name: str
    kind: str
    instructions: str
    options: tuple[DecisionOptionSpec, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or _QUESTION_NAME.fullmatch(self.name) is None:
            raise InvalidValue("question name must be a short lowercase identifier")
        if self.kind not in _KINDS:
            raise InvalidValue("question kind must be predicate, choice or score")
        object.__setattr__(
            self,
            "instructions",
            _text(self.instructions, "question instructions", INSTRUCTIONS_MAX_LENGTH),
        )
        if not isinstance(self.options, tuple) or any(
            not isinstance(o, DecisionOptionSpec) for o in self.options
        ):
            raise InvalidValue("question options must be a tuple of options")
        if self.kind == "predicate":
            if self.options:
                raise InvalidValue("a predicate question has no options")
            return
        if not MIN_OPTIONS <= len(self.options) <= MAX_OPTIONS:
            raise InvalidValue(
                f"a {self.kind} question needs {MIN_OPTIONS} to {MAX_OPTIONS} options"
            )
        if len({o.label for o in self.options}) != len(self.options):
            raise InvalidValue("option labels must be unique")
        if self.kind == "choice" and any(o.label == RESERVED_CHOICE for o in self.options):
            raise InvalidValue(f"'{RESERVED_CHOICE}' is added by the server")

    @property
    def declared_labels(self) -> tuple[str, ...]:
        """답이 고를 수 있는 값. choice에는 서버가 더한 후보가 마지막에 붙는다."""
        labels = tuple(o.label for o in self.options)
        return (*labels, RESERVED_CHOICE) if self.kind == "choice" else labels


@dataclass(frozen=True, slots=True)
class DecisionRequestSpec:
    decision_point: str
    use: DecisionUse
    facts: tuple[DecisionFact, ...]
    questions: tuple[DecisionQuestionSpec, ...]
    assumptions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "decision_point", _text(self.decision_point, "decision point", POINT_MAX_LENGTH)
        )
        if not isinstance(self.use, DecisionUse):
            raise InvalidValue("decision use must be one of the declared uses")
        if not isinstance(self.facts, tuple) or not 1 <= len(self.facts) <= MAX_FACTS:
            raise InvalidValue(f"a decision needs 1 to {MAX_FACTS} confirmed facts")
        if any(not isinstance(f, DecisionFact) for f in self.facts):
            raise InvalidValue("facts must be DecisionFact values")
        if len({(f.source_ref, f.excerpt) for f in self.facts}) != len(self.facts):
            raise InvalidValue("the same fact is listed twice")
        if not isinstance(self.assumptions, tuple) or len(self.assumptions) > MAX_ASSUMPTIONS:
            raise InvalidValue(f"a decision carries at most {MAX_ASSUMPTIONS} assumptions")
        object.__setattr__(
            self,
            "assumptions",
            tuple(_text(a, "assumption", ASSUMPTION_MAX_LENGTH) for a in self.assumptions),
        )
        if not isinstance(self.questions, tuple) or not 1 <= len(self.questions) <= MAX_QUESTIONS:
            raise InvalidValue(f"a decision asks 1 to {MAX_QUESTIONS} questions")
        if any(not isinstance(q, DecisionQuestionSpec) for q in self.questions):
            raise InvalidValue("questions must be DecisionQuestionSpec values")
        if len({q.name for q in self.questions}) != len(self.questions):
            raise InvalidValue("question names must be unique")

    def model_input(self) -> str:
        """모델에 보내는 입력. 확인된 근거와 가정을 서로 다른 구역에 둔다."""
        lines = [f"판단 지점: {self.decision_point}", "", "확인된 근거:"]
        lines.extend(
            f"[{index}] ({fact.source_ref}) {fact.excerpt}"
            for index, fact in enumerate(self.facts, start=1)
        )
        if self.assumptions:
            lines.extend(["", "가정(확인되지 않은 내용이며 사실로 쓰지 않는다):"])
            lines.extend(f"- {assumption}" for assumption in self.assumptions)
        return "\n".join(lines)

    @property
    def digest(self) -> str:
        """질문, 후보, 근거, 가정, 사용처를 모두 덮는 SHA256."""
        canonical = json.dumps(
            {
                "point": self.decision_point,
                "use": self.use.value,
                "facts": [[f.source_ref, f.excerpt] for f in self.facts],
                "assumptions": list(self.assumptions),
                "questions": [
                    {
                        "name": q.name,
                        "kind": q.kind,
                        "instructions": q.instructions,
                        "options": [[o.label, o.description] for o in q.options],
                    }
                    for q in self.questions
                ],
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def decision_call_id(tenant_id: str, run_id: str, tool_call_id: str) -> str:
    """run과 도구 호출 하나가 Decision 호출 하나를 가리킨다. 재전송은 같은 ID를 얻는다."""
    for what, value in (("tenant", tenant_id), ("run", run_id)):
        if not isinstance(value, str) or not value.strip():
            raise InvalidValue(f"decision call {what} must not be blank")
    if (
        not isinstance(tool_call_id, str)
        or not tool_call_id.strip()
        or len(tool_call_id) > TOOL_CALL_ID_MAX_LENGTH
    ):
        raise InvalidValue("decision call requires the actual tool call identity")
    return str(uuid5(_NAMESPACE, f"{tenant_id}\x1f{run_id}\x1f{tool_call_id}"))


def unverified_facts(spec: DecisionRequestSpec, sources: Mapping[str, str]) -> tuple[str, ...]:
    """발췌가 이름 붙인 출처에 없는 근거의 출처 참조. 비어 있어야 호출할 수 있다.

    출처 글은 호출 쪽이 이번 run이 실제로 본 것에서 모은다. 출처를 모르거나 출처에 발췌가 없으면
    그 근거는 확인되지 않은 것이다. 다른 매장의 기준이나 오래된 자료를 근거로 끌어오는 일을 여기서
    막는다.
    """
    return tuple(
        fact.source_ref
        for fact in spec.facts
        if not quote_in_source(fact.excerpt, sources.get(fact.source_ref, ""))
    )


# --- 답을 질문에 대조해 읽는다 -------------------------------------------------


class AnswerState(StrEnum):
    ANSWERED = "answered"
    REFUSED = "refused"
    UNUSABLE = "unusable"


@dataclass(frozen=True, slots=True)
class QuestionResult:
    name: str
    kind: str
    state: AnswerState
    probability: float | None = None
    choice: str | None = None
    probabilities: tuple[tuple[str, float], ...] = ()
    score: float | None = None
    level_probabilities: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True, slots=True)
class DecisionOutcome:
    results: tuple[QuestionResult, ...]

    @property
    def needs_more_information(self) -> bool:
        """거절, 쓸 수 없는 답, 또는 '어느 후보도 아님'은 자료를 더 모아야 한다는 신호이다."""
        return any(
            r.state is not AnswerState.ANSWERED or r.choice == RESERVED_CHOICE for r in self.results
        )


def _unit(value: object) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0.0 <= value <= 1.0
    )


def _labeled(
    entries: tuple[tuple[str, float], ...], declared: tuple[str, ...]
) -> tuple[tuple[str, float], ...] | None:
    labels = [label for label, _ in entries]
    if len(set(labels)) != len(labels) or any(label not in declared for label in labels):
        return None
    if any(not _unit(p) for _, p in entries):
        return None
    return tuple((label, float(p)) for label, p in entries)


def _read(question: DecisionQuestionSpec, answer: DecisionAnswer) -> QuestionResult:
    unusable = QuestionResult(question.name, question.kind, AnswerState.UNUSABLE)
    if answer.refusal:
        return QuestionResult(question.name, question.kind, AnswerState.REFUSED)
    if question.kind == "predicate":
        if not _unit(answer.probability):
            return unusable
        return QuestionResult(
            question.name,
            question.kind,
            AnswerState.ANSWERED,
            probability=float(answer.probability),  # type: ignore[arg-type]
        )
    declared = question.declared_labels
    if question.kind == "choice":
        probabilities = _labeled(answer.probabilities, declared)
        if answer.choice not in declared or probabilities is None:
            return unusable
        return QuestionResult(
            question.name,
            question.kind,
            AnswerState.ANSWERED,
            choice=answer.choice,
            probabilities=probabilities,
        )
    levels = _labeled(answer.level_probabilities, declared)
    score = answer.score
    if (
        levels is None
        or isinstance(score, bool)
        or not isinstance(score, int | float)
        or not math.isfinite(score)
        or not 0 <= score <= len(declared) - 1
    ):
        return unusable
    return QuestionResult(
        question.name,
        question.kind,
        AnswerState.ANSWERED,
        score=float(score),
        level_probabilities=levels,
    )


def interpret_answers(
    spec: DecisionRequestSpec, answers: tuple[DecisionAnswer, ...]
) -> DecisionOutcome:
    """질문마다 이름이 같은 답이 정확히 하나일 때만 읽는다. 아니면 그 질문의 답은 쓸 수 없다."""
    results: list[QuestionResult] = []
    for question in spec.questions:
        matching = [a for a in answers if a.name == question.name]
        if len(matching) != 1:
            results.append(QuestionResult(question.name, question.kind, AnswerState.UNUSABLE))
            continue
        results.append(_read(question, matching[0]))
    return DecisionOutcome(tuple(results))
