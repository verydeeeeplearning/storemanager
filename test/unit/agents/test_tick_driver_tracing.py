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
        self.coverage_checks: list[str] = []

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

    def record_many_guarded(self, ctx: Any, specs: Any) -> None:
        """배치 발화(PLAN_51 §10.9) — 게이트웨이가 모델 호출 뒤 3건을 이것으로 묶는다.

        🔒 순서대로 `events` 에 쌓는다. 이 파일은 **무엇이 어떤 순서로** 발화되는지를 보므로
        배치를 통째로 한 항목으로 접으면 그 단언이 눈을 잃는다.
        """
        try:
            for event_name, logical_key, _kwargs in specs:
                self.record(ctx, event_name, logical_key)
        except Exception:  # noqa: BLE001 -- 실물 `record_many_guarded` 와 같은 계약
            return None

    def check_terminal_coverage(self, _ctx: Any, *, terminal_status: str) -> None:
        """Phase 6 커버리지 판정 자리 — 이 파일은 **무엇이 발화되는지**를 본다.

        🔒 대역이 이 메서드를 빼먹으면 tick 이 `AttributeError` 로 죽는다(실측: 3건 실패).
        실물 계약이 "raise 하지 않는다" 이므로 대역도 그래야 한다.
        """
        self.coverage_checks.append(terminal_status)
        return None


def _driver(tracer: Any, graph: Any) -> Any:
    return build_agent_tick_driver(
        resolve_context=_Resolver(_ctx()),
        approvals=_Approvals(),
        gateway=_Gateway(),
        instruction_for=lambda _c: "오늘 확인할 것",
        prepared_decision_for=lambda _c, _s: None,
        checkpointer_for=lambda _t: None,
        graph_factory=lambda **_kw: graph,
        store_for=lambda _scope: object(),
        research_for=lambda _c, _s: (),
        notifier_for=lambda _c, _s: _StubNotifier(),
        grounding_for=lambda _c: object(),
        # PLAN_54 C3 Phase 3·4: 집행 여부도 명시다 — 기본값으로 두면 승인 대기열이
        # 왜 비는지 아무도 모른다. 여기서는 "집행 안 한다"를 말로 한다.
        executes=lambda _c: False,
        executor_for=lambda _ctx, _scope: None,
        tracer=tracer,
        stale_sources_for=lambda: (),
        kernel_tools_for=lambda _c, _s: ((), None),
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
        prepared_decision_for=lambda _c, _s: None,
        checkpointer_for=lambda _t: None,
        store_for=lambda _scope: object(),
        research_for=lambda _c, _s: (),
        notifier_for=lambda _c, _s: _StubNotifier(),
        grounding_for=lambda _c: object(),
        # PLAN_54 C3 Phase 3·4: 집행 여부도 명시다 — 기본값으로 두면 승인 대기열이
        # 왜 비는지 아무도 모른다. 여기서는 "집행 안 한다"를 말로 한다.
        executes=lambda _c: False,
        executor_for=lambda _ctx, _scope: None,
        kernel_tools_for=lambda _c, _s: ((), None),
    )
    with pytest.raises(InvalidValue, match="trace"):
        driver(_claimed(), _Scope())


def test_composition_wraps_the_gateway_for_the_model_boundary() -> None:
    """짝 센서 — AST 로 조립 지점을 본다.

    런타임으로 확인하려면 실 모델을 불러야 하므로, 여기서는 `GatewayBoundModelFactory` 가
    **감싸지 않은 `gateway`** 를 받지 않는지 문법이 아니라 AST 로 고정한다.
    """
    import ast

    from test.support.composition_source import composition_trees

    builder = next(
        node
        for _path, _source, tree in composition_trees()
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


def test_waiting_for_approval_leaves_an_approval_gate_span() -> None:
    """🚨 SC-4 — 승인 대기에 걸린 run 에 `approval.gate` 가 남는다 (PLAN_51 Phase 4).

    `ACTIVE_TRACE_BASELINE["interrupt"]` 가 그것을 **요구**한다. 없으면 승인 대기 run 의
    커버리지가 영구 미달이고, 그 run 이 왜 멈춰 있는지 트레이스에서 읽을 수 없다.

    🔒 `trace.persist` 는 내지 않는다 — 아직 도는 run 이다(`done=False`).
    """
    tracer = _Tracer()

    class _Interrupting(_RecordingGraph):
        def get_state(self, _config: dict) -> Any:
            # 실제 승인 대기는 인터럽트를 실은 task 가 있다. 인터럽트 없이 `next` 만 남은 상태는
            # 조각 한도로 이어 가는 대기(`running`)이고 `approval.gate` 가 아니다(PLAN_70 · 4.10).
            task = type("T", (), {"interrupts": (object(),), "error": None})()
            return type(
                "S", (), {"next": ("approval",), "created_at": "2026-08-17", "tasks": (task,)}
            )()

    outcome = _driver(tracer, _Interrupting())(_claimed(), _Scope())

    names = [name for name, _ in tracer.events]
    assert "approval.gate" in names, f"승인 대기 흔적이 없다: {names}"
    assert "trace.persist" not in names, "아직 도는 run 에 종결 이벤트를 찍으면 완결로 보인다"
    assert outcome.done is False


def test_a_run_that_continues_on_the_next_tick_is_not_an_approval_gate() -> None:
    """조각 한도로 다음 tick 에 이어 가는 대기(`running`)는 승인과 무관하다 (PLAN_70 · 4.10).

    평가(`mon03_semantic`)가 `approval.gate` 를 '효과 이벤트'로 읽으므로, 승인이 아닌 대기에
    그 이름을 붙이면 효과가 없는 run 이 효과가 있는 것처럼 보인다.
    """
    tracer = _Tracer()

    class _Pending(_RecordingGraph):
        def get_state(self, _config: dict) -> Any:
            return type("S", (), {"next": ("tools",), "created_at": "2026-10-08", "tasks": ()})()

    outcome = _driver(tracer, _Pending())(_claimed(), _Scope())

    names = [name for name, _ in tracer.events]
    assert (outcome.done, outcome.termination_reason) == (False, "running")
    assert "approval.gate" not in names, names
    assert "trace.persist" not in names, names


def test_a_failed_run_leaves_a_guardrail_block() -> None:
    """실패 종결은 `guardrail.block` → `trace.persist` 다.

    `_terminal` 이 `failed` 에도 `done=True` 를 주므로 `trace.persist` 는 오늘도 나간다.
    빠진 것은 **실패 표시**였고, 그것이 없으면 커버리지가 실패 run 을 성공 경로로 읽는다.
    """
    tracer = _Tracer()

    class _Failing(_RecordingGraph):
        def get_state(self, _config: dict) -> Any:
            task = type("T", (), {"error": RuntimeError("node died")})()
            return type("S", (), {"next": (), "created_at": "2026-08-17", "tasks": (task,)})()

    _driver(tracer, _Failing())(_claimed(), _Scope())

    names = [name for name, _ in tracer.events]
    assert "guardrail.block" in names, f"실패 종결 흔적이 없다: {names}"
    assert names.index("guardrail.block") < names.index("trace.persist")


def test_completion_does_not_emit_driver_call() -> None:
    """🔒 `driver.call` 을 완료 신호로 쓰지 않는다 (검토 V-3 · SPEC:1290).

    그 어휘의 필수 속성은 driver name·endpoint class·retry·degraded·latency 로 **외부 드라이버
    호출**을 뜻한다. "tick 이 끝났다" 에 붙이면 SPEC 위반이고, 카나리 승격이 완료 run 을
    `sync_success`(9종 요구)로 읽어 **전부 error 로 센다**(R-10).

    실측: 이 레포의 외부 드라이버는 **배치 경로**(`ingest_bizinfo_grants`·`run_source_watch`)에서
    돈다 — 전역 행이고 run 컨텍스트가 없다. 즉 에이전트 run 은 구조적으로 `driver.call` 을
    낼 수 없고, 낼 필요도 없다: 커버리지 추론이 `model.turn` 만 보고 `model_no_action` 으로
    보낸다(`runtime_trace.py:232-233`).
    """
    tracer = _Tracer()

    _driver(tracer, _RecordingGraph())(_claimed(), _Scope())

    assert "driver.call" not in [name for name, _ in tracer.events]
