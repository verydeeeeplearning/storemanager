"""통합 capability HITL 그래프 — sense→decide→gate→[consume_resume→]act (PLAN_38 F-D-3).

InMemorySaver로 그래프 로직(interrupt/resume/routing·INV-2/3/5)을 검증한다(PG 불요). PG durable
크로스-프로세스는 별도 test(test_default_graph_driver_hitl·F-D-4 e2e).
"""

import uuid
from dataclasses import replace

import pytest
from src.application.capability_tick import CapabilityTickService
from src.domain.interfaces.ports import Observation
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.runtime.graph_driver import GraphRunDriver, build_capability_graph

from test.builders import make_run_context
from test.fakes import FakeModelGateway, FakeSensor, FakeTenantScope

pytestmark = [pytest.mark.integration]


class _Resolver:
    """ctx_resolver 페이크 — run_id로 RunContext(실 budget knobs) 해결."""

    def __init__(self, allowed_tools, max_turns):
        self._allowed = allowed_tools
        self._max_turns = max_turns

    def resolve(self, run_id, scope):
        return make_run_context(
            allowed_tools=self._allowed,
            max_turns=self._max_turns,
            run_id=run_id,
            actor_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            actor_role="agent",
            auth_type="platform_service_account",
        )


class _Nonce:
    """nonce_consumer 페이크 — approval당 1회만 True(이후 False=이미소비, graph_resumes UNIQUE)."""

    def __init__(self):
        self.consumed: set[str] = set()

    def __call__(self, run_id, approval_request_id, scope) -> bool:
        if approval_request_id in self.consumed:
            return False
        self.consumed.add(approval_request_id)
        return True


def _build(
    *,
    signals,
    allowed_tools,
    max_turns=8,
    nonce=None,
    action_exists=None,
    approval_stager=None,
):
    calls: list[str] = []
    sensor = FakeSensor(Observation(capability="mon03", summary_ref="s:1", signals=signals))
    service = CapabilityTickService(
        sensor=sensor, model_gateway=FakeModelGateway(), tool_policy=StaticToolPolicyGateway()
    )

    def executor_factory(run_id, scope, intent):
        def _exec() -> str:
            calls.append(run_id)
            return f"ref:{run_id}"

        return _exec

    graph = build_capability_graph(
        service=service,
        ctx_resolver=_Resolver(allowed_tools, max_turns),
        scope_factory=FakeTenantScope,
        approval_stager=approval_stager or (lambda run_id, scope, intent: f"appr:{run_id}"),
        nonce_consumer=nonce or _Nonce(),
        executor_factory=executor_factory,
        action_exists=action_exists,
    )
    return GraphRunDriver(graph, initial_state={"steps": []}, seed_identity=True), calls


_READ = {"tool_name": "okf_search", "category": "read"}
_WRITE = {"tool_name": "propose_x", "category": "propose", "tier": "R2"}


def test_system_run_carries_stable_requester_and_tool_ids_to_approval_stage():
    captured: list[dict[str, str]] = []

    def capture(run_id, scope, intent):
        captured.append(intent)
        return f"appr:{run_id}"

    driver, _ = _build(
        signals=_WRITE,
        allowed_tools={"propose_x": "R2"},
        approval_stager=capture,
    )
    driver.drive("run-system", tenant_id="t1")

    intent = captured[0]
    assert intent["auth_type"] == "platform_service_account"
    assert intent["required_approval_role"] == "tenant"
    assert uuid.UUID(intent["requester_actor_id"])
    assert intent["tool_call_id"] == str(
        uuid.uuid5(uuid.NAMESPACE_URL, "storeos:tool-call:tc:run-system")
    )
    assert intent["preview_ref"] == "tc:run-system"


def test_read_capability_completes_without_interrupt():
    driver, calls = _build(signals=_READ, allowed_tools={"okf_search": "R1"})
    out = driver.drive("run-read", tenant_id="t1")
    assert out.done is True
    assert out.termination_reason == "completed"
    assert calls == ["run-read"]  # read=EXECUTE_SYNC → act 1회, park 0


def test_write_parks_then_resume_yes_acts_once():
    driver, calls = _build(signals=_WRITE, allowed_tools={"propose_x": "R2"})
    out1 = driver.drive("run-w", tenant_id="t1")
    assert out1.done is False
    assert out1.termination_reason == "waiting_approval"
    assert calls == []  # 승인 전 executor 0 (INV-5)

    out2 = driver.drive("run-w", resume="yes", tenant_id="t1")
    assert out2.done is True
    assert out2.termination_reason == "completed"
    assert calls == ["run-w"]  # 승인 후 act 정확히 1회


def test_write_resume_no_terminates_rejected_without_act():
    driver, calls = _build(signals=_WRITE, allowed_tools={"propose_x": "R2"})
    driver.drive("run-r", tenant_id="t1")  # park
    out = driver.drive("run-r", resume="no", tenant_id="t1")
    assert out.done is True
    assert out.termination_reason == "approval_rejected"  # INV-3 terminal
    assert calls == []  # 거부 → act 0


def test_budget_exhausted_reaches_no_act():
    driver, calls = _build(signals=_READ, allowed_tools={"okf_search": "R1"}, max_turns=1)
    out = driver.drive("run-b", tenant_id="t1")
    assert out.done is True
    assert calls == []  # budget 소진 → act 미도달(executor 0)


def test_already_consumed_nonce_bypasses_act():
    nonce = _Nonce()
    nonce.consumed.add("appr:run-x")  # 승인 nonce 선소비(크래시 후 재개 시뮬)
    driver, calls = _build(
        signals=_WRITE,
        allowed_tools={"propose_x": "R2"},
        nonce=nonce,
        action_exists=lambda _run_id, _scope, _intent: True,
    )
    driver.drive("run-x", tenant_id="t1")  # park
    out = driver.drive("run-x", resume="yes", tenant_id="t1")
    assert out.done is True
    assert calls == []  # 이미 소비 → consume_resume가 act 우회(INV-2 exactly-once)


def test_consumed_nonce_without_action_record_retries_act():
    nonce = _Nonce()
    nonce.consumed.add("appr:run-y")  # nonce는 소비됐지만 action/outbox 기록은 없음
    driver, calls = _build(
        signals=_WRITE,
        allowed_tools={"propose_x": "R2"},
        nonce=nonce,
        action_exists=lambda _run_id, _scope, _intent: False,
    )
    driver.drive("run-y", tenant_id="t1")  # park
    out = driver.drive("run-y", resume="yes", tenant_id="t1")
    assert out.done is True
    assert calls == ["run-y"]  # crash-window 보정: action 기록 없으면 act 재시도


def test_consumed_nonce_without_action_checker_defaults_to_retry():
    nonce = _Nonce()
    nonce.consumed.add("appr:run-z")
    driver, calls = _build(
        signals=_WRITE,
        allowed_tools={"propose_x": "R2"},
        nonce=nonce,
    )
    driver.drive("run-z", tenant_id="t1")
    out = driver.drive("run-z", resume="yes", tenant_id="t1")
    assert out.done is True
    assert calls == ["run-z"]


# ── 정책 드리프트 pin (deferrable ①, INV-4 sub-clause) ──


class _DriftResolver:
    """resolve 호출 순서대로 policy snapshot_hash를 바꿔 preview↔execution 드리프트를 모사."""

    def __init__(self, allowed_tools, hashes):
        self._allowed = allowed_tools
        self._hashes = iter(hashes)

    def resolve(self, run_id, scope):
        h = next(self._hashes, "H2")
        ctx = make_run_context(
            allowed_tools=self._allowed,
            run_id=run_id,
            actor_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            actor_role="agent",
            auth_type="platform_service_account",
        )
        return replace(ctx, policy=replace(ctx.policy, snapshot_hash=h))


def _build_drift(*, hashes):
    calls: list[str] = []
    service = CapabilityTickService(
        sensor=FakeSensor(Observation(capability="mon03", summary_ref="s:1", signals=_WRITE)),
        model_gateway=FakeModelGateway(),
        tool_policy=StaticToolPolicyGateway(),
    )

    def executor_factory(run_id, scope, intent):
        def _exec() -> str:
            calls.append(run_id)
            return f"ref:{run_id}"

        return _exec

    graph = build_capability_graph(
        service=service,
        ctx_resolver=_DriftResolver({"propose_x": "R2"}, hashes),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=_Nonce(),
        executor_factory=executor_factory,
    )
    return GraphRunDriver(graph, initial_state={"steps": []}, seed_identity=True), calls


def test_policy_drift_between_preview_and_execution_blocks_act():
    # resolve 순서: sense=H1, decide=H1(pin), act=H2 → 드리프트 → 집행 0(fail-closed).
    driver, calls = _build_drift(hashes=["H1", "H1", "H2"])
    driver.drive("run-d", tenant_id="t1")  # park(decide가 H1 pin)
    out = driver.drive("run-d", resume="yes", tenant_id="t1")  # act resolve→H2
    assert out.done is True
    assert out.termination_reason == "policy_drift"  # terminal(거짓 completed 아님)
    assert calls == []  # 드리프트 → executor 0


def test_no_policy_drift_executes_normally():
    # 정책 불변(H1 내내) → 드리프트 없음 → 승인 후 정상 집행 1회.
    driver, calls = _build_drift(hashes=["H1", "H1", "H1"])
    driver.drive("run-n", tenant_id="t1")
    out = driver.drive("run-n", resume="yes", tenant_id="t1")
    assert out.done is True
    assert out.termination_reason == "completed"
    assert calls == ["run-n"]  # 드리프트 없음 → 집행 1회
