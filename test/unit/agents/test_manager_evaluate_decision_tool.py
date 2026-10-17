"""동적 Decision 도구: 모델은 질문과 근거를 내고, 근거 대조와 상한과 기록은 서버가 한다 (PLAN71 R2).

## 무엇을 확인하나

- 도구는 선언된 서비스 도구 집합에 있고, 모델 스키마에 매장, 점주, 권한 필드가 없다.
- 근거 발췌는 이번 run이 실제로 본 도구 결과나 점주 메시지에 있어야 한다.
- 모든 결과 문장에 '참고 자료이며 권한, 예산, 완료 판정을 바꾸지 않는다'는 안내가 들어 있다.
- 실패, 거절, 상한 초과는 구조화된 결과이고, 같은 요청을 반복하지 말라는 안내가 붙는다.
"""

import json
from dataclasses import dataclass, field, replace

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from src.application.use_cases.manager_decision_evaluations import ManagerDecisionEvaluations
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_decision_request import RESERVED_CHOICE, DecisionOutcome
from src.domain.errors import PermissionDenied, ToolPolicyDenied
from src.domain.interfaces.ports.manager_decision_calls import (
    BeganCall,
    DecisionCallRefusal,
    DecisionCallStatus,
    StoredDecisionCall,
)
from src.domain.interfaces.ports.runtime_decision import DecisionAnswer, DecisionMode
from src.domain.services.manager_workload_catalog import (
    MANAGER_AGENT_DECISION_TOOL_NAMES,
    MANAGER_AGENT_TOOL_NAMES,
)
from src.domain.services.safe_model_data import (
    contains_person_name_field,
    contains_sensitive_identity_data,
)
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.manager_tool_policy import (
    MANAGER_SERVICE_TOOLS,
    ManagerServiceToolMiddleware,
)
from src.infrastructure.agents.tools.manager_evaluate_decision import (
    ADVISORY,
    build_manager_evaluate_decision_tool,
    fact_sources,
)
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message
from test.support.runtime_decision import ScriptedDecisionPort

NAME = "manager_evaluate_decision"
OWNER_TEXT = "토요일 오전 근무자 한 명이 결근한다고 연락이 왔습니다"
ARGUMENTS = {
    "decision_point": "토요일 오전 결원을 어떻게 메울지",
    "use": "next_step",
    "facts": [{"source_ref": "message:1", "excerpt": "토요일 오전 근무자 한 명이 결근한다고"}],
    "questions": [
        {"name": "staff_needed", "kind": "predicate", "instructions": "대체 인력이 필요한가"},
        {
            "name": "next_action",
            "kind": "choice",
            "instructions": "무엇을 먼저 하나",
            "options": [
                {"label": "ask_part_timers", "description": "단기 근무자에게 연락"},
                {"label": "reduce_hours", "description": "영업시간 단축"},
            ],
        },
    ],
}
GOOD_ANSWERS = (
    DecisionAnswer("staff_needed", probability=0.8),
    DecisionAnswer(
        "next_action",
        choice="ask_part_timers",
        probabilities=(("ask_part_timers", 0.7), ("reduce_hours", 0.2), (RESERVED_CHOICE, 0.1)),
    ),
)


def context(store_id="store-001"):
    return make_run_context(
        capability="mgr01",
        store_id=store_id,
        auth_type="platform_service_account",
        actor_role="platform_service_account",
        caller_actor_id="human-owner",
        authority_context={
            "manager_stage": "agent",
            "manager_wakeup_kind": "morning_check",
            "acting_for_actor_id": "human-owner",
            "acting_for_role": "owner",
        },
        allowed_tools={NAME: TOOL_SPECS[NAME].action_risk_tier.value},
    )


@dataclass
class FakeCalls:
    refusal: DecisionCallRefusal | None = None
    stored: StoredDecisionCall | None = None
    began: list[str] = field(default_factory=list)

    def begin(self, ctx, spec, call_id, *, shown):
        self.began.append(call_id)
        if self.refusal is not None:
            return BeganCall(None, self.refusal)
        self.stored = StoredDecisionCall(
            call_id, spec.digest, DecisionCallStatus.REQUESTED, 1, shown=shown
        )
        return BeganCall(self.stored)

    def complete(self, ctx, call_id, outcome):
        self.stored = replace(self.stored, status=DecisionCallStatus.ANSWERED, outcome=outcome)
        return self.stored

    def fail(self, ctx, call_id, reason):
        self.stored = replace(self.stored, status=DecisionCallStatus.UNAVAILABLE, reason=reason)
        return self.stored


def tool_for(calls=None, port=None, *, mode=DecisionMode.ON):
    service = ManagerDecisionEvaluations(
        calls or FakeCalls(),
        port=port if port is not None else ScriptedDecisionPort(GOOD_ANSWERS),
        mode=mode,
        timeout_s=8.0,
        assert_current=lambda _ctx: None,
    )
    return build_manager_evaluate_decision_tool(service, context=context())


def run_script(tool, calls, *, store="store-001", user_text=OWNER_TEXT):
    ctx = context()
    gateway = StaticToolPolicyGateway(audit_sink=InMemoryAuditSink())
    model = ScriptedChatModel(responses=[*calls, final_message("끝")], calls=[])
    graph = create_agent(
        model=model,
        tools=[tool],
        middleware=[ManagerServiceToolMiddleware(ctx=ctx, gateway=gateway)],
        context_schema=StoreOsContext,
    )
    result = graph.invoke(
        {"messages": [{"role": "user", "content": user_text}]},
        context=StoreOsContext(StoreId(store)),
    )
    return result, gateway


def payload_of(result):
    return json.loads(
        next(m for m in result["messages"] if getattr(m, "name", None) == NAME).content
    )


def call(arguments=None, call_id="call-one"):
    return tool_call_message(NAME, arguments or ARGUMENTS, call_id)


# ── 선언된 표면 ─────────────────────────────────────────────────────────────────────


def test_the_tool_is_part_of_the_declared_service_set_and_has_an_internal_spec():
    spec = TOOL_SPECS[NAME]
    assert NAME in MANAGER_AGENT_DECISION_TOOL_NAMES and NAME in MANAGER_AGENT_TOOL_NAMES
    assert NAME in MANAGER_SERVICE_TOOLS
    assert spec.external_effect.value == "none" and spec.allowed_capabilities == ("mgr01",)
    assert set(spec.arguments_schema["required"]) == {
        "decision_point",
        "use",
        "facts",
        "questions",
    }


def test_the_model_schema_has_no_tenant_actor_store_or_threshold_field():
    schema = tool_for().tool_call_schema.model_json_schema()
    assert set(schema["properties"]) == {
        "decision_point",
        "use",
        "facts",
        "questions",
        "assumptions",
    }
    forbidden = {"tenant_id", "actor_id", "role", "store_id", "threshold", "accept_min", "action"}
    assert not forbidden & set(schema["properties"])
    assert set(schema["properties"]["use"]["enum"]) == {
        "next_step",
        "prioritize",
        "information_sufficiency",
        "draft_review",
    }


def test_the_use_list_has_no_authority_approval_or_completion_choice():
    uses = set(tool_for().tool_call_schema.model_json_schema()["properties"]["use"]["enum"])
    assert not {"approve", "execute", "authorize", "complete", "budget"} & uses


# ── 호출 ────────────────────────────────────────────────────────────────────────────


def test_a_scripted_agent_gets_an_advisory_answer_when_its_facts_are_in_the_owner_message():
    result, gateway = run_script(tool_for(), [call()])
    payload = payload_of(result)
    assert payload["outcome"] == "answered"
    assert payload["advisory"] == ADVISORY and payload["calibration"] == "unverified"
    assert payload["needs_more_information"] is False
    predicate, choice = payload["results"]
    assert predicate["probability"] == 0.8 and choice["choice"] == "ask_part_timers"
    assert choice["probabilities"][RESERVED_CHOICE] == 0.1
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]


def test_the_advisory_sentence_says_the_result_changes_no_authority_budget_or_completion():
    assert "승인, 권한, 예산, 완료 판정을 바꾸지 않습니다" in ADVISORY
    description = tool_for().description
    assert "승인, 권한, 예산, 완료 판정을 바꾸지 않습니다" in description


def test_a_fact_that_is_not_in_the_owner_message_is_refused_and_nothing_is_called():
    calls, port = FakeCalls(), ScriptedDecisionPort(GOOD_ANSWERS)
    arguments = {
        **ARGUMENTS,
        "facts": [{"source_ref": "message:1", "excerpt": "다른 매장의 마진 기준표가 바뀌었습니다"}],
    }
    result, _ = run_script(tool_for(calls, port), [call(arguments)])
    payload = payload_of(result)
    assert payload["outcome"] == "refused" and payload["reason"] == "unverified_facts"
    assert payload["unverified_sources"] == ["message:1"]
    assert port.calls == [] and calls.began == []


def test_a_fact_that_names_a_source_the_run_never_saw_is_refused():
    arguments = {
        **ARGUMENTS,
        "facts": [
            {"source_ref": "tool:never-called", "excerpt": "토요일 오전 근무자 한 명이 결근한다고"}
        ],
    }
    result, _ = run_script(tool_for(), [call(arguments)])
    assert payload_of(result)["reason"] == "unverified_facts"


def test_a_choice_question_without_enough_options_is_a_correctable_rejection():
    arguments = json.loads(json.dumps(ARGUMENTS))
    arguments["questions"][1]["options"] = [{"label": "only", "description": "하나뿐"}]
    calls = FakeCalls()
    result, _ = run_script(tool_for(calls), [call(arguments)])
    payload = payload_of(result)
    assert payload["outcome"] == "rejected" and payload["reason"] == "invalid_request"
    assert calls.began == []


def test_the_none_of_the_above_value_cannot_be_declared_by_the_model():
    arguments = json.loads(json.dumps(ARGUMENTS))
    arguments["questions"][1]["options"].append(
        {"label": RESERVED_CHOICE, "description": "직접 만든 같은 값"}
    )
    result, _ = run_script(tool_for(), [call(arguments)])
    assert payload_of(result)["reason"] == "invalid_request"


def test_null_optional_arguments_are_treated_as_omitted():
    arguments = {**ARGUMENTS, "assumptions": None}
    arguments["questions"] = [
        {
            "name": "staff_needed",
            "kind": "predicate",
            "instructions": "대체 인력이 필요한가",
            "options": None,
        }
    ]
    port = ScriptedDecisionPort((DecisionAnswer("staff_needed", probability=0.4),))
    result, _ = run_script(tool_for(port=port), [call(arguments)])
    assert payload_of(result)["outcome"] == "answered"


def test_the_payload_passes_the_model_transfer_identity_checks():
    result, _ = run_script(tool_for(), [call()])
    payload = payload_of(result)
    assert not contains_person_name_field(payload)
    assert not contains_sensitive_identity_data(payload)


# ── 보이지 않는 결과와 실패 ─────────────────────────────────────────────────────────


def test_shadow_mode_tells_the_model_nothing_about_the_answer():
    result, _ = run_script(tool_for(mode=DecisionMode.SHADOW), [call()])
    payload = payload_of(result)
    assert payload["outcome"] == "recorded"
    assert "results" not in payload and "probability" not in json.dumps(payload)
    assert "판단 없이 진행" in payload["message"]


@pytest.mark.parametrize("refusal", list(DecisionCallRefusal))
def test_a_limit_is_a_structured_refusal_with_a_sentence(refusal):
    result, _ = run_script(tool_for(FakeCalls(refusal=refusal)), [call()])
    payload = payload_of(result)
    assert payload["outcome"] == "refused" and payload["reason"] == refusal.value
    assert payload["message"] and "results" not in payload


@pytest.mark.parametrize("status", ["blocked", "failed", "invalid", "circuit_open", "error"])
def test_a_provider_failure_tells_the_model_not_to_repeat_the_request(status):
    class Failure(Exception):
        pass

    error = Failure(status)
    error.status = status
    result, _ = run_script(tool_for(port=ScriptedDecisionPort(error)), [call()])
    payload = payload_of(result)
    assert payload["outcome"] == "unavailable" and payload["reason"] == status
    assert "반복하지 않" in payload["message"]


def test_an_unanswerable_question_asks_the_model_to_gather_more_information():
    answers = (
        DecisionAnswer("staff_needed", refusal="refusal"),
        DecisionAnswer("next_action", choice="invented", probabilities=(("invented", 1.0),)),
    )
    result, _ = run_script(tool_for(port=ScriptedDecisionPort(answers)), [call()])
    payload = payload_of(result)
    assert payload["needs_more_information"] is True
    assert [r["state"] for r in payload["results"]] == ["refused", "unusable"]
    assert "probability" not in payload["results"][0] and "choice" not in payload["results"][1]


def test_a_run_that_is_no_longer_current_fails_loudly_instead_of_reporting_a_result():
    def stale(_ctx):
        raise PermissionDenied("run is no longer current")

    service = ManagerDecisionEvaluations(
        FakeCalls(),
        port=ScriptedDecisionPort(GOOD_ANSWERS),
        mode=DecisionMode.ON,
        timeout_s=8.0,
        assert_current=stale,
    )
    with pytest.raises(PermissionDenied):
        run_script(build_manager_evaluate_decision_tool(service, context=context()), [call()])


def test_an_authority_field_in_the_arguments_is_denied_by_policy():
    with pytest.raises(ToolPolicyDenied) as caught:
        run_script(tool_for(), [call({**ARGUMENTS, "tenant_id": "other"})])
    assert caught.value.reason_code == "reserved_authority_arguments"


def test_a_threshold_or_action_argument_does_not_exist():
    with pytest.raises(ToolPolicyDenied):
        run_script(tool_for(), [call({**ARGUMENTS, "accept_min": 0.5})])


# ── 출처 모으기 ─────────────────────────────────────────────────────────────────────


def test_only_successful_tool_results_and_owner_messages_become_sources():
    state = {
        "messages": [
            HumanMessage("첫 점주 메시지입니다"),
            AIMessage("", tool_calls=[{"name": "t", "args": {}, "id": "ok-1"}]),
            ToolMessage("조회 결과 본문", tool_call_id="ok-1", name="t"),
            ToolMessage("오류 본문", tool_call_id="bad-1", name="t", status="error"),
            HumanMessage("두 번째 점주 메시지입니다"),
        ]
    }
    assert fact_sources(state) == {
        "message:1": "첫 점주 메시지입니다",
        "tool:ok-1": "조회 결과 본문",
        "message:2": "두 번째 점주 메시지입니다",
    }


def test_text_blocks_are_joined_and_unknown_state_gives_no_sources():
    state = {"messages": [HumanMessage([{"type": "text", "text": "블록 문장"}, "문자열 조각"])]}
    assert fact_sources(state) == {"message:1": "블록 문장\n문자열 조각"}
    assert fact_sources(None) == {} and fact_sources({"messages": None}) == {}


def test_an_outcome_object_is_never_part_of_a_refusal_payload():
    result, _ = run_script(tool_for(FakeCalls(refusal=DecisionCallRefusal.RUN_LIMIT)), [call()])
    assert isinstance(DecisionOutcome(()), DecisionOutcome)
    assert "results" not in payload_of(result)
