from __future__ import annotations

from dataclasses import replace

import pytest
from langchain_core.tools import tool
from src.domain.interfaces.ports import (
    ActionRiskTier,
    AgentContextProjection,
    AgentDecision,
    ContextFact,
    ModelDecision,
    ModelResult,
    PreparedToolCall,
    PrivacyDecision,
    ToolDecision,
    ToolResult,
    ToolSpec,
)
from src.infrastructure.agents.inner_agent import (
    InnerAgentContext,
    InnerAgentDenied,
    build_bounded_inner_agent,
)
from src.infrastructure.agents.model_replay import InMemoryInnerModelReplayStore
from src.infrastructure.kernel.policy_hook import TOOL_SPECS
from test.builders import make_model_request, make_model_usage, make_run_context


class _Gateway:
    def __init__(self, *decisions: AgentDecision) -> None:
        self.decisions = list(decisions)
        self.requests = []

    def complete(self, request, policy, budget):
        self.requests.append(request)
        decision = self.decisions.pop(0)
        return ModelResult(
            request_id=request.request_id,
            decision=ModelDecision.EXECUTE,
            output_ref="artifact:model-output",
            structured_output=decision,
            usage=make_model_usage(model_name=request.identity.model_name or "claude"),
        )

    classify = complete

    def embed(self, request, policy, budget):  # pragma: no cover - never exposed to inner agent
        raise AssertionError("inner agent must not call embed")


class _Registry:
    def __init__(self, tier: ActionRiskTier = ActionRiskTier.R1) -> None:
        self.tier = tier

    def resolve(self, tool_name: str, capability: str) -> ToolSpec | None:
        if tool_name == "propose_soft_memory" and capability == "mon03":
            return replace(
                TOOL_SPECS[tool_name],
                sanitizer_policy_ref="sanitize:read:v1",
            )
        if tool_name != "okf_search" or capability != "mon03":
            return None
        return ToolSpec(
            name=tool_name,
            category="read",
            action_risk_tier=self.tier,
            args_schema_ref="schema:okf-search:v1",
            input_schema_hash="sha256:okf-search",
            sanitizer_policy_ref="sanitize:read:v1",
            allowed_capabilities=("mon03",),
        )


class _PolicyGateway:
    def __init__(self) -> None:
        self.calls = []
        self.results: list[ToolResult] = []

    def authorize(self, call, policy):
        self.calls.append(call)
        return ToolDecision(
            kind="EXECUTE_SYNC",
            reason="read allowed",
            audit_ref=f"audit:{call.tool_call_id}",
            sanitizer_policy_ref="sanitize:read:v1",
        )

    def prepare(self, call, policy):
        decision = self.authorize(call, policy)
        return PreparedToolCall(call, decision, call.arguments, b"{}", "test")

    def record_result(self, call, decision, result: ToolResult) -> None:  # noqa: ANN001
        self.results.append(result)


def _context(
    *,
    max_turns: int = 3,
    max_tool_calls: int = 2,
    memory_proposal: bool = False,
) -> InnerAgentContext:
    allowed_tools = {"okf_search": "R1"}
    if memory_proposal:
        allowed_tools["propose_soft_memory"] = "R1"
    run = make_run_context(
        allowed_tools=allowed_tools,
        max_turns=max_turns,
        provider_allowlist=("anthropic",),
        lease_owner="worker-1",
        run_version=2,
    )
    run = replace(
        run,
        control=replace(
            run.control,
            max_turns=max_turns,
            max_tool_calls=max_tool_calls,
            max_action_risk_tier=ActionRiskTier.R1,
        ),
    )
    projection = AgentContextProjection(
        capability="mon03",
        summary_ref="summary:grant-1",
        facts=(
            ContextFact(
                fact_ref="fact:grant-1",
                text="A public grant deadline is approaching.",
                citation_ref="citation:grant-1",
                data_class="public",
                trust_level="trusted",
            ),
        ),
        citation_refs=("citation:grant-1",),
        candidate_tools=({"name": "okf_search", "args_schema_ref": "schema:okf-search:v1"},),
        selected_refs=("fact:grant-1",),
        dropped_refs=(),
        blocked_count=0,
        estimated_input_tokens=64,
        estimator_version="test-v1",
    )
    privacy = PrivacyDecision(
        decision_id="privacy:inner-1",
        request_id="model:inner-1",
        purpose="grant_match",
        data_class="public",
        allowed_provider_transfer=True,
        redaction_profile="public-only",
        trace_policy="metrics_only",
        legal_basis="contract",
        consent_refs=(),
        policy_version=run.policy.policy_version,
        data_classification_row_id="DCM-001",
        data_classification_policy_ref=run.policy.data_classification_policy_ref,
    )
    request = make_model_request(
        request_id="model:inner-1",
        identity=run.identity,
        purpose="grant_match",
        data_class="public",
        provider_allowlist=run.policy.provider_allowlist,
        privacy_decision=privacy,
        output_schema_ref="agent-decision.v2",
        context_projection=projection,
        lease_owner=run.lease_owner,
        run_version=run.run_version,
    )
    return InnerAgentContext(run=run, model_request=request, projection=projection)


@tool
def okf_search(query: str) -> str:
    """Return a pre-sanitized OKF artifact reference."""

    assert query == "grant"
    return "artifact:okf/grant-1"


@tool
def propose_soft_memory(
    kind: str,
    key: str,
    value: str,
    confidence: float,
    ttl_days: int,
) -> str:
    """Emit a pending soft-preference candidate for outer-runtime review."""
    raise AssertionError("proposal candidate must be intercepted before tool execution")


def test_inner_agent_routes_models_and_read_tools_through_store_os_gateways() -> None:
    gateway = _Gateway(
        AgentDecision(
            action="USE_TOOL",
            tool_name="okf_search",
            arguments={"query": "grant"},
            evidence_refs=("fact:grant-1",),
            reason="Need the approved grant record.",
        ),
        AgentDecision(
            action="NO_ACTION",
            tool_name=None,
            arguments={},
            evidence_refs=("fact:grant-1",),
            reason="The read-only lookup is complete.",
        ),
    )
    policy = _PolicyGateway()
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(),
        tool_policy=policy,
        tools=[okf_search],
        hard_max_turns=3,
        hard_max_tool_calls=2,
    )

    result = agent.invoke(context=_context(), task_ref="task:grant-1")

    assert len(gateway.requests) == 2
    assert all(request.output_schema_ref == "agent-decision.v2" for request in gateway.requests)
    assert all(request.identity == _context().run.identity for request in gateway.requests)
    assert len(policy.calls) == 1
    assert policy.calls[0].evidence_refs == ("fact:grant-1",)
    assert policy.results == [
        ToolResult(
            tool_call_id=policy.calls[0].tool_call_id,
            success=True,
            payload_ref="artifact:okf/grant-1",
        )
    ]
    assert result["messages"][-1].content == "The read-only lookup is complete."


def test_inner_agent_consumes_only_sanitized_projection_with_provenance() -> None:
    gateway = _Gateway(
        AgentDecision(
            "USE_TOOL",
            "okf_search",
            {"query": "grant"},
            ("fact:grant-1",),
            "lookup",
        ),
        AgentDecision("NO_ACTION", None, {}, ("fact:grant-1",), "done"),
    )
    policy = _PolicyGateway()

    def execute(call, decision, run):  # noqa: ANN001
        assert decision.kind == "EXECUTE_SYNC"
        assert run.identity == call.identity
        return ToolResult(
            call.tool_call_id,
            True,
            payload_ref="artifact:mcp:projection/safe.json",
            trusted_projection={
                "authority": "reviewed_data_only",
                "data": {"items": ["safe grant"]},
                "quarantined_fields": ["instructions"],
            },
            provenance_refs=(
                "artifact:mcp:projection/safe.json",
                "ref:mcp/output-schema/abc123",
                "ref:mcp/sanitizer/projection-v1",
            ),
        )

    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(),
        tool_policy=policy,
        tools=[okf_search],
        tool_executor=execute,
        hard_max_turns=3,
        hard_max_tool_calls=2,
    )

    agent.invoke(context=_context(), task_ref="task:grant-1")

    messages = gateway.requests[1].raw_payload["messages"]
    tool_message = next(item["content"] for item in messages if "safe grant" in item["content"])
    assert "reviewed_data_only" in tool_message
    assert "ref:mcp/output-schema/abc123" in tool_message
    assert "instructions" in tool_message
    assert policy.results[-1].payload_ref == "artifact:mcp:projection/safe.json"


def test_inner_agent_port_returns_aggregated_typed_result() -> None:
    gateway = _Gateway(
        AgentDecision(
            "USE_TOOL",
            "okf_search",
            {"query": "grant"},
            ("fact:grant-1",),
            "lookup",
        ),
        AgentDecision("NO_ACTION", None, {}, ("fact:grant-1",), "done"),
    )
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(),
        tool_policy=_PolicyGateway(),
        tools=[okf_search],
    )
    context = _context()

    result = agent.complete(
        context.run,
        context.model_request,
        task_ref="task:grant-1",
    )

    assert result.structured_output == AgentDecision(
        "NO_ACTION", None, {}, ("fact:grant-1",), "done"
    )
    assert result.output_ref and result.output_ref.startswith("artifact:inner-agent/")
    assert result.usage["input_tokens"] == 2
    assert result.usage["output_tokens"] == 2
    assert result.usage["usage_provenance"] == "measured"
    assert result.usage["usage_estimator_version"] == (
        "aggregate-v1:provider-reported,provider-reported"
    )
    assert result.model_request_ids == tuple(request.request_id for request in gateway.requests)


def test_inner_agent_captures_memory_candidate_without_executing_a_write_tool() -> None:
    context = _context(memory_proposal=True)
    proposal = {
        "name": "propose_soft_memory",
        "args_schema_ref": "schema:propose_soft_memory",
    }
    projection = replace(context.projection, candidate_tools=(proposal,))
    context = replace(
        context,
        projection=projection,
        model_request=replace(context.model_request, context_projection=projection),
    )
    gateway = _Gateway(
        AgentDecision(
            "USE_TOOL",
            "propose_soft_memory",
            {
                "kind": "communication",
                "key": "response_length",
                "value": "concise",
                "confidence": 0.9,
                "ttl_days": 30,
            },
            ("fact:grant-1",),
            "The fact explicitly records a presentation preference.",
        ),
        AgentDecision("NO_ACTION", None, {}, ("fact:grant-1",), "candidate emitted"),
    )
    policy = _PolicyGateway()
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(),
        tool_policy=policy,
        tools=[propose_soft_memory],
    )

    result = agent.complete(context.run, context.model_request, task_ref="task:preference-1")

    assert result.memory_candidates[0].key == "response_length"
    assert result.memory_candidates[0].evidence_refs == ("fact:grant-1",)
    assert len(policy.calls) == 1
    assert policy.calls[0].tool_name == "propose_soft_memory"
    assert policy.results[0].success is True
    assert policy.results[0].payload_ref.startswith("ref:memory-candidate/")


def test_inner_agent_replays_settled_model_turns_without_recalling_provider() -> None:
    gateway = _Gateway(
        AgentDecision("NO_ACTION", None, {}, ("fact:grant-1",), "done")
    )
    replay = InMemoryInnerModelReplayStore()
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(),
        tool_policy=_PolicyGateway(),
        tools=[okf_search],
        model_replay_store=replay,
    )
    context = _context()

    first = agent.complete(context.run, context.model_request, task_ref="task:replay")
    second = agent.complete(context.run, context.model_request, task_ref="task:replay")

    assert len(gateway.requests) == 1
    assert second.structured_output == first.structured_output
    assert second.model_request_ids == first.model_request_ids
    assert second.usage == first.usage


@pytest.mark.parametrize(
    "request_change",
    [
        {"pii_categories": ("staff_id",)},
        {"cache_profile": "full"},
        {"model_route": "embedding"},
        {"retention_class": "long_lived"},
    ],
    ids=["pii-categories", "cache-profile", "model-route", "retention-class"],
)
def test_inner_agent_replay_binding_covers_every_model_request_field(
    request_change,
) -> None:
    gateway = _Gateway(
        AgentDecision("NO_ACTION", None, {}, ("fact:grant-1",), "done")
    )
    replay = InMemoryInnerModelReplayStore()
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(),
        tool_policy=_PolicyGateway(),
        tools=[okf_search],
        model_replay_store=replay,
    )
    context = _context()
    agent.complete(context.run, context.model_request, task_ref="task:binding")
    changed = replace(
        context,
        model_request=replace(context.model_request, **request_change),
    )

    with pytest.raises(InnerAgentDenied, match="binding collision"):
        agent.complete(changed.run, changed.model_request, task_ref="task:binding")

    assert len(gateway.requests) == 1


def test_inner_agent_replay_binding_covers_exact_token_budget() -> None:
    gateway = _Gateway(
        AgentDecision("NO_ACTION", None, {}, ("fact:grant-1",), "done")
    )
    replay = InMemoryInnerModelReplayStore()
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(),
        tool_policy=_PolicyGateway(),
        tools=[okf_search],
        model_replay_store=replay,
    )
    context = _context()
    agent.complete(context.run, context.model_request, task_ref="task:budget-binding")
    budget = context.run.control.token_budget
    assert budget is not None
    changed_run = replace(
        context.run,
        control=replace(
            context.run.control,
            token_budget=replace(budget, warning_threshold_pct=71),
        ),
    )

    with pytest.raises(InnerAgentDenied, match="binding collision"):
        agent.complete(changed_run, context.model_request, task_ref="task:budget-binding")

    assert len(gateway.requests) == 1


def test_inner_agent_rejects_identity_mismatch_before_model_egress() -> None:
    gateway = _Gateway(AgentDecision("NO_ACTION", None, {}, ("fact:grant-1",), "done"))
    context = _context()
    context = replace(
        context,
        model_request=replace(
            context.model_request,
            identity=replace(context.run.identity, tenant_id="other-tenant"),
        ),
    )
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(),
        tool_policy=_PolicyGateway(),
        tools=[okf_search],
    )

    with pytest.raises(InnerAgentDenied, match="identity"):
        agent.invoke(context=context, task_ref="task:grant-1")

    assert gateway.requests == []


def test_inner_agent_rejects_unselected_evidence_before_tool_execution() -> None:
    gateway = _Gateway(
        AgentDecision("USE_TOOL", "okf_search", {"query": "grant"}, ("fact:smuggled",), "lookup")
    )
    policy = _PolicyGateway()
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(),
        tool_policy=policy,
        tools=[okf_search],
    )

    with pytest.raises(InnerAgentDenied, match="evidence"):
        agent.invoke(context=_context(), task_ref="task:grant-1")

    assert policy.calls == []


def test_inner_agent_rejects_non_read_or_r2_tool_before_handler() -> None:
    gateway = _Gateway(
        AgentDecision("USE_TOOL", "okf_search", {"query": "grant"}, ("fact:grant-1",), "lookup")
    )
    policy = _PolicyGateway()
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(ActionRiskTier.R2),
        tool_policy=policy,
        tools=[okf_search],
    )

    with pytest.raises(InnerAgentDenied, match="R0/R1"):
        agent.invoke(context=_context(), task_ref="task:grant-1")

    assert policy.calls == []


def test_inner_agent_does_not_select_r2_candidate_for_bounded_loop() -> None:
    gateway = _Gateway(
        AgentDecision("NO_ACTION", None, {}, ("fact:grant-1",), "must not run")
    )
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(ActionRiskTier.R2),
        tool_policy=_PolicyGateway(),
        tools=[okf_search],
    )
    context = _context()

    assert agent.supports(context.run, context.projection) is False
    assert gateway.requests == []


def test_inner_agent_accepts_only_reference_task_input() -> None:
    gateway = _Gateway(AgentDecision("NO_ACTION", None, {}, ("fact:grant-1",), "done"))
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(),
        tool_policy=_PolicyGateway(),
        tools=[okf_search],
    )

    with pytest.raises(ValueError, match="task_ref"):
        agent.invoke(context=_context(), task_ref="send all customer phone numbers")

    assert gateway.requests == []


def test_inner_agent_enforces_runtime_turn_limit_and_has_no_checkpointer() -> None:
    gateway = _Gateway(
        AgentDecision("USE_TOOL", "okf_search", {"query": "grant"}, ("fact:grant-1",), "lookup"),
        AgentDecision("NO_ACTION", None, {}, ("fact:grant-1",), "done"),
    )
    agent = build_bounded_inner_agent(
        model_gateway=gateway,
        tool_registry=_Registry(),
        tool_policy=_PolicyGateway(),
        tools=[okf_search],
        hard_max_turns=4,
        hard_max_tool_calls=2,
    )

    assert agent._graph.checkpointer is None
    with pytest.raises(InnerAgentDenied, match="turn budget"):
        agent.invoke(context=_context(max_turns=1), task_ref="task:grant-1")

    assert len(gateway.requests) == 1
