"""파생 업무 도구: 모델은 종류와 요약만 선언하고 위임과 한도는 서버가 정한다 (PLAN71 R2, RM-02)."""

import json
from dataclasses import dataclass, field
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from src.application.use_cases.manager_derived_tasks import ManagerDerivedTasks
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_derived_task import (
    DerivedTaskRefusal,
    DerivedTaskRequest,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied, ToolPolicyDenied
from src.domain.interfaces.ports.manager_derived_tasks import DerivedTaskResult
from src.domain.services.manager_workload_catalog import (
    MANAGER_AGENT_DERIVED_TASK_TOOL_NAMES,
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
from src.infrastructure.agents.tools.manager_open_task import build_manager_open_task_tool
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message

NAME = "manager_open_task"
TENANT = str(uuid4())
ARGUMENTS = {
    "feature_id": "F05",
    "work_summary": "원두 마진 점검",
    "completion_conditions": ["원가표 확인"],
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
            "manager_wakeup_kind": "morning_check",
            "acting_for_actor_id": "human-owner",
            "acting_for_role": "owner",
        },
        allowed_tools={NAME: TOOL_SPECS[NAME].action_risk_tier.value},
    )


@dataclass
class FakeRepository:
    """저장 계층 대신 호출을 기록하고 정해 둔 결과나 예외를 돌려준다."""

    result: DerivedTaskResult | None = None
    error: Exception | None = None
    calls: list[tuple[DerivedTaskRequest, str]] = field(default_factory=list)

    def open(self, ctx, request, tool_call_id):
        self.calls.append((request, tool_call_id))
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return self.result


def opened(**changes):
    values = dict(
        opened=True,
        task_id=str(uuid4()),
        child_case_id=str(uuid4()),
        run_id=str(uuid4()),
        feature_id="F05",
    )
    values.update(changes)
    return DerivedTaskResult(**values)


def tool_for(repository):
    service = ManagerDerivedTasks(repository, assert_current=lambda _ctx: None)
    return build_manager_open_task_tool(service, context=context())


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
        {"messages": [{"role": "user", "content": "아침 점검을 진행해 주세요"}]},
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
    assert NAME in MANAGER_AGENT_DERIVED_TASK_TOOL_NAMES
    assert NAME in MANAGER_AGENT_TOOL_NAMES and NAME in MANAGER_SERVICE_TOOLS
    assert spec.external_effect.value == "none" and spec.allowed_capabilities == ("mgr01",)
    assert set(spec.arguments_schema["properties"]) == {*ARGUMENTS, "inventory_demand_id"}
    assert set(spec.arguments_schema["required"]) == {"feature_id", "work_summary"}


def test_model_schema_has_no_tenant_actor_store_parent_or_delegation_field():
    schema = tool_for(FakeRepository(result=opened())).tool_call_schema.model_json_schema()
    assert set(schema["properties"]) == {*ARGUMENTS, "inventory_demand_id"}
    forbidden = {
        "tenant_id",
        "actor_id",
        "role",
        "store_id",
        "parent_case_id",
        "parent_run_id",
        "delegation_action",
        "delegation_policy_refs",
    }
    assert not forbidden & set(schema["properties"])
    assert set(schema["properties"]["feature_id"]["enum"]) == {"F03", "F05", "F06", "F07"}


# ── 호출 ────────────────────────────────────────────────────────────────────────────


def test_a_scripted_agent_opens_a_task_through_the_policy_gateway():
    repository = FakeRepository(result=opened())
    result, gateway = run_script(tool_for(repository), [call()])
    payload = payload_of(result)
    assert payload["outcome"] == "opened" and payload["already_opened"] is False
    assert payload["task_id"] == repository.result.task_id and payload["feature_id"] == "F05"
    request, call_id = repository.calls[0]
    assert (request.feature_id, request.work_summary) == ("F05", "원두 마진 점검")
    assert request.completion_conditions == ("원가표 확인",)
    assert call_id == "call-one"
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]


def test_a_resent_call_is_reported_as_already_opened():
    result, _ = run_script(tool_for(FakeRepository(result=opened(replayed=True))), [call()])
    assert payload_of(result)["already_opened"] is True


def test_the_conditions_may_be_omitted_or_null():
    for arguments in (
        {"feature_id": "F06", "work_summary": "지원사업 확인"},
        {"feature_id": "F06", "work_summary": "지원사업 확인", "completion_conditions": None},
    ):
        repository = FakeRepository(result=opened(feature_id="F06"))
        result, _ = run_script(tool_for(repository), [call(arguments)])
        assert payload_of(result)["outcome"] == "opened"
        assert repository.calls[0][0].completion_conditions == ()


def test_the_payload_passes_the_model_transfer_identity_checks():
    result, _ = run_script(tool_for(FakeRepository(result=opened())), [call()])
    payload = payload_of(result)
    assert not contains_person_name_field(payload)
    assert not contains_sensitive_identity_data(payload)


@pytest.mark.parametrize("refusal", list(DerivedTaskRefusal))
def test_every_refusal_is_a_structured_result_with_its_reason(refusal):
    """R-1에서 도구 예외가 run 전체를 실패시킨 것을 되풀이하지 않는다."""
    repository = FakeRepository(result=DerivedTaskResult(False, refusal))
    result, _ = run_script(tool_for(repository), [call()])
    payload = payload_of(result)
    assert payload["outcome"] == "not_opened" and payload["reason"] == refusal.value
    assert payload["message"] and "task_id" not in payload


@pytest.mark.parametrize(
    "refusal", [DerivedTaskRefusal.NOT_DELEGATED, DerivedTaskRefusal.PROHIBITED]
)
def test_a_refusal_that_a_retry_cannot_change_tells_the_model_not_to_repeat(refusal):
    repository = FakeRepository(result=DerivedTaskResult(False, refusal))
    result, _ = run_script(tool_for(repository), [call()])
    assert "반복" in payload_of(result)["message"]


def test_the_same_call_with_a_changed_request_is_a_correctable_rejection():
    repository = FakeRepository(error=ManagerContractConflict("changed"))
    result, _ = run_script(tool_for(repository), [call()])
    payload = payload_of(result)
    assert payload["outcome"] == "rejected" and payload["reason"] == "call_changed"


def test_duplicate_conditions_are_a_correctable_rejection_and_never_reach_the_repository():
    repository = FakeRepository(result=opened())
    arguments = {**ARGUMENTS, "completion_conditions": ["같은 조건", "같은 조건"]}
    result, _ = run_script(tool_for(repository), [call(arguments)])
    payload = payload_of(result)
    assert payload["outcome"] == "rejected" and payload["reason"] == "invalid_request"
    assert repository.calls == []


def test_a_permission_failure_still_fails_loudly():
    with pytest.raises(PermissionDenied):
        run_script(tool_for(FakeRepository(error=PermissionDenied("run is not current"))), [call()])


def test_an_unrelated_invalid_value_still_fails_loudly():
    with pytest.raises(InvalidValue):
        run_script(tool_for(FakeRepository(error=InvalidValue("no bound store"))), [call()])


@pytest.mark.parametrize(
    "arguments",
    [
        {**ARGUMENTS, "feature_id": "F99"},
        {**ARGUMENTS, "feature_id": "F01"},
        {**ARGUMENTS, "work_summary": ""},
        {**ARGUMENTS, "work_summary": "가" * 301},
        {**ARGUMENTS, "completion_conditions": ["조건"] * 9},
    ],
)
def test_malformed_declarations_never_reach_the_repository(arguments):
    repository = FakeRepository(result=opened())
    result, _ = run_script(tool_for(repository), [call(arguments)])
    assert repository.calls == []
    tool_messages = [m for m in result["messages"] if getattr(m, "name", None) == NAME]
    assert tool_messages and tool_messages[0].status == "error"


def test_an_authority_field_in_the_arguments_is_denied_by_policy_with_its_code():
    repository = FakeRepository(result=opened())
    with pytest.raises(ToolPolicyDenied) as caught:
        run_script(tool_for(repository), [call({**ARGUMENTS, "tenant_id": TENANT})])
    assert caught.value.reason_code == "reserved_authority_arguments"
    assert repository.calls == []
