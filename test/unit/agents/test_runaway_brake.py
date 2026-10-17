"""폭주 제동 middleware가 정책 값을 읽어 run 을 멈춘다. PLAN_70 Phase 4 (4.15, 4.17), D-15.

## 결함

정책의 `max_no_progress_turns`(20)와 `max_repeated_tool_calls`(30)는 run 문맥까지 옮겨졌지만 그 값을
읽어 정지를 판정하는 코드가 `src` 에 없었다. `apps.py` 는 이 값을 '남은 유일한 runaway 제동'이라고
적었고, 값이 존재하는지만 재던 시험 `test_runaway_brakes_survived_the_uncapping` 이 그 거짓을
초록으로 가렸다. 모델이 같은 호출을 되풀이하며 모델 호출 상한(400)까지 비용을 쓰는 길이 열려
있었다.

## 이 파일이 재는 것 (동작)

- 같은 도구를 같은 인자로 정책 값만큼 연속 부르면 다음 호출부터 멈춘다. 중간에 다른 호출이 끼면
  연속이 끊긴다.
- 같은 호출과 같은 결과가 정책 값만큼 이어지면 같은 호출을 다시 요청하는 순간 멈춘다. 결과가 매번
  달라지면 이 제동은 걸리지 않는다.
- 계수는 체크포인트에 쌓인 메시지에서 유도하므로 조각 한도(`recursion_limit`)를 건너 누적된다.
- 정책 기본 공급자(PG, 정적)의 값이 실제로 run 을 멈춘다.
- 값이 없거나 0 이면 제동 없이 구동하지 않고 조립이 실패한다.
- 제동은 그래프 노드를 늘리지 않는다(`wrap_tool_call`).

## 한도 의미

둘 다 `ModelCallBudget` 처럼 **허용 횟수**다. `max_repeated_tool_calls=30` 은 같은 호출 30번까지
허용하고 31번째 요청에서 멈춘다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain_core.tools import StructuredTool
from src.domain.agents.errors import (
    GuardrailError,
    NoProgressLimitReachedError,
    RepeatedToolCallLimitReachedError,
    RunLimitReachedError,
    SubagentCallLimitReachedError,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RuntimeControlKnobs
from src.infrastructure.agents.middleware.runaway_brake import RunawayBrakeMiddleware

from test.support.models import ScriptedChatModel, final_message, tool_call_message

_UNBOUNDED = 10_000


def _tool(log: list[dict[str, Any]], result: Callable[[int], str] = lambda _n: "같은 결과") -> Any:
    def probe(query: str) -> str:
        log.append({"query": query})
        return result(len(log))

    return StructuredTool.from_function(func=probe, name="probe", description="조회")


def _calls(queries: list[str]) -> list[Any]:
    """질의 문자열마다 `probe` 호출 1개. 호출 id 는 모두 다르다."""
    return [
        tool_call_message("probe", {"query": query}, f"call-{index}")
        for index, query in enumerate(queries)
    ]


def _agent(
    log: list[dict[str, Any]],
    queries: list[str],
    *,
    repeated: int = _UNBOUNDED,
    no_progress: int = _UNBOUNDED,
    result: Callable[[int], str] = lambda _n: "같은 결과",
) -> Any:
    model = ScriptedChatModel(responses=[*_calls(queries), final_message("끝")], calls=[])
    return create_agent(
        model=model,
        tools=[_tool(log, result)],
        middleware=[
            RunawayBrakeMiddleware(
                max_repeated_tool_calls=repeated, max_no_progress_turns=no_progress
            )
        ],
    )


def _run(agent: Any) -> Any:
    return agent.invoke(
        {"messages": [{"role": "user", "content": "조회"}]}, {"recursion_limit": 500}
    )


# ---------------------------------------------------------------------------
# 같은 도구를 같은 인자로 연속 호출
# ---------------------------------------------------------------------------


def test_the_call_after_the_allowed_repeats_is_refused() -> None:
    log: list[dict[str, Any]] = []

    with pytest.raises(RepeatedToolCallLimitReachedError):
        _run(_agent(log, ["같은 질의"] * 10, repeated=5, result=lambda n: f"결과 {n}"))

    assert len(log) == 5, "허용한 5번까지 실행하고 6번째 요청에서 멈춘다"


def test_an_interleaved_different_call_breaks_the_streak() -> None:
    log: list[dict[str, Any]] = []
    queries = ["a", "a", "a", "b", "a", "a", "a", "b", "a", "a", "a"]

    outcome = _run(_agent(log, queries, repeated=3, result=lambda n: f"결과 {n}"))

    assert len(log) == len(queries)
    assert outcome["messages"][-1].content == "끝"


def test_different_arguments_are_not_the_same_call() -> None:
    log: list[dict[str, Any]] = []

    outcome = _run(_agent(log, [f"질의 {n}" for n in range(12)], repeated=3))

    assert len(log) == 12
    assert outcome["messages"][-1].content == "끝"


def test_a_model_that_only_varies_the_store_id_cannot_evade_the_brake() -> None:
    """`TenantScopeMiddleware` 가 `store_id` 를 덮어쓰므로 그 값만 바꾼 호출은 같은 호출이다."""
    log: list[dict[str, Any]] = []

    def probe(query: str, store_id: str = "") -> str:
        log.append({"query": query, "store_id": store_id})
        return f"결과 {len(log)}"

    tool = StructuredTool.from_function(func=probe, name="probe", description="조회")
    model = ScriptedChatModel(
        responses=[
            *(
                tool_call_message("probe", {"query": "q", "store_id": f"store-{n}"}, f"c{n}")
                for n in range(10)
            ),
            final_message("끝"),
        ],
        calls=[],
    )
    agent = create_agent(
        model=model,
        tools=[tool],
        middleware=[
            RunawayBrakeMiddleware(max_repeated_tool_calls=4, max_no_progress_turns=_UNBOUNDED)
        ],
    )

    with pytest.raises(RepeatedToolCallLimitReachedError):
        _run(agent)

    assert len(log) == 4


def test_argument_order_does_not_hide_a_repeat() -> None:
    log: list[dict[str, Any]] = []
    model = ScriptedChatModel(
        responses=[
            tool_call_message("probe", {"query": "q", "extra": 1}, "c0"),
            tool_call_message("probe", {"extra": 1, "query": "q"}, "c1"),
            tool_call_message("probe", {"query": "q", "extra": 1}, "c2"),
            final_message("끝"),
        ],
        calls=[],
    )

    def probe(query: str, extra: int = 0) -> str:
        log.append({"query": query})
        return f"결과 {len(log)}"

    agent = create_agent(
        model=model,
        tools=[StructuredTool.from_function(func=probe, name="probe", description="조회")],
        middleware=[
            RunawayBrakeMiddleware(max_repeated_tool_calls=2, max_no_progress_turns=_UNBOUNDED)
        ],
    )

    with pytest.raises(RepeatedToolCallLimitReachedError):
        _run(agent)

    assert len(log) == 2


def test_parallel_calls_in_one_message_count_each() -> None:
    log: list[dict[str, Any]] = []
    parallel = tool_call_message("probe", {"query": "q"}, "p0")
    parallel.tool_calls.append(
        {"name": "probe", "args": {"query": "q"}, "id": "p1", "type": "tool_call"}
    )
    parallel.tool_calls.append(
        {"name": "probe", "args": {"query": "q"}, "id": "p2", "type": "tool_call"}
    )
    model = ScriptedChatModel(responses=[parallel, final_message("끝")], calls=[])
    agent = create_agent(
        model=model,
        tools=[_tool(log, lambda n: f"결과 {n}")],
        middleware=[
            RunawayBrakeMiddleware(max_repeated_tool_calls=2, max_no_progress_turns=_UNBOUNDED)
        ],
    )

    with pytest.raises(RepeatedToolCallLimitReachedError):
        _run(agent)


# ---------------------------------------------------------------------------
# 진전 없는 차례: 같은 호출 + 같은 결과
# ---------------------------------------------------------------------------


def test_the_same_call_with_the_same_result_stops_at_the_no_progress_limit() -> None:
    log: list[dict[str, Any]] = []

    with pytest.raises(NoProgressLimitReachedError):
        _run(_agent(log, ["같은 질의"] * 12, no_progress=4))

    assert len(log) == 4, "같은 호출과 같은 결과가 4번 나온 뒤 같은 호출을 다시 요청하면 멈춘다"


def test_a_changing_result_is_progress_even_when_the_call_repeats() -> None:
    log: list[dict[str, Any]] = []

    outcome = _run(_agent(log, ["같은 질의"] * 8, no_progress=3, result=lambda n: f"결과 {n}"))

    assert len(log) == 8
    assert outcome["messages"][-1].content == "끝"


def test_the_no_progress_limit_fires_before_the_repeat_limit_when_results_match() -> None:
    log: list[dict[str, Any]] = []

    with pytest.raises(NoProgressLimitReachedError):
        _run(_agent(log, ["같은 질의"] * 20, repeated=10, no_progress=4))

    assert len(log) == 4


def test_the_repeat_limit_catches_a_loop_whose_results_keep_changing() -> None:
    log: list[dict[str, Any]] = []

    with pytest.raises(RepeatedToolCallLimitReachedError):
        _run(_agent(log, ["같은 질의"] * 20, repeated=10, no_progress=4, result=lambda n: f"{n}"))

    assert len(log) == 10


# ---------------------------------------------------------------------------
# 예외 계층과 한도 종류
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (RepeatedToolCallLimitReachedError, "repeated_tool_calls"),
        (NoProgressLimitReachedError, "no_progress_turns"),
        (SubagentCallLimitReachedError, "subagent_calls"),
    ],
)
def test_each_brake_names_its_limit_kind(error: type[RunLimitReachedError], kind: str) -> None:
    assert issubclass(error, GuardrailError)
    assert error.limit_kind == kind


# ---------------------------------------------------------------------------
# 값은 run 문맥(정책)에서 온다
# ---------------------------------------------------------------------------


def test_the_brake_reads_both_values_from_the_run_control() -> None:
    brake = RunawayBrakeMiddleware.from_control(
        RuntimeControlKnobs(max_no_progress_turns=7, max_repeated_tool_calls=11)
    )

    assert brake.max_no_progress_turns == 7
    assert brake.max_repeated_tool_calls == 11


@pytest.mark.parametrize(("repeated", "no_progress"), [(0, 5), (5, 0), (-1, 5), (5, -1), (0, 0)])
def test_a_missing_or_non_positive_value_refuses_to_assemble(
    repeated: int, no_progress: int
) -> None:
    """0 을 '제동 없음'으로 읽으면 폭주 제동이 조용히 꺼진다. 제동 없이 구동하지 않는다."""
    with pytest.raises(InvalidValue):
        RunawayBrakeMiddleware(max_repeated_tool_calls=repeated, max_no_progress_turns=no_progress)


def test_a_control_without_the_values_refuses_to_assemble() -> None:
    with pytest.raises(InvalidValue):
        RunawayBrakeMiddleware.from_control(RuntimeControlKnobs())


@pytest.mark.parametrize("provider", ["postgres", "static"])
def test_the_policy_providers_default_values_actually_stop_a_looping_run(provider: str) -> None:
    """공급자가 주는 값(20, 30)이 실제로 run 을 멈춘다. 값의 존재가 아니라 동작을 잰다.

    같은 호출과 같은 결과는 `max_no_progress_turns` 가 먼저 멈추고, 결과가 매번 달라지는
    같은 호출은 `max_repeated_tool_calls` 가 멈춘다.
    """
    from src.infrastructure.policy.postgres_policy_provider import _DEFAULT_BUDGET_CAPS as PG

    from test.support.static_policy_provider import _DEFAULT_BUDGET_CAPS as STATIC

    caps = PG if provider == "postgres" else STATIC
    brake = RunawayBrakeMiddleware.from_control(
        RuntimeControlKnobs(
            max_no_progress_turns=caps["max_no_progress_turns"],
            max_repeated_tool_calls=caps["max_repeated_tool_calls"],
        )
    )

    def agent(log: list[dict[str, Any]], result: Callable[[int], str]) -> Any:
        model = ScriptedChatModel(
            responses=[*_calls(["같은 질의"] * 80), final_message("끝")], calls=[]
        )
        return create_agent(model=model, tools=[_tool(log, result)], middleware=[brake])

    stuck: list[dict[str, Any]] = []
    with pytest.raises(NoProgressLimitReachedError):
        _run(agent(stuck, lambda _n: "같은 결과"))
    assert len(stuck) == caps["max_no_progress_turns"]

    moving: list[dict[str, Any]] = []
    with pytest.raises(RepeatedToolCallLimitReachedError):
        _run(agent(moving, lambda n: f"결과 {n}"))
    assert len(moving) == caps["max_repeated_tool_calls"]


# ---------------------------------------------------------------------------
# 그래프 모양
# ---------------------------------------------------------------------------


def test_the_brake_adds_no_graph_node() -> None:
    """노드를 늘리면 모델 호출당 단계가 늘어 `recursion_limit` 조각 크기를 다시 계산해야 한다."""
    log: list[dict[str, Any]] = []
    model = ScriptedChatModel(responses=[final_message("끝")], calls=[])
    plain = create_agent(model=model, tools=[_tool(log)])
    braked = create_agent(
        model=model,
        tools=[_tool(log)],
        middleware=[RunawayBrakeMiddleware(max_repeated_tool_calls=3, max_no_progress_turns=3)],
    )

    assert set(braked.get_graph().nodes) == set(plain.get_graph().nodes)


# ---------------------------------------------------------------------------
# 조립 위치
# ---------------------------------------------------------------------------


def test_the_container_places_the_brake_right_after_the_run_guard() -> None:
    """중지 요청(`RunAuthority`)이 폭주 제동보다 먼저 반영된다. 제동은 검토 게이트보다 바깥이다."""
    from langgraph.store.memory import InMemoryStore
    from src.infrastructure.agents.config.container import build_container
    from src.infrastructure.agents.middleware.review_gate import ReviewGate
    from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
    from src.infrastructure.agents.middleware.tenant_scope import TenantScopeMiddleware

    container = build_container(
        store=InMemoryStore(),
        run_guard=RunAuthorityMiddleware(assert_runnable=lambda: None),
        runaway_brake=RunawayBrakeMiddleware(max_repeated_tool_calls=3, max_no_progress_turns=3),
    )

    assert [type(m) for m in container.online_middleware] == [
        TenantScopeMiddleware,
        RunAuthorityMiddleware,
        RunawayBrakeMiddleware,
        ReviewGate,
    ]


# ---------------------------------------------------------------------------
# 하위 에이전트 `task` 호출 수 (정책 `max_subagents`, P71 loop)
# ---------------------------------------------------------------------------
#
# 정책의 `max_subagents` 는 값만 있고 집행하는 코드가 없었다. 하위 에이전트마다 모델 호출 상한(20)은
# 있었지만 `task` 를 몇 번 부르는지는 부모 모델 호출 수(400)에만 기댔다. 인자를 조금씩 바꿔
# `task` 를 부르면 같은 호출 반복 제동도 피해 가므로, 횟수 자체를 센다.


def _task_tool(log: list[dict[str, Any]]) -> Any:
    def task(description: str, subagent_type: str) -> str:
        log.append({"description": description, "subagent_type": subagent_type})
        return f"조사 {len(log)}"

    return StructuredTool.from_function(func=task, name="task", description="하위 에이전트")


def _task_agent(log: list[dict[str, Any]], calls: int, *, limit: int | None) -> Any:
    model = ScriptedChatModel(
        responses=[
            *(
                tool_call_message(
                    "task",
                    {"description": f"조사 {n}", "subagent_type": "margin-research"},
                    f"t{n}",
                )
                for n in range(calls)
            ),
            final_message("끝"),
        ],
        calls=[],
    )
    return create_agent(
        model=model,
        tools=[_task_tool(log)],
        middleware=[
            RunawayBrakeMiddleware(
                max_repeated_tool_calls=_UNBOUNDED,
                max_no_progress_turns=_UNBOUNDED,
                max_subagent_calls=limit,
            )
        ],
    )


def test_the_task_call_after_the_allowed_subagent_calls_is_refused() -> None:
    log: list[dict[str, Any]] = []

    with pytest.raises(SubagentCallLimitReachedError):
        _run(_task_agent(log, 6, limit=3))

    assert len(log) == 3, "허용한 3번까지 실행하고 4번째 요청에서 멈춘다"


def test_task_calls_with_different_descriptions_still_count() -> None:
    """설명을 바꿔 가며 불러도 같은 호출 반복 제동만 피할 뿐 횟수는 센다."""
    log: list[dict[str, Any]] = []

    with pytest.raises(SubagentCallLimitReachedError):
        _run(_task_agent(log, 10, limit=2))

    assert len({entry["description"] for entry in log}) == 2


def test_calls_within_the_task_limit_finish_normally() -> None:
    log: list[dict[str, Any]] = []

    outcome = _run(_task_agent(log, 3, limit=3))

    assert len(log) == 3 and outcome["messages"][-1].content == "끝"


def test_other_tools_do_not_use_up_the_subagent_calls() -> None:
    log: list[dict[str, Any]] = []
    queries = [f"질의 {n}" for n in range(8)]
    agent = create_agent(
        model=ScriptedChatModel(responses=[*_calls(queries), final_message("끝")], calls=[]),
        tools=[_tool(log)],
        middleware=[
            RunawayBrakeMiddleware(
                max_repeated_tool_calls=_UNBOUNDED,
                max_no_progress_turns=_UNBOUNDED,
                max_subagent_calls=1,
            )
        ],
    )

    outcome = _run(agent)

    assert len(log) == 8 and outcome["messages"][-1].content == "끝"


def test_parallel_task_calls_in_one_message_count_each() -> None:
    log: list[dict[str, Any]] = []
    parallel = tool_call_message("task", {"description": "a", "subagent_type": "x"}, "p0")
    for index in (1, 2):
        parallel.tool_calls.append(
            {
                "name": "task",
                "args": {"description": f"b{index}", "subagent_type": "x"},
                "id": f"p{index}",
                "type": "tool_call",
            }
        )
    agent = create_agent(
        model=ScriptedChatModel(responses=[parallel, final_message("끝")], calls=[]),
        tools=[_task_tool(log)],
        middleware=[
            RunawayBrakeMiddleware(
                max_repeated_tool_calls=_UNBOUNDED,
                max_no_progress_turns=_UNBOUNDED,
                max_subagent_calls=2,
            )
        ],
    )

    with pytest.raises(SubagentCallLimitReachedError):
        _run(agent)


def test_without_a_subagent_limit_the_direct_constructor_does_not_cap_task_calls() -> None:
    log: list[dict[str, Any]] = []

    outcome = _run(_task_agent(log, 12, limit=None))

    assert len(log) == 12 and outcome["messages"][-1].content == "끝"


def test_the_brake_reads_max_subagents_from_the_run_control() -> None:
    brake = RunawayBrakeMiddleware.from_control(
        RuntimeControlKnobs(max_no_progress_turns=7, max_repeated_tool_calls=11, max_subagents=2)
    )

    assert brake.max_subagent_calls == 2


def test_a_control_without_max_subagents_uses_the_work_kind_default_not_unlimited() -> None:
    """0 은 '이 스냅샷에 값이 없다'는 뜻이다. 제한 없음으로 읽지 않고 작업 종류의 기본값을 쓴다."""
    from src.domain.services.loop_limits import WorkKind, run_limits

    control = RuntimeControlKnobs(max_no_progress_turns=7, max_repeated_tool_calls=11)

    default = RunawayBrakeMiddleware.from_control(control)
    operational = RunawayBrakeMiddleware.from_control(control, kind=WorkKind.MANAGER_OPERATIONAL)

    assert default.max_subagent_calls == run_limits(WorkKind.ONLINE_AGENT).subagent_tasks
    assert operational.max_subagent_calls == run_limits(WorkKind.MANAGER_OPERATIONAL).subagent_tasks
    assert default.max_subagent_calls > 0


@pytest.mark.parametrize("bad", [0, -1, True])
def test_a_non_positive_subagent_limit_refuses_to_assemble(bad: Any) -> None:
    with pytest.raises(InvalidValue):
        RunawayBrakeMiddleware(
            max_repeated_tool_calls=5, max_no_progress_turns=5, max_subagent_calls=bad
        )
