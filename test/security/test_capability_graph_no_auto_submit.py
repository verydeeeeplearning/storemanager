"""보안: capability HITL 그래프는 승인 전 비가역 action을 자동제출하지 않는다 (SPEC §5.1 T3).

PLAN_38 F-D-3 INV-5/INV-3. write capability는 gate에서 정지(executor 0)하고, 거부는 act 0으로
terminal화한다. 권한·게이트는 프롬프트가 아니라 그래프 구조(코드)로 강제한다.
"""

import pytest
from src.application.capability_tick import CapabilityTickService
from src.domain.interfaces.ports import Observation
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.runtime.graph_driver import GraphRunDriver, build_capability_graph

from test.builders import make_run_context
from test.fakes import FakeModelGateway, FakeSensor, FakeTenantScope

pytestmark = [pytest.mark.security]

_WRITE = {"source": "state:proposal_inputs", "row_count": "1"}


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


def _build():
    calls: list[str] = []
    sensor = FakeSensor(Observation(capability="mon03", summary_ref="s:1", signals=_WRITE))
    service = CapabilityTickService(
        sensor=sensor, model_gateway=FakeModelGateway(), tool_policy=StaticToolPolicyGateway()
    )
    graph = build_capability_graph(
        service=service,
        ctx_resolver=_Resolver(),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=lambda run_id, approval_request_id, scope: True,
        executor_factory=lambda r, s, i: lambda: calls.append(r) or f"ref:{r}",
    )
    return GraphRunDriver(graph, initial_state={"steps": []}, seed_identity=True), calls


def test_write_does_not_auto_submit_before_approval():
    driver, calls = _build()
    out = driver.drive("run-w", tenant_id="t1")
    assert out.done is False  # 승인 대기로 정지
    assert out.termination_reason == "waiting_approval"
    assert calls == []  # 비가역 action 자동제출 0 (T3)


def test_redrive_without_decision_stays_parked_no_submit():
    driver, calls = _build()
    driver.drive("run-w", tenant_id="t1")  # park
    out = driver.drive("run-w", resume=None, tenant_id="t1")  # 결정 없이 재구동
    assert out.done is False  # durable interrupt 보존
    assert calls == []  # 재구동에도 자동제출 0


def test_rejected_terminates_without_submit():
    driver, calls = _build()
    driver.drive("run-w", tenant_id="t1")  # park
    out = driver.drive("run-w", resume="no", tenant_id="t1")
    assert out.termination_reason == "approval_rejected"
    assert calls == []  # 거부 → act 0 (INV-3)
