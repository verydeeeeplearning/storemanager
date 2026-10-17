# ruff: noqa: E501
"""매니저가 필요한 지점에서 새 질문을 구성해 Decision에 묻는 도구 (PLAN71 R2, DEC-11~18).

질문 이름, 후보, 등급은 호출마다 모델이 정하는 데이터이다. 개발자가 질문을 미리 등록하지 않는다. 모델은
판단 지점, 사용처, 출처가 붙은 근거, 가정, 질문을 낸다. 서버는 근거 발췌가 이번 run이 실제로 본 도구
결과나 점주 메시지에 있는지 대조하고, 후보 질문에 '어느 후보도 아님'을 더하고, 호출 상한과 기록을
관리한다.

이 도구의 결과는 참고 자료이다. 승인, 권한, 예산, 완료 판정을 바꾸지 못하고, 확률에 보정된 기준이
없으므로 모델은 결과로 업무를 확정하지 않고 자료를 더 모을지 정하는 데 쓴다. 이 도구가 돌려주는
문장에는 그 사실이 항상 들어 있다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from langchain.tools import ToolRuntime
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_decision_evaluations import (
    Evaluation,
    EvaluationStatus,
    ManagerDecisionEvaluations,
)
from src.domain.entities.manager_decision_request import (
    DESCRIPTION_MAX_LENGTH,
    EXCERPT_MAX_LENGTH,
    INSTRUCTIONS_MAX_LENGTH,
    MAX_ASSUMPTIONS,
    MAX_FACTS,
    MAX_OPTIONS,
    MAX_QUESTIONS,
    POINT_MAX_LENGTH,
    SOURCE_REF_MAX_LENGTH,
    AnswerState,
    DecisionFact,
    DecisionOptionSpec,
    DecisionQuestionSpec,
    DecisionRequestSpec,
    DecisionUse,
    QuestionResult,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id

TOOL_NAME = "manager_evaluate_decision"

ADVISORY = (
    "이 결과는 참고 자료입니다. 승인, 권한, 예산, 완료 판정을 바꾸지 않습니다. 확률에는 보정된 "
    "기준이 없으므로 업무를 확정하는 근거로 쓰지 않고, 자료를 더 모을지와 다음에 무엇을 살필지 "
    "정하는 데 씁니다."
)
_MESSAGES = {
    "unverified_facts": (
        "근거 발췌가 이번 실행에서 본 출처에서 확인되지 않아 호출하지 않았습니다. 근거는 조회 결과나 "
        "점주 메시지에서 그대로 옮긴 문장이어야 합니다."
    ),
    "run_limit": "이번 실행에서 부를 수 있는 판단 호출 횟수를 넘었습니다. 지금까지의 결과로 진행합니다.",
    "goal_day_limit": "오늘 이 목표에서 부를 수 있는 판단 호출 횟수를 넘었습니다. 내일 다시 시도합니다.",
    "attempts_exhausted": "같은 호출을 이미 두 번 시도했지만 응답이 없었습니다. 같은 요청을 반복하지 않습니다.",
    "decision_off": "판단 기능이 꺼져 있습니다. 같은 요청을 반복하지 않고 판단 없이 진행합니다.",
    "not_configured": "판단 기능이 설정되지 않았습니다. 같은 요청을 반복하지 않고 판단 없이 진행합니다.",
    "blocked": "정책이나 예산 때문에 호출하지 못했습니다. 같은 요청을 반복하지 않습니다.",
    "failed": "판단 서비스가 응답하지 못했습니다. 같은 요청을 반복하지 않고 판단 없이 진행합니다.",
    "invalid": "판단 서비스의 응답이 요청과 맞지 않았습니다. 같은 요청을 반복하지 않습니다.",
    "circuit_open": "판단 서비스가 연속으로 실패해 잠시 쉬고 있습니다. 같은 요청을 반복하지 않고 판단 없이 진행합니다.",
    "error": "판단 호출 중 오류가 났습니다. 같은 요청을 반복하지 않고 판단 없이 진행합니다.",
}
_DEFAULT_MESSAGE = "판단을 받지 못했습니다. 같은 요청을 반복하지 않고 판단 없이 진행합니다."


class FactArgument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_ref: str = Field(
        min_length=3,
        max_length=SOURCE_REF_MAX_LENGTH,
        description="발췌의 출처. 'tool:<도구 호출 ID>' 또는 'message:<점주 메시지 번호>'입니다.",
    )
    excerpt: str = Field(
        min_length=1,
        max_length=EXCERPT_MAX_LENGTH,
        description="그 출처에 실제로 있는 문장을 그대로 옮긴 발췌입니다.",
    )


class OptionArgument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=DESCRIPTION_MAX_LENGTH)


class QuestionArgument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=40, description="소문자 식별자입니다.")
    kind: Literal["predicate", "choice", "score"]
    instructions: str = Field(min_length=1, max_length=INSTRUCTIONS_MAX_LENGTH)
    options: list[OptionArgument] | None = Field(
        default=None,
        max_length=MAX_OPTIONS,
        description="choice는 후보, score는 낮은 등급부터 높은 등급 순서입니다. predicate는 비웁니다.",
    )


class ManagerEvaluateDecisionArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    decision_point: str = Field(min_length=1, max_length=POINT_MAX_LENGTH)
    use: Literal["next_step", "prioritize", "information_sufficiency", "draft_review"]
    facts: list[FactArgument] = Field(min_length=1, max_length=MAX_FACTS)
    questions: list[QuestionArgument] = Field(min_length=1, max_length=MAX_QUESTIONS)
    assumptions: list[str] | None = Field(default=None, max_length=MAX_ASSUMPTIONS)
    runtime: ToolRuntime[StoreOsContext]


def _body(outcome: str, **fields: object) -> str:
    return json.dumps({"outcome": outcome, **fields}, ensure_ascii=False)


def _text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, Sequence):
        return "\n".join(
            block if isinstance(block, str) else str(block.get("text", ""))
            for block in content
            if isinstance(block, str) or (isinstance(block, Mapping) and "text" in block)
        )
    return ""


def fact_sources(state: Any) -> dict[str, str]:
    """이번 run이 실제로 본 출처 글. 성공한 도구 결과와 점주 메시지만 근거가 될 수 있다."""
    messages = state.get("messages") if isinstance(state, Mapping) else None
    sources: dict[str, str] = {}
    human_index = 0
    for message in messages if isinstance(messages, list | tuple) else ():
        if isinstance(message, ToolMessage):
            if message.status != "error" and message.tool_call_id:
                sources[f"tool:{message.tool_call_id}"] = _text(message.content)
        elif isinstance(message, HumanMessage):
            human_index += 1
            sources[f"message:{human_index}"] = _text(message.content)
    return sources


def _result_fields(result: QuestionResult) -> dict[str, object]:
    fields: dict[str, object] = {
        "question": result.name,
        "kind": result.kind,
        "state": result.state.value,
    }
    if result.state is not AnswerState.ANSWERED:
        return fields
    if result.kind == "predicate":
        fields["probability"] = result.probability
    elif result.kind == "choice":
        fields["choice"] = result.choice
        fields["probabilities"] = {label: p for label, p in result.probabilities}
    else:
        fields["score"] = result.score
        fields["level_probabilities"] = {label: p for label, p in result.level_probabilities}
    return fields


def _evaluation_body(evaluation: Evaluation) -> str:
    if evaluation.status is EvaluationStatus.ANSWERED and evaluation.outcome is not None:
        return _body(
            "answered",
            advisory=ADVISORY,
            calibration="unverified",
            needs_more_information=evaluation.needs_more_information,
            already_answered=evaluation.replayed,
            results=[_result_fields(r) for r in evaluation.outcome.results],
        )
    if evaluation.status is EvaluationStatus.RECORDED:
        return _body(
            "recorded",
            message="기록만 했고 이 호출의 결과는 제공되지 않습니다. 이 판단 없이 진행합니다.",
        )
    reason = evaluation.reason or "error"
    fields: dict[str, object] = {
        "reason": reason,
        "message": _MESSAGES.get(reason, _DEFAULT_MESSAGE),
    }
    if evaluation.unverified:
        fields["unverified_sources"] = list(evaluation.unverified)
    return _body(
        "refused" if evaluation.status is EvaluationStatus.REFUSED else "unavailable", **fields
    )


def _spec(args: Mapping[str, Any]) -> DecisionRequestSpec:
    return DecisionRequestSpec(
        decision_point=args["decision_point"],
        use=DecisionUse(args["use"]),
        facts=tuple(DecisionFact(f["source_ref"], f["excerpt"]) for f in args["facts"]),
        assumptions=tuple(args.get("assumptions") or ()),
        questions=tuple(
            DecisionQuestionSpec(
                q["name"],
                q["kind"],
                q["instructions"],
                tuple(
                    DecisionOptionSpec(o["label"], o["description"]) for o in q.get("options") or ()
                ),
            )
            for q in args["questions"]
        ),
    )


def build_manager_evaluate_decision_tool(
    service: ManagerDecisionEvaluations, *, context: RunContext
) -> BaseTool:
    def manager_evaluate_decision(
        decision_point: str,
        use: str,
        facts: list[FactArgument],
        questions: list[QuestionArgument],
        runtime: ToolRuntime[StoreOsContext],
        assumptions: list[str] | None = None,
    ) -> str:
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("decision tool requires its injected runtime call identity")
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("decision runtime differs from the bound manager store")
        try:
            request = _spec(
                {
                    "decision_point": decision_point,
                    "use": use,
                    "facts": [f if isinstance(f, dict) else f.model_dump() for f in facts],
                    "assumptions": assumptions,
                    "questions": [q if isinstance(q, dict) else q.model_dump() for q in questions],
                }
            )
        except InvalidValue as exc:
            return _body("rejected", reason="invalid_request", message=str(exc))
        evaluation = service.evaluate(
            context,
            request,
            tool_call_id=call_id,
            fact_sources=fact_sources(runtime.state),
        )
        return _evaluation_body(evaluation)

    return StructuredTool.from_function(
        func=manager_evaluate_decision,
        name=TOOL_NAME,
        args_schema=ManagerEvaluateDecisionArguments,
        description="판단이 필요한 지점에서 새 질문을 구성해 빠른 판단 모델에 묻습니다. 판단 지점, 사용처, "
        "이번 실행에서 본 조회 결과나 점주 메시지의 발췌(출처 포함), 확인되지 않은 가정, 질문(predicate는 "
        "참일 확률, choice는 후보 중 선택, score는 등급 점수)을 냅니다. 후보 질문에는 '어느 후보도 "
        "아님'이 자동으로 더해집니다. "
        + ADVISORY
        + " 결과가 refused나 unavailable이면 같은 요청을 "
        "반복하지 않습니다.",
    )
