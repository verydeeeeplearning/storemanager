"""계획 도구: 모델은 읽은 revision과 단계의 추가·취소만 선언하고 채택은 서버가 정한다 (RT-01)."""

import json
from dataclasses import dataclass, field
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from src.application.use_cases.manager_goal_plan import ManagerGoalPlans
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_derived_task import DerivedTaskRefusal, DerivedTaskRequest
from src.domain.entities.manager_plan_revision import PlanChange, PlanRefusal
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied, ToolPolicyDenied
from src.domain.interfaces.ports.manager_goal_plan import PlanResult, PlanSnapshot, PlanStepView
from src.domain.services.manager_workload_catalog import (
    MANAGER_AGENT_PLAN_TOOL_NAMES,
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
from src.infrastructure.agents.tools.manager_plan import (
    READ_TOOL_NAME as READ,
)
from src.infrastructure.agents.tools.manager_plan import (
    REVISE_TOOL_NAME as REVISE,
)
from src.infrastructure.agents.tools.manager_plan import (
    build_manager_read_plan_tool,
    build_manager_revise_plan_tool,
)
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message

GOAL = str(uuid4())
STEP_A, STEP_B = str(uuid4()), str(uuid4())


def context(name):
    return make_run_context(
        capability="mgr01",
        store_id="store-001",
        auth_type="platform_service_account",
        actor_role="platform_service_account",
        caller_actor_id="human-owner",
        authority_context={
            "manager_stage": "agent",
            "manager_wakeup_kind": "morning_check",
            "acting_for_actor_id": "human-owner",
            "acting_for_role": "owner",
        },
        allowed_tools={name: TOOL_SPECS[name].action_risk_tier.value},
    )


def view(step_id, summary="원두 마진 점검", generation=1):
    return PlanStepView(step_id, "F05", summary, generation, "d" * 64)


def snapshot(revision=1, *steps):
    return PlanSnapshot(GOAL, revision, steps or (view(STEP_A),))


@dataclass
class FakePlans:
    """저장 계층 대신 호출을 기록하고 정해 둔 결과나 예외를 돌려준다."""

    plan: PlanSnapshot = field(default_factory=snapshot)
    result: PlanResult | None = None
    error: Exception | None = None
    calls: list[tuple[PlanChange, int, str]] = field(default_factory=list)

    def read(self, ctx):
        return self.plan

    def adopt(self, ctx, change, *, expected_revision, adoption_key):
        self.calls.append((change, expected_revision, adoption_key))
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return self.result


def tool_for(builder, name, repository):
    service = ManagerGoalPlans(repository, assert_current=lambda _ctx: None)
    return builder(service, context=context(name))


def run_script(tool, name, calls):
    ctx = context(name)
    gateway = StaticToolPolicyGateway(audit_sink=InMemoryAuditSink())
    model = ScriptedChatModel(responses=[*calls, final_message("끝")], calls=[])
    graph = create_agent(
        model=model,
        tools=[tool],
        middleware=[ManagerServiceToolMiddleware(ctx=ctx, gateway=gateway)],
        context_schema=StoreOsContext,
    )
    result = graph.invoke(
        {"messages": [{"role": "user", "content": "계획을 정리해 주세요"}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    return result, gateway


def payload_of(result, name):
    return json.loads(
        next(m for m in result["messages"] if getattr(m, "name", None) == name).content
    )


def revise_call(arguments, call_id="call-one"):
    return tool_call_message(REVISE, arguments, call_id)


ADD = {
    "feature_id": "F05",
    "work_summary": "원두 마진 점검",
    "completion_conditions": ["원가표 확인"],
}


# ── 선언된 표면 ─────────────────────────────────────────────────────────────────────────


def test_both_tools_are_in_the_declared_set_and_have_internal_specs():
    for name in (READ, REVISE):
        spec = TOOL_SPECS[name]
        assert name in MANAGER_AGENT_PLAN_TOOL_NAMES and name in MANAGER_AGENT_TOOL_NAMES
        assert name in MANAGER_SERVICE_TOOLS
        assert spec.external_effect.value == "none" and spec.allowed_capabilities == ("mgr01",)


def test_the_schemas_have_no_goal_tenant_actor_store_or_delegation_field():
    forbidden = {"goal_id", "tenant_id", "actor_id", "role", "store_id", "delegation_action"}
    for builder, name in (
        (build_manager_read_plan_tool, READ),
        (build_manager_revise_plan_tool, REVISE),
    ):
        schema = tool_for(builder, name, FakePlans()).tool_call_schema.model_json_schema()
        assert not forbidden & set(schema["properties"])
    revise = tool_for(
        build_manager_revise_plan_tool, REVISE, FakePlans()
    ).tool_call_schema.model_json_schema()
    assert set(revise["properties"]) == {"expected_revision", "add", "cancel"}
    assert set(revise["required"]) == {"expected_revision"}


# ── 읽기 ────────────────────────────────────────────────────────────────────────────────


def test_a_scripted_agent_reads_the_current_plan():
    repository = FakePlans(plan=snapshot(3, view(STEP_A), view(STEP_B, "교체 업무", 2)))
    result, gateway = run_script(
        tool_for(build_manager_read_plan_tool, READ, repository),
        READ,
        [tool_call_message(READ, {}, "read-one")],
    )
    payload = payload_of(result, READ)
    assert payload["outcome"] == "plan" and payload["revision"] == 3
    assert [step["step_id"] for step in payload["steps"]] == [STEP_A, STEP_B]
    assert payload["steps"][1]["generation"] == 2
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]
    assert not contains_person_name_field(payload) and not contains_sensitive_identity_data(payload)


# ── 수정 ────────────────────────────────────────────────────────────────────────────────


def test_a_scripted_agent_adopts_a_change_with_the_expected_revision_and_call_identity():
    repository = FakePlans(result=PlanResult(True, snapshot(2, view(STEP_A), view(STEP_B, "추가"))))
    arguments = {"expected_revision": 1, "add": [ADD], "cancel": [STEP_A]}
    result, gateway = run_script(
        tool_for(build_manager_revise_plan_tool, REVISE, repository),
        REVISE,
        [revise_call(arguments)],
    )
    payload = payload_of(result, REVISE)
    assert payload["outcome"] == "adopted" and payload["revision"] == 2
    assert payload["already_adopted"] is False
    change, expected, key = repository.calls[0]
    assert expected == 1 and key == "call-one"
    assert change.cancel == (STEP_A,)
    assert change.add == (DerivedTaskRequest("F05", "원두 마진 점검", ("원가표 확인",)),)
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]


def test_a_resent_adoption_is_reported_as_already_adopted():
    repository = FakePlans(result=PlanResult(True, snapshot(2), replayed=True))
    result, _ = run_script(
        tool_for(build_manager_revise_plan_tool, REVISE, repository),
        REVISE,
        [revise_call({"expected_revision": 1, "add": [ADD]})],
    )
    assert payload_of(result, REVISE)["already_adopted"] is True


@pytest.mark.parametrize("refusal", list(PlanRefusal))
def test_every_plan_refusal_is_a_structured_result_with_the_current_plan(refusal):
    """늦게 온 수정은 예외로 run을 죽이지 않고, 지금 계획을 담아 차이만 다시 내게 한다."""
    repository = FakePlans(result=PlanResult(False, snapshot(5, view(STEP_B)), refusal))
    result, _ = run_script(
        tool_for(build_manager_revise_plan_tool, REVISE, repository),
        REVISE,
        [revise_call({"expected_revision": 1, "add": [ADD]})],
    )
    payload = payload_of(result, REVISE)
    assert payload["outcome"] == "not_adopted" and payload["reason"] == refusal.value
    assert payload["message"] and payload["revision"] == 5
    assert [step["step_id"] for step in payload["steps"]] == [STEP_B]


@pytest.mark.parametrize("refusal", list(DerivedTaskRefusal))
def test_a_refusal_to_open_a_step_names_its_reason_and_leaves_the_plan_unchanged(refusal):
    repository = FakePlans(
        result=PlanResult(False, snapshot(1), opening_refusal=refusal),
    )
    result, _ = run_script(
        tool_for(build_manager_revise_plan_tool, REVISE, repository),
        REVISE,
        [revise_call({"expected_revision": 1, "add": [ADD]})],
    )
    payload = payload_of(result, REVISE)
    assert payload["outcome"] == "not_adopted" and payload["reason"] == refusal.value
    assert payload["revision"] == 1


def test_the_same_call_with_a_changed_change_is_a_correctable_rejection():
    repository = FakePlans(error=ManagerContractConflict("changed"))
    result, _ = run_script(
        tool_for(build_manager_revise_plan_tool, REVISE, repository),
        REVISE,
        [revise_call({"expected_revision": 1, "add": [ADD]})],
    )
    payload = payload_of(result, REVISE)
    assert payload["outcome"] == "rejected" and payload["reason"] == "call_changed"


def test_duplicate_cancel_ids_are_a_correctable_rejection_and_never_reach_the_repository():
    repository = FakePlans(result=PlanResult(True, snapshot(2)))
    result, _ = run_script(
        tool_for(build_manager_revise_plan_tool, REVISE, repository),
        REVISE,
        [revise_call({"expected_revision": 1, "cancel": [STEP_A, STEP_A]})],
    )
    payload = payload_of(result, REVISE)
    assert payload["outcome"] == "rejected" and payload["reason"] == "invalid_request"
    assert repository.calls == []


def test_a_permission_failure_still_fails_loudly():
    repository = FakePlans(error=PermissionDenied("no goal"))
    with pytest.raises(PermissionDenied):
        run_script(
            tool_for(build_manager_revise_plan_tool, REVISE, repository),
            REVISE,
            [revise_call({"expected_revision": 1, "add": [ADD]})],
        )


def test_an_unrelated_invalid_value_still_fails_loudly():
    repository = FakePlans(error=InvalidValue("no bound store"))
    with pytest.raises(InvalidValue):
        run_script(
            tool_for(build_manager_revise_plan_tool, REVISE, repository),
            REVISE,
            [revise_call({"expected_revision": 1, "add": [ADD]})],
        )


@pytest.mark.parametrize(
    "arguments",
    [
        {"expected_revision": -1, "add": [ADD]},
        {"expected_revision": 1, "add": [ADD] * 4},
        {"expected_revision": 1, "add": [{**ADD, "feature_id": "F99"}]},
        {"expected_revision": 1, "add": [{**ADD, "work_summary": ""}]},
        {"expected_revision": 1, "cancel": [STEP_A] * 9},
    ],
)
def test_malformed_declarations_never_reach_the_repository(arguments):
    repository = FakePlans(result=PlanResult(True, snapshot(2)))
    result, _ = run_script(
        tool_for(build_manager_revise_plan_tool, REVISE, repository),
        REVISE,
        [revise_call(arguments)],
    )
    assert repository.calls == []
    tool_messages = [m for m in result["messages"] if getattr(m, "name", None) == REVISE]
    assert tool_messages and tool_messages[0].status == "error"


def test_an_authority_field_in_the_arguments_is_denied_by_policy():
    repository = FakePlans(result=PlanResult(True, snapshot(2)))
    with pytest.raises(ToolPolicyDenied) as caught:
        run_script(
            tool_for(build_manager_revise_plan_tool, REVISE, repository),
            REVISE,
            [revise_call({"expected_revision": 1, "add": [ADD], "tenant_id": str(uuid4())})],
        )
    assert caught.value.reason_code == "reserved_authority_arguments"
    assert repository.calls == []
