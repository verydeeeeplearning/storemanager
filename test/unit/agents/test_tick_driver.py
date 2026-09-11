"""도너 그래프가 `/tick` 계약을 지킨다 — Phase 3.2 접합 센서.

PLAN: PLAN_45 Phase 3.2 · PLAN_27 A.11

**INV-1이 이 파일의 이유다.** invoke가 커밋된 직후 워커가 죽으면 다음 tick이 같은 run을
재claim한다. 그때 그래프를 다시 부르면 **두 번째 모델콜과 두 번째 외부효과**가 난다.
`next`와 `created_at`으로 fresh·completed·interrupted를 갈라야 멱등이 성립한다.

실 LangGraph 그래프로 검증한다 — snapshot 모양을 가짜로 흉내내면 계약이 아니라
내 상상을 테스트하게 된다.
"""

from __future__ import annotations

from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from src.domain.errors import InvalidValue
from src.infrastructure.agents.tick_driver import AgentGraphDriver, AgentNodeFailure
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.kernel.run_queue import ClaimedRun
from typing_extensions import TypedDict

_TENANT = "11111111-1111-4111-8111-111111111111"
_RUN = "22222222-2222-4222-8222-222222222222"


class _State(TypedDict, total=False):
    steps: list[str]
    decision: str


class _Scope:
    tenant_id = _TENANT


def _claimed() -> ClaimedRun:
    return ClaimedRun(run_id=_RUN, run_version=0, status="created")


def _driver(graph: Any, *, resume: Any = None, calls: list | None = None) -> AgentGraphDriver:
    def initial(_c: Any, _s: Any) -> dict:
        if calls is not None:
            calls.append("initial")
        return {"steps": ["seed"]}

    return AgentGraphDriver(
        graph=graph,
        context_for=lambda _c, _s: None,
        initial_input=initial,
        resume_for=lambda _c, _s: resume,
    )


def _linear_graph(counter: list) -> Any:
    def work(_state: _State) -> _State:
        counter.append("model-call")
        return {"steps": ["worked"]}

    builder: Any = StateGraph(_State)
    builder.add_node("work", work)
    builder.add_edge(START, "work")
    builder.add_edge("work", END)
    return builder.compile(checkpointer=InMemorySaver())


def _interrupting_graph(counter: list) -> Any:
    def ask(_state: _State) -> _State:
        counter.append("model-call")
        return {"decision": interrupt({"question": "집행할까요"})}

    builder: Any = StateGraph(_State)
    builder.add_node("ask", ask)
    builder.add_edge(START, "ask")
    builder.add_edge("ask", END)
    return builder.compile(checkpointer=InMemorySaver())


def test_fresh_run_seeds_the_initial_input_and_completes() -> None:
    counter: list = []
    outcome = _driver(_linear_graph(counter))(_claimed(), _Scope())

    assert outcome.done is True
    assert outcome.termination_reason == "completed"
    assert counter == ["model-call"]


def test_completed_run_is_idempotent_and_never_reinvokes() -> None:
    """🚨 크래시창 멱등 — invoke 커밋 후 죽어 재claim돼도 두 번째 모델콜이 없다.

    `next`만 보면 최초 실행과 완료가 둘 다 `()`라 구별되지 않는다. 그때 재invoke하면
    같은 run이 모델을 두 번 부르고 외부효과를 두 번 낸다.
    """
    counter: list = []
    seeds: list = []
    graph = _linear_graph(counter)
    driver = _driver(graph, calls=seeds)

    first = driver(_claimed(), _Scope())
    second = driver(_claimed(), _Scope())  # 재claim 흉내

    assert first.done is True and second.done is True
    assert counter == ["model-call"]  # 두 번째 모델콜 0
    assert seeds == ["initial"]  # 재시드 0


@pytest.mark.parametrize("status", ["resuming", "waiting_approval"])
def test_approval_recovery_never_seeds_a_run_whose_checkpoint_is_missing(status: str) -> None:
    calls: list = []
    seeds: list = []
    driver = _driver(_linear_graph(calls), calls=seeds)
    claimed = ClaimedRun(run_id=_RUN, run_version=1, status=status)
    outcome = driver(claimed, _Scope())
    assert outcome.done is True
    assert outcome.termination_reason == "failed"
    assert outcome.event_name == "agent.checkpoint_missing"
    assert calls == [] and seeds == []


def test_transient_failure_resumes_without_reseeding_or_repeating_completed_nodes() -> None:
    calls = {"prepare": 0, "work": 0}
    seeds: list = []

    def prepare(_state: _State) -> _State:
        calls["prepare"] += 1
        return {"steps": ["prepared"]}

    def work(state: _State) -> _State:
        assert state["steps"] == ["prepared"]
        calls["work"] += 1
        if calls["work"] == 1:
            raise TimeoutError("one transient failure")
        return {"steps": ["worked"]}

    builder: Any = StateGraph(_State)
    builder.add_node("prepare", prepare)
    builder.add_node("work", work)
    builder.add_edge(START, "prepare")
    builder.add_edge("prepare", "work")
    builder.add_edge("work", END)
    graph = builder.compile(checkpointer=InMemorySaver())
    driver = _driver(graph, calls=seeds)

    with pytest.raises(AgentNodeFailure, match="TimeoutError"):
        driver(_claimed(), _Scope())
    config = {"configurable": {"thread_id": f"{_TENANT}:{_RUN}"}}
    assert graph.get_state(config).next == ("work",)

    recovered = driver(_claimed(), _Scope())
    assert recovered.done is True
    assert recovered.termination_reason == "completed"
    assert calls == {"prepare": 1, "work": 2}
    assert seeds == ["initial"]

    assert driver(_claimed(), _Scope()).done is True
    assert calls == {"prepare": 1, "work": 2}


def test_pending_checkpoint_resumes_in_a_fresh_graph_and_driver() -> None:
    calls: list[str] = []
    seeds: list = []
    saver = InMemorySaver()

    def build_graph(*, pause: bool) -> Any:
        def prepare(_state: _State) -> _State:
            calls.append("prepare")
            return {"steps": ["prepared"]}

        def work(state: _State) -> _State:
            assert state["steps"] == ["prepared"]
            calls.append("work")
            return {"steps": ["worked"]}

        builder: Any = StateGraph(_State)
        builder.add_node("prepare", prepare)
        builder.add_node("work", work)
        builder.add_edge(START, "prepare")
        builder.add_edge("prepare", "work")
        builder.add_edge("work", END)
        return builder.compile(checkpointer=saver, interrupt_after=["prepare"] if pause else None)

    first = _driver(build_graph(pause=True), calls=seeds)(_claimed(), _Scope())
    assert first.done is False
    assert first.termination_reason == "running"
    assert calls == ["prepare"]

    restarted = _driver(build_graph(pause=False), calls=seeds)(_claimed(), _Scope())
    assert restarted.done is True
    assert restarted.termination_reason == "completed"
    assert calls == ["prepare", "work"]
    assert seeds == ["initial"]


@pytest.mark.security
def test_interrupt_without_a_decision_is_preserved_not_advanced() -> None:
    """🔒 승인 결정이 없으면 재invoke하지 않는다 — 여기서 부르면 승인 없이 한 발 나간다."""
    counter: list = []
    graph = _interrupting_graph(counter)
    driver = _driver(graph)

    first = driver(_claimed(), _Scope())
    second = driver(_claimed(), _Scope())

    assert first.termination_reason == "waiting_approval"
    assert second.termination_reason == "waiting_approval"
    assert first.done is False and second.done is False
    assert counter == ["model-call"]  # 대기 중에는 그래프가 전진하지 않는다


def test_a_decision_resumes_the_interrupted_run() -> None:
    counter: list = []
    graph = _interrupting_graph(counter)

    waiting = _driver(graph)(_claimed(), _Scope())
    resumed = _driver(graph, resume="yes")(_claimed(), _Scope())

    assert waiting.termination_reason == "waiting_approval"
    assert resumed.done is True
    assert resumed.termination_reason == "completed"


@pytest.mark.security
@pytest.mark.parametrize(
    "scope",
    [None, type("S", (), {"tenant_id": ""})(), type("S", (), {})()],
    ids=["none", "blank", "missing"],
)
def test_scopeless_drive_fails_closed(scope: Any) -> None:
    """🔒 테넌트 없이는 체크포인트를 결속할 수 없다 — 조용히 넘어가지 않는다."""
    with pytest.raises(InvalidValue, match="tenant-bound scope"):
        _driver(_linear_graph([]))(_claimed(), scope)


def test_thread_id_is_the_tenant_bound_canonical_form() -> None:
    """체크포인트 thread는 `{tenant_id}:{run_id}` — DB 함수가 SQL에서 강제하는 형식이다."""
    seen: list = []

    class _Graph:
        def get_state(self, config: dict) -> Any:
            seen.append(config["configurable"]["thread_id"])
            return type("S", (), {"next": (), "created_at": "2026-08-14", "tasks": ()})()

    _driver(_Graph())(_claimed(), _Scope())

    assert seen == [f"{_TENANT}:{_RUN}"]


def test_a_failed_task_is_not_reported_as_completed() -> None:
    """실패를 완료로 위장하지 않는다 — 그러면 오류가 성공으로 기록된다."""

    class _Graph:
        def get_state(self, _config: dict) -> Any:
            task = type("T", (), {"error": RuntimeError("node blew up"), "interrupts": ()})()
            return type("S", (), {"next": (), "created_at": "2026-08-14", "tasks": (task,)})()

    outcome = _driver(_Graph())(_claimed(), _Scope())

    assert outcome.done is True
    assert outcome.termination_reason == "failed"
    assert outcome.event_name == "agent.failed"


# ─────────────────────────────────────────────────────────────────────────────
# 실제 도너 그래프 접합 — Phase 3.2
#
# 실측(2026-08-14): `build_patrol_agent`에는 checkpointer가 없어 `get_state`가
# `ValueError: No checkpointer set`으로 깨진다. 도너는 patrol을 **단발 배치**로 설계했다
# (HITL 없음 → 인터럽트도 없음 → 상태 보존이 필요 없다).
#
# 그런데 `/tick`은 lease 기반 크로스-tick 런타임이다. checkpointer가 없으면
#   · 크래시창 멱등이 성립하지 않는다 — 재claim된 run이 처음부터 다시 돌며 모델콜·외부효과를 중복
#   · 한 tick 데드라인 안에 끝나야 한다 — outer 런타임의 lease/drain 설계와 어긋난다
# 그래서 patrol도 checkpointer를 받는다(concierge와 같은 자리).
# ─────────────────────────────────────────────────────────────────────────────


def _donor_patrol(responses: list, saver: Any) -> Any:
    from src.infrastructure.agents.apps import build_patrol_agent
    from src.infrastructure.agents.config.container import build_container

    from test.support.models import ScriptedChatModel

    return build_patrol_agent(
        build_container(),
        model=ScriptedChatModel(responses=responses),
        checkpointer=saver,
    )


def _donor_driver(graph: Any, seeds: list) -> AgentGraphDriver:
    from src.domain.agents.value_objects.ids import StoreId
    from src.infrastructure.agents.context import StoreOsContext

    def initial(_c: Any, _s: Any) -> dict:
        seeds.append("seed")
        return {"messages": [{"role": "user", "content": "오늘 확인할 것"}]}

    return AgentGraphDriver(
        graph=graph,
        context_for=lambda _c, _s: StoreOsContext(store_id=StoreId("store-1")),
        initial_input=initial,
    )


def test_donor_patrol_graph_is_drivable_by_tick() -> None:
    """🔍 실제 도너 그래프가 `/tick` 계약을 통과한다 — fake 그래프만으로는 알 수 없다."""
    from test.support.models import final_message

    saver = InMemorySaver()
    graph = _donor_patrol([final_message("확인했습니다")], saver)

    outcome = _donor_driver(graph, [])(_claimed(), _Scope())

    assert outcome.done is True
    assert outcome.termination_reason == "completed"


def test_donor_patrol_run_is_idempotent_across_ticks() -> None:
    """🚨 재claim된 도너 run이 그래프를 두 번 돌리지 않는다."""
    from test.support.models import final_message

    graph = _donor_patrol([final_message("확인했습니다")], InMemorySaver())
    seeds: list = []
    driver = _donor_driver(graph, seeds)
    config = {"configurable": {"thread_id": f"{_TENANT}:{_RUN}"}}

    driver(_claimed(), _Scope())
    before = len(graph.get_state(config).values["messages"])
    driver(_claimed(), _Scope())  # 재claim 흉내
    after = len(graph.get_state(config).values["messages"])

    assert seeds == ["seed"]  # 재시드 0
    assert before == after  # 메시지가 늘지 않았다 = 재invoke 0


# ─────────────────────────────────────────────────────────────────────────────
# C6 — 그래프 밖으로 나가는 예외 살균 (PLAN_45 Phase 3.4)
#
# tick의 테넌트 격리 로거는 `str(exc)`를 남긴다. 도너 노드·툴·서드파티 예외 메시지에
# 매장 데이터가 섞이면 로그가 유출 경로가 된다. 골격 `safe_graph_node`가 노드 이름만
# 남기는 것과 같은 규칙을 도너 그래프 경계에도 적용한다.
# ─────────────────────────────────────────────────────────────────────────────


def _exploding_graph(exc: Exception) -> Any:
    class _Graph:
        def get_state(self, _config: dict) -> Any:
            return type("S", (), {"next": (), "created_at": None, "tasks": ()})()

        def invoke(
            self, _payload: Any, _config: dict, context: Any = None, durability: str = "async"
        ) -> None:
            assert durability == "sync"
            raise exc

    return _Graph()


@pytest.mark.security
def test_a_third_party_exception_message_never_escapes_the_graph() -> None:
    """🔒 매장 데이터가 섞인 예외 메시지가 로그로 나가지 않는다."""
    from src.infrastructure.agents.tick_driver import AgentNodeFailure

    leaky = RuntimeError("row 42: 사장님 010-1234-5678 / 사업자 123-45-67890")

    with pytest.raises(AgentNodeFailure) as caught:
        _driver(_exploding_graph(leaky))(_claimed(), _Scope())

    message = str(caught.value)
    assert "010-1234-5678" not in message
    assert "123-45-67890" not in message
    assert "RuntimeError" in message  # 분류는 가능해야 한다


@pytest.mark.security
def test_the_original_exception_is_not_chained_into_the_traceback() -> None:
    """🔒 `__cause__`로 원본을 달면 traceback에 그대로 다시 나타난다."""
    from src.infrastructure.agents.tick_driver import AgentNodeFailure

    leaky = RuntimeError("사장님 010-1234-5678")

    with pytest.raises(AgentNodeFailure) as caught:
        _driver(_exploding_graph(leaky))(_claimed(), _Scope())

    assert caught.value.__cause__ is None


def test_our_own_domain_errors_keep_their_authored_message() -> None:
    """우리가 지은 메시지는 통과한다 — 차단 사유를 잃으면 진단이 불가능해진다."""
    from src.infrastructure.agents.model_seam import ModelCallBlocked

    blocked = ModelCallBlocked("provider deepseek not allowed")

    with pytest.raises(ModelCallBlocked, match="not allowed"):
        _driver(_exploding_graph(blocked))(_claimed(), _Scope())


# ─────────────────────────────────────────────────────────────────────────────
# C1 — INV-3 tri-state를 도너 HITL이 이해하는 형태로 옮긴다 (PLAN_45 Phase 3.4)
#
# 실측(2026-08-14): 도너 `HumanInTheLoopMiddleware`는 resume 값을
#   {"decisions": [{"type": "approve"|"reject"}, ...]}
# 로 읽는다(`interrupt_result["decisions"]`). INV-3가 내는 "yes"/"no"를 그대로 넘기면
#   TypeError: string indices must be integers
# 로 깨진다. 3.2/3.3에서 tri-state를 **그대로** 전달했으므로 이 경로는 실제로 부러져 있었다.
# 내 인터럽트 테스트가 bare `interrupt()`(아무 값이나 받는다)를 썼기 때문에 못 잡았다.
#
# 결정 수는 중단된 tool call 수와 **같아야** 한다(다르면 미들웨어가 ValueError).
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.security
@pytest.mark.parametrize(
    ("tri_state", "expected"),
    [("yes", "approve"), ("no", "reject")],
    ids=["approved", "rejected"],
)
def test_tri_state_becomes_a_decision_the_donor_hitl_understands(
    tri_state: str, expected: str
) -> None:
    from src.infrastructure.agents.tick_driver import hitl_decisions

    assert hitl_decisions(tri_state, 1) == {"decisions": [{"type": expected}]}


@pytest.mark.security
def test_no_decision_stays_none_so_the_interrupt_is_preserved() -> None:
    """🔒 미결은 미결이다 — 임의 결정으로 바꾸면 승인 없이 집행된다."""
    from src.infrastructure.agents.tick_driver import hitl_decisions

    assert hitl_decisions(None, 1) is None


def test_one_decision_per_hanging_tool_call() -> None:
    """중단된 호출이 여러 개면 결정도 그 수만큼 — 다르면 미들웨어가 거부한다."""
    from src.infrastructure.agents.tick_driver import hitl_decisions

    assert hitl_decisions("yes", 3) == {"decisions": [{"type": "approve"}] * 3}


@pytest.mark.security
def test_an_unknown_resume_signal_is_refused() -> None:
    """🔒 모르는 신호를 승인으로 해석하지 않는다."""
    from src.domain.errors import InvalidValue
    from src.infrastructure.agents.tick_driver import hitl_decisions

    with pytest.raises(InvalidValue, match="resume"):
        hitl_decisions("maybe", 1)


@pytest.mark.security
def test_the_donor_hitl_graph_actually_resumes_and_rejects() -> None:
    """🔍 실 도너 HITL 그래프로 확인 — 거부하면 executor가 **불리지 않는다**."""
    from src.domain.agents.value_objects.ids import StoreId
    from src.infrastructure.agents.apps import build_concierge_agent
    from src.infrastructure.agents.config.container import build_container
    from src.infrastructure.agents.context import StoreOsContext

    from test.support.models import ScriptedChatModel, final_message, tool_call_message

    class _Exec:
        def __init__(self) -> None:
            self.calls: list = []

        def execute(self, store_id: Any, action: str, detail: str) -> str:
            self.calls.append((action, detail))
            return "receipt"

    def drive(tri_state: str) -> _Exec:
        from types import SimpleNamespace

        executor = _Exec()
        graph = build_concierge_agent(
            build_container(),
            model=ScriptedChatModel(
                responses=[
                    tool_call_message(
                        EXECUTE_TOOL, {"store_id": "s", "action": "a", "detail": "d"}
                    ),
                    final_message("done"),
                ]
            ),
            executor=executor,
            checkpointer=InMemorySaver(),
        )
        driver = AgentGraphDriver(
            graph=graph,
            context_for=lambda _c, _s: StoreOsContext(store_id=StoreId("store-1")),
            initial_input=lambda _c, _s: {"messages": [{"role": "user", "content": "집행해줘"}]},
            resume_for=lambda _c, _s: tri_state,
            # This test isolates HITL decision conversion; PG staging is tested separately.
            stage_for=lambda _c, _s, _action, _detail: None,
            approval_resume=SimpleNamespace(
                prepare=lambda _c, _s: SimpleNamespace(decision=tri_state),
                acknowledge=lambda _c, _s, _binding: None,
            ),
        )
        driver(_claimed(), _Scope())  # 최초 — 인터럽트에서 멈춘다
        driver(_claimed(), _Scope())  # 결정을 들고 재개
        return executor

    assert len(drive("yes").calls) == 1  # 승인 → 집행 1회
    assert drive("no").calls == []  # 🔒 거부 → 집행 0회
