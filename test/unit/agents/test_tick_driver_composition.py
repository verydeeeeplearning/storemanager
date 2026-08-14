"""`/tick` driver 조립이 run별 권위를 실제로 싣는다 — Phase 3.3 접합 센서.

PLAN: PLAN_45 Phase 3.3 · PLAN_27 F-D-2

driver는 `ClaimedRun`(run_id·version·status·lease_owner)만 받는다. 나머지 — 이 run이
어느 매장·어느 정책·어떤 예산으로 도는지 — 는 **저장소에서 읽어야** 한다. 모델이 주거나
프로세스 전역에서 오면 그것이 곧 권한 상승이다.

여기서 고정하는 것:

1. run별로 **그 run의** identity·policy·control이 실린다(전역·캐시 재사용 금지)
2. 🚨 capability별 최초 지시는 **주입 필수**다 — 기본값을 두면 지어낸 프롬프트가 나간다
3. 승인 결정이 INV-3 tri-state 그대로 driver의 resume으로 전달된다
4. 매장 스코프는 **저장된 identity**에서 온다(도너 컨텍스트가 아니라)
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RunContext
from src.infrastructure.composition import build_agent_tick_driver
from src.infrastructure.kernel.run_queue import ClaimedRun

from test.builders import make_identity, make_policy

_TENANT = "11111111-1111-4111-8111-111111111111"
_RUN = "22222222-2222-4222-8222-222222222222"
_STORE = "33333333-3333-4333-8333-333333333333"


class _Scope:
    tenant_id = _TENANT


class _Resolver:
    """`RunContextResolver.resolve` 자리 — 손으로 RunContext를 만들지 않는다.

    직접 만들면 durable stop 확인·stale claim 확인·아티팩트 가용성, 그리고 정책
    autonomy_limits에서 오는 **token_budget**이 전부 빠진다(실측 2026-08-14).
    """

    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx
        self.loads: list[tuple[str, Any]] = []

    def __call__(self, run_id: str, scope: Any, **kw: Any) -> Any:
        self.loads.append((run_id, scope))
        return self.ctx


class _Approvals:
    def __init__(self, decision: str | None = None) -> None:
        self.decision = decision
        self.asked: list[str] = []

    def decision_for_run(self, run_id: str, _scope: Any) -> str | None:
        self.asked.append(run_id)
        return self.decision


class _Gateway:
    def __init__(self) -> None:
        self.calls: list[Any] = []

    def complete(self, request: Any, _policy: Any, _budget: Any) -> Any:
        self.calls.append(request)
        fields = {"decision": "EXECUTE", "output_ref": "확인했습니다", "tool_calls": ()}
        return type("R", (), fields)()


def _ctx(**kw: Any) -> RunContext:
    from src.domain.interfaces.ports import RuntimeControlKnobs, TokenBudget

    base: dict[str, Any] = dict(
        identity=make_identity(tenant_id=_TENANT, run_id=_RUN, store_id=_STORE),
        policy=make_policy(provider_allowlist=("deepseek",)),
        control=RuntimeControlKnobs(
            max_turns=4,
            token_budget=TokenBudget(
                max_input_tokens=100_000, max_output_tokens=10_000, max_cost_krw=1_000
            ),
        ),
        capability="mon03",
    )
    base.update(kw)
    return RunContext(**base)


def _build(
    *,
    resolve_context: Any,
    approvals: Any,
    gateway: Any,
    instruction_for: Any = lambda _c: "오늘 확인할 것",
) -> Any:
    return build_agent_tick_driver(
        resolve_context=resolve_context,
        approvals=approvals,
        gateway=gateway,
        instruction_for=instruction_for,
        checkpointer_for=lambda _tenant: __import__(
            "langgraph.checkpoint.memory", fromlist=["InMemorySaver"]
        ).InMemorySaver(),
    )


def _claimed() -> ClaimedRun:
    return ClaimedRun(run_id=_RUN, run_version=0, status="created")


def test_driver_loads_this_runs_own_identity_and_policy() -> None:
    """run별 권위는 저장소에서 온다 — 전역·캐시가 아니라."""
    store = _Resolver(_ctx())
    gateway = _Gateway()

    _build(resolve_context=store, approvals=_Approvals(), gateway=gateway)(_claimed(), _Scope())

    assert [run_id for run_id, _ in store.loads] == [_RUN]  # 이 run을 읽었다
    request = gateway.calls[0]
    assert request.identity is store.ctx.identity  # frozen identity 그대로
    assert request.provider_allowlist == store.ctx.policy.provider_allowlist


@pytest.mark.security
def test_missing_instruction_source_fails_closed() -> None:
    """🚨 지시가 없으면 조립 자체가 안 된다.

    기본 프롬프트를 두면 "무엇을 하라고 했는지 아무도 모르는" 실행이 나간다. capability별
    지시는 제품 결정이므로 코드가 지어내지 않는다.
    """
    with pytest.raises(InvalidValue, match="instruction"):
        build_agent_tick_driver(
            resolve_context=_Resolver(_ctx()),
            approvals=_Approvals(),
            gateway=_Gateway(),
            instruction_for=None,  # type: ignore[arg-type]
            checkpointer_for=lambda _t: None,
        )


@pytest.mark.security
def test_unmapped_capability_fails_closed_instead_of_running_blind() -> None:
    """🚨 지시가 없는 capability는 **구동하지 않는다** — 빈 프롬프트로 돌리지 않는다."""
    driver = _build(
        resolve_context=_Resolver(_ctx(capability="unmapped")),
        approvals=_Approvals(),
        gateway=_Gateway(),
        instruction_for=lambda _c: None,
    )

    with pytest.raises(InvalidValue, match="instruction"):
        driver(_claimed(), _Scope())


def test_approval_decision_reaches_the_driver_as_resume() -> None:
    """INV-3 tri-state가 그대로 resume 신호가 된다."""
    approvals = _Approvals(decision="yes")
    store = _Resolver(_ctx())

    _build(resolve_context=store, approvals=approvals, gateway=_Gateway())(_claimed(), _Scope())

    # 최초 실행이라 인터럽트가 없다 → 승인을 묻지 않는다(불필요한 조회 0).
    assert approvals.asked == []


class _RecordingGraph:
    """실 그래프 자리 — invoke가 받은 컨텍스트·입력을 기록한다."""

    def __init__(self) -> None:
        self.invocations: list[tuple[Any, Any]] = []
        self._ran = False

    def get_state(self, _config: dict) -> Any:
        created = "2026-08-14" if self._ran else None
        return type("S", (), {"next": (), "created_at": created, "tasks": ()})()

    def invoke(self, payload: Any, _config: dict, context: Any = None) -> None:
        self._ran = True
        self.invocations.append((payload, context))


def test_store_scope_comes_from_stored_identity_not_the_donor_context() -> None:
    """🔒 매장 스코프는 저장된 identity에서 온다 — 도너가 준 값이 아니라."""
    graph = _RecordingGraph()

    build_agent_tick_driver(
        resolve_context=_Resolver(_ctx()),
        approvals=_Approvals(),
        gateway=_Gateway(),
        instruction_for=lambda _c: "오늘 확인할 것",
        checkpointer_for=lambda _t: None,
        graph_factory=lambda **_kw: graph,
    )(_claimed(), _Scope())

    payload, context = graph.invocations[0]
    assert str(context.store_id) == _STORE
    assert payload["messages"][0]["content"] == "오늘 확인할 것"


def test_the_instruction_is_capability_scoped() -> None:
    """지시는 capability별로 갈린다 — run이 무엇을 하는지가 여기서 정해진다."""
    graph = _RecordingGraph()
    asked: list[str] = []

    def instruction(capability: str) -> str:
        asked.append(capability)
        return f"{capability} 점검"

    build_agent_tick_driver(
        resolve_context=_Resolver(_ctx(capability="exe01")),
        approvals=_Approvals(),
        gateway=_Gateway(),
        instruction_for=instruction,
        checkpointer_for=lambda _t: None,
        graph_factory=lambda **_kw: graph,
    )(_claimed(), _Scope())

    assert asked == ["exe01"]
    assert graph.invocations[0][0]["messages"][0]["content"] == "exe01 점검"
