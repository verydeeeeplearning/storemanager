"""구두 위임 기록 도구: 모델은 선언만 하고 권한과 근거 확인은 서버가 한다 (PLAN71 R1-A)."""

import json
from dataclasses import dataclass, field
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from src.application.use_cases.operating_instructions import OperatingInstructions
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.operating_instruction import (
    SUPPORTED_DELEGATIONS,
    InstructionOutcome,
    OperatingInstructionDeclaration,
    OperatingInstructionReceipt,
    QuoteNotInSource,
)
from src.domain.errors import InvalidValue, PermissionDenied, ToolPolicyDenied
from src.domain.services.manager_workload_catalog import (
    MANAGER_AGENT_DELEGATION_TOOL_NAMES,
    MANAGER_AGENT_TOOL_NAMES,
)
from src.domain.services.safe_model_data import (
    contains_person_name_field,
    contains_sensitive_identity_data,
)
from src.domain.services.task_auto_assignment import AUTO_ASSIGN_ACTION
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.manager_tool_policy import (
    MANAGER_SERVICE_TOOLS,
    ManagerServiceToolMiddleware,
)
from src.infrastructure.agents.tools.manager_record_delegation import (
    build_manager_record_delegation_tool,
)
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message

NAME = "manager_record_delegation"
TENANT, ACTOR = str(uuid4()), str(uuid4())
ARGUMENTS = {
    "action": AUTO_ASSIGN_ACTION,
    "effect": "allow",
    "scope": "this_store",
    "source_quote": "직원 업무는 알아서 배정해",
}


def context(store_id="store-001"):
    return make_run_context(
        capability="mgr01",
        store_id=store_id,
        auth_type="platform_service_account",
        actor_role="platform_service_account",
        caller_actor_id="human-owner",
        authority_context={
            "manager_stage": "agent",
            "acting_for_actor_id": "human-owner",
            "acting_for_role": "owner",
        },
        allowed_tools={NAME: TOOL_SPECS[NAME].action_risk_tier.value},
    )


@dataclass
class FakeRecorder:
    """저장 계층 대신 호출을 기록하고 정해 둔 결과나 예외를 돌려준다."""

    receipt: OperatingInstructionReceipt | None = None
    error: Exception | None = None
    calls: list[tuple[OperatingInstructionDeclaration, str]] = field(default_factory=list)

    def record(self, ctx, access, *, declaration, tool_call_id):
        self.calls.append((declaration, tool_call_id))
        if self.error is not None:
            raise self.error
        assert self.receipt is not None
        return self.receipt


def applied(declaration_effect="allow", **changes):
    from src.domain.entities.operating_instruction import InstructionEffect, InstructionScope

    values = dict(
        instruction_id=str(uuid4()),
        outcome=InstructionOutcome.APPLIED,
        action=AUTO_ASSIGN_ACTION,
        effect=InstructionEffect(declaration_effect),
        scope=InstructionScope.THIS_STORE,
        label="직원 업무 담당자 자동 배정",
        policy_version=2,
        replayed=False,
    )
    values.update(changes)
    return OperatingInstructionReceipt(**values)


def tool_for(recorder, role="owner"):
    access = ConversationAccess(TENANT, ACTOR, frozenset({str(uuid4())}), role=role)
    service = OperatingInstructions(
        recorder, run_access=lambda _ctx: access, assert_current=lambda _ctx: None
    )
    return build_manager_record_delegation_tool(service, context=context())


def run_script(tool, calls, *, store="store-001"):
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
        {"messages": [{"role": "user", "content": "앞으로 직원 업무는 알아서 배정해"}]},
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
    assert NAME in MANAGER_AGENT_DELEGATION_TOOL_NAMES
    assert NAME in MANAGER_AGENT_TOOL_NAMES and NAME in MANAGER_SERVICE_TOOLS
    assert spec.external_effect.value == "none" and spec.allowed_capabilities == ("mgr01",)
    assert set(spec.arguments_schema["properties"]) == set(ARGUMENTS)
    assert set(spec.arguments_schema["required"]) == set(ARGUMENTS)


def test_model_schema_has_no_tenant_actor_store_message_or_role_field():
    schema = tool_for(FakeRecorder(receipt=applied())).tool_call_schema.model_json_schema()
    assert set(schema["properties"]) == set(ARGUMENTS)
    forbidden = {"tenant_id", "actor_id", "role", "store_id", "message_id", "policy_version"}
    assert not forbidden & set(schema["properties"])
    assert set(schema["properties"]["effect"]["enum"]) == {"allow", "revoke"}
    assert set(schema["properties"]["scope"]["enum"]) == {"this_store", "all_stores"}


def test_the_supported_actions_are_disclosed_to_the_model():
    """모델이 알 수 없는 어휘는 시도할 수도 없다(R-1 마진 근거 항목 이름에서 같은 일이 있었다)."""
    tool = tool_for(FakeRecorder(receipt=applied()))
    assert AUTO_ASSIGN_ACTION in tool.description
    assert (
        AUTO_ASSIGN_ACTION
        in tool.tool_call_schema.model_json_schema()["properties"]["action"]["description"]
    )


# ── 호출 ────────────────────────────────────────────────────────────────────────────


def test_a_scripted_agent_records_the_delegation_through_the_policy_gateway():
    recorder = FakeRecorder(receipt=applied())
    result, gateway = run_script(tool_for(recorder), [call()])
    payload = payload_of(result)
    assert payload["outcome"] == "applied" and payload["policy_version"] == 2
    assert payload["action"] == AUTO_ASSIGN_ACTION and payload["already_recorded"] is False
    declaration, call_id = recorder.calls[0]
    assert (declaration.action, declaration.source_quote) == (
        AUTO_ASSIGN_ACTION,
        ARGUMENTS["source_quote"],
    )
    assert call_id == "call-one"
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]


def test_the_payload_passes_the_model_transfer_identity_checks():
    result, _ = run_script(tool_for(FakeRecorder(receipt=applied())), [call()])
    payload = payload_of(result)
    assert not contains_person_name_field(payload)
    assert not contains_sensitive_identity_data(payload)


def test_an_unsupported_action_is_reported_as_not_applied_with_the_supported_list():
    receipt = applied(outcome=InstructionOutcome.UNSUPPORTED, label=None, policy_version=None)
    result, _ = run_script(
        tool_for(FakeRecorder(receipt=receipt)), [call({**ARGUMENTS, "action": "order_stock"})]
    )
    payload = payload_of(result)
    assert payload["outcome"] == "unsupported"
    assert payload["supported_actions"] == sorted(SUPPORTED_DELEGATIONS)
    assert AUTO_ASSIGN_ACTION in payload["supported_actions"]
    assert "policy_version" not in payload


def test_a_quote_the_owner_never_said_is_a_correctable_rejection_not_a_failed_run():
    """R-1에서 도구 예외가 run 전체를 실패시킨 것을 되풀이하지 않는다."""
    recorder = FakeRecorder(error=QuoteNotInSource("not in message"))
    result, _ = run_script(tool_for(recorder), [call()])
    payload = payload_of(result)
    assert payload["outcome"] == "rejected" and payload["reason"] == "source_quote_not_in_message"


def test_a_conflicting_instruction_in_one_message_is_a_structured_rejection():
    recorder = FakeRecorder(error=ManagerContractConflict("conflict"))
    result, _ = run_script(tool_for(recorder), [call()])
    assert payload_of(result)["reason"] == "conflicting_instruction"


@pytest.mark.parametrize("role", ["store_manager", "staff", "auditor"])
def test_a_role_that_cannot_delegate_is_refused_by_the_service(role):
    recorder = FakeRecorder(receipt=applied())
    with pytest.raises(PermissionDenied):
        run_script(tool_for(recorder, role=role), [call()])
    assert recorder.calls == []


def test_an_unrelated_invalid_value_still_fails_loudly():
    """인용 불일치가 아닌 잘못된 값은 거절 결과로 삼키지 않는다."""
    recorder = FakeRecorder(error=InvalidValue("no bound store"))
    with pytest.raises(InvalidValue):
        run_script(tool_for(recorder), [call()])


@pytest.mark.parametrize(
    "arguments",
    [
        {**ARGUMENTS, "effect": "delete"},
        {**ARGUMENTS, "scope": "everything"},
        {**ARGUMENTS, "source_quote": ""},
    ],
)
def test_malformed_declarations_never_reach_the_recorder(arguments):
    recorder = FakeRecorder(receipt=applied())
    result, _ = run_script(tool_for(recorder), [call(arguments)])
    assert recorder.calls == []
    tool_messages = [m for m in result["messages"] if getattr(m, "name", None) == NAME]
    assert tool_messages and tool_messages[0].status == "error"


def test_an_authority_field_in_the_arguments_is_denied_by_policy_with_its_code():
    """모델이 테넌트를 지정해도 정책 경계가 닫힌 사유 코드로 거부한다(R0 S1 경로 확인)."""
    recorder = FakeRecorder(receipt=applied())
    with pytest.raises(ToolPolicyDenied) as caught:
        run_script(tool_for(recorder), [call({**ARGUMENTS, "tenant_id": TENANT})])
    assert caught.value.reason_code == "reserved_authority_arguments"
    assert recorder.calls == []
