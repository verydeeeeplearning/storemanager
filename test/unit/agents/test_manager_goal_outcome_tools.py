# ruff: noqa: E501
"""목표 성공 기준 도구: 모델은 점주의 말과 측정 서술만 선언하고 기준값 완화는 서버가 막는다 (PLAN71 R2, DEC-R03).

## 무엇을 확인하나

- 점주 도구는 점주 본인의 말에서 옮긴 문장, 주 지표와 방어 지표, 기간만 받는다. 보조 지표와 권한
  필드가 모델 스키마에 없다.
- 에이전트 도구는 측정 서술 수정과 보조 지표 추가만 받는다. 점주의 기준값, 방향, 기간, 목표 문장,
  지표 삭제를 선언할 방법이 없다.
- 모델이 고칠 수 있는 거절은 예외로 run을 죽이지 않고 이유를 담은 결과로 돌려준다. 권한 실패는
  그대로 run을 멈춘다.
"""

import json
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from langchain.tools import ToolRuntime
from src.application.use_cases.manager_goal_criteria import AgentGoalCriteria, OwnerGoalCriteria
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_goal_criteria import (
    CriterionOrigin,
    GoalCriteria,
    MetricDirection,
    MetricRole,
    ObservationWindow,
    OutcomeMetric,
    RevisionKind,
    RevisionRefusal,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.operating_instruction import QuoteNotInSource
from src.domain.errors import PermissionDenied, ToolPolicyDenied
from src.domain.interfaces.ports.manager_goal_criteria import CriteriaChange, GoalChoice
from src.domain.services.manager_workload_catalog import (
    MANAGER_AGENT_GOAL_REFINE_TOOL_NAMES,
    MANAGER_AGENT_GOAL_STATE_TOOL_NAMES,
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
from src.infrastructure.agents.tools.manager_refine_goal_outcome import (
    build_manager_refine_goal_outcome_tool,
)
from src.infrastructure.agents.tools.manager_set_goal_outcome import (
    build_manager_set_goal_outcome_tool,
)
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message

SET, REFINE = "manager_set_goal_outcome", "manager_refine_goal_outcome"
TENANT, ACTOR, GOAL = str(uuid4()), str(uuid4()), str(uuid4())
NOW = datetime(2026, 10, 15, 9, 0, tzinfo=UTC)
SET_ARGUMENTS = {
    "statement_quote": "품절을 줄이고 폐기는 늘리지 마",
    "metrics": [
        {
            "key": "stockout_days",
            "label": "품절 일수",
            "role": "primary",
            "direction": "decrease_from_baseline",
            "reference": "6",
            "definition": "재고 원장에서 재고 0이 하루 종일 이어진 날 수",
        },
        {
            "key": "waste_cost_krw",
            "label": "폐기 비용",
            "role": "guard",
            "direction": "not_increase_from_baseline",
            "reference": "120000",
            "definition": "폐기 기록의 원가 합계",
        },
    ],
    "window_start": "2026-10-01",
    "window_end": "2026-10-31",
}


def context(name, stage="agent"):
    return make_run_context(
        capability="mgr01",
        store_id="store-001",
        auth_type="platform_service_account",
        actor_role="platform_service_account",
        caller_actor_id="human-owner",
        authority_context={
            "manager_stage": stage,
            "manager_wakeup_kind": "scheduled",
            "acting_for_actor_id": "human-owner",
            "acting_for_role": "owner",
        },
        allowed_tools={name: TOOL_SPECS[name].action_risk_tier.value},
    )


def stockout(**changes):
    values = dict(
        key="stockout_days",
        label="품절 일수",
        role=MetricRole.PRIMARY,
        origin=CriterionOrigin.OWNER_STATED,
        direction=MetricDirection.DECREASE_FROM_BASELINE,
        reference=Decimal("6"),
        definition="재고 원장에서 재고 0이 하루 종일 이어진 날 수",
    )
    values.update(changes)
    return OutcomeMetric(**values)


def waste():
    return OutcomeMetric(
        "waste_cost_krw",
        "폐기 비용",
        MetricRole.GUARD,
        CriterionOrigin.OWNER_STATED,
        MetricDirection.NOT_INCREASE_FROM_BASELINE,
        Decimal("120000"),
        "폐기 기록의 원가 합계",
    )


def current(**changes):
    values = dict(
        goal_id=GOAL,
        version=1,
        statement="품절을 줄이고 폐기는 늘리지 마",
        metrics=(stockout(), waste()),
        window=ObservationWindow(date(2026, 10, 1), date(2026, 10, 31)),
        effective_from=NOW,
        supersedes_version=None,
        revision_kind=None,
        reason="점주가 처음 말한 목표입니다.",
    )
    values.update(changes)
    return GoalCriteria(**values)


@dataclass
class FakeCriteria:
    """저장 계층 대신 호출을 기록하고, 에이전트 개정은 현재 판에 실제로 적용해 보인다."""

    change: CriteriaChange | None = None
    error: Exception | None = None
    stored: GoalCriteria = field(default_factory=current)
    owner_calls: list[dict] = field(default_factory=list)
    agent_calls: list[dict] = field(default_factory=list)

    def set_by_owner(self, ctx, access, **kwargs):
        self.owner_calls.append(kwargs)
        if self.error is not None:
            raise self.error
        assert self.change is not None
        return self.change

    def refine_by_agent(self, ctx, *, kind, build, reason, tool_call_id):
        self.agent_calls.append({"kind": kind, "reason": reason, "tool_call_id": tool_call_id})
        if self.error is not None:
            raise self.error
        if self.change is not None:
            return self.change
        built = replace(
            build(self.stored),
            version=2,
            supersedes_version=1,
            revision_kind=kind,
            reason=reason,
        )
        return CriteriaChange(True, built)


def applied(**changes):
    return CriteriaChange(True, replace(current(), **changes))


def set_tool(repository, role="owner"):
    access = ConversationAccess(TENANT, ACTOR, frozenset({str(uuid4())}), role=role)
    service = OwnerGoalCriteria(
        repository, run_access=lambda _ctx: access, assert_current=lambda _ctx: None
    )
    return build_manager_set_goal_outcome_tool(service, context=context(SET))


def refine_tool(repository):
    service = AgentGoalCriteria(repository, assert_current=lambda _ctx: None)
    return build_manager_refine_goal_outcome_tool(service, context=context(REFINE))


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
        {"messages": [{"role": "user", "content": "목표 기준을 정리해 주세요"}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    return result, gateway


def payload_of(result, name):
    return json.loads(
        next(m for m in result["messages"] if getattr(m, "name", None) == name).content
    )


def set_call(arguments=None, call_id="call-one"):
    return tool_call_message(SET, arguments or SET_ARGUMENTS, call_id)


def refine_call(arguments, call_id="call-one"):
    return tool_call_message(REFINE, arguments, call_id)


# ── 선언된 표면 ─────────────────────────────────────────────────────────────────────────


def test_each_tool_is_in_its_declared_set_and_has_an_internal_spec():
    assert (
        SET in MANAGER_AGENT_GOAL_STATE_TOOL_NAMES
        and REFINE in MANAGER_AGENT_GOAL_REFINE_TOOL_NAMES
    )
    for name in (SET, REFINE):
        spec = TOOL_SPECS[name]
        assert name in MANAGER_AGENT_TOOL_NAMES and name in MANAGER_SERVICE_TOOLS
        assert spec.external_effect.value == "none" and spec.allowed_capabilities == ("mgr01",)


def test_the_owner_tool_schema_has_no_authority_field_and_no_auxiliary_role():
    schema = set_tool(FakeCriteria(change=applied())).tool_call_schema.model_json_schema()
    forbidden = {"tenant_id", "actor_id", "role", "store_id", "message_id", "origin", "proposer"}
    assert not forbidden & set(schema["properties"])
    metric = schema["$defs"]["OwnerMetricArgument"]
    # 지표의 role은 행위자 권한이 아니라 지표의 역할(주 지표, 보호 지표)이다. 보조 역할은 점주가 못 낸다.
    assert not (forbidden - {"role"}) & set(metric["properties"])
    assert set(metric["properties"]["role"]["enum"]) == {"primary", "guard"}


def test_the_agent_tool_schema_can_only_name_wording_and_auxiliary_additions():
    schema = refine_tool(FakeCriteria()).tool_call_schema.model_json_schema()
    assert set(schema["properties"]) == {
        "kind",
        "reason",
        "definition_updates",
        "auxiliary_metrics",
    }
    assert set(schema["properties"]["kind"]["enum"]) == {"measurement_definition", "auxiliary_goal"}
    update = schema["$defs"]["DefinitionUpdate"]["properties"]
    assert set(update) == {"key", "definition", "label"}
    for forbidden in ("reference", "direction", "role", "window_start", "statement"):
        assert forbidden not in update


# ── 점주 도구 ───────────────────────────────────────────────────────────────────────────


def test_a_scripted_agent_records_the_owners_criteria_through_the_policy_gateway():
    repository = FakeCriteria(change=applied())
    result, gateway = run_script(set_tool(repository), SET, [set_call()])
    payload = payload_of(result, SET)
    assert payload["outcome"] == "applied" and payload["criteria_version"] == 1
    assert payload["already_recorded"] is False and payload["goal_id"] == GOAL
    call = repository.owner_calls[0]
    assert call["statement_quote"] == SET_ARGUMENTS["statement_quote"]
    assert call["tool_call_id"] == "call-one" and call["goal_id"] is None
    assert call["expected_version"] is None
    assert call["window_start"] == date(2026, 10, 1) and call["window_end"] == date(2026, 10, 31)
    metrics = {metric.key: metric for metric in call["metrics"]}
    assert metrics["stockout_days"].role is MetricRole.PRIMARY
    assert metrics["waste_cost_krw"].role is MetricRole.GUARD
    assert all(metric.origin is CriterionOrigin.OWNER_STATED for metric in metrics.values())
    assert metrics["stockout_days"].reference == Decimal("6")
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]


def test_a_resent_owner_statement_is_reported_as_already_recorded():
    repository = FakeCriteria(change=replace(applied(), replayed=True))
    result, _ = run_script(set_tool(repository), SET, [set_call()])
    assert payload_of(result, SET)["already_recorded"] is True


def test_the_owner_payload_passes_the_model_transfer_identity_checks():
    result, _ = run_script(set_tool(FakeCriteria(change=applied())), SET, [set_call()])
    payload = payload_of(result, SET)
    assert not contains_person_name_field(payload)
    assert not contains_sensitive_identity_data(payload)


def test_a_quote_the_owner_did_not_say_is_a_correctable_rejection():
    repository = FakeCriteria(error=QuoteNotInSource("not there"))
    result, _ = run_script(set_tool(repository), SET, [set_call()])
    payload = payload_of(result, SET)
    assert (
        payload["outcome"] == "rejected" and payload["reason"] == "statement_quote_not_in_message"
    )


def test_a_version_conflict_is_a_correctable_rejection():
    repository = FakeCriteria(error=ManagerContractConflict("stale"))
    result, _ = run_script(set_tool(repository), SET, [set_call()])
    payload = payload_of(result, SET)
    assert payload["outcome"] == "rejected" and payload["reason"] == "version_conflict"


def test_several_active_goals_return_the_choices_instead_of_a_guess():
    choices = (GoalChoice(GOAL, "매출 목표", None), GoalChoice(str(uuid4()), "인건비 목표", 2))
    repository = FakeCriteria(change=CriteriaChange(False, choices=choices))
    result, _ = run_script(set_tool(repository), SET, [set_call()])
    payload = payload_of(result, SET)
    assert payload["outcome"] == "choose_goal" and len(payload["goals"]) == 2
    assert payload["goals"][1]["criteria_version"] == 2


def test_a_blank_label_is_a_correctable_rejection_and_never_reaches_the_repository():
    arguments = {
        **SET_ARGUMENTS,
        "metrics": [{**SET_ARGUMENTS["metrics"][0], "label": "   "}],
    }
    repository = FakeCriteria(change=applied())
    result, _ = run_script(set_tool(repository), SET, [set_call(arguments)])
    payload = payload_of(result, SET)
    assert payload["outcome"] == "rejected" and payload["reason"] == "invalid_request"
    assert repository.owner_calls == []


def test_an_unknown_field_inside_an_owner_metric_is_returned_as_a_format_error():
    """모르는 필드를 조용히 버리면, 말씀에 없던 값이 기준에 들어갔다고 오해하게 된다."""
    arguments = {
        **SET_ARGUMENTS,
        "metrics": [{**SET_ARGUMENTS["metrics"][0], "origin": "agent_defined"}],
    }
    repository = FakeCriteria(change=applied())
    result, _ = run_script(set_tool(repository), SET, [set_call(arguments)])
    tool_messages = [m for m in result["messages"] if getattr(m, "name", None) == SET]
    assert tool_messages and tool_messages[0].status == "error"
    assert repository.owner_calls == []


def runtime_of(store, call_id="direct-call"):
    return ToolRuntime(
        state={},
        context=StoreOsContext(StoreId(store)),
        config={},
        stream_writer=lambda value: None,
        tool_call_id=call_id,
        store=None,
    )


def test_the_owner_tool_itself_refuses_a_runtime_of_another_store():
    """정책 미들웨어를 거치지 않고 도구를 직접 부르는 경로에서도 매장 대조가 막는다."""
    repository = FakeCriteria(change=applied())
    with pytest.raises(PermissionDenied):
        set_tool(repository).func(**SET_ARGUMENTS, runtime=runtime_of("store-other"))
    assert repository.owner_calls == []


def test_only_an_owner_role_reaches_the_repository():
    repository = FakeCriteria(change=applied())
    with pytest.raises(PermissionDenied):
        run_script(set_tool(repository, role="store_manager"), SET, [set_call()])
    assert repository.owner_calls == []


def test_a_permission_failure_still_fails_loudly():
    with pytest.raises(PermissionDenied):
        run_script(set_tool(FakeCriteria(error=PermissionDenied("not current"))), SET, [set_call()])


@pytest.mark.parametrize(
    "arguments",
    [
        {**SET_ARGUMENTS, "metrics": []},
        {**SET_ARGUMENTS, "metrics": [SET_ARGUMENTS["metrics"][0]] * 7},
        {**SET_ARGUMENTS, "metrics": [{**SET_ARGUMENTS["metrics"][0], "role": "auxiliary"}]},
        {**SET_ARGUMENTS, "metrics": [{**SET_ARGUMENTS["metrics"][0], "key": "Bad Key"}]},
        {**SET_ARGUMENTS, "metrics": [{**SET_ARGUMENTS["metrics"][0], "direction": "sideways"}]},
        {**SET_ARGUMENTS, "statement_quote": ""},
        {**SET_ARGUMENTS, "window_start": "not-a-date"},
        {**SET_ARGUMENTS, "expected_version": 0},
    ],
)
def test_malformed_owner_declarations_never_reach_the_repository(arguments):
    repository = FakeCriteria(change=applied())
    result, _ = run_script(set_tool(repository), SET, [set_call(arguments)])
    assert repository.owner_calls == []
    tool_messages = [m for m in result["messages"] if getattr(m, "name", None) == SET]
    assert tool_messages and tool_messages[0].status == "error"


def test_an_authority_field_in_the_owner_arguments_is_denied_by_policy():
    repository = FakeCriteria(change=applied())
    with pytest.raises(ToolPolicyDenied) as caught:
        run_script(set_tool(repository), SET, [set_call({**SET_ARGUMENTS, "tenant_id": TENANT})])
    assert caught.value.reason_code == "reserved_authority_arguments"
    assert repository.owner_calls == []


# ── 에이전트 도구 ───────────────────────────────────────────────────────────────────────


def reword(key="stockout_days", **changes):
    return {
        "kind": "measurement_definition",
        "reason": "영업일 기준으로 셉니다.",
        "definition_updates": [{"key": key, "definition": "영업일 기준 재고 0 일수", **changes}],
    }


def test_a_scripted_agent_rewords_a_measurement_and_only_the_wording_changes():
    repository = FakeCriteria()
    result, gateway = run_script(refine_tool(repository), REFINE, [refine_call(reword())])
    payload = payload_of(result, REFINE)
    assert payload["outcome"] == "applied" and payload["criteria_version"] == 2
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]
    assert repository.agent_calls[0]["kind"] is RevisionKind.MEASUREMENT_DEFINITION
    assert repository.agent_calls[0]["tool_call_id"] == "call-one"


def test_the_builder_changes_only_the_definition_and_optionally_the_label():
    seen = {}

    class Capturing(FakeCriteria):
        def refine_by_agent(self, ctx, *, kind, build, reason, tool_call_id):
            seen["built"] = build(self.stored)
            return super().refine_by_agent(
                ctx, kind=kind, build=build, reason=reason, tool_call_id=tool_call_id
            )

    run_script(refine_tool(Capturing()), REFINE, [refine_call(reword(label="영업일 품절 일수"))])
    before, after = current().metrics, seen["built"].metrics
    assert after[0].definition == "영업일 기준 재고 0 일수" and after[0].label == "영업일 품절 일수"
    assert replace(after[0], definition=before[0].definition, label=before[0].label) == before[0]
    assert after[1] == before[1]
    assert seen["built"].statement == current().statement
    assert seen["built"].window == current().window


def test_a_resent_refinement_is_reported_as_already_recorded():
    repository = FakeCriteria(change=replace(applied(), replayed=True))
    result, _ = run_script(refine_tool(repository), REFINE, [refine_call(reword())])
    payload = payload_of(result, REFINE)
    assert payload["outcome"] == "applied" and payload["already_recorded"] is True


def test_the_refine_tool_itself_refuses_a_runtime_of_another_store():
    repository = FakeCriteria()
    with pytest.raises(PermissionDenied):
        refine_tool(repository).func(**reword(), runtime=runtime_of("store-other"))
    assert repository.agent_calls == []


def test_an_unknown_metric_key_is_a_correctable_rejection():
    result, _ = run_script(
        refine_tool(FakeCriteria()), REFINE, [refine_call(reword(key="unknown_metric"))]
    )
    payload = payload_of(result, REFINE)
    assert payload["outcome"] == "rejected" and payload["reason"] == "invalid_request"


def test_an_auxiliary_metric_is_added_with_the_auxiliary_role_and_agent_origin():
    seen = {}

    class Capturing(FakeCriteria):
        def refine_by_agent(self, ctx, *, kind, build, reason, tool_call_id):
            seen["built"] = build(self.stored)
            return super().refine_by_agent(
                ctx, kind=kind, build=build, reason=reason, tool_call_id=tool_call_id
            )

    arguments = {
        "kind": "auxiliary_goal",
        "reason": "발주 소요일도 함께 봅니다.",
        "auxiliary_metrics": [
            {
                "key": "order_lead_days",
                "label": "발주 소요일",
                "direction": "at_most",
                "reference": "2",
                "definition": "발주부터 입고까지 평균 일수",
            }
        ],
    }
    result, _ = run_script(refine_tool(Capturing()), REFINE, [refine_call(arguments)])
    assert payload_of(result, REFINE)["outcome"] == "applied"
    added = seen["built"].metrics[-1]
    assert (added.role, added.origin) == (MetricRole.AUXILIARY, CriterionOrigin.AGENT_DEFINED)
    assert seen["built"].metrics[:2] == current().metrics


@pytest.mark.parametrize(
    "arguments",
    [
        {"kind": "measurement_definition", "reason": "이유"},
        {"kind": "auxiliary_goal", "reason": "이유"},
        {
            **reword(),
            "kind": "auxiliary_goal",
            "auxiliary_metrics": [
                {
                    "key": "order_lead_days",
                    "label": "발주 소요일",
                    "direction": "at_most",
                    "reference": "2",
                    "definition": "평균 일수",
                }
            ],
        },
        {
            **reword(),
            "auxiliary_metrics": [
                {
                    "key": "order_lead_days",
                    "label": "발주 소요일",
                    "direction": "at_most",
                    "reference": "2",
                    "definition": "평균 일수",
                }
            ],
        },
    ],
)
def test_a_kind_with_the_wrong_payload_is_rejected_before_the_repository(arguments):
    repository = FakeCriteria()
    result, _ = run_script(refine_tool(repository), REFINE, [refine_call(arguments)])
    payload = payload_of(result, REFINE)
    assert payload["outcome"] == "rejected" and payload["reason"] == "invalid_request"
    assert repository.agent_calls == []


@pytest.mark.parametrize("refusal", list(RevisionRefusal))
def test_every_refusal_is_a_structured_result_with_its_reason(refusal):
    repository = FakeCriteria(change=CriteriaChange(False, refusal=refusal))
    result, _ = run_script(refine_tool(repository), REFINE, [refine_call(reword())])
    payload = payload_of(result, REFINE)
    assert payload["outcome"] == "not_applied" and payload["reason"] == refusal.value
    assert payload["message"] and "criteria_version" not in payload


def test_the_same_call_with_changed_content_is_a_correctable_rejection():
    repository = FakeCriteria(error=ManagerContractConflict("changed"))
    result, _ = run_script(refine_tool(repository), REFINE, [refine_call(reword())])
    payload = payload_of(result, REFINE)
    assert payload["outcome"] == "rejected" and payload["reason"] == "call_changed"


@pytest.mark.parametrize(
    "extra",
    [
        {"reference": "1"},
        {"direction": "at_most"},
        {"role": "primary"},
        {"goal_id": GOAL},
        {"statement": "다른 목표"},
        {"window_end": "2027-01-01"},
    ],
)
def test_the_agent_cannot_even_declare_a_reference_direction_goal_or_period_change(extra):
    repository = FakeCriteria()
    arguments = reword()
    if set(extra) <= {"reference", "direction", "role"}:
        # 지표 안의 알 수 없는 필드는 도구 스키마가 형식 오류로 되돌린다.
        arguments["definition_updates"][0].update(extra)
        result, _ = run_script(refine_tool(repository), REFINE, [refine_call(arguments)])
        tool_messages = [m for m in result["messages"] if getattr(m, "name", None) == REFINE]
        assert tool_messages and tool_messages[0].status == "error"
    else:
        # 최상위의 알 수 없는 필드는 정책 관문이 도구 실행 전에 거부한다.
        arguments.update(extra)
        with pytest.raises(ToolPolicyDenied):
            run_script(refine_tool(repository), REFINE, [refine_call(arguments)])
    assert repository.agent_calls == []


def test_a_permission_failure_in_the_agent_tool_still_fails_loudly():
    with pytest.raises(PermissionDenied):
        run_script(
            refine_tool(FakeCriteria(error=PermissionDenied("no goal"))),
            REFINE,
            [refine_call(reword())],
        )
