"""매니저가 runtime에 구성한 Decision 요청을 실행하는 흐름 (PLAN71 R2, DEC-11~18).

질문, 후보, 근거는 요청 데이터로 받는다. 이 흐름이 서버 쪽에서 하는 일은 다섯 가지이다.

1. 근거 발췌가 이번 run이 실제로 본 출처에 있는지 대조한다. 출처에 없는 근거가 하나라도 있으면
   호출하지 않는다.
2. 호출 전에 요청을 기록하고 run과 목표의 호출 상한을 확인한다. 같은 요청이 이미 쓸 수 없다고
   끝났으면 다시 부르지 않는다.
3. 켜기 방식(`DecisionMode`)을 따른다. `off`와 공급자 미설정은 호출 없이 쓸 수 없음을 돌려주고,
   `shadow`는 호출하고 기록하되 결과를 매니저에게 보여 주지 않는다.
4. 응답을 질문에 대조해 읽는다. 쓸 수 없는 답, 거절, '어느 후보도 아님'은 자료를 더 모으라는 신호로
   돌려준다. 사람 승인으로 보내지 않는다.
5. 응답이 늦게 도착해 run이 더 이상 현재가 아니면 결과를 쓰지 않고 중단한다.

이 결과는 참고 자료이다. 승인, 권한, 예산, 완료 판정에 쓰이지 않는다. 그래서 이 모듈은 임계값을
갖지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from src.domain.entities.manager_decision_request import (
    RESERVED_CHOICE,
    RESERVED_DESCRIPTION,
    DecisionOutcome,
    DecisionRequestSpec,
    decision_call_id,
    interpret_answers,
    unverified_facts,
)
from src.domain.interfaces.ports import RunContext
from src.domain.interfaces.ports.manager_decision_calls import (
    DecisionCallStatus,
    ManagerDecisionCallPort,
    StoredDecisionCall,
)
from src.domain.interfaces.ports.runtime_decision import (
    DecisionChoice,
    DecisionLevel,
    DecisionMode,
    DecisionQuestion,
    RuntimeDecisionPort,
)

PURPOSE: Final = "manager_intake"
_KNOWN_FAILURES = frozenset({"blocked", "failed", "invalid", "circuit_open", "error"})


class EvaluationStatus(StrEnum):
    ANSWERED = "answered"
    RECORDED = "recorded"
    """그림자 모드. 호출하고 기록했지만 결과를 매니저에게 보여 주지 않는다."""
    UNAVAILABLE = "unavailable"
    REFUSED = "refused"


@dataclass(frozen=True, slots=True)
class Evaluation:
    status: EvaluationStatus
    outcome: DecisionOutcome | None = None
    reason: str | None = None
    unverified: tuple[str, ...] = ()
    replayed: bool = False

    @property
    def needs_more_information(self) -> bool:
        return self.outcome is not None and self.outcome.needs_more_information


def _questions(spec: DecisionRequestSpec) -> tuple[DecisionQuestion, ...]:
    questions: list[DecisionQuestion] = []
    for question in spec.questions:
        if question.kind == "predicate":
            questions.append(DecisionQuestion("predicate", question.name, question.instructions))
        elif question.kind == "choice":
            choices = tuple(DecisionChoice(o.label, o.description) for o in question.options)
            reserved = DecisionChoice(RESERVED_CHOICE, RESERVED_DESCRIPTION)
            questions.append(
                DecisionQuestion(
                    "choice", question.name, question.instructions, (*choices, reserved)
                )
            )
        else:
            levels = tuple(DecisionLevel(o.label, o.description) for o in question.options)
            questions.append(
                DecisionQuestion("score", question.name, question.instructions, levels=levels)
            )
    return tuple(questions)


def _failure_code(error: Exception) -> str:
    status = getattr(error, "status", None)
    return status if isinstance(status, str) and status in _KNOWN_FAILURES else "error"


class ManagerDecisionEvaluations:
    def __init__(
        self,
        calls: ManagerDecisionCallPort,
        *,
        port: RuntimeDecisionPort | None,
        mode: DecisionMode,
        timeout_s: float,
        assert_current: Callable[[RunContext], None],
    ) -> None:
        self._calls, self._port, self._mode = calls, port, mode
        self._timeout_s, self._assert_current = timeout_s, assert_current

    def evaluate(
        self,
        context: RunContext,
        spec: DecisionRequestSpec,
        *,
        tool_call_id: str,
        fact_sources: Mapping[str, str],
    ) -> Evaluation:
        self._assert_current(context)
        call_id = decision_call_id(
            context.identity.tenant_id, context.identity.run_id, tool_call_id
        )
        missing = unverified_facts(spec, fact_sources)
        if missing:
            return Evaluation(
                EvaluationStatus.REFUSED, reason="unverified_facts", unverified=missing
            )
        if self._mode is DecisionMode.OFF:
            return Evaluation(EvaluationStatus.UNAVAILABLE, reason="decision_off")
        if self._port is None:
            return Evaluation(EvaluationStatus.UNAVAILABLE, reason="not_configured")
        shown = self._mode is DecisionMode.ON
        began = self._calls.begin(context, spec, call_id, shown=shown)
        if began.refusal is not None:
            return Evaluation(EvaluationStatus.REFUSED, reason=began.refusal.value)
        if began.repeat_of is not None:
            return Evaluation(
                EvaluationStatus.UNAVAILABLE, reason=began.repeat_of.reason, replayed=True
            )
        stored = began.call
        if stored is None:
            raise RuntimeError("a call that was not refused has its record")
        if began.existing and stored.status is not DecisionCallStatus.REQUESTED:
            return self._from_stored(stored, replayed=True)
        return self._ask(context, spec, call_id)

    def _ask(self, context: RunContext, spec: DecisionRequestSpec, call_id: str) -> Evaluation:
        port = self._port
        if port is None:
            raise RuntimeError("asking requires a decision port")
        try:
            answers = port.decide(
                input=spec.model_input(),
                questions=_questions(spec),
                purpose=PURPOSE,
                request_id=f"dyn:{call_id}",
                timeout_s=self._timeout_s,
            )
        except Exception as error:  # noqa: BLE001 - 어떤 실패든 쓸 수 없음으로 기록한다.
            reason = _failure_code(error)
            self._calls.fail(context, call_id, reason)
            return Evaluation(EvaluationStatus.UNAVAILABLE, reason=reason)
        try:
            self._assert_current(context)
        except Exception:
            self._calls.fail(context, call_id, "run_not_current")
            raise
        stored = self._calls.complete(context, call_id, interpret_answers(spec, answers))
        return self._from_stored(stored, replayed=False)

    @staticmethod
    def _from_stored(stored: StoredDecisionCall, *, replayed: bool) -> Evaluation:
        if stored.status is DecisionCallStatus.UNAVAILABLE:
            return Evaluation(EvaluationStatus.UNAVAILABLE, reason=stored.reason, replayed=replayed)
        if not stored.shown:
            return Evaluation(EvaluationStatus.RECORDED, replayed=replayed)
        return Evaluation(EvaluationStatus.ANSWERED, outcome=stored.outcome, replayed=replayed)
