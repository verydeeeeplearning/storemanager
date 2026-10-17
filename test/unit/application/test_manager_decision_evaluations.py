"""PLAN71 R2 (DEC-11~18): 매니저가 구성한 Decision 요청을 실행하는 흐름.

## 무엇을 확인하나

- 근거 발췌가 이번 run이 본 출처에 없으면 호출하지 않고 저장도 하지 않는다.
- `off`와 공급자 미설정은 호출 없이 쓸 수 없음을 돌려주고, `shadow`는 호출하고 기록하되
  결과를 보여 주지 않는다.
- 호출 전에 기록하고, 상한이 거절하면 호출하지 않는다. 같은 요청이 이미 쓸 수 없다고 끝났으면 다시
  부르지 않는다.
- 응답은 질문에 대조해 읽는다. 거절, 쓸 수 없는 답, '어느 후보도 아님'은 자료를 더 모으라는
  신호이다.
- 포트 실패는 사유 코드로 기록하고, 응답이 늦게 도착해 run이 현재가 아니면 결과를 쓰지 않는다.
- 재전송은 저장된 결과를 다시 쓰고 provider를 부르지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import pytest
from src.application.use_cases.manager_decision_evaluations import (
    PURPOSE,
    EvaluationStatus,
    ManagerDecisionEvaluations,
)
from src.domain.entities.manager_decision_request import (
    RESERVED_CHOICE,
    DecisionFact,
    DecisionOptionSpec,
    DecisionOutcome,
    DecisionQuestionSpec,
    DecisionRequestSpec,
    DecisionUse,
    decision_call_id,
)
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.manager_decision_calls import (
    BeganCall,
    DecisionCallRefusal,
    DecisionCallStatus,
    StoredDecisionCall,
)
from src.domain.interfaces.ports.runtime_decision import DecisionAnswer, DecisionMode

from test.builders import make_run_context
from test.support.runtime_decision import ScriptedDecisionPort

FACT = DecisionFact("tool:call-1", "토요일 오전 근무자 한 명이 결근 통보")
SOURCES = {"tool:call-1": "조회 결과: 토요일 오전 근무자 한 명이 결근 통보 접수"}


def spec(**changes):
    values = {
        "decision_point": "토요일 오전 결원을 어떻게 메울지",
        "use": DecisionUse.NEXT_STEP,
        "facts": (FACT,),
        "questions": (
            DecisionQuestionSpec("staff_needed", "predicate", "대체 인력이 필요한가"),
            DecisionQuestionSpec(
                "next_action",
                "choice",
                "무엇을 먼저 하나",
                (
                    DecisionOptionSpec("ask_part_timers", "단기 근무자 연락"),
                    DecisionOptionSpec("reduce_hours", "영업시간 단축"),
                ),
            ),
        ),
    }
    values.update(changes)
    return DecisionRequestSpec(**values)


GOOD_ANSWERS = (
    DecisionAnswer("staff_needed", probability=0.8),
    DecisionAnswer(
        "next_action",
        choice="ask_part_timers",
        probabilities=(("ask_part_timers", 0.7), ("reduce_hours", 0.2), (RESERVED_CHOICE, 0.1)),
    ),
)


@dataclass
class FakeCalls:
    """저장 계층 대역. 호출 순서와 기록을 남긴다."""

    refusal: DecisionCallRefusal | None = None
    existing: StoredDecisionCall | None = None
    repeat_of: StoredDecisionCall | None = None
    events: list[str] = field(default_factory=list)
    stored: StoredDecisionCall | None = None
    shown_args: list[bool] = field(default_factory=list)

    def begin(self, context, spec, call_id, *, shown):
        self.events.append("begin")
        self.shown_args.append(shown)
        if self.refusal is not None:
            return BeganCall(None, self.refusal)
        if self.repeat_of is not None:
            return BeganCall(self.repeat_of, repeat_of=self.repeat_of)
        if self.existing is not None:
            return BeganCall(self.existing, existing=True)
        self.stored = StoredDecisionCall(
            call_id, spec.digest, DecisionCallStatus.REQUESTED, 1, shown=shown
        )
        return BeganCall(self.stored)

    def complete(self, context, call_id, outcome):
        self.events.append("complete")
        assert self.stored is not None
        self.stored = replace(self.stored, status=DecisionCallStatus.ANSWERED, outcome=outcome)
        return self.stored

    def fail(self, context, call_id, reason):
        self.events.append(f"fail:{reason}")
        assert self.stored is not None
        self.stored = replace(self.stored, status=DecisionCallStatus.UNAVAILABLE, reason=reason)
        return self.stored


class CountingCurrent:
    """`assert_current` 대역. 지정한 번째 확인부터 run이 현재가 아니다."""

    def __init__(self, stale_from: int | None = None) -> None:
        self.calls, self._stale_from = 0, stale_from

    def __call__(self, context) -> None:
        self.calls += 1
        if self._stale_from is not None and self.calls >= self._stale_from:
            raise PermissionDenied("run is no longer current")


def context():
    return make_run_context(
        capability="mgr01",
        authority_context={"manager_stage": "agent", "manager_wakeup_kind": "morning_check"},
    )


def service(calls, port, *, mode=DecisionMode.ON, current=None):
    return ManagerDecisionEvaluations(
        calls,
        port=port,
        mode=mode,
        timeout_s=8.0,
        assert_current=current or CountingCurrent(),
    )


def run(svc, request=None, *, tool_call_id="tc-1", sources=None):
    return svc.evaluate(
        context(), request or spec(), tool_call_id=tool_call_id, fact_sources=sources or SOURCES
    )


# ── 근거 대조 ────────────────────────────────────────────────────────────────────


def test_a_fact_missing_from_its_source_is_refused_before_anything_is_written_or_sent():
    calls, port = FakeCalls(), ScriptedDecisionPort(GOOD_ANSWERS)
    outcome = run(service(calls, port), sources={"tool:call-1": "전혀 다른 조회 결과"})
    assert outcome.status is EvaluationStatus.REFUSED
    assert outcome.reason == "unverified_facts" and outcome.unverified == ("tool:call-1",)
    assert calls.events == [] and port.calls == []


# ── 켜는 방식 ────────────────────────────────────────────────────────────────────


def test_when_decision_is_off_nothing_is_written_or_sent():
    calls, port = FakeCalls(), ScriptedDecisionPort(GOOD_ANSWERS)
    outcome = run(service(calls, port, mode=DecisionMode.OFF))
    assert (outcome.status, outcome.reason) == (EvaluationStatus.UNAVAILABLE, "decision_off")
    assert calls.events == [] and port.calls == []


def test_without_a_provider_nothing_is_written_and_the_reason_says_so():
    calls = FakeCalls()
    outcome = run(service(calls, None))
    assert (outcome.status, outcome.reason) == (EvaluationStatus.UNAVAILABLE, "not_configured")
    assert calls.events == []


def test_shadow_mode_calls_and_records_but_shows_no_result():
    calls, port = FakeCalls(), ScriptedDecisionPort(GOOD_ANSWERS)
    outcome = run(service(calls, port, mode=DecisionMode.SHADOW))
    assert outcome.status is EvaluationStatus.RECORDED and outcome.outcome is None
    assert len(port.calls) == 1 and calls.events == ["begin", "complete"]
    assert calls.shown_args == [False]


def test_on_mode_shows_the_interpreted_result():
    calls, port = FakeCalls(), ScriptedDecisionPort(GOOD_ANSWERS)
    outcome = run(service(calls, port))
    assert outcome.status is EvaluationStatus.ANSWERED
    assert isinstance(outcome.outcome, DecisionOutcome) and not outcome.needs_more_information
    assert calls.shown_args == [True]


# ── 호출 모양 ────────────────────────────────────────────────────────────────────


def test_the_request_is_recorded_before_the_provider_is_called():
    order: list[str] = []
    calls = FakeCalls(events=order)

    def reply(_input, _questions):
        order.append("provider")
        return GOOD_ANSWERS

    run(service(calls, ScriptedDecisionPort(reply)))
    assert order == ["begin", "provider", "complete"]


def test_the_server_builds_the_input_the_purpose_and_the_stable_request_id():
    calls, port = FakeCalls(), ScriptedDecisionPort(GOOD_ANSWERS)
    request = spec(assumptions=("대체 인력이 있을 것이다",))
    run(service(calls, port), request)
    [sent] = port.calls
    assert sent.input == request.model_input()
    assert sent.purpose == PURPOSE == "manager_intake"
    ctx = context()
    assert sent.request_id == "dyn:" + decision_call_id(
        ctx.identity.tenant_id, ctx.identity.run_id, "tc-1"
    )
    assert sent.timeout_s == 8.0


def test_every_choice_question_carries_the_server_added_none_of_the_above_choice():
    port = ScriptedDecisionPort(GOOD_ANSWERS)
    run(service(FakeCalls(), port))
    [sent] = port.calls
    predicate, choice = sent.questions
    assert predicate.kind == "predicate" and predicate.choices == ()
    assert [c.value for c in choice.choices] == ["ask_part_timers", "reduce_hours", RESERVED_CHOICE]


def test_a_score_question_is_sent_with_its_levels_in_the_given_order():
    request = spec(
        questions=(
            DecisionQuestionSpec(
                "urgency",
                "score",
                "얼마나 급한가",
                (DecisionOptionSpec("낮음", "여유"), DecisionOptionSpec("높음", "오늘")),
            ),
        )
    )
    port = ScriptedDecisionPort(
        (DecisionAnswer("urgency", score=1.0, level_probabilities=(("높음", 1.0),)),)
    )
    outcome = run(service(FakeCalls(), port), request)
    [sent] = port.calls
    assert [(level.label, level.description) for level in sent.questions[0].levels] == [
        ("낮음", "여유"),
        ("높음", "오늘"),
    ]
    assert outcome.outcome.results[0].score == 1.0


# ── 상한과 반복 ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("refusal", list(DecisionCallRefusal))
def test_a_limit_refusal_stops_before_the_provider_is_called(refusal):
    calls, port = FakeCalls(refusal=refusal), ScriptedDecisionPort(GOOD_ANSWERS)
    outcome = run(service(calls, port))
    assert (outcome.status, outcome.reason) == (EvaluationStatus.REFUSED, refusal.value)
    assert port.calls == [] and calls.events == ["begin"]


def test_a_request_that_already_ended_unavailable_in_this_run_is_not_sent_again():
    earlier = StoredDecisionCall("c", "d" * 64, DecisionCallStatus.UNAVAILABLE, 1, reason="failed")
    calls, port = FakeCalls(repeat_of=earlier), ScriptedDecisionPort(GOOD_ANSWERS)
    outcome = run(service(calls, port))
    assert outcome.status is EvaluationStatus.UNAVAILABLE and outcome.reason == "failed"
    assert outcome.replayed and port.calls == []


# ── 응답을 읽는 규칙 ─────────────────────────────────────────────────────────────


def test_a_refusal_and_an_unusable_answer_ask_for_more_information_without_failing():
    answers = (
        DecisionAnswer("staff_needed", refusal="refusal"),
        DecisionAnswer("next_action", choice="invented", probabilities=(("invented", 1.0),)),
    )
    outcome = run(service(FakeCalls(), ScriptedDecisionPort(answers)))
    assert outcome.status is EvaluationStatus.ANSWERED
    assert outcome.needs_more_information


def test_choosing_none_of_the_above_asks_for_more_information():
    answers = (
        DecisionAnswer("staff_needed", probability=0.4),
        DecisionAnswer(
            "next_action", choice=RESERVED_CHOICE, probabilities=((RESERVED_CHOICE, 0.7),)
        ),
    )
    outcome = run(service(FakeCalls(), ScriptedDecisionPort(answers)))
    assert outcome.needs_more_information


# ── 실패와 늦은 응답 ─────────────────────────────────────────────────────────────


class StatusError(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (StatusError("blocked"), "blocked"),
        (StatusError("circuit_open"), "circuit_open"),
        (StatusError("failed"), "failed"),
        (StatusError("something_new"), "error"),
        (TimeoutError(), "error"),
    ],
)
def test_a_port_failure_is_recorded_by_its_code_and_never_leaks_its_message(error, reason):
    calls = FakeCalls()
    outcome = run(service(calls, ScriptedDecisionPort(error)))
    assert (outcome.status, outcome.reason) == (EvaluationStatus.UNAVAILABLE, reason)
    assert calls.events == ["begin", f"fail:{reason}"]


def test_an_answer_that_arrives_after_the_run_stopped_being_current_is_not_stored_as_a_result():
    calls = FakeCalls()
    svc = service(calls, ScriptedDecisionPort(GOOD_ANSWERS), current=CountingCurrent(stale_from=2))
    with pytest.raises(PermissionDenied):
        run(svc)
    assert calls.events == ["begin", "fail:run_not_current"]


# ── 재전송과 재개 ─────────────────────────────────────────────────────────────────


def test_a_resent_call_returns_the_stored_result_without_calling_the_provider():
    stored = StoredDecisionCall(
        "c",
        "d" * 64,
        DecisionCallStatus.ANSWERED,
        1,
        outcome=DecisionOutcome(()),
    )
    calls, port = FakeCalls(existing=stored), ScriptedDecisionPort(GOOD_ANSWERS)
    outcome = run(service(calls, port))
    assert outcome.status is EvaluationStatus.ANSWERED and outcome.replayed
    assert port.calls == [] and calls.events == ["begin"]


def test_a_resent_shadow_call_still_shows_nothing():
    stored = StoredDecisionCall(
        "c", "d" * 64, DecisionCallStatus.ANSWERED, 1, outcome=DecisionOutcome(()), shown=False
    )
    outcome = run(service(FakeCalls(existing=stored), ScriptedDecisionPort(GOOD_ANSWERS)))
    assert outcome.status is EvaluationStatus.RECORDED and outcome.outcome is None


def test_a_call_that_was_requested_but_never_answered_is_asked_again_with_the_same_id():
    requested = StoredDecisionCall("c", "d" * 64, DecisionCallStatus.REQUESTED, 2)
    calls = FakeCalls(existing=requested)
    calls.stored = requested
    port = ScriptedDecisionPort(GOOD_ANSWERS)
    outcome = run(service(calls, port))
    assert outcome.status is EvaluationStatus.ANSWERED
    assert len(port.calls) == 1 and calls.events == ["begin", "complete"]
    ctx = context()
    assert port.calls[0].request_id == "dyn:" + decision_call_id(
        ctx.identity.tenant_id, ctx.identity.run_id, "tc-1"
    )


def test_a_resent_unavailable_result_is_returned_with_its_reason():
    stored = StoredDecisionCall("c", "d" * 64, DecisionCallStatus.UNAVAILABLE, 1, reason="blocked")
    outcome = run(service(FakeCalls(existing=stored), ScriptedDecisionPort(GOOD_ANSWERS)))
    assert (outcome.status, outcome.reason, outcome.replayed) == (
        EvaluationStatus.UNAVAILABLE,
        "blocked",
        True,
    )
