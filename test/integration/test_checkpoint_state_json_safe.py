"""INV-4 — capability state는 JSON refs만(도메인 클래스 직렬화 금지) (PLAN_38 F-D-3).

PolicySnapshot/RunContext 등을 체크포인터에 직렬화하면 클래스 진화 시 parked run 역직렬화
불능·stale snapshot 집행. CapabilityState 주석 + 실제 park된 state의 json 직렬화로 강제한다.
"""

import json
import typing

import pytest
from src.application.capability_tick import CapabilityTickService
from src.domain.interfaces.ports import Observation
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.graph_driver import (
    CapabilityState,
    GraphRunDriver,
    build_capability_graph,
)

from test.builders import make_run_context
from test.fakes import FakeModelGateway, FakeSensor, FakeTenantScope

pytestmark = [pytest.mark.integration]

_FORBIDDEN_TYPES = (
    "PolicySnapshot",
    "RunContext",
    "RuntimeIdentity",
    "DecideResult",
    "ModelResult",
    "ToolDecision",
    "ToolCallEnvelope",
    "RuntimeControlKnobs",
)


class _Resolver:
    def resolve(self, run_id, scope, **claim):
        return make_run_context(
            allowed_tools={"propose_x": "R2"},
            run_id=run_id,
            actor_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            actor_role="agent",
            auth_type="platform_service_account",
            **claim,
        )


def _write_graph():
    sensor = FakeSensor(
        Observation(
            capability="mon03",
            summary_ref="s:1",
            signals={
                "source": "state:proposal_inputs",
                "row_count": "1",
                "raw_customer_note": "call 010-1234-5678",
                "credential_ref": "sk-live-secret",
            },
        )
    )
    service = CapabilityTickService(
        sensor=sensor, model_gateway=FakeModelGateway(), tool_policy=StaticToolPolicyGateway()
    )
    return build_capability_graph(
        service=service,
        ctx_resolver=_Resolver(),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=lambda run_id, approval_request_id, scope: True,
        executor_factory=lambda r, s, i: lambda: "ref",
    )


def test_capability_state_annotations_have_no_domain_classes():
    hints = typing.get_type_hints(CapabilityState)
    for name, hint in hints.items():
        text = str(hint)
        leak = [t for t in _FORBIDDEN_TYPES if t in text]
        assert not leak, f"CapabilityState.{name}이 도메인 클래스 운반(INV-4): {leak}"


def test_parked_state_is_json_serializable():
    graph = _write_graph()
    config = {"configurable": {"thread_id": "t1:run-w"}}
    driver = GraphRunDriver(graph, initial_state={"steps": []}, seed_identity=True)
    driver(
        ClaimedRun(
            run_id="run-w",
            run_version=7,
            status="running",
            lease_owner="worker-secret",
        ),
        FakeTenantScope("t1"),
    )  # gate에서 park
    values = graph.get_state(config).values
    # 도메인 클래스가 state에 새면 json.dumps가 TypeError → INV-4 위반.
    json.dumps(values)
    signals = values["observation"]["signals"]
    assert signals == {"source": "state:proposal_inputs", "row_count": "1"}
    assert values.get("needs_approval") is True  # write는 승인 대기로 park
    assert "observation" in values  # refs(dict)만 운반
    # Queue claim은 invocation-only Runtime context다. checkpoint config/metadata에 남으면
    # stale worker 권한이 resume history를 통해 재주입될 수 있다.
    for snapshot in graph.get_state_history(config):
        persisted = json.dumps(
            {"config": snapshot.config, "metadata": snapshot.metadata},
            default=str,
        )
        assert '"lease_owner"' not in persisted
        assert '"run_version"' not in persisted
        assert "worker-secret" not in persisted
