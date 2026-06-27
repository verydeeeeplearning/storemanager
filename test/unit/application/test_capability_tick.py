"""CapabilityTickService — sense/decide/act 한 경로 (PLAN_38 F-D-1). DB 불요 단위.

(a) complete 정확히 1회·non-null PrivacyDecision
(b) DENY 단락 — executor 0
(c) interrupt-kind needs_approval — side-effect 0
(d) sync-kind — executor 1회
(e) max_turns=1 → BUDGET_EXHAUSTED — authorize 미도달
(f) 모델 BLOCK(privacy 부재/거부) → blocked·act skip
"""

from dataclasses import replace

import pytest
from src.application.capability_tick import CapabilityTickService
from src.domain.errors import ExecutorRequired, InvalidValue
from src.domain.interfaces.ports import ModelDecision, Observation, TerminationReason
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_run_context
from test.fakes import FakeModelGateway, FakeOutbox, FakeSensor


def _service(*, sensor, gateway, tool_policy=None):
    return CapabilityTickService(
        sensor=sensor,
        model_gateway=gateway,
        tool_policy=tool_policy or StaticToolPolicyGateway(),
    )


def _obs(**signals):
    return Observation(capability="mon03", summary_ref="s:1", signals=signals)


def test_a_complete_called_once_with_privacy():
    gw = FakeModelGateway()
    ctx = make_run_context(allowed_tools={"okf_search": "R1"})
    svc = _service(sensor=FakeSensor(_obs(tool_name="okf_search", category="read")), gateway=gw)
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    assert gw.calls == 1  # 모델 정확히 1회
    assert gw.last_request.privacy_decision is not None  # PrivacyDecision 포함 ModelRequest
    assert decide.termination_reason == TerminationReason.COMPLETED
    assert decide.tool_decision is not None and decide.tool_decision.kind == "EXECUTE_SYNC"


def test_e_budget_exhausted_blocks_authorize():
    ctx = make_run_context(allowed_tools={"okf_search": "R1"}, max_turns=1)
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="okf_search", category="read")), gateway=FakeModelGateway()
    )
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    assert decide.termination_reason == TerminationReason.BUDGET_EXHAUSTED
    assert decide.tool_decision is None  # 게이트 미도달(budget 종료)


def test_model_usage_budget_exhausted_blocks_authorize():
    ctx = make_run_context(allowed_tools={"okf_search": "R1"})
    policy = StaticToolPolicyGateway()
    gw = FakeModelGateway(
        usage={
            "input_tokens": 200_000,
            "output_tokens": 0,
            "model_name": "gpt-4o-mini",
            "latency_ms": 0,
            "estimated_cost_krw": 0,
        }
    )
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="okf_search", category="read")),
        gateway=gw,
        tool_policy=policy,
    )

    decide = svc.decide(ctx, svc.sense(ctx, object()))

    assert decide.termination_reason == TerminationReason.BUDGET_EXHAUSTED
    assert decide.tool_decision is None
    assert policy.audit == []  # measured model usage stops before ToolPolicyGateway.authorize


def test_f_model_block_skips_act():
    gw = FakeModelGateway(forced=ModelDecision.BLOCK)
    ctx = make_run_context(allowed_tools={"okf_search": "R1"})
    svc = _service(sensor=FakeSensor(_obs(tool_name="okf_search", category="read")), gateway=gw)
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    assert decide.blocked is True
    assert decide.termination_reason == TerminationReason.MODEL_BLOCKED
    assert decide.tool_decision is None
    out = FakeOutbox()
    act = svc.act(decide, executor=out)
    assert act.executed is False
    assert out.calls == []  # 모델 BLOCK → act 미실행(egress-0)


def test_b_deny_short_circuits_executor():
    ctx = make_run_context(allowed_tools={})  # okf_search 미등록 → DENY
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="okf_search", category="read")), gateway=FakeModelGateway()
    )
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    assert decide.termination_reason == TerminationReason.POLICY_DENIED
    assert decide.tool_decision.kind == "DENY"
    out = FakeOutbox()
    act = svc.act(decide, executor=out)
    assert act.denied is True
    assert out.calls == []


def test_c_interrupt_kind_needs_approval_no_side_effect():
    ctx = make_run_context(allowed_tools={"propose_manual": "R2"})
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="propose_manual", category="propose", tier="R2")),
        gateway=FakeModelGateway(),
    )
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    assert decide.tool_decision.kind == "STAGE_AND_INTERRUPT"
    out = FakeOutbox()
    act = svc.act(decide, executor=out)
    assert act.needs_approval is True
    assert out.calls == []  # 승인 전 side-effect 0


def test_d_sync_kind_runs_executor_once():
    ctx = make_run_context(allowed_tools={"okf_search": "R1"})
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="okf_search", category="read")), gateway=FakeModelGateway()
    )
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    out = FakeOutbox()
    act = svc.act(decide, executor=out)
    assert act.executed is True
    assert act.side_effect == out.calls[0]
    assert len(out.calls) == 1


def test_execute_sync_requires_executor_fail_closed():
    ctx = make_run_context(allowed_tools={"okf_search": "R1"})
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="okf_search", category="read")), gateway=FakeModelGateway()
    )
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    with pytest.raises(ExecutorRequired):
        svc.act(decide, executor=None)


# ── 프라이버시 데이터분류 게이트 (architect Concern A) ──


def test_confidential_capability_marks_request_non_transferable():
    # 민감 capability(peo01)는 data_class=confidential·transfer 미허용으로 합성된다.
    gw = FakeModelGateway()
    ctx = make_run_context(capability="peo01", allowed_tools={"okf_search": "R1"})
    svc = _service(sensor=FakeSensor(_obs(tool_name="okf_search", category="read")), gateway=gw)
    svc.decide(ctx, svc.sense(ctx, object()))
    assert gw.last_request.data_class == "confidential"
    assert gw.last_request.privacy_decision.allowed_provider_transfer is False


def test_confidential_engages_real_gateway_redaction():
    # 실 StaticModelGateway: 민감+transfer 미허용 → EXECUTE 아님(REDACT_AND_EXECUTE).
    gw = StaticModelGateway(provider=lambda payload: "out:x")
    ctx = make_run_context(capability="peo01", allowed_tools={"okf_search": "R1"})
    svc = _service(sensor=FakeSensor(_obs(tool_name="okf_search", category="read")), gateway=gw)
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    assert decide.model_result.decision == ModelDecision.REDACT_AND_EXECUTE


def test_internal_capability_executes_on_real_gateway():
    # 비민감(mon03=internal) → 실 gateway EXECUTE(redact 없음).
    gw = StaticModelGateway(provider=lambda payload: "out:x")
    ctx = make_run_context(capability="mon03", allowed_tools={"okf_search": "R1"})
    svc = _service(sensor=FakeSensor(_obs(tool_name="okf_search", category="read")), gateway=gw)
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    assert decide.model_result.decision == ModelDecision.EXECUTE


def test_unmapped_capability_defaults_confidential():
    gw = FakeModelGateway()
    ctx = make_run_context(capability="unknown_cap", allowed_tools={"okf_search": "R1"})
    svc = _service(sensor=FakeSensor(_obs(tool_name="okf_search", category="read")), gateway=gw)
    svc.decide(ctx, svc.sense(ctx, object()))
    assert gw.last_request.data_class == "confidential"  # 미매핑 → 보수적


def test_sensor_data_class_hint_overrides_capability_default():
    gw = FakeModelGateway()
    ctx = make_run_context(capability="mon03", allowed_tools={"okf_search": "R1"})
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="okf_search", category="read", data_class="restricted")),
        gateway=gw,
    )
    svc.decide(ctx, svc.sense(ctx, object()))
    assert gw.last_request.data_class == "restricted"  # sensor 신호가 capability 기본을 덮어씀


# ── 추가 경로 커버리지 (architect 권고) ──


def test_token_budget_none_fails_closed():
    ctx = make_run_context(allowed_tools={"okf_search": "R1"})
    ctx = replace(ctx, control=replace(ctx.control, token_budget=None))
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="okf_search", category="read")), gateway=FakeModelGateway()
    )
    with pytest.raises(InvalidValue):
        svc.decide(ctx, svc.sense(ctx, object()))


def test_no_tool_signal_completes_without_gate():
    # signals는 있으나 tool_name 없음 → 모델콜 후 게이트할 tool 없음 → COMPLETED·tool_decision None.
    gw = FakeModelGateway()
    ctx = make_run_context(allowed_tools={})
    svc = _service(sensor=FakeSensor(_obs(data_class="internal")), gateway=gw)
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    assert gw.calls == 1  # 신호는 있어 모델콜은 발생(단락 아님)
    assert decide.termination_reason == TerminationReason.COMPLETED
    assert decide.tool_decision is None
    out = FakeOutbox()
    assert svc.act(decide, executor=out).executed is False
    assert out.calls == []


def test_empty_observation_short_circuits_model_call():
    # deferrable ④: 신호 0 관측(no-op) → 유료 모델콜 단락 + COMPLETED(model_result None).
    gw = FakeModelGateway()
    ctx = make_run_context(allowed_tools={})
    svc = _service(sensor=FakeSensor(_obs()), gateway=gw)  # _obs()=빈 signals
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    assert gw.calls == 0  # 모델콜 0(유료콜 절약)
    assert decide.termination_reason == TerminationReason.COMPLETED
    assert decide.model_result is None
    assert decide.tool_decision is None


def test_sense_injected_sensor_overrides_default():
    # F-D-4: 주입 sensor가 기본 self.sensor를 덮어쓴다(레지스트리 dispatch seam).
    default = FakeSensor(_obs(tool_name="default_tool", category="read"))
    injected = FakeSensor(_obs(tool_name="injected_tool", category="read"))
    svc = _service(sensor=default, gateway=FakeModelGateway())
    obs = svc.sense(make_run_context(), object(), sensor=injected)
    assert obs.signals["tool_name"] == "injected_tool"
    assert injected.calls == 1 and default.calls == 0


def test_commit_enqueue_after_approval_needs_approval():
    # commit category → ENQUEUE_OUTBOX_AFTER_APPROVAL → needs_approval·side-effect 0.
    ctx = make_run_context(allowed_tools={"commit_grant": "R3"})
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="commit_grant", category="commit", tier="R3")),
        gateway=FakeModelGateway(),
    )
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    assert decide.tool_decision.kind == "ENQUEUE_OUTBOX_AFTER_APPROVAL"
    out = FakeOutbox()
    act = svc.act(decide, executor=out)
    assert act.needs_approval is True
    assert out.calls == []


def test_unknown_tool_category_raises_fail_closed():
    ctx = make_run_context(allowed_tools={"okf_search": "R1"})
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="okf_search", category="bogus")),
        gateway=FakeModelGateway(),
    )
    with pytest.raises(InvalidValue):
        svc.decide(ctx, svc.sense(ctx, object()))


def test_sensor_data_class_hint_cannot_downgrade_capability_default():
    gw = FakeModelGateway()
    ctx = make_run_context(capability="peo01", allowed_tools={"okf_search": "R1"})
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="okf_search", category="read", data_class="public")),
        gateway=gw,
    )
    svc.decide(ctx, svc.sense(ctx, object()))
    assert gw.last_request.data_class == "confidential"


def test_tool_tier_comes_from_policy_not_sensor_signal():
    ctx = make_run_context(allowed_tools={"propose_manual": "R2"})
    svc = _service(
        sensor=FakeSensor(_obs(tool_name="propose_manual", category="propose", tier="R1")),
        gateway=FakeModelGateway(),
    )
    decide = svc.decide(ctx, svc.sense(ctx, object()))
    assert decide.tool_call is not None
    assert decide.tool_call.action_risk_tier.value == "R2"
    assert decide.tool_decision is not None
    assert decide.tool_decision.kind == "STAGE_AND_INTERRUPT"
