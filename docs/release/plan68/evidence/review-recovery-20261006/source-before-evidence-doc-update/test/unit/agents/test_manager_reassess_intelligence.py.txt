"""PLAN68 K08-A: a reassessment calls its workload tools for real and ends in ToolStrategy.

The model reads the changed source through the run's own read/compute tools. Each call goes
through the policy gateway and the execution registry, and the run keeps a record of what was
called. A tool outside the catalog is rejected and recorded, and a final candidate naming a
tool outside the options is refused by deterministic validation.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from src.domain.entities.manager_intelligence import ManagerToolOption
from src.domain.entities.manager_next_action import ManagerActionBasis, NextActionKind
from src.domain.entities.manager_reassessment import ActionSignature, ManagerReassessmentInput
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ModelToolCall, ToolResult
from src.domain.interfaces.ports.manager_reassessment import (
    ReassessmentStopped,
    ReassessmentToolCall,
)
from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence
from src.infrastructure.agents.manager_reassessment_judge import GatewayManagerReassessmentJudge
from src.infrastructure.agents.middleware.manager_reassess_tools import (
    ManagerReassessToolMiddleware,
)
from src.infrastructure.agents.tools.kernel import build_kernel_tools
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.runtime.manager_instructions import manager_instruction

from test.builders import make_run_context, make_sync_decision

EVIDENCE, COMPUTE = "manager_margin_evidence", "manager_margin_compute"
OUTPUT = "ManagerNextActionOutput"


def reassess_input(**changes: Any) -> ManagerReassessmentInput:
    now = datetime.now(UTC)
    tenant, store, actor, case = (str(uuid4()) for _ in range(4))
    value = ManagerReassessmentInput(
        scope=ManagerWorkScope(tenant, store),
        case_id=case,
        case_version=3,
        commitment_id=str(uuid4()),
        owner_actor_id=actor,
        feature_id="F05",
        summary="오늘 상품별 마진을 확인합니다.",
        previous_action=ActionSignature(NextActionKind.WAIT, None, "new_evidence", ()),
        basis=(ManagerActionBasis(f"manager-case:{case}", 3, now, now + timedelta(hours=1)),),
        facts=((f"manager-case:{case}", "판매량 자료가 새로 들어왔습니다."),),
        tools=(ManagerToolOption(EVIDENCE, "read"), ManagerToolOption(COMPUTE, "compute")),
        expected_result_refs=("result:margin_assessment",),
        now=now,
        expires_at=now + timedelta(minutes=10),
    )
    return replace(value, **changes) if changes else value


def context(value: ManagerReassessmentInput, **authority: Any):
    ctx = make_run_context(
        capability="mgr01",
        tenant_id=value.scope.tenant_id,
        store_id=value.scope.store_id,
        actor_id=value.owner_actor_id,
        actor_role="owner",
        caller_actor_id=value.owner_actor_id,
        lease_owner="manager-worker",
        run_version=1,
        max_turns=4,
        authority_context={
            "manager_stage": "reassess",
            "manager_instruction_ref": manager_instruction("reassess", "F05").reference,
            "manager_feature_id": "F05",
            "manager_case_id": value.case_id,
            "manager_subject_kind": "case",
            "manager_subject_id": value.case_id,
            "manager_wakeup_commitment_id": value.commitment_id,
            "manager_business_date": "2026-07-14",
            **authority,
        },
    )
    return replace(
        ctx,
        policy=replace(
            ctx.policy,
            tenant_id=value.scope.tenant_id,
            data_classification_policy_ref="manager-dc-v1",
            trace_policy_ref="metrics-only-v1",
            allowed_tools={EVIDENCE: "R0", COMPUTE: "R2"},
        ),
    )


def final(kind: str = "compute", **changes: Any) -> dict[str, Any]:
    compute = kind == "compute"
    return {
        "action_kind": kind,
        "tool_name": COMPUTE if compute else None,
        "arguments": {},
        "expected_result_ref": "result:margin_assessment",
        "reason_code": "evidence_complete" if compute else "await_event",
        "confidence_basis": "observed" if compute else "partial",
        "missing_inputs": [],
        "wait_condition": None if compute else "new_evidence",
        "next_check_at": None,
        **changes,
    }


class ScriptedGateway:
    """Test-only model: each step either calls a tool by name or returns the final output."""

    def __init__(self, steps: list[tuple[str, Any]]) -> None:
        self.steps = list(steps)
        self.requests: list[Any] = []

    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        self.requests.append(request)
        kind, value = self.steps.pop(0)
        if kind == "tools":
            calls = tuple(
                ModelToolCall(name=name, arguments={}, call_id=f"call-{len(self.requests)}-{i}")
                for i, name in enumerate(value)
            )
            return SimpleNamespace(decision="EXECUTE", output_ref="", tool_calls=calls)
        if kind == "tool":
            call = ModelToolCall(name=value, arguments={}, call_id=f"call-{len(self.requests)}")
        else:
            user = next(m for m in request.raw_payload["messages"] if m["role"] == "user")
            case_ref = json.loads(user["content"])["facts"][0]["ref"]
            # The case ref is generated per test; the model cites the fact it was given.
            output = {**value, "basis_refs": [case_ref]}
            call = ModelToolCall(name=OUTPUT, arguments=output, call_id="final")
        return SimpleNamespace(decision="EXECUTE", output_ref="", tool_calls=(call,))


class Registry:
    def __init__(
        self, coverage: str = "complete", tools: tuple[str, ...] = (EVIDENCE, COMPUTE)
    ) -> None:
        self.coverage = coverage
        self.supported_tools = tools
        self.executed: list[str] = []

    def execute(self, envelope, scope, *, context=None, decision=None):
        self.executed.append(envelope.tool_name)
        return ToolResult(
            envelope.tool_call_id,
            True,
            payload_ref=f"state:manager-work-context:{envelope.tool_name}",
            trusted_projection={"signals": {"coverage": self.coverage}},
        )


class PolicyGateway:
    def __init__(self, deny: frozenset[str] = frozenset()) -> None:
        self.deny = deny

    def authorize(self, envelope, policy):
        if envelope.tool_name in self.deny:
            return make_sync_decision(kind="DENY", reason="test denial")
        return make_sync_decision()


def tools_for(registry: Registry, policy_gateway: PolicyGateway | None = None):
    specs = StaticToolRegistry()

    def supply(ctx, scope):
        middleware = ManagerReassessToolMiddleware(
            ctx=ctx,
            scope=scope,
            registry=registry,
            gateway=policy_gateway or PolicyGateway(),
            resolve_spec=lambda name: specs.resolve(name, "mgr01"),
        )
        resolved = [specs.resolve(name, "mgr01") for name in registry.supported_tools]
        return build_kernel_tools(resolved), middleware

    return supply


def judge(value, gateway, registry=None, policy_gateway=None, ctx=None):
    registry, ctx = registry or Registry(), ctx or context(value)
    tools, middleware = tools_for(registry, policy_gateway)(ctx, object())
    intelligence = GatewayManagerIntelligence(ctx, gateway)
    return intelligence.reassess(value, tools=tools, middleware=middleware), registry


def test_the_model_reads_through_the_real_tool_before_its_final_output():
    value = reassess_input()
    gateway = ScriptedGateway([("tool", EVIDENCE), ("final", final())])
    judgement, registry = judge(value, gateway)

    assert registry.executed == [EVIDENCE]
    assert judgement.candidate.action_kind is NextActionKind.COMPUTE
    assert judgement.candidate.tool_name == COMPUTE
    assert judgement.tool_calls == (
        ReassessmentToolCall(EVIDENCE, "executed", f"state:manager-work-context:{EVIDENCE}"),
    )
    # The second model call saw the tool's sanitized projection, not only a reference.
    tool_messages = [m for m in gateway.requests[1].raw_payload["messages"] if m["role"] == "tool"]
    assert json.loads(tool_messages[0]["content"])["projection"]["signals"]["coverage"] == (
        "complete"
    )
    offered = {s["function"]["name"] for s in gateway.requests[0].tool_schemas}
    assert offered == {EVIDENCE, COMPUTE, OUTPUT}


def test_a_tool_outside_the_catalog_is_rejected_and_recorded():
    value = reassess_input()
    gateway = ScriptedGateway(
        [("tool", "delete_menu_costs"), ("tool", EVIDENCE), ("final", final("wait"))]
    )
    judgement, registry = judge(value, gateway)

    assert registry.executed == [EVIDENCE]
    assert judgement.tool_calls[0] == ReassessmentToolCall("delete_menu_costs", "rejected", None)
    assert judgement.tool_calls[1].status == "executed"
    assert judgement.candidate.action_kind is NextActionKind.WAIT


def test_a_denied_tool_call_is_recorded_without_executing():
    value = reassess_input()
    gateway = ScriptedGateway([("tool", COMPUTE), ("final", final("wait"))])
    judgement, registry = judge(value, gateway, policy_gateway=PolicyGateway(frozenset({COMPUTE})))

    assert registry.executed == []
    assert judgement.tool_calls == (ReassessmentToolCall(COMPUTE, "denied", None),)


@pytest.mark.security
def test_a_final_candidate_naming_a_tool_outside_the_options_is_refused():
    value = reassess_input(tools=(ManagerToolOption(EVIDENCE, "read"),))
    gateway = ScriptedGateway([("tool", EVIDENCE), ("final", final())])
    with pytest.raises(ReassessmentStopped) as stopped:
        judge(value, gateway, registry=Registry(tools=(EVIDENCE,)))
    assert stopped.value.reason_code == "candidate_rejected"
    assert stopped.value.tool_calls[0].tool_name == EVIDENCE


def test_an_exhausted_model_call_budget_stops_the_judgement():
    value = reassess_input()
    gateway = ScriptedGateway([("tool", EVIDENCE)] * 6)
    with pytest.raises(ReassessmentStopped) as stopped:
        judge(value, gateway)
    assert stopped.value.reason_code == "model_budget_exhausted"
    assert len(gateway.requests) == 4
    assert {call.status for call in stopped.value.tool_calls} == {"executed"}


@pytest.mark.security
@pytest.mark.parametrize(
    "authority",
    [
        {"manager_stage": "plan"},
        {"manager_subject_kind": "intent_draft"},
        {"manager_case_id": str(uuid4())},
        {"manager_subject_id": str(uuid4())},
        {"manager_wakeup_commitment_id": str(uuid4())},
        {"manager_feature_id": "F03"},
        {"manager_instruction_ref": "manager.margin.v1"},
    ],
)
def test_the_judgement_is_bound_to_its_own_reassessment_run(authority):
    value = reassess_input()
    gateway = ScriptedGateway([("final", final())])
    with pytest.raises(PermissionDenied):
        judge(value, gateway, ctx=context(value, **authority))
    assert gateway.requests == []


@pytest.mark.security
def test_offered_tools_cannot_exceed_the_prepared_options():
    value = reassess_input(tools=(ManagerToolOption(EVIDENCE, "read"),))
    gateway = ScriptedGateway([("final", final("wait"))])
    with pytest.raises(PermissionDenied, match="prepared options"):
        judge(value, gateway)
    assert gateway.requests == []


@pytest.mark.security
def test_offered_tools_cannot_exceed_the_frozen_policy():
    value = reassess_input()
    ctx = context(value)
    narrowed = replace(ctx, policy=replace(ctx.policy, allowed_tools={EVIDENCE: "R0"}))
    gateway = ScriptedGateway([("final", final())])
    with pytest.raises(PermissionDenied):
        judge(value, gateway, ctx=narrowed)
    assert gateway.requests == []


def test_the_judge_offers_only_the_tools_in_the_prepared_options():
    # A margin case without a business date gets no tool options; the supplier still builds
    # every registry tool, and the judge must not offer them.
    value = reassess_input(tools=())
    registry = Registry()
    gateway = ScriptedGateway([("tool", EVIDENCE), ("final", final("wait"))])
    judgement = GatewayManagerReassessmentJudge(
        gateway, tools_for(registry), source_validator=lambda _context, value: value.now
    ).judge(context(value), value)
    assert judgement.candidate.action_kind is NextActionKind.WAIT
    assert {s["function"]["name"] for s in gateway.requests[0].tool_schemas} == {OUTPUT}
    # A tool named anyway is still refused and recorded.
    assert registry.executed == []
    assert judgement.tool_calls == (ReassessmentToolCall(EVIDENCE, "rejected", None),)


@pytest.mark.security
def test_a_registry_tool_outside_the_options_is_not_executed_when_called_by_name():
    value = reassess_input(tools=(ManagerToolOption(EVIDENCE, "read"),))
    registry = Registry()
    gateway = ScriptedGateway([("tool", COMPUTE), ("final", final("wait"))])
    judgement = GatewayManagerReassessmentJudge(
        gateway, tools_for(registry), source_validator=lambda _context, value: value.now
    ).judge(context(value), value)
    assert registry.executed == []
    assert judgement.tool_calls == (ReassessmentToolCall(COMPUTE, "rejected", None),)
    assert {s["function"]["name"] for s in gateway.requests[0].tool_schemas} == {EVIDENCE, OUTPUT}


def test_the_tool_record_stops_at_its_stored_bound():
    value = reassess_input()
    registry = Registry()
    gateway = ScriptedGateway([("tools", [EVIDENCE] * 33), ("final", final("wait"))])
    judgement, registry = judge(value, gateway, registry=registry)
    assert len(registry.executed) == 32
    assert len(judgement.tool_calls) == 32
