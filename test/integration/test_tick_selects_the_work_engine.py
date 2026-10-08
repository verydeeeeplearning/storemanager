"""`/tick` 이 **결속을 보고** 그래프를 고른다 (PLAN_61 Phase 9.2).

## 🔴 이 파일이 지키는 것은 두 방향이다

앞으로: `WorkflowBinding` 이 있는 run 은 업무 엔진으로 간다 — Phase 3 이 세운 그 아홉
노드가 점주의 매장에서 **실제로** 돈다.

뒤로: 결속이 없는 `exe01`·`mon03` 은 **도너 그래프 그대로** 간다. 전환이 회귀가 되면 안
된다 — 지금 도는 유일한 제품 경로가 그것이다.

## 🥇 셋째 단언이 핵심이다 — **조용한 도너 낙하**를 막는다

결속이 있는데 엔진 공급자가 없으면, 가장 자연스러운 구현은 *"그럼 도너로"* 다. 그러면
선언 기반 판정이 **한 번도 일어나지 않는데 run 은 완료로 끝난다.** 화면에는 아무 차이가
없다([[wiring-exists-vs-wiring-runs]]). 그래서 낙하 대신 죽는다.

## ⚠️ 넷째 — `NEEDS_HUMAN` 은 *"할 일이 없었다"* 가 아니다

엔진의 `_decide` 는 단정하지 않은 판정을 `NEEDS_HUMAN` 으로 적어 두는데, LangGraph
관점에서 그 run 은 **정상 종료**다(`next == ()`). 그대로 두면 사람이 기준을 확인해 줘야
움직이는 매장이 잘 도는 매장과 **글자 하나 다르지 않게** 기록된다
([[zero-firings-looks-like-idle]]).
"""

from __future__ import annotations

from typing import Any

import pytest
from langgraph.store.memory import InMemoryStore
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RunContext, WorkflowBinding
from src.infrastructure.composition import build_agent_tick_driver
from src.infrastructure.kernel.run_queue import ClaimedRun

from test.builders import make_identity, make_policy
from test.e2e.test_work_engine_three_patterns import _plan

_TENANT = "11111111-1111-4111-8111-111111111111"
_RUN = "22222222-2222-4222-8222-222222222222"
_STORE = "33333333-3333-4333-8333-333333333333"
_TEMPLATE = "44444444-4444-4444-8444-444444444444"

_BINDING = WorkflowBinding(
    pattern_id="P1",
    declaration_ref=f"template:{_TEMPLATE}@1",
    subject_ref=f"store:{_STORE}",
)


class _Scope:
    tenant_id = _TENANT


class _Graph:
    """그래프 자리. 🔒 `AgentGraphDriver` 의 INV-1 3분기를 그대로 통과하는 최소 모양이다."""

    def __init__(self, values: dict[str, Any] | None = None) -> None:
        self.invocations: list[tuple[Any, Any]] = []
        self.values = values or {}
        self._ran = False

    def get_graph(self) -> Any:
        """조각 크기(`piece_recursion_limit`)를 정하려고 운영 driver 가 노드 이름을 읽는다."""
        return type("G", (), {"nodes": {"model": None, "tools": None}})()

    def get_state(self, _config: dict) -> Any:
        return type(
            "S",
            (),
            {
                "next": (),
                "created_at": "2026-08-31" if self._ran else None,
                "tasks": (),
                "values": dict(self.values) if self._ran else {},
            },
        )()

    def invoke(
        self, payload: Any, _config: dict, context: Any = None, *, durability: str = "async"
    ) -> None:
        assert durability == "sync"
        self._ran = True
        self.invocations.append((payload, context))


class _Tracer:
    def record(self, *_a: Any, **_kw: Any) -> None:
        return None

    def record_guarded(self, *_a: Any, **_kw: Any) -> None:
        return None

    def record_many_guarded(self, *_a: Any, **_kw: Any) -> None:
        return None

    def check_terminal_coverage(self, *_a: Any, **_kw: Any) -> None:
        return None


class _Stub:
    """도너 갈래가 요구하는 대역들. 이 파일은 **갈림**을 보지 동작을 보지 않는다."""

    def send(self, *_a: Any, **_kw: Any) -> None:
        return None

    def is_grounded(self, *_a: Any, **_kw: Any) -> bool:
        return True


class _Gateway:
    def complete(self, request: Any, _policy: Any, _budget: Any) -> Any:
        del request
        return type("R", (), {"decision": "EXECUTE", "output_ref": "ok", "tool_calls": ()})()


def _ctx(*, workflow: WorkflowBinding | None, capability: str = "mon03") -> RunContext:
    from src.domain.interfaces.ports import RuntimeControlKnobs, TokenBudget

    return RunContext(
        identity=make_identity(tenant_id=_TENANT, run_id=_RUN, store_id=_STORE),
        policy=make_policy(provider_allowlist=("deepseek",)),
        control=RuntimeControlKnobs(
            max_turns=4,
            # 폭주 제동 값(PLAN_70 4.15). 정책 공급자의 기본값과 같다. 0 이면 운영 driver 가
            # 제동 없이 구동하지 않으므로 조립이 실패한다(test/builders.py 와 같은 값).
            max_no_progress_turns=20,
            max_repeated_tool_calls=30,
            token_budget=TokenBudget(
                max_input_tokens=100_000, max_output_tokens=10_000, max_cost_krw=1_000
            ),
        ),
        capability=capability,
        workflow=workflow,
    )


def _driver(
    *,
    ctx: RunContext,
    donor: _Graph,
    work_engine_for: Any = None,
    supplied: bool = True,
) -> Any:
    kwargs: dict[str, Any] = dict(
        resolve_context=lambda *_a, **_k: ctx,
        approvals=type("A", (), {"decision_for_run": lambda *_a, **_k: None})(),
        gateway=_Gateway(),
        instruction_for=lambda _c: "오늘 확인할 것",
        prepared_decision_for=lambda _c, _s: None,
        checkpointer_for=lambda _t: None,
        graph_factory=lambda **_kw: donor,
        store_for=lambda _scope: InMemoryStore(),
        research_for=lambda _ctx, _scope: (),
        tracer=_Tracer(),
        stale_sources_for=lambda: (),
        notifier_for=lambda _ctx, _scope: _Stub(),
        grounding_for=lambda _ctx: _Stub(),
        executes=lambda _c: False,
        executor_for=lambda _ctx, _scope: None,
        kernel_tools_for=lambda _c, _s: ((), None),
    )
    if supplied:
        kwargs["work_engine_for"] = work_engine_for
    return build_agent_tick_driver(**kwargs)


def _claimed() -> ClaimedRun:
    return ClaimedRun(run_id=_RUN, run_version=0, status="created")


# ── 9.2 첫째: 결속이 있으면 업무 엔진으로 간다 ────────────────────────────


def test_a_bound_run_drives_the_work_engine() -> None:
    """🔴 이 단언이 없으면 Phase 3~8 전부가 **아무도 안 부르는 코드**다."""
    donor = _Graph()
    engine = _Graph()
    engine_context = {"plan": _plan(), "capability": "mon03"}
    asked: list[Any] = []

    def supplier(ctx: Any, scope: Any, checkpointer: Any) -> tuple[Any, Any]:
        asked.append((ctx, scope, checkpointer))
        return engine, engine_context

    outcome = _driver(ctx=_ctx(workflow=_BINDING), donor=donor, work_engine_for=supplier)(
        _claimed(), _Scope()
    )

    assert engine.invocations, "업무 엔진이 한 번도 안 돌았다"
    assert not donor.invocations, "결속이 있는 run 이 도너로 갔다"
    assert outcome.done is True
    # 🔒 컨텍스트는 **공급자가 만든 그것**이다. driver 가 다시 지어내면 권한이 두 출처가 된다.
    payload, context = engine.invocations[0]
    assert context is engine_context
    # 🔒 초기 입력은 도너의 `{"messages": …}` 가 아니다 — 엔진 상태에 그 키가 없다.
    assert payload == {}
    assert asked and asked[0][0] is not None


# ── 9.2 둘째: 결속이 없으면 도너 그대로 (회귀 금지) ───────────────────────


@pytest.mark.parametrize("capability", ["exe01", "mon03"])
def test_an_unbound_capability_run_still_drives_the_donor_graph(capability: str) -> None:
    """🥇 지금 도는 유일한 제품 경로다 — 전환이 이것을 건드리면 안 된다."""
    donor = _Graph()
    engine = _Graph()

    outcome = _driver(
        ctx=_ctx(workflow=None, capability=capability),
        donor=donor,
        work_engine_for=lambda _c, _s, _cp: (engine, {"plan": _plan()}),
    )(_claimed(), _Scope())

    assert donor.invocations, "결속 없는 run 이 도너로 안 갔다"
    assert not engine.invocations, "결속 없는 run 이 업무 엔진으로 샜다"
    assert outcome.done is True
    assert donor.invocations[0][0]["messages"][0]["content"] == "오늘 확인할 것"


# ── 9.2 셋째(핵심): 조용한 도너 낙하를 막는다 ─────────────────────────────


@pytest.mark.security
def test_a_bound_run_refuses_to_fall_back_to_the_donor_graph() -> None:
    """🔴 낙하하면 선언 판정이 **한 번도 안 일어나는데** run 은 완료로 끝난다.

    ⚠️ 조립 시점이 아니라 **구동 시점**에 죽는 것이 중요하다 — 결속 없는 run 은 공급자
    없이도 정상이므로, 조립을 막으면 도너 경로가 함께 닫힌다.
    """
    donor = _Graph()

    driver = _driver(ctx=_ctx(workflow=_BINDING), donor=donor, work_engine_for=None)

    with pytest.raises(InvalidValue, match="업무 엔진|work engine"):
        driver(_claimed(), _Scope())
    assert not donor.invocations, "거부해야 할 run 이 도너를 한 번 돌렸다"


@pytest.mark.security
def test_the_engine_supplier_is_optional_only_for_unbound_runs() -> None:
    """🔒 **양성 대조.** 공급자를 아예 안 넘겨도 결속 없는 run 은 그대로 돈다."""
    donor = _Graph()

    outcome = _driver(ctx=_ctx(workflow=None), donor=donor, supplied=False)(_claimed(), _Scope())

    assert donor.invocations
    assert outcome.done is True


# ── 9.2 넷째: `NEEDS_HUMAN` 은 완료가 아니다 ──────────────────────────────


def test_a_needs_human_decision_is_not_recorded_as_an_ordinary_completion() -> None:
    """⚠️ 그래프는 정상 종료했지만 **사람이 기준을 확인해야** 한다. 둘을 같은 값으로 안 적는다.

    ## 🔴 처음에 `waiting_approval` 로 적으려다 되돌렸다 — 그것이 더 조용한 실패였다

    주차(`park_waiting`)는 claim 대상에서 빼는 것이고, 그 run 을 다시 깨우는 것은
    **승인 결정**뿐이다. 그런데 여기서 사람이 할 일은 승인이 아니라 **기준 확인**이라
    `approval_requests` 행이 없고, 만료 sweeper 는 `FROM approval_requests` 로 돌기 때문에
    (`approval_expiry.py:59`) 그 run 을 **아예 보지 못한다.** 주차하면 영원히 거기 있는다 —
    막으려던 침묵을 더 깊은 자리로 옮기는 셈이다([[two-guards-cancel-each-other]]).

    🥇 확인 카드 대기열(`confirmation_candidates`)은 **질의로 파생**된다 — 넣어 둘 행이
    애초에 없고 늘 최신이다. 그러니 run 은 끝나되 **끝난 이유가 남는다.**
    """
    engine = _Graph(values={"decision": "NEEDS_HUMAN"})

    outcome = _driver(
        ctx=_ctx(workflow=_BINDING),
        donor=_Graph(),
        work_engine_for=lambda _c, _s, _cp: (engine, {"plan": _plan()}),
    )(_claimed(), _Scope())

    assert outcome.done is True
    assert outcome.termination_reason == "needs_confirmation", (
        "사람이 기준을 확인해야 하는 run 이 '할 일이 없었다' 와 같은 값으로 적혔다"
    )


def test_an_ordinary_engine_run_still_completes() -> None:
    """🔒 **양성 대조.** 위 단언이 모든 엔진 run 을 그 값으로 적으면 아무것도 증명 못 한다."""
    engine = _Graph(values={"decision": "NO_ACTION"})

    outcome = _driver(
        ctx=_ctx(workflow=_BINDING),
        donor=_Graph(),
        work_engine_for=lambda _c, _s, _cp: (engine, {"plan": _plan()}),
    )(_claimed(), _Scope())

    assert outcome.done is True
    assert outcome.termination_reason == "completed"
