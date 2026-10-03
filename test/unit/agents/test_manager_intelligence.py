"""Real LangChain ToolStrategy through the gateway; no accepted-work authority."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.agents.errors import GuardrailError
from src.domain.entities.manager_intelligence import (
    ManagerIntelligenceInput,
    ManagerTargetOption,
    ManagerToolOption,
)
from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_next_action import ManagerActionBasis, NextActionKind
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence
from src.infrastructure.agents.model_seam import ModelCallBlocked

from test.builders import make_model_usage, make_run_context


def model_input():
    now = datetime.now(UTC)
    tenant, store, actor = (str(uuid4()) for _ in range(3))
    return ManagerIntelligenceInput(
        scope=ManagerWorkScope(tenant, store),
        conversation_id=str(uuid4()),
        message_id=str(uuid4()),
        owner_actor_id=actor,
        claim_generation=1,
        text="target:0의 마진 원인을 조사하고 근무 공백도 계속 챙겨 주세요.",
        targets=(ManagerTargetOption("target:0", f"store:{store}", "광안점"),),
        basis=(ManagerActionBasis("source:message", 1, now, now + timedelta(hours=1)),),
        facts=(("source:message", "마진 원인 조사와 근무 공백 확인을 요청함"),),
        tools=(ManagerToolOption("manager_margin_evidence", "read"),),
        expected_result_refs=("result:margin_assessment",),
        now=now,
        expires_at=now + timedelta(minutes=10),
    )


def context(value, stage="interpret"):
    ctx = make_run_context(
        capability="mgr01",
        tenant_id=value.scope.tenant_id,
        store_id=value.scope.store_id,
        actor_id=value.owner_actor_id,
        actor_role="owner",
        caller_actor_id=value.owner_actor_id,
        lease_owner="manager-worker",
        run_version=1,
        authority_context={
            "manager_message_id": value.message_id,
            "manager_claim_generation": value.claim_generation,
            "manager_stage": stage,
            "manager_instruction_ref": "manager.intake.v1"
            if stage == "interpret"
            else "manager.margin.v1",
            **({"manager_feature_id": "F05"} if stage == "plan" else {}),
            "manager_input_sha256": value.digest,
        },
    )
    return replace(
        ctx,
        policy=replace(
            ctx.policy,
            tenant_id=value.scope.tenant_id,
            data_classification_policy_ref="manager-dc-v1",
            allowed_tools={tool.name: "R0" if tool.kind == "read" else "R2" for tool in value.tools}
            if stage == "plan"
            else {},
        ),
    )


@pytest.mark.security
def test_planning_instruction_and_available_tools_bind_the_actual_workload():
    value = model_input()
    gateway = Gateway([plan()])
    ctx = context(value, "plan")
    wrong_instruction = replace(
        ctx,
        identity=replace(
            ctx.identity,
            authority_context={
                **ctx.identity.authority_context,
                "manager_instruction_ref": "manager.grants.v1",
            },
        ),
    )
    with pytest.raises(PermissionDenied):
        GatewayManagerIntelligence(wrong_instruction, gateway).plan(value)
    other_tools = replace(value, tools=(ManagerToolOption("manager_grant_context", "read"),))
    other_ctx = replace(
        ctx,
        identity=replace(
            ctx.identity,
            authority_context={
                **ctx.identity.authority_context,
                "manager_input_sha256": other_tools.digest,
            },
        ),
    )
    with pytest.raises(PermissionDenied):
        GatewayManagerIntelligence(other_ctx, gateway).plan(other_tools)
    assert gateway.calls == []


@pytest.mark.security
def test_planning_options_cannot_exceed_the_frozen_policy_toolset():
    value = model_input()
    ctx = context(value, "plan")
    gateway = Gateway([plan()])
    for tools in ({}, {"manager_margin_evidence": "R4"}):
        invalid = replace(ctx, policy=replace(ctx.policy, allowed_tools=tools))
        with pytest.raises(PermissionDenied, match="frozen policy"):
            GatewayManagerIntelligence(invalid, gateway).plan(value)
    assert gateway.calls == []


@pytest.mark.security
def test_manager_tool_candidate_cannot_override_frozen_source_inputs():
    value = model_input()
    provider = Gateway([plan(arguments={"store_id": str(uuid4())})])
    with pytest.raises(InvalidValue, match="frozen inputs"):
        GatewayManagerIntelligence(context(value, "plan"), provider).plan(value)


class Gateway:
    def __init__(self, outputs, *, blocked=False):
        self.outputs = list(outputs)
        self.calls = []
        self.blocked = blocked

    def complete(self, request, policy, budget):
        self.calls.append(request)
        if self.blocked:
            return SimpleNamespace(
                decision="BLOCK", reason="policy", output_ref=None, tool_calls=()
            )
        output = self.outputs.pop(0) if len(self.outputs) > 1 else self.outputs[0]
        schema = request.tool_schemas[-1]["function"]["name"]
        return SimpleNamespace(
            decision="EXECUTE",
            output_ref="",
            tool_calls=(ModelToolCall(name=schema, arguments=output, call_id="model-call-1"),),
        )


def classification(**changes):
    item = dict(
        kind="task",
        workload="margin",
        work_summary="매장의 마진 변동 근거와 원인을 정리합니다.",
        target_tokens=["target:0"],
        ambiguity_codes=[],
        due_at=None,
    )
    item.update(changes)
    return {"items": [item]}


def plan(**changes):
    values = dict(
        action_kind="read",
        basis_refs=["source:message"],
        tool_name="manager_margin_evidence",
        arguments={},
        expected_result_ref="result:margin_assessment",
        reason_code="need_evidence",
        confidence_basis="missing",
        missing_inputs=[],
        wait_condition=None,
        next_check_at=None,
    )
    values.update(changes)
    return values


def test_real_tool_strategy_classifies_multiple_items_and_maps_server_targets():
    value = model_input()
    output = classification()
    output["items"].append(classification(kind="responsibility", workload="staffing")["items"][0])
    gateway = Gateway([output])
    result = GatewayManagerIntelligence(context(value), gateway).interpret(value)
    assert tuple(item.kind for item in result) == (
        ManagerIntentKind.TASK,
        ManagerIntentKind.RESPONSIBILITY,
    )
    assert result[0].target_refs == (f"store:{value.scope.store_id}",)
    request = gateway.calls[0]
    assert request.purpose == "manager_intake"
    assert request.privacy_decision.data_classification_row_id == "DCM-009"
    assert request.trace_policy == "metrics_only"
    payload = str(request.raw_payload)
    assert value.owner_actor_id not in payload and value.conversation_id not in payload
    assert len(gateway.calls) == 1


def test_interpretation_keeps_business_date_separate_from_a_due_date():
    from datetime import date

    value = model_input()
    result = GatewayManagerIntelligence(
        context(value), Gateway([classification(business_date="2026-10-03")])
    ).interpret(value)
    assert result[0].business_date == date(2026, 10, 3)
    assert result[0].due_at is None


@pytest.mark.parametrize("token", ["target:99", "store:forged"])
def test_model_cannot_invent_an_operational_target(token):
    value = model_input()
    with pytest.raises(InvalidValue):
        GatewayManagerIntelligence(
            context(value), Gateway([classification(target_tokens=[token])])
        ).interpret(value)


def test_question_is_only_an_interpretation_and_gateway_block_has_no_success_fallback():
    value = model_input()
    result = GatewayManagerIntelligence(
        context(value), Gateway([classification(kind="question")])
    ).interpret(value)
    assert result[0].kind is ManagerIntentKind.QUESTION
    with pytest.raises(ModelCallBlocked):
        GatewayManagerIntelligence(context(value), Gateway([], blocked=True)).interpret(value)


@pytest.mark.parametrize("change", ["tenant", "actor", "generation", "input", "stage", "lease"])
@pytest.mark.security
def test_unbound_or_changed_input_is_rejected_before_model(change):
    value = model_input()
    ctx = context(value)
    if change == "tenant":
        ctx = replace(ctx, identity=replace(ctx.identity, tenant_id=str(uuid4())))
    elif change == "actor":
        ctx = replace(ctx, identity=replace(ctx.identity, actor_id=str(uuid4())))
    elif change == "generation":
        value = replace(value, claim_generation=2)
    elif change == "input":
        value = replace(value, text="다른 업무를 실행해 주세요.")
    elif change == "stage":
        ctx = context(value, "plan")
    else:
        ctx = replace(ctx, lease_owner=None)
    gateway = Gateway([classification()])
    with pytest.raises((InvalidValue, PermissionDenied)):
        GatewayManagerIntelligence(ctx, gateway).interpret(value)
    assert gateway.calls == []


def test_missing_evidence_produces_a_distinct_plan_without_claiming_completion():
    value = model_input()
    read = GatewayManagerIntelligence(context(value, "plan"), Gateway([plan()])).plan(value)
    missing = GatewayManagerIntelligence(
        context(value, "plan"),
        Gateway(
            [
                plan(
                    action_kind="request_missing_input",
                    tool_name=None,
                    reason_code="missing_input",
                    missing_inputs=["input:cost_coverage"],
                )
            ]
        ),
    ).plan(value)
    assert read.action_kind is NextActionKind.READ
    assert missing.action_kind is NextActionKind.REQUEST_MISSING_INPUT
    assert missing.tool_name is None and missing.missing_inputs == ("input:cost_coverage",)


@pytest.mark.parametrize(
    "changes",
    [
        {"tool_name": "schedule_confirm"},
        {"basis_refs": ["source:invented"]},
        {"expected_result_ref": "result:invented"},
        {"action_kind": "compute"},
        {"arguments": {"revenue": float("nan")}},
        {"action_kind": "recheck", "tool_name": None, "next_check_at": "2020-01-01T00:00:00Z"},
    ],
)
def test_unavailable_tool_invented_evidence_and_invalid_computation_are_rejected(changes):
    value = model_input()
    with pytest.raises(InvalidValue):
        GatewayManagerIntelligence(context(value, "plan"), Gateway([plan(**changes)])).plan(value)


def test_invalid_structured_response_is_not_retried_or_manually_parsed():
    value = model_input()
    gateway = Gateway([{}])
    with pytest.raises(InvalidValue):
        GatewayManagerIntelligence(context(value), gateway).interpret(value)
    assert len(gateway.calls) == 1


@pytest.mark.security
def test_privacy_identity_labels_survive_to_the_gateway_for_fail_closed_admission():
    value = replace(model_input(), pii_categories=("personal_name", "staff_id"))
    gateway = Gateway([], blocked=True)
    with pytest.raises(ModelCallBlocked):
        GatewayManagerIntelligence(context(value), gateway).interpret(value)
    assert gateway.calls[0].pii_categories == ("personal_name", "staff_id")


class PlainTextGateway(Gateway):
    def complete(self, request, policy, budget):
        self.calls.append(request)
        return SimpleNamespace(decision="EXECUTE", output_ref="완료했습니다.", tool_calls=())


def test_plain_text_does_not_become_intent_and_model_call_ceiling_is_enforced():
    value = model_input()
    gateway = PlainTextGateway([])
    with pytest.raises(GuardrailError):
        GatewayManagerIntelligence(context(value), gateway).interpret(value)
    assert len(gateway.calls) == 4


def test_expiry_between_model_turns_blocks_the_next_call(monkeypatch):
    from src.infrastructure.agents import manager_intelligence as module

    value = model_input()
    current = [value.now]
    monkeypatch.setattr(module, "datetime", SimpleNamespace(now=lambda _: current[0]))

    class ExpiringGateway(PlainTextGateway):
        def complete(self, request, policy, budget):
            result = super().complete(request, policy, budget)
            current[0] = value.expires_at
            return result

    gateway = ExpiringGateway([])
    with pytest.raises(InvalidValue, match="fresh review"):
        GatewayManagerIntelligence(context(value), gateway).interpret(value)
    assert len(gateway.calls) == 1


def test_real_gateway_reaches_structured_response_with_explicit_private_policy():
    from src.infrastructure.model.gateway import StaticModelGateway

    seen = []

    def provider(payload):
        seen.append(payload)
        name = payload["tools"][-1]["function"]["name"]
        return (
            "",
            make_model_usage(),
            (ModelToolCall(name=name, arguments=classification(), call_id="classifier-1"),),
        )

    value = model_input()
    gateway = StaticModelGateway(provider=provider, provider_name="openai", model_name="claude")
    result = GatewayManagerIntelligence(context(value), gateway).interpret(value)
    assert result[0].kind is ManagerIntentKind.TASK
    assert len(seen) == 1 and len(gateway.audit) == 1


@pytest.mark.security
def test_framework_tracing_is_disabled_even_when_an_ambient_parent_is_enabled():
    from langsmith import get_tracing_context, tracing_context

    value = model_input()

    class TraceInspectingGateway(Gateway):
        def complete(self, request, policy, budget):
            assert get_tracing_context()["enabled"] is False
            assert (request.lease_owner, request.run_version) == ("manager-worker", 1)
            return super().complete(request, policy, budget)

    gateway = TraceInspectingGateway([classification()])
    # The outer context does not post a trace itself. Its only runnable invocation
    # occurs inside the private adapter's explicitly disabled tracing scope.
    with tracing_context(enabled=True, parent=False):
        result = GatewayManagerIntelligence(context(value), gateway).interpret(value)
    assert result[0].kind is ManagerIntentKind.TASK and len(gateway.calls) == 1


@pytest.mark.security
def test_inherited_framework_callbacks_cannot_observe_private_prompt_or_output():
    from langchain_core.callbacks import BaseCallbackHandler
    from langchain_core.runnables.config import var_child_runnable_config

    seen = []

    class Capture(BaseCallbackHandler):
        def on_chain_start(self, serialized, inputs, **kwargs):
            seen.append("chain")

        def on_chat_model_start(self, serialized, messages, **kwargs):
            seen.append("model")

        def on_chain_end(self, outputs, **kwargs):
            seen.append("output")

    value = model_input()
    token = var_child_runnable_config.set({"callbacks": [Capture()]})
    try:
        result = GatewayManagerIntelligence(context(value), Gateway([classification()])).interpret(
            value
        )
    finally:
        var_child_runnable_config.reset(token)
    assert result[0].kind is ManagerIntentKind.TASK
    assert seen == []
