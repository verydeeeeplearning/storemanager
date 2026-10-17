"""실행 한도의 관계: 조각 한도는 이어 가고, run 전체 한도가 끝을 정한다. PLAN_70 Phase 4.

## 결함

`recursion_limit` 60은 한 번의 `graph.invoke` 가 처리하는 그래프 단계 수다. 모델 호출 약 11~14회에
닿아서 모델 호출 상한 400보다 먼저 걸렸고, 닿으면 `GraphRecursionError` 가 일반 실패(`tool_error`,
`failed`)로 기록됐다. 모델 호출 상한에 닿아도 같은 일반 실패였다. 종료 사유로는 어느 한도였는지
알 수 없었다. 그렇다고 `recursion_limit` 을 400 호출 분량으로 올리면 한 번의 `/tick` 요청이 수
시간 동안 돌 수 있어 요청 제한(900초)과 lease(600초)를 넘긴다.

## 4.0 결정 (선택지 b)

- 모델 호출 상한 400은 그대로다. 체크포인트에 쌓인 `ModelCallBudget` 이 run 전체를 맡는다.
- `recursion_limit` 은 한 tick 에서 처리하는 **조각**의 크기다. 조각 한도에 닿으면 실패가 아니라
  다음 tick 이 체크포인트에서 이어 가는 대기로 기록한다. 재시도 실패 횟수를 늘리지 않는다.
- 모델 호출 상한에 닿으면 `budget_exhausted`, 폭주 제동이 멈추면 `failed` 로 기록하고 한도 종류를
  종료 사유와 감사 기록(`graph_checkpoints.event_name`)에 남긴다.

## 이 파일이 재는 것

조각 대기, 재개를 건너는 누적, 한도 종류별 종료 사유, 조각 크기가 단계 수와 요청 제한 안에 드는지,
`AGENT_RECURSION_LIMIT` 환경 변수가 사라졌는지.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.store.memory import InMemoryStore
from src.domain.agents.errors import RunLimitReachedError
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents import tick_driver
from src.infrastructure.agents.apps import (
    DEFAULT_MAX_MODEL_CALLS,
    build_concierge_agent,
    build_patrol_agent,
)
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.middleware.runaway_brake import RunawayBrakeMiddleware
from src.infrastructure.agents.tick_driver import (
    AGENT_PIECE_MODEL_CALLS,
    DEFAULT_RECURSION_LIMIT,
    AgentGraphDriver,
    AgentNodeFailure,
    piece_recursion_limit,
    steps_per_model_call,
)
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.tick import DriveOutcome
from typing_extensions import TypedDict

from test.support.models import ScriptedChatModel, final_message, tool_call_message

_TENANT = "11111111-1111-4111-8111-111111111111"
_RUN = "22222222-2222-4222-8222-222222222222"
_REPO = Path(__file__).resolve().parents[3]


class _Scope:
    tenant_id = _TENANT


def _claimed() -> ClaimedRun:
    return ClaimedRun(run_id=_RUN, run_version=0, status="running")


def _container(*, brake: RunawayBrakeMiddleware | None = None) -> Any:
    return build_container(
        store=InMemoryStore(),
        run_guard=RunAuthorityMiddleware(assert_runnable=lambda: None),
        runaway_brake=brake,
    )


def _looping_model(turns: int) -> ScriptedChatModel:
    """`retrieve_criteria` 를 같은 인자로 `turns` 번 부른 뒤 끝나는 모델. 호출 id 는 모두 다르다."""
    calls = [
        tool_call_message("retrieve_criteria", {"store_id": "x"}, f"call-{n}") for n in range(turns)
    ]
    return ScriptedChatModel(responses=[*calls, final_message("끝")], calls=[])


def _driver(graph: Any, *, piece: bool = True, seeds: list[str] | None = None) -> AgentGraphDriver:
    def initial(_c: Any, _s: Any) -> dict[str, Any]:
        if seeds is not None:
            seeds.append("seed")
        return {"messages": [{"role": "user", "content": "점검"}]}

    return AgentGraphDriver(
        graph=graph,
        context_for=lambda _c, _s: StoreOsContext(store_id=StoreId("store-001")),
        initial_input=initial,
        piece_limit=piece_recursion_limit(graph) if piece else None,
    )


def _drive_to_the_end(driver: AgentGraphDriver, *, pieces: int = 300) -> list[DriveOutcome]:
    """run 이 끝날 때까지 tick 을 되풀이한다. 각 호출이 tick 하나다."""
    outcomes: list[DriveOutcome] = []
    for _ in range(pieces):
        outcome = driver(_claimed(), _Scope())
        outcomes.append(outcome)
        if outcome.done:
            return outcomes
    raise AssertionError(f"{pieces} tick 안에 끝나지 않았다")


# ---------------------------------------------------------------------------
# 조각 한도는 실패가 아니라 대기다
# ---------------------------------------------------------------------------


def test_a_piece_limit_hit_is_a_pending_run_not_a_failure() -> None:
    model = _looping_model(10)
    seeds: list[str] = []
    graph = build_patrol_agent(_container(), model=model, checkpointer=InMemorySaver())

    outcomes = _drive_to_the_end(_driver(graph, seeds=seeds))

    *waiting, last = outcomes
    assert len(waiting) >= 2, "10번 도구를 부르는 run 이 조각 하나에 끝났다 - 조각이 너무 크다"
    for outcome in waiting:
        assert (outcome.done, outcome.termination_reason) == (False, "running")
        assert outcome.event_name == "agent.piece_limit"
    assert (last.done, last.termination_reason) == (True, "completed")
    assert len(model.calls) == 11, "조각을 건너 이어 가도 모델 호출이 중복되지 않는다"
    assert seeds == ["seed"], "재개는 최초 입력을 다시 넣지 않는다"


_FRESH = SimpleNamespace(created_at=None, next=(), tasks=(), interrupts=(), config=None)


def _after_piece(*, next_nodes: tuple[str, ...], interrupts: tuple[object, ...]) -> SimpleNamespace:
    tasks = (SimpleNamespace(interrupts=interrupts, error=None),) if interrupts else ()
    return SimpleNamespace(
        created_at="2026-10-08T00:00:00Z", next=next_nodes, tasks=tasks, interrupts=(), config=None
    )


class _RecursingGraph:
    """첫 상태는 최초 상태이고, `invoke` 는 조각 한도 오류를 내며, 그 뒤 상태는 `after` 다."""

    def __init__(self, after: SimpleNamespace) -> None:
        self._after = after
        self.invocations = 0

    def get_state(self, _config: Any) -> SimpleNamespace:
        return _FRESH if self.invocations == 0 else self._after

    def invoke(self, *_args: Any, **_kwargs: Any) -> Any:
        self.invocations += 1
        raise GraphRecursionError("limit")


def _recursing_driver(after: SimpleNamespace) -> AgentGraphDriver:
    return AgentGraphDriver(
        graph=_RecursingGraph(after),
        context_for=lambda _c, _s: StoreOsContext(store_id=StoreId("store-001")),
        initial_input=lambda _c, _s: {"messages": []},
        piece_limit=18,
    )


def test_a_piece_limit_with_somewhere_to_continue_is_a_pending_run() -> None:
    """대조군: 이어 갈 노드가 있고 인터럽트가 없으면 대기다."""
    outcome = _recursing_driver(_after_piece(next_nodes=("tools",), interrupts=()))(
        _claimed(), _Scope()
    )

    assert (outcome.done, outcome.termination_reason) == (False, "running")


@pytest.mark.parametrize(
    ("label", "after"),
    [
        ("이어 갈 노드가 없다", _after_piece(next_nodes=(), interrupts=())),
        ("인터럽트가 걸려 있다", _after_piece(next_nodes=("tools",), interrupts=(object(),))),
    ],
)
def test_a_piece_limit_without_a_valid_continuation_is_not_disguised_as_waiting(
    label: str, after: SimpleNamespace
) -> None:
    """조각 한도가 만들 수 없는 모양(승인 대기, 이어 갈 곳 없음)은 대기로 위장하지 않고 실패다."""
    with pytest.raises(AgentNodeFailure):
        _recursing_driver(after)(_claimed(), _Scope())


def test_recursion_at_a_durable_end_boundary_finishes_without_another_model_call():
    after = _after_piece(next_nodes=(), interrupts=())
    after.metadata = {"source": "loop", "step": 18}
    after.values = {"messages": [final_message("확인 결과를 정리했습니다.")]}
    driver = _recursing_driver(after)
    first = driver(_claimed(), _Scope())
    assert first.done and first.termination_reason == "completed"
    assert driver(_claimed(), _Scope()).termination_reason == "completed"
    assert driver.graph.invocations == 1


@pytest.mark.parametrize("state_kind", ["input", "tool_call", "missing_messages", "failed_task"])
def test_a_nonterminal_or_failed_boundary_is_not_made_complete_by_recursion(state_kind):
    after = _after_piece(next_nodes=(), interrupts=())
    after.metadata = {"source": "loop", "step": 18}
    after.values = {"messages": [final_message("정리했습니다.")]}
    if state_kind == "input":
        after.metadata["source"] = "input"
    elif state_kind == "tool_call":
        after.values["messages"] = [tool_call_message("pending", {}, "pending-one")]
    elif state_kind == "missing_messages":
        after.values = {}
    else:
        after.tasks = (SimpleNamespace(error="failed", interrupts=()),)
    with pytest.raises(AgentNodeFailure):
        _recursing_driver(after)(_claimed(), _Scope())


class _Executor:
    def execute(self, store_id: Any, action: str, detail: str) -> str:
        return f"실행됨: {action}"


def _graph(kind: str, model: ScriptedChatModel, container: Any, **kwargs: Any) -> Any:
    if kind == "patrol":
        return build_patrol_agent(container, model=model, checkpointer=InMemorySaver(), **kwargs)
    return build_concierge_agent(
        container, model=model, executor=_Executor(), checkpointer=InMemorySaver(), **kwargs
    )


@pytest.mark.parametrize("kind", ["patrol", "concierge"])
def test_each_piece_holds_the_model_calls_the_run_window_allows(kind: str) -> None:
    """조각마다 모델 호출이 `AGENT_PIECE_MODEL_CALLS` 번을 넘지 않는다. 단계 수가 달라도 같다."""
    model = _looping_model(40)
    graph = _graph(kind, model, _container())
    driver = _driver(graph)
    per_piece: list[int] = []
    before = 0

    for _ in range(60):
        outcome = driver(_claimed(), _Scope())
        per_piece.append(len(model.calls) - before)
        before = len(model.calls)
        if outcome.done:
            break

    assert outcome.done
    assert max(per_piece) <= AGENT_PIECE_MODEL_CALLS, per_piece
    assert sorted(per_piece)[len(per_piece) // 2] == AGENT_PIECE_MODEL_CALLS, (
        "조각이 너무 작다 - 대부분의 조각이 모델 호출을 4번 담아야 한다",
        per_piece,
    )
    assert sum(per_piece) == 41


def test_the_model_call_cap_counts_across_pieces() -> None:
    """상한은 재개를 건너 누적된다. 조각마다 다시 0 에서 세면 400은 의미가 없다."""
    cap = 10
    model = _looping_model(40)
    graph = build_patrol_agent(
        _container(), model=model, checkpointer=InMemorySaver(), max_model_calls=cap
    )

    outcomes = _drive_to_the_end(_driver(graph))

    assert len(outcomes) >= 3, "상한이 조각 안에서 세어졌다"
    assert len(model.calls) == cap
    last = outcomes[-1]
    assert (last.done, last.termination_reason) == (True, "budget_exhausted")
    assert last.event_name == "agent.limit.model_calls"


def test_the_production_cap_is_still_400() -> None:
    """2026-08-19 사용자 결정. 조각 크기를 정하며 이 값을 건드리지 않는다."""
    assert DEFAULT_MAX_MODEL_CALLS == 400


# ---------------------------------------------------------------------------
# 한도 종류가 종료 사유와 감사 기록에 남는다
# ---------------------------------------------------------------------------


def test_the_repeat_brake_ends_the_run_as_failed_with_its_kind() -> None:
    # 결과가 같으면 진전 없음 제동이 먼저 걸리므로 그것은 크게 열어 둔 상태다.
    brake = RunawayBrakeMiddleware(max_repeated_tool_calls=6, max_no_progress_turns=1000)
    model = _looping_model(40)
    graph = build_patrol_agent(_container(brake=brake), model=model, checkpointer=InMemorySaver())

    outcomes = _drive_to_the_end(_driver(graph))

    last = outcomes[-1]
    assert (last.done, last.termination_reason) == (True, "failed")
    assert last.event_name == "agent.limit.repeated_tool_calls"
    assert len(model.calls) == 7, "6번 허용하고 7번째 요청(모델 호출 7번째)에서 멈춘다"


def test_the_no_progress_brake_ends_the_run_as_failed_with_its_kind() -> None:
    brake = RunawayBrakeMiddleware(max_repeated_tool_calls=1000, max_no_progress_turns=5)
    model = _looping_model(40)
    graph = build_patrol_agent(_container(brake=brake), model=model, checkpointer=InMemorySaver())

    outcomes = _drive_to_the_end(_driver(graph))

    last = outcomes[-1]
    assert (last.done, last.termination_reason) == (True, "failed")
    assert last.event_name == "agent.limit.no_progress_turns"


def test_the_brake_counts_across_pieces_like_one_run() -> None:
    """조각을 나눠도 멈추는 호출 수가 같다. 계수가 조각마다 0 에서 시작하면 제동이 무력해진다."""
    queries = 8

    def calls_until_stop(piece: bool) -> int:
        brake = RunawayBrakeMiddleware(max_repeated_tool_calls=queries, max_no_progress_turns=1000)
        model = _looping_model(60)
        graph = build_patrol_agent(
            _container(brake=brake), model=model, checkpointer=InMemorySaver()
        )
        outcomes = _drive_to_the_end(_driver(graph, piece=piece))
        assert outcomes[-1].event_name == "agent.limit.repeated_tool_calls"
        return len(model.calls)

    assert calls_until_stop(piece=True) == calls_until_stop(piece=False) == queries + 1


def _subclasses(base: type) -> set[type]:
    found: set[type] = set()
    for sub in base.__subclasses__():
        found.add(sub)
        found |= _subclasses(sub)
    return found


def test_every_limit_kind_has_a_termination_reason() -> None:
    """한도를 새로 만들면 종료 사유를 정해야 한다. 표에 없으면 시험이 먼저 빨개진다."""
    import src.infrastructure.agents.middleware.guardrails  # noqa: F401
    import src.infrastructure.agents.middleware.runaway_brake  # noqa: F401

    kinds = {cls.limit_kind for cls in _subclasses(RunLimitReachedError)}

    assert kinds == {"model_calls", "repeated_tool_calls", "no_progress_turns", "subagent_calls"}
    assert set(tick_driver._LIMIT_TERMINATION) == kinds
    assert set(tick_driver._LIMIT_TERMINATION.values()) <= {"budget_exhausted", "failed"}
    assert tick_driver._LIMIT_TERMINATION["model_calls"] == "budget_exhausted"
    assert tick_driver._LIMIT_TERMINATION["subagent_calls"] == "budget_exhausted"


# ---------------------------------------------------------------------------
# 조각 없는 driver(업무 엔진)는 이전 동작 그대로다
# ---------------------------------------------------------------------------


_COUNT_PIECE = 18


class _LoopState(TypedDict, total=False):
    count: int


def _counting_graph(target: int) -> Any:
    def step(state: _LoopState) -> _LoopState:
        return {"count": state.get("count", 0) + 1}

    def route(state: _LoopState) -> str:
        return "again" if state.get("count", 0) < target else "done"

    builder: Any = StateGraph(_LoopState)
    builder.add_node("step", step)
    builder.add_edge(START, "step")
    builder.add_conditional_edges("step", route, {"again": "step", "done": END})
    return builder.compile(checkpointer=InMemorySaver())


def _count_driver(graph: Any, *, piece_limit: int | None) -> AgentGraphDriver:
    return AgentGraphDriver(
        graph=graph,
        context_for=lambda _c, _s: None,
        initial_input=lambda _c, _s: {"count": 0},
        piece_limit=piece_limit,
    )


def test_without_a_piece_limit_the_hard_cap_still_fails_the_run() -> None:
    """업무 엔진 경로는 조각을 쓰지 않는다. 끝나지 않는 그래프를 틱마다 이어 가면 끝이 없다."""
    graph = _counting_graph(DEFAULT_RECURSION_LIMIT * 2)

    with pytest.raises(AgentNodeFailure, match="GraphRecursionError"):
        _count_driver(graph, piece_limit=None)(_claimed(), _Scope())


def test_with_a_piece_limit_the_same_graph_continues_to_the_end() -> None:
    target = DEFAULT_RECURSION_LIMIT * 2
    graph = _counting_graph(target)
    driver = _count_driver(graph, piece_limit=_COUNT_PIECE)

    outcomes = _drive_to_the_end(driver)

    assert len(outcomes) > 2
    assert outcomes[-1].termination_reason == "completed"
    state = graph.get_state({"configurable": {"thread_id": f"{_TENANT}:{_RUN}"}})
    assert state.values["count"] == target


# ---------------------------------------------------------------------------
# 조각 크기: 단계 수와 요청 제한
# ---------------------------------------------------------------------------


def test_the_steps_per_model_call_are_counted_from_the_assembled_graph() -> None:
    """middleware 훅이 늘면 모델 호출당 단계가 늘고 조각 크기가 따라 바뀐다.

    상수로 적지 않고 조립된 그래프에서 센다. patrol 은 5(`RunAuthority.before_model`,
    `ModelCallBudget.before_model`, `IdentityOutputGuard.after_model`), concierge 는 6(HITL
    `after_model` 이 더해진다). 폭주 제동과 매장 범위는 `wrap_tool_call` 이라 노드를 더하지 않는다.
    """
    brake = RunawayBrakeMiddleware(max_repeated_tool_calls=30, max_no_progress_turns=20)
    container = _container(brake=brake)
    model = ScriptedChatModel(responses=[final_message("끝")], calls=[])

    patrol = _graph("patrol", model, container)
    concierge = _graph("concierge", model, container)

    assert steps_per_model_call(patrol) == 5
    assert steps_per_model_call(concierge) == 6


def test_the_brake_and_the_scope_add_no_steps() -> None:
    model = ScriptedChatModel(responses=[final_message("끝")], calls=[])
    guard = RunAuthorityMiddleware(assert_runnable=lambda: None)
    bare = build_container(store=InMemoryStore(), run_guard=guard)
    braked = _container(
        brake=RunawayBrakeMiddleware(max_repeated_tool_calls=3, max_no_progress_turns=3)
    )

    assert steps_per_model_call(_graph("patrol", model, braked)) == steps_per_model_call(
        _graph("patrol", model, bare)
    )


@pytest.mark.parametrize(("kind", "expected"), [("patrol", 18), ("concierge", 22)])
def test_the_piece_recursion_limit_leaves_room_for_the_two_extra_steps(
    kind: str, expected: int
) -> None:
    """한 번의 `invoke` 는 `recursion_limit + 2` 단계를 실행한다(설치본 실측). 그 2를 뺀다."""
    model = ScriptedChatModel(responses=[final_message("끝")], calls=[])
    graph = _graph(kind, model, _container())

    assert piece_recursion_limit(graph) == AGENT_PIECE_MODEL_CALLS * steps_per_model_call(graph) - 2
    assert piece_recursion_limit(graph) == expected


def test_a_piece_fits_the_outer_run_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """조각 하나가 최악의 공급자 지연에서도 run 창, lease, tick 요청 제한 안에 든다.

    `parts._outer_run_timing_from_env` 는 run 하나가 `INNER_AGENT_MAX_TURNS` 번의 모델 호출을 최악의
    공급자 창으로 쓴다고 가정하고 lease 와 요청 제한을 검증한다. 조각이 그 가정보다 모델 호출을 더
    담으면 요청이 먼저 끊기고, lease 만료로 재claim 되어 재시도 실패 횟수가 쌓인다.
    """
    from src.infrastructure.composition import parts

    for key in (
        "DEEPSEEK_TIMEOUT_S",
        "DEEPSEEK_MAX_RETRIES",
        "INNER_AGENT_MAX_TURNS",
        "OUTER_RUN_LEASE_SECONDS",
        "TICK_REQUEST_TIMEOUT_SECONDS",
        "TICK_LIVE_RUNS_PER_REQUEST",
    ):
        monkeypatch.delenv(key, raising=False)
    timing = parts._outer_run_timing_from_env()
    provider_window = timing.run_window_seconds / timing.inner_max_turns

    worst_piece_seconds = AGENT_PIECE_MODEL_CALLS * provider_window

    assert AGENT_PIECE_MODEL_CALLS <= timing.inner_max_turns
    assert worst_piece_seconds <= timing.run_window_seconds
    assert worst_piece_seconds + timing.safety_margin_seconds <= timing.lease_seconds
    assert worst_piece_seconds + timing.safety_margin_seconds <= timing.tick_timeout_seconds


#: 하위 에이전트를 한 번 부르는 tick 이 요청 제한 안에 들기 위해 모델 호출 1회에 허용되는
#: 평균 지연의 하한(초). 공급자 호출 제한(`DEEPSEEK_TIMEOUT_S` 기본 60초)의 절반이다.
#: 이 값은 제품 판단이다.
_MIN_AVERAGE_CALL_SECONDS_FOR_ONE_SUBAGENT_TASK = 30


def test_one_subagent_task_and_a_piece_fit_the_tick_request_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """조각 하나(부모 4회)와 하위 에이전트 한 번(20회)이 같은 요청 안에 든다.

    사용자 결정 2026-10-08로 하위 에이전트 상한을 100에서 20으로 낮췄다.

    조각 한도는 부모 그래프의 단계만 세므로, `task` 도구 한 단계 안에서 하위 에이전트가 자기
    상한까지 모델을 부를 수 있다. 하위 에이전트를 부르는 tick 은 '한 tick = 모델 호출
    `AGENT_PIECE_MODEL_CALLS`회' 라는 가정을 넘는다. 이 시험은 그 합(부모 조각 + 하위 1회)을
    tick 요청 제한에서 안전 여유를 뺀 시간에 나눈 호출당 평균 지연 허용치가
    `_MIN_AVERAGE_CALL_SECONDS_FOR_ONE_SUBAGENT_TASK` 이상임을 지킨다. 상한을 100으로 되돌리면
    허용치가 약 8초로 떨어져 이 시험이 빨개진다.

    한계: 최악의 공급자 지연(호출당 120초)에서는 이 합이 요청 제한을 넘는다. 그리고 한 조각
    안에서 `task` 를 여러 번 부르면 하위 호출 수가 그 횟수만큼 곱해진다. 둘 다 이 시험이
    지키지 않는다.
    """
    from src.infrastructure.agents.apps import SUBAGENT_MAX_MODEL_CALLS
    from src.infrastructure.composition import parts

    for key in (
        "DEEPSEEK_TIMEOUT_S",
        "DEEPSEEK_MAX_RETRIES",
        "INNER_AGENT_MAX_TURNS",
        "OUTER_RUN_LEASE_SECONDS",
        "TICK_REQUEST_TIMEOUT_SECONDS",
        "TICK_LIVE_RUNS_PER_REQUEST",
    ):
        monkeypatch.delenv(key, raising=False)
    timing = parts._outer_run_timing_from_env()

    calls_in_the_request = AGENT_PIECE_MODEL_CALLS + SUBAGENT_MAX_MODEL_CALLS
    seconds_per_call = (
        timing.tick_timeout_seconds - timing.safety_margin_seconds
    ) / calls_in_the_request

    assert seconds_per_call >= _MIN_AVERAGE_CALL_SECONDS_FOR_ONE_SUBAGENT_TASK, (
        f"조각 {AGENT_PIECE_MODEL_CALLS}회 + 하위 {SUBAGENT_MAX_MODEL_CALLS}회 = "
        f"{calls_in_the_request}회가 요청 제한 {timing.tick_timeout_seconds}초에 들려면 "
        f"호출당 평균 {seconds_per_call:.1f}초 이하여야 한다"
    )


# ---------------------------------------------------------------------------
# AGENT_RECURSION_LIMIT 은 사라졌다
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "relative",
    [
        ".env.example",
        "src/infrastructure/agents/tick_driver.py",
        "src/infrastructure/composition/runtime.py",
        "src/infrastructure/composition/parts.py",
    ],
)
def test_the_recursion_limit_env_variable_is_gone(relative: str) -> None:
    """운영에서 한 번도 조정되지 않은 손잡이다. 조각 크기는 단계 수와 요청 제한에서 유도한다."""
    text = (_REPO / relative).read_text(encoding="utf-8")

    assert "AGENT_RECURSION_LIMIT" not in text


def test_the_env_variable_no_longer_changes_the_piece_size(monkeypatch: pytest.MonkeyPatch) -> None:
    """환경 변수를 줘도 조각 크기가 바뀌지 않는다."""
    monkeypatch.setenv("AGENT_RECURSION_LIMIT", "5")
    graph = _counting_graph(30)
    driver = _count_driver(graph, piece_limit=None)

    outcome = driver(_claimed(), _Scope())

    assert (outcome.done, outcome.termination_reason) == (True, "completed")
