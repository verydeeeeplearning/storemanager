"""커널은 executor 없이 write/승인 경로를 가짜 완료로 끝내선 안 된다 (PLAN_38 app-3).

감사 application-3: EXECUTE_SYNC·승인 resume이 executor=None이면 리터럴 'side-effect'를 기록하고
COMPLETED를 반환 → write 미실행인데 성공 종료(silent no-op). fail-closed로 ExecutorRequired.
"""
import pytest
from src.application.kernel import KernelOrchestrator
from src.domain.errors import ExecutorRequired
from src.domain.interfaces.ports import ActionRiskTier, ToolDecision
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from test.builders import make_identity, make_policy, make_tool_call
from test.fakes import FakeTenantScope, InMemoryRunStore

_TENANT = "11111111-1111-1111-1111-111111111111"


class _FixedGateway:
    """authorize가 고정 kind를 반환하는 최소 fake (record_result no-op)."""

    def __init__(self, kind: str) -> None:
        self._kind = kind
        self.recorded: list[str] = []

    def authorize(self, call, policy):  # noqa: ANN001, ANN201
        return ToolDecision(kind=self._kind, reason="test")  # type: ignore[arg-type]

    def record_result(self, call_id, result):  # noqa: ANN001, ANN201
        self.recorded.append(call_id)


def _read_call(identity):  # noqa: ANN001, ANN202
    return make_tool_call(
        "okf_search", category="read", tier=ActionRiskTier.R1, identity=identity
    )


def test_execute_sync_requires_executor():
    store = InMemoryRunStore()
    orch = KernelOrchestrator(store, _FixedGateway("EXECUTE_SYNC"))
    scope = FakeTenantScope(_TENANT)
    identity = make_identity(run_id="run-sync")
    policy = make_policy(allowed_tools={"okf_search": "R1"})

    with pytest.raises(ExecutorRequired):
        orch.run(
            identity=identity, scope=scope, policy=policy,
            tool_call=_read_call(identity), executor=None,
        )
    cps = store.checkpoints("run-sync", scope)
    assert "tool_result" not in cps  # 가짜 side-effect 기록 없음
    assert "finalize_projection" not in cps  # COMPLETED 아님


def test_execute_sync_happy_path_runs_executor_once():
    calls: list[int] = []
    gw = _FixedGateway("EXECUTE_SYNC")
    orch = KernelOrchestrator(InMemoryRunStore(), gw)
    scope = FakeTenantScope(_TENANT)
    identity = make_identity(run_id="run-sync2")
    policy = make_policy(allowed_tools={"okf_search": "R1"})

    out = orch.run(
        identity=identity, scope=scope, policy=policy,
        tool_call=_read_call(identity), executor=lambda: (calls.append(1) or "ref:1"),
    )
    assert out.status == "completed"
    assert out.side_effects == ("ref:1",)
    assert calls == [1]


def test_degrade_records_explicit_marker_without_executor():
    orch = KernelOrchestrator(InMemoryRunStore(), _FixedGateway("DEGRADE"))
    scope = FakeTenantScope(_TENANT)
    identity = make_identity(run_id="run-degrade")
    policy = make_policy(allowed_tools={"okf_search": "R1"})

    out = orch.run(
        identity=identity, scope=scope, policy=policy,
        tool_call=_read_call(identity), executor=None,
    )
    # DEGRADE는 executor 불요 — 가짜 'side-effect' 리터럴 금지, 외부효과 0.
    assert out.side_effects == ()
    assert "side-effect" not in out.side_effects


def test_read_path_completes_without_executor():
    orch = KernelOrchestrator(InMemoryRunStore(), StaticToolPolicyGateway())
    scope = FakeTenantScope(_TENANT)
    identity = make_identity(run_id="run-read")
    out = orch.run(
        identity=identity, scope=scope, policy=make_policy(),
        tool_call=None, executor=None,
    )
    assert out.status == "completed"
    assert out.side_effects == ()


def test_resume_approved_requires_executor():
    store = InMemoryRunStore()
    orch = KernelOrchestrator(store, StaticToolPolicyGateway())
    scope = FakeTenantScope(_TENANT)
    identity = make_identity(run_id="run-resume")
    policy = make_policy(allowed_tools={"propose_manual": "R2"})
    write_call = make_tool_call(
        "propose_manual", category="propose", tier=ActionRiskTier.R2, identity=identity
    )
    out = orch.run(
        identity=identity, scope=scope, policy=policy, tool_call=write_call,
        approval_request_id="appr-1", resume_nonce="n1", executor=lambda: "x",
    )
    assert out.status == "waiting_approval"

    with pytest.raises(ExecutorRequired):
        orch.resume(
            run_id="run-resume", scope=scope, approved=True,
            approval_request_id="appr-1", resume_nonce="n1", executor=None,
        )
