"""ingress→context_load→plan→agent_loop→gate→act→persist 경로 + write tool gate 분기.

PLAN: PLAN_01 Phase 4 · SPEC §3.2
GREEN: application `KernelOrchestrator`가 노드 파이프라인을 순서대로 실행하고, write tool은
gate에서 staging+interrupt로 분기한다(side-effect 전 중단). 프레임워크 독립(in-memory store).
"""

from src.application.kernel import KernelOrchestrator
from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway

from test.builders import make_identity, make_policy, make_tool_call
from test.fakes import FakeTenantScope, InMemoryRunStore

_TENANT = "11111111-1111-1111-1111-111111111111"


def test_graph_node_path_and_gate():
    scope = FakeTenantScope(_TENANT)

    # (a) read tool(R1) → sync 경로 → 전체 노드 통과 후 completed, side-effect 실행.
    orch = KernelOrchestrator(InMemoryRunStore(), StaticToolPolicyGateway())
    identity = make_identity(run_id="run-read")
    policy = make_policy(allowed_tools={"okf_search": "R1"})
    read_call = make_tool_call(
        "okf_search",
        category="context",
        tier=ActionRiskTier.R1,
        identity=identity,
        arguments={"query": "weekly sales"},
    )
    out = orch.run(
        identity=identity,
        scope=scope,
        policy=policy,
        tool_call=read_call,
        executor=lambda: "read:1",
    )
    assert out.status == "completed"
    assert out.side_effects == ("read:1",)
    assert out.checkpoints == (
        "ingress",
        "context_loaded",
        "planned",
        "agent_loop",
        "tool_result",
        "finalize_projection",
    )

    # (b) write tool(propose, R2) → gate 분기 → waiting_approval, side-effect 0(interrupt 전).
    orch2 = KernelOrchestrator(InMemoryRunStore(), StaticToolPolicyGateway())
    identity2 = make_identity(run_id="run-write")
    policy2 = make_policy(allowed_tools={"propose_manual": "R2"})
    write_call = make_tool_call(
        "propose_manual", category="propose", tier=ActionRiskTier.R2, identity=identity2
    )
    out2 = orch2.run(
        identity=identity2,
        scope=scope,
        policy=policy2,
        tool_call=write_call,
        approval_request_id="appr-1",
        resume_nonce="n1",
        executor=lambda: "must-not-run",  # interrupt 경로라 호출되면 안 됨
    )
    assert out2.status == "waiting_approval"
    assert out2.interrupt is not None
    assert out2.interrupt.approval_request_id == "appr-1"
    assert out2.side_effects == ()  # 외부효과는 승인 후에만 — interrupt 전 0건(진단 S2)
    assert "approval_interrupt" in out2.checkpoints
    assert "tool_result" not in out2.checkpoints
    assert "finalize_projection" not in out2.checkpoints
