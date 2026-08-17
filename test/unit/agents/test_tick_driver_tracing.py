"""에이전트 run이 관측에 남는가 (PLAN_46 Phase 5.4 · PLAN_45 C2).

**갭.** 에이전트 경로는 `graph_checkpoints`는 쓰지만 **trajectory 봉투를 내지 않았다**
(2026-08-15 실측). `ActiveRuntimeTracer.record()`가 있는데 `build_agent_tick_driver`가
부르지 않았고, `agent.run`/`agent.step`/`trace.persist`를 내는 곳은 평가 **그림자**
경로(`shadow_runtime.py`)뿐이었다.

결과가 무엇이었나: 실 tenant에서 도는 에이전트 run이 트레이스 싱크(OTel→Langfuse)에 **보이지 않고**,
`validate_terminal`의 커버리지 판정이 성립할 수 없다. 베이스라인
(`ACTIVE_TRACE_BASELINE`)은 이미 `no_action` 경로에 세 이벤트를 요구하고 있었다 —
요구는 있는데 내는 쪽이 없었다.

🔒 **checkpoint는 trace가 아니다.** `graph_checkpoints`는 재개(resume)를 위한 것이고
같은 테이블·같은 소비자가 아니다. 하나가 있다고 다른 하나가 있는 것이 아니다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agents.tick_driver import AgentNodeFailure
from src.infrastructure.composition import build_agent_tick_driver

from test.unit.agents.test_tick_driver_composition import (  # noqa: PLC2701
    _Approvals,
    _claimed,
    _ctx,
    _Gateway,
    _RecordingGraph,
    _Resolver,
    _Scope,
    _StubNotifier,
)


class _Tracer:
    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []

    def record(self, _ctx: Any, event_name: str, logical_key: str, **_kw: Any) -> None:
        self.events.append((event_name, logical_key))

    def record_guarded(self, ctx: Any, event_name: str, logical_key: str, **kw: Any) -> None:
        """tick 은 봉쇄된 발화를 쓴다(PLAN_51 Phase 1 · SC-7).

        🔒 대역이 실물과 **같은 봉쇄 의미**를 갖게 한다 — 여기서 그냥 `record` 로 위임하면
        예외가 그대로 새고, 그러면 이 파일의 실패 경로 테스트가 실물보다 관대해진다.
        """
        try:
            self.record(ctx, event_name, logical_key, **kw)
        except Exception:  # noqa: BLE001 -- 실물 `record_guarded` 와 같은 계약
            return None


def _driver(tracer: Any, graph: Any) -> Any:
    return build_agent_tick_driver(
        resolve_context=_Resolver(_ctx()),
        approvals=_Approvals(),
        gateway=_Gateway(),
        instruction_for=lambda _c: "오늘 확인할 것",
        checkpointer_for=lambda _t: None,
        graph_factory=lambda **_kw: graph,
        store_for=lambda _scope: object(),
        research_for=lambda _c, _s: (),
        notifier_for=lambda _c, _s: _StubNotifier(),
        grounding_for=lambda _c: object(),
        tracer=tracer,
        stale_sources_for=lambda: (),
    )


def test_an_agent_run_emits_the_baseline_events() -> None:
    """🔑 `agent.run` → `agent.step` → `trace.persist`.

    `ACTIVE_TRACE_BASELINE["no_action"]`이 요구하는 셋이다. 하나라도 빠지면
    `validate_terminal`이 커버리지 미달로 막는다.
    """
    tracer = _Tracer()
    _driver(tracer, _RecordingGraph())(_claimed(), _Scope())

    names = [name for name, _ in tracer.events]
    assert names[0] == "agent.run", f"첫 이벤트가 agent.run이 아닙니다: {names}"
    assert "agent.step" in names
    assert names[-1] == "trace.persist", f"마지막이 trace.persist가 아닙니다: {names}"


def test_the_run_event_comes_before_the_graph_moves() -> None:
    """🔒 `agent.run`은 그래프가 움직이기 **전에** 남는다.

    구동 중 죽으면 아무 흔적도 없이 사라진다 — "돌긴 돌았나"에 답할 수 없다.
    """
    tracer = _Tracer()
    graph = _RecordingGraph()

    class _Exploding(type(graph)):  # type: ignore[misc]
        def invoke(self, *_a: Any, **_kw: Any) -> Any:
            raise RuntimeError("노드 폭발")

    # 드라이버가 노드 예외를 `AgentNodeFailure`로 감싼다 — 그 감싸기까지 함께 고정한다.
    # (`Exception`으로 두면 감싸기가 사라져도, 엉뚱한 예외가 나도 통과한다.)
    with pytest.raises(AgentNodeFailure):
        _driver(tracer, _Exploding())(_claimed(), _Scope())

    assert [n for n, _ in tracer.events][:1] == ["agent.run"], (
        "그래프가 죽었는데 착수 흔적이 없습니다"
    )


@pytest.mark.security
def test_the_driver_refuses_to_run_without_a_tracer() -> None:
    """🚨 관측 없이 구동하지 않는다.

    기본값을 no-op으로 두면 실 tenant run이 **조용히** 관측 밖으로 나간다 —
    store·notifier·grounding과 같은 부류의 다섯 번째 사례가 된다.
    """
    driver = build_agent_tick_driver(
        resolve_context=_Resolver(_ctx()),
        approvals=_Approvals(),
        gateway=_Gateway(),
        instruction_for=lambda _c: "지시",
        checkpointer_for=lambda _t: None,
        store_for=lambda _scope: object(),
        research_for=lambda _c, _s: (),
        notifier_for=lambda _c, _s: _StubNotifier(),
        grounding_for=lambda _c: object(),
    )
    with pytest.raises(InvalidValue, match="trace"):
        driver(_claimed(), _Scope())


def test_composition_wraps_the_gateway_for_the_model_boundary() -> None:
    """짝 센서 — AST 로 조립 지점을 본다.

    런타임으로 확인하려면 실 모델을 불러야 하므로, 여기서는 `GatewayBoundModelFactory` 가
    **감싸지 않은 `gateway`** 를 받지 않는지 문법이 아니라 AST 로 고정한다.
    """
    import ast
    from pathlib import Path

    source = (Path(__file__).resolve().parents[3] / "src/infrastructure/composition.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)
    builder = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "build_agent_tick_driver"
    )
    factory_calls = [
        node
        for node in ast.walk(builder)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "GatewayBoundModelFactory"
    ]

    assert factory_calls, "센서가 대상을 못 찾았다 — 배선이 바뀌었으면 센서를 먼저 고쳐라"
    for call in factory_calls:
        passed = {kw.arg: kw.value for kw in call.keywords}
        gateway_arg = passed.get("gateway")
        assert isinstance(gateway_arg, ast.Name), "gateway 인자를 읽을 수 없다"
        assert gateway_arg.id == "traced_gateway", (
            f"모델 경계가 관측을 지나지 않는다: gateway={gateway_arg.id}"
        )
