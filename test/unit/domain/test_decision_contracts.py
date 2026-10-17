"""Decision 질문·답 계약 (D2-2). 도메인은 외부 의존 0이고, 잘못된 모양은 만들어지지 않는다.

이 시험은 OpenAI Decisions API가 받는 질문 모양(predicate, choice, score)과 돌려주는 답 모양
(predicate, choice, score, refusal)을 도메인 값으로 고정한다. SDK 타입은 쓰지 않는다.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects.decision import (
    DECISION_MODEL,
    DECISION_PROVIDER,
    MAX_QUESTIONS_PER_REQUEST,
    ChoiceAnswer,
    ChoiceProbability,
    ChoiceQuestion,
    DecisionChoice,
    DecisionQuestionSet,
    PredicateAnswer,
    PredicateQuestion,
    RefusalAnswer,
    ScoreAnswer,
    ScoreLevel,
    ScoreProbability,
    ScoreQuestion,
    validate_answers,
)

_ROOT = Path(__file__).resolve().parents[3]


def _predicate(name: str = "is_polite") -> PredicateQuestion:
    return PredicateQuestion(name=name, instructions="문장이 공손한가")


def _choice(name: str = "route") -> ChoiceQuestion:
    return ChoiceQuestion(
        name=name,
        instructions="요청을 분류한다",
        choices=(
            DecisionChoice("schedule", "근무표 요청"),
            DecisionChoice("margin", "마진 질문"),
            DecisionChoice("other", "그 밖"),
        ),
    )


def _score(name: str = "quality") -> ScoreQuestion:
    return ScoreQuestion(
        name=name,
        instructions="답변 품질",
        levels=(
            ScoreLevel("bad", "틀림"),
            ScoreLevel("ok", "쓸 만함"),
            ScoreLevel("good", "정확함"),
        ),
    )


def test_the_only_supported_model_and_provider_are_named_once() -> None:
    assert DECISION_MODEL == "gpt-6-luna"
    assert DECISION_PROVIDER == "openai"


# --- 질문 -----------------------------------------------------------------


@pytest.mark.parametrize("name", ["", " ", "has space", "1starts_with_digit", "x" * 65, "한글"])
def test_a_question_name_must_be_a_short_identifier(name: str) -> None:
    with pytest.raises(InvalidValue):
        PredicateQuestion(name=name, instructions="i")


def test_instructions_must_not_be_blank() -> None:
    with pytest.raises(InvalidValue):
        PredicateQuestion(name="a", instructions="  ")


def test_a_choice_question_needs_two_distinct_choice_values() -> None:
    with pytest.raises(InvalidValue):
        ChoiceQuestion(name="c", instructions="i", choices=(DecisionChoice("only"),))
    with pytest.raises(InvalidValue):
        ChoiceQuestion(
            name="c", instructions="i", choices=(DecisionChoice("a"), DecisionChoice("a"))
        )


def test_choice_values_are_typed_so_the_string_true_and_the_boolean_true_differ() -> None:
    question = ChoiceQuestion(
        name="flag", instructions="i", choices=(DecisionChoice("true"), DecisionChoice(True))
    )
    assert [c.value for c in question.choices] == ["true", True]
    with pytest.raises(InvalidValue):
        ChoiceQuestion(
            name="flag", instructions="i", choices=(DecisionChoice(True), DecisionChoice(True))
        )


def test_a_choice_value_is_a_string_or_a_boolean_only() -> None:
    with pytest.raises(InvalidValue):
        DecisionChoice(1)  # type: ignore[arg-type]
    with pytest.raises(InvalidValue):
        DecisionChoice("")


def test_a_score_question_needs_two_levels_with_distinct_labels() -> None:
    with pytest.raises(InvalidValue):
        ScoreQuestion(name="s", instructions="i", levels=(ScoreLevel("only"),))
    with pytest.raises(InvalidValue):
        ScoreQuestion(name="s", instructions="i", levels=(ScoreLevel("x"), ScoreLevel("x")))
    with pytest.raises(InvalidValue):
        ScoreLevel("  ")


def test_choices_and_levels_must_be_immutable_tuples() -> None:
    with pytest.raises(InvalidValue):
        ChoiceQuestion(
            name="c",
            instructions="i",
            choices=[DecisionChoice("a"), DecisionChoice("b")],  # type: ignore[arg-type]
        )


def test_a_question_set_needs_unique_names_and_a_bounded_size() -> None:
    with pytest.raises(InvalidValue):
        DecisionQuestionSet(())
    with pytest.raises(InvalidValue):
        DecisionQuestionSet((_predicate("same"), _score("same")))
    too_many = tuple(_predicate(f"q{i}") for i in range(MAX_QUESTIONS_PER_REQUEST + 1))
    with pytest.raises(InvalidValue):
        DecisionQuestionSet(too_many)
    assert len(DecisionQuestionSet((_predicate("a"), _choice("b"), _score("c")))) == 3


def test_the_question_digest_is_stable_and_covers_every_judged_word() -> None:
    base = DecisionQuestionSet((_predicate(), _score()))
    same = DecisionQuestionSet((_predicate(), _score()))
    assert base.digest == same.digest and len(base.digest) == 64

    reworded = DecisionQuestionSet(
        (PredicateQuestion("is_polite", "문장이 매우 공손한가"), _score())
    )
    relabeled = DecisionQuestionSet(
        (
            _predicate(),
            ScoreQuestion(
                "quality",
                "답변 품질",
                (ScoreLevel("bad", "틀림"), ScoreLevel("ok", "쓸 만함"), ScoreLevel("great")),
            ),
        )
    )
    reordered = DecisionQuestionSet((_score(), _predicate()))
    digests = {base.digest, reworded.digest, relabeled.digest, reordered.digest}
    assert len(digests) == 4, "문구, 레벨, 순서 중 하나만 바뀌어도 digest가 달라야 한다"


def test_a_choice_question_digest_distinguishes_typed_values() -> None:
    string_true = ChoiceQuestion("f", "i", (DecisionChoice("true"), DecisionChoice("other")))
    bool_true = ChoiceQuestion("f", "i", (DecisionChoice(True), DecisionChoice("other")))
    assert DecisionQuestionSet((string_true,)).digest != DecisionQuestionSet((bool_true,)).digest


# --- 답 -------------------------------------------------------------------


def test_probabilities_and_confidence_must_be_finite_and_between_zero_and_one() -> None:
    for bad in (-0.01, 1.01, float("nan"), float("inf")):
        with pytest.raises(InvalidValue):
            PredicateAnswer("a", bad)
    PredicateAnswer("a", 0.0)
    PredicateAnswer("a", 1.0)
    with pytest.raises(InvalidValue):
        ChoiceAnswer("c", "a", 1.5, (ChoiceProbability("a", 1.0),))
    with pytest.raises(InvalidValue):
        ScoreAnswer("s", 0.5, -0.1, ())


def _valid_answers() -> tuple[PredicateAnswer | ChoiceAnswer | ScoreAnswer | RefusalAnswer, ...]:
    return (
        PredicateAnswer("is_polite", 0.92),
        ChoiceAnswer(
            "route",
            "margin",
            0.8,
            (ChoiceProbability("margin", 0.8), ChoiceProbability("other", 0.2)),
        ),
        ScoreAnswer(
            "quality",
            1.7,
            0.6,
            (
                ScoreProbability(1, "ok", 0.3),
                ScoreProbability(2, "good", 0.7),
            ),
        ),
    )


def _questions() -> DecisionQuestionSet:
    return DecisionQuestionSet((_predicate(), _choice(), _score()))


def test_valid_answers_in_question_order_pass_validation() -> None:
    validate_answers(_questions(), _valid_answers())


def test_a_refusal_may_replace_any_one_answer() -> None:
    answers = (_valid_answers()[0], RefusalAnswer("route"), _valid_answers()[2])
    validate_answers(_questions(), answers)


def test_answer_count_order_name_and_type_must_match_the_questions() -> None:
    answers = _valid_answers()
    with pytest.raises(InvalidValue, match="count"):
        validate_answers(_questions(), answers[:2])
    with pytest.raises(InvalidValue, match="name"):
        validate_answers(_questions(), (answers[1], answers[0], answers[2]))
    with pytest.raises(InvalidValue, match="type"):
        validate_answers(_questions(), (answers[0], PredicateAnswer("route", 0.5), answers[2]))


def test_a_choice_answer_must_pick_one_of_the_declared_choices() -> None:
    answers = list(_valid_answers())
    answers[1] = ChoiceAnswer("route", "invented", 0.9, (ChoiceProbability("margin", 0.9),))
    with pytest.raises(InvalidValue, match="choice"):
        validate_answers(_questions(), tuple(answers))
    answers[1] = ChoiceAnswer("route", "margin", 0.9, (ChoiceProbability("invented", 0.9),))
    with pytest.raises(InvalidValue, match="choice"):
        validate_answers(_questions(), tuple(answers))


def test_a_score_must_lie_between_the_first_and_last_level_index() -> None:
    answers = list(_valid_answers())
    with pytest.raises(InvalidValue):
        ScoreAnswer("quality", -0.1, 0.5, (ScoreProbability(0, "bad", 1.0),))
    answers[2] = ScoreAnswer("quality", 2.01, 0.5, (ScoreProbability(0, "bad", 1.0),))
    with pytest.raises(InvalidValue, match="score"):
        validate_answers(_questions(), tuple(answers))
    answers[2] = ScoreAnswer("quality", 2.0, 0.5, (ScoreProbability(2, "good", 1.0),))
    validate_answers(_questions(), tuple(answers))


def test_score_probabilities_must_name_real_levels_with_their_own_labels() -> None:
    answers = list(_valid_answers())
    answers[2] = ScoreAnswer("quality", 1.0, 0.5, (ScoreProbability(1, "wrong-label", 1.0),))
    with pytest.raises(InvalidValue, match="level"):
        validate_answers(_questions(), tuple(answers))
    answers[2] = ScoreAnswer("quality", 1.0, 0.5, (ScoreProbability(7, "ok", 1.0),))
    with pytest.raises(InvalidValue, match="level"):
        validate_answers(_questions(), tuple(answers))


# --- 계층 -----------------------------------------------------------------


def test_the_decision_value_objects_import_nothing_outside_the_standard_library() -> None:
    source = (_ROOT / "src/domain/value_objects/decision.py").read_text(encoding="utf-8")
    allowed_roots = {
        "__future__",
        "dataclasses",
        "hashlib",
        "json",
        "math",
        "re",
        "typing",
        "collections",
        "src",
    }
    for node in ast.walk(ast.parse(source)):
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules = [node.module]
        for module in modules:
            assert module.split(".")[0] in allowed_roots, f"외부 의존: {module}"
            if module.startswith("src"):
                assert module.startswith("src.domain"), f"도메인 밖 의존: {module}"
