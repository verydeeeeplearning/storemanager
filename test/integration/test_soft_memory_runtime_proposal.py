from __future__ import annotations

import pytest
from src.application.capability_tick import CapabilityTickService
from src.domain.interfaces.ports import AgentDecision, ContextFact, Observation
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.runtime.graph_driver import GraphRunDriver, build_capability_graph

from test.builders import make_run_context
from test.fakes import FakeModelGateway, FakeSensor, FakeTenantScope

pytestmark = [pytest.mark.integration]


class _Resolver:
    def resolve(self, run_id, scope, **claim):  # noqa: ANN001
        return make_run_context(
            run_id=run_id,
            actor_id="11111111-1111-1111-1111-111111111111",
            actor_role="owner",
            auth_type="on_behalf_of",
            allowed_tools={"propose_soft_memory": "R1"},
            **claim,
        )


class _Proposals:
    def __init__(self) -> None:
        self.calls = []

    def eligible(self, ctx) -> bool:  # noqa: ANN001
        return True

    def propose(self, ctx, candidates):  # noqa: ANN001
        self.calls.append((ctx.identity.run_id, candidates))
        return ("memory:11111111-1111-1111-1111-111111111111:v1",)


def test_active_graph_terminal_stores_only_opaque_memory_proposal_ref() -> None:
    observation = Observation(
        capability="mon03",
        summary_ref="summary:user-preference",
        signals={"source": "user:feedback", "row_count": "1"},
        facts=(
            ContextFact(
                fact_ref="fact:user-preference-1",
                text="The user explicitly asked for shorter answers.",
                citation_ref="feedback:message-1",
                data_class="internal",
                trust_level="reviewed",
            ),
        ),
    )
    proposals = _Proposals()
    service = CapabilityTickService(
        sensor=FakeSensor(observation),
        model_gateway=FakeModelGateway(
            structured_output=AgentDecision(
                "USE_TOOL",
                "propose_soft_memory",
                {
                    "kind": "communication",
                    "key": "response_length",
                    "value": "concise",
                    "confidence": 0.9,
                    "ttl_days": 30,
                },
                ("fact:user-preference-1",),
                "Explicit preference should be reviewed.",
            )
        ),
        tool_policy=StaticToolPolicyGateway(),
        memory_proposals=proposals,
    )
    graph = build_capability_graph(
        service=service,
        ctx_resolver=_Resolver(),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: pytest.fail(
            "a memory candidate must not enter the generic approval/tool path"
        ),
        nonce_consumer=lambda run_id, approval_request_id, scope: True,
        executor_factory=lambda run_id, scope, intent: lambda: pytest.fail(
            "a memory candidate must not execute as a tool"
        ),
    )
    driver = GraphRunDriver(graph, initial_state={"steps": []}, seed_identity=True)

    outcome = driver.drive("run-memory", tenant_id="11111111-1111-1111-1111-111111111111")

    assert outcome.done is True
    assert outcome.termination_reason == "completed"
    assert outcome.payload_ref == "memory:11111111-1111-1111-1111-111111111111:v1"
    assert len(proposals.calls) == 1
    snapshot = graph.get_state(
        {
            "configurable": {
                "thread_id": "11111111-1111-1111-1111-111111111111:run-memory"
            }
        }
    )
    assert snapshot.values["memory_proposal_refs"] == [outcome.payload_ref]
    assert "concise" not in str(snapshot.values)
