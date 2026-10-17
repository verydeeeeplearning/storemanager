"""PLAN71 R2 (DEC-11~18): 매니저가 runtime에 구성하는 Decision 요청의 계약.

## 무엇을 확인하나

- 요청의 모양(근거, 가정, 질문, 후보)은 한도 안에서만 만들어지고, 어긋나면 만들어지지 않는다.
- 모델 입력은 서버가 만든다. 확인된 근거와 가정은 서로 다른 구역에 들어간다.
- 후보 질문에는 서버가 '어느 후보도 아님'을 더하고, 같은 값을 매니저가 쓰지 못한다.
- 답은 질문과 대조해 읽는다. 선언하지 않은 후보, 범위 밖 점수, 형식이 틀린 확률은 쓸 수 없는 답이다.
- 같은 run과 도구 호출은 같은 호출 ID를 얻는다.
"""

from __future__ import annotations

import pytest
from src.domain.entities.manager_decision_request import (
    MAX_ASSUMPTIONS,
    MAX_FACTS,
    MAX_OPTIONS,
    MAX_QUESTIONS,
    RESERVED_CHOICE,
    AnswerState,
    DecisionFact,
    DecisionOptionSpec,
    DecisionQuestionSpec,
    DecisionRequestSpec,
    DecisionUse,
    decision_call_id,
    interpret_answers,
    unverified_facts,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.runtime_decision import DecisionAnswer

FACT = DecisionFact("case:abc123", "토요일 오전 근무자 한 명이 결근 통보")


def predicate(name="staff_needed"):
    return DecisionQuestionSpec(name, "predicate", "대체 인력이 필요한가")


def option(label, description="설명"):
    return DecisionOptionSpec(label, description)


def choice(name="next_action", labels=("ask_part_timers", "reduce_hours")):
    return DecisionQuestionSpec(
        name, "choice", "무엇을 먼저 하나", tuple(option(x) for x in labels)
    )


def score(name="urgency", labels=("낮음", "보통", "높음")):
    return DecisionQuestionSpec(name, "score", "얼마나 급한가", tuple(option(x) for x in labels))


def spec(**changes):
    values = {
        "decision_point": "토요일 오전 결원을 어떻게 메울지",
        "use": DecisionUse.NEXT_STEP,
        "facts": (FACT,),
        "questions": (predicate(),),
    }
    values.update(changes)
    return DecisionRequestSpec(**values)


# ── 요청의 모양 ──────────────────────────────────────────────────────────────────


def test_a_well_formed_request_is_built_with_a_stable_digest():
    first, second = spec(), spec()
    assert first.digest == second.digest and len(first.digest) == 64


@pytest.mark.parametrize(
    "changes",
    [
        {"decision_point": "   "},
        {"decision_point": "가" * 201},
        {"use": "approve_action"},
        {"facts": ()},
        {"facts": (FACT,) * 2},
        {
            "facts": tuple(
                DecisionFact(f"case:c{i}", f"확인된 사실 번호 {i}") for i in range(MAX_FACTS + 1)
            )
        },
        {"assumptions": tuple(f"가정 {i}" for i in range(MAX_ASSUMPTIONS + 1))},
        {"assumptions": (" ",)},
        {"questions": ()},
        {"questions": tuple(predicate(f"q{i}") for i in range(MAX_QUESTIONS + 1))},
        {"questions": (predicate("same"), predicate("same"))},
    ],
    ids=[
        "blank_point",
        "long_point",
        "use_outside_the_declared_set",
        "no_facts",
        "duplicate_fact",
        "too_many_facts",
        "too_many_assumptions",
        "blank_assumption",
        "no_questions",
        "too_many_questions",
        "duplicate_question_name",
    ],
)
def test_a_malformed_request_is_never_built(changes):
    with pytest.raises(InvalidValue):
        spec(**changes)


@pytest.mark.parametrize(
    "source_ref", ["", "abc", "Case:1", "case:", "case:한글", "c:1", "case:" + "a" * 120]
)
def test_a_fact_must_name_its_source_as_kind_and_identifier(source_ref):
    with pytest.raises(InvalidValue):
        DecisionFact(source_ref, "발췌")


def test_a_fact_needs_an_excerpt_within_the_limits():
    with pytest.raises(InvalidValue):
        DecisionFact("case:1", " ")
    with pytest.raises(InvalidValue):
        DecisionFact("case:1", "가나다라마")
    with pytest.raises(InvalidValue):
        DecisionFact("case:1", "가" * 401)
    assert DecisionFact("case:1", "가나다라마바").excerpt == "가나다라마바"


# ── 근거가 이번 run이 본 출처에 있는가 ─────────────────────────────────────────────


def test_every_fact_found_in_its_named_source_is_verified():
    sources = {"case:abc123": "토요일 오전 근무자 한 명이 결근 통보 후 연락 두절"}
    assert unverified_facts(spec(), sources) == ()


def test_whitespace_differences_do_not_hide_a_real_quote():
    sources = {"case:abc123": "토요일  오전\n근무자 한 명이 결근 통보"}
    assert unverified_facts(spec(), sources) == ()


def test_a_fact_missing_from_its_source_is_reported_by_its_reference():
    sources = {"case:abc123": "일요일 오후 근무표 변경 요청"}
    assert unverified_facts(spec(), sources) == ("case:abc123",)


def test_a_fact_from_a_source_the_run_never_saw_is_reported():
    assert unverified_facts(spec(), {}) == ("case:abc123",)


def test_a_quote_cannot_be_borrowed_from_another_source():
    request = spec(facts=(FACT, DecisionFact("tool:call-9", "다른 매장의 마진 기준표")))
    sources = {"case:abc123": FACT.excerpt, "tool:call-1": "다른 매장의 마진 기준표"}
    assert unverified_facts(request, sources) == ("tool:call-9",)


@pytest.mark.parametrize(
    "question",
    [
        lambda: DecisionQuestionSpec("Bad Name", "predicate", "x"),
        lambda: DecisionQuestionSpec("q", "essay", "x"),
        lambda: DecisionQuestionSpec("q", "predicate", " "),
        lambda: DecisionQuestionSpec("q", "predicate", "가" * 301),
        lambda: DecisionQuestionSpec("q", "predicate", "x", (option("a"), option("b"))),
        lambda: DecisionQuestionSpec("q", "choice", "x", (option("only"),)),
        lambda: DecisionQuestionSpec(
            "q", "choice", "x", tuple(option(f"c{i}") for i in range(MAX_OPTIONS + 1))
        ),
        lambda: DecisionQuestionSpec("q", "choice", "x", (option("a"), option("a"))),
        lambda: DecisionQuestionSpec("q", "score", "x", (option("only"),)),
        lambda: DecisionQuestionSpec("q", "choice", "x", (option("a"), option(RESERVED_CHOICE))),
    ],
    ids=[
        "name_shape",
        "kind",
        "blank_instructions",
        "long_instructions",
        "predicate_with_options",
        "choice_with_one_option",
        "too_many_options",
        "duplicate_option",
        "score_with_one_level",
        "reserved_choice_by_the_caller",
    ],
)
def test_a_malformed_question_is_never_built(question):
    with pytest.raises(InvalidValue):
        question()


def test_the_digest_changes_with_every_part_of_the_request():
    base = spec(assumptions=("대체 인력이 있을 것이다",), questions=(choice(), score())).digest
    variants = [
        spec(
            decision_point="다른 판단",
            assumptions=("대체 인력이 있을 것이다",),
            questions=(choice(), score()),
        ),
        spec(
            use=DecisionUse.PRIORITIZE,
            assumptions=("대체 인력이 있을 것이다",),
            questions=(choice(), score()),
        ),
        spec(
            facts=(DecisionFact("case:abc123", "다른 내용의 발췌문"),),
            assumptions=("대체 인력이 있을 것이다",),
            questions=(choice(), score()),
        ),
        spec(assumptions=("대체 인력이 없을 것이다",), questions=(choice(), score())),
        spec(
            assumptions=("대체 인력이 있을 것이다",),
            questions=(choice(labels=("ask_part_timers", "close_early")), score()),
        ),
        spec(
            assumptions=("대체 인력이 있을 것이다",),
            questions=(choice(), score(labels=("낮음", "높음"))),
        ),
        spec(assumptions=("대체 인력이 있을 것이다",), questions=(score(), choice())),
    ]
    assert len({base, *(v.digest for v in variants)}) == len(variants) + 1


# ── 모델 입력은 서버가 만든다 ──────────────────────────────────────────────────────


def test_the_model_input_separates_confirmed_facts_from_assumptions():
    text = spec(assumptions=("대체 인력이 있을 것이다",)).model_input()
    facts_part, assumptions_part = text.split("가정(")
    assert FACT.excerpt in facts_part and FACT.source_ref in facts_part
    assert "대체 인력이 있을 것이다" in assumptions_part and FACT.excerpt not in assumptions_part
    assert "사실로 쓰지 않는다" in assumptions_part


def test_the_model_input_has_no_assumption_section_without_assumptions():
    assert "가정" not in spec().model_input()


# ── 서버가 더하는 후보 ─────────────────────────────────────────────────────────────


def test_a_choice_question_always_offers_none_of_the_above_last():
    assert choice().declared_labels == ("ask_part_timers", "reduce_hours", RESERVED_CHOICE)


def test_the_other_kinds_do_not_get_the_extra_choice():
    assert predicate().declared_labels == ()
    assert score().declared_labels == ("낮음", "보통", "높음")


# ── 답을 질문에 대조해 읽는다 ──────────────────────────────────────────────────────


def answers(*items):
    return tuple(items)


def test_a_valid_predicate_answer_is_read_as_a_probability():
    outcome = interpret_answers(spec(), answers(DecisionAnswer("staff_needed", probability=0.8)))
    [result] = outcome.results
    assert result.state is AnswerState.ANSWERED and result.probability == 0.8
    assert not outcome.needs_more_information


@pytest.mark.parametrize("probability", [None, -0.1, 1.2, float("nan"), True])
def test_a_predicate_probability_outside_zero_to_one_is_unusable(probability):
    [result] = interpret_answers(
        spec(), answers(DecisionAnswer("staff_needed", probability=probability))
    ).results
    assert result.state is AnswerState.UNUSABLE and result.probability is None


def test_a_valid_choice_answer_keeps_the_chosen_value_and_distribution():
    request = spec(questions=(choice(),))
    given = DecisionAnswer(
        "next_action",
        choice="ask_part_timers",
        probabilities=(("ask_part_timers", 0.7), ("reduce_hours", 0.2), (RESERVED_CHOICE, 0.1)),
    )
    [result] = interpret_answers(request, answers(given)).results
    assert result.state is AnswerState.ANSWERED and result.choice == "ask_part_timers"
    assert dict(result.probabilities)["reduce_hours"] == 0.2


@pytest.mark.parametrize(
    "given",
    [
        DecisionAnswer("next_action", choice="invented", probabilities=(("invented", 0.9),)),
        DecisionAnswer("next_action", choice="reduce_hours", probabilities=(("invented", 0.9),)),
        DecisionAnswer(
            "next_action",
            choice="reduce_hours",
            probabilities=(("reduce_hours", 0.5), ("reduce_hours", 0.4)),
        ),
        DecisionAnswer(
            "next_action", choice="reduce_hours", probabilities=(("reduce_hours", 1.5),)
        ),
        DecisionAnswer("next_action", choice=None),
    ],
    ids=[
        "undeclared_choice",
        "undeclared_in_distribution",
        "duplicate_value",
        "out_of_range",
        "no_choice",
    ],
)
def test_a_choice_answer_that_does_not_match_the_declared_choices_is_unusable(given):
    [result] = interpret_answers(spec(questions=(choice(),)), answers(given)).results
    assert result.state is AnswerState.UNUSABLE and result.choice is None


def test_choosing_none_of_the_above_asks_for_more_information():
    given = DecisionAnswer(
        "next_action", choice=RESERVED_CHOICE, probabilities=((RESERVED_CHOICE, 0.6),)
    )
    outcome = interpret_answers(spec(questions=(choice(),)), answers(given))
    assert outcome.results[0].state is AnswerState.ANSWERED
    assert outcome.needs_more_information


def test_a_valid_score_answer_is_read_with_its_level_distribution():
    given = DecisionAnswer("urgency", score=1.6, level_probabilities=(("보통", 0.4), ("높음", 0.6)))
    [result] = interpret_answers(spec(questions=(score(),)), answers(given)).results
    assert result.state is AnswerState.ANSWERED and result.score == 1.6
    assert dict(result.level_probabilities)["높음"] == 0.6


@pytest.mark.parametrize(
    "given",
    [
        DecisionAnswer("urgency", score=3.0, level_probabilities=()),
        DecisionAnswer("urgency", score=-0.5, level_probabilities=()),
        DecisionAnswer("urgency", score=float("inf"), level_probabilities=()),
        DecisionAnswer("urgency", score=1.0, level_probabilities=(("없는 등급", 1.0),)),
        DecisionAnswer("urgency", score=None),
    ],
    ids=["above_range", "below_range", "infinite", "undeclared_level", "no_score"],
)
def test_a_score_answer_outside_the_declared_levels_is_unusable(given):
    [result] = interpret_answers(spec(questions=(score(),)), answers(given)).results
    assert result.state is AnswerState.UNUSABLE and result.score is None


def test_a_refusal_is_kept_apart_from_an_unusable_answer_and_asks_for_more_information():
    outcome = interpret_answers(spec(), answers(DecisionAnswer("staff_needed", refusal="refusal")))
    assert outcome.results[0].state is AnswerState.REFUSED
    assert outcome.needs_more_information


def test_one_refused_question_does_not_spoil_the_others():
    request = spec(questions=(predicate(), score()))
    outcome = interpret_answers(
        request,
        answers(
            DecisionAnswer("staff_needed", refusal="refusal"),
            DecisionAnswer("urgency", score=2.0, level_probabilities=(("높음", 1.0),)),
        ),
    )
    assert [r.state for r in outcome.results] == [AnswerState.REFUSED, AnswerState.ANSWERED]


@pytest.mark.parametrize(
    "given",
    [
        (),
        (DecisionAnswer("other_name", probability=0.5),),
        (
            DecisionAnswer("staff_needed", probability=0.5),
            DecisionAnswer("staff_needed", probability=0.9),
        ),
    ],
    ids=["no_answer", "answer_for_another_question", "two_answers_for_one_question"],
)
def test_a_missing_or_ambiguous_answer_is_unusable(given):
    [result] = interpret_answers(spec(), given).results
    assert result.state is AnswerState.UNUSABLE


def test_a_predicate_answer_cannot_be_read_for_a_choice_question():
    given = DecisionAnswer("next_action", probability=0.9)
    [result] = interpret_answers(spec(questions=(choice(),)), answers(given)).results
    assert result.state is AnswerState.UNUSABLE


# ── 호출 ID ───────────────────────────────────────────────────────────────────────


def test_the_same_run_and_tool_call_get_the_same_call_id():
    assert decision_call_id("t", "run-1", "call-1") == decision_call_id("t", "run-1", "call-1")


@pytest.mark.parametrize(
    "other",
    [("t2", "run-1", "call-1"), ("t", "run-2", "call-1"), ("t", "run-1", "call-2")],
)
def test_a_different_tenant_run_or_call_gets_a_different_call_id(other):
    assert decision_call_id("t", "run-1", "call-1") != decision_call_id(*other)


@pytest.mark.parametrize("call_id", ["", " ", "x" * 201, None])
def test_a_call_without_its_real_tool_call_identity_has_no_id(call_id):
    with pytest.raises(InvalidValue):
        decision_call_id("t", "run-1", call_id)
