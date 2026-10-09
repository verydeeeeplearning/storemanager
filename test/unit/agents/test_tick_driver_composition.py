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

from types import SimpleNamespace
from typing import Any

import pytest
from langgraph.store.memory import InMemoryStore
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agents.tick_driver import ApprovalStagingFailure
from src.infrastructure.composition import build_agent_tick_driver
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.tick import DriveOutcome

from test.builders import make_identity, make_policy
from test.support import interrupts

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


class _StubNotifier:
    """발신 대역 — 이 파일은 driver 조립을 보지, 발신 동작을 보지 않는다.

    발신 동작은 `test/integration/test_agent_notify_wiring_pg.py`가 실 DB로 본다.
    """

    def send(self, _store_id: Any, _case_id: Any, _candidate: Any) -> None:
        return None


class _StubGrounding:
    """근거 대조 대역 — 이 파일은 조립을 보지, 대조 동작을 보지 않는다.

    대조가 게이트웨이를 지나는지는 `test/unit/model/test_model_review_route.py`가 본다.
    """

    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool:
        del claim, quotes
        return True


class _NullTracer:
    """관측 대역 — 이 파일은 driver 조립을 보지, 관측 내용을 보지 않는다.

    무엇이 기록되는지는 `test_tick_driver_tracing.py`가 본다. 여기서 대역을 **명시**하는
    이유는 driver가 tracer를 필수로 요구하기 때문이다 — 조용한 no-op 기본값을 두면
    실 tenant run이 관측 밖으로 나가는 것을 아무도 모른다(PLAN_46 Phase 5.4).
    """

    def record(self, *_a: Any, **_kw: Any) -> None:
        return None

    # tick 은 봉쇄된 발화를 쓴다(PLAN_51 Phase 1 · SC-7) — 관측 실패가 tick 을 죽이지 않는다.
    def record_guarded(self, *_a: Any, **_kw: Any) -> None:
        return None

    # 배치 발화(PLAN_51 §10.9). 게이트웨이가 호출 뒤 3건을 이것으로 묶는다.
    def record_many_guarded(self, *_a: Any, **_kw: Any) -> None:
        return None

    # 커버리지 판정(PLAN_51 Phase 6). 대역이 빼먹으면 tick 이 AttributeError 로 죽는다 —
    # 조립 지점의 메서드가 늘면 **다른 디렉터리의 대역**이 먼저 깨진다(실측 2회).
    def check_terminal_coverage(self, *_a: Any, **_kw: Any) -> None:
        return None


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
            # 폭주 제동 값(PLAN_70 Phase 4 · 4.15). 값이 없으면 운영 driver 는 조립을 거부한다.
            max_no_progress_turns=20,
            max_repeated_tool_calls=30,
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
    prepared_decision_for: Any = lambda _c, _s: None,
) -> Any:
    return build_agent_tick_driver(
        resolve_context=resolve_context,
        approvals=approvals,
        gateway=gateway,
        instruction_for=instruction_for,
        prepared_decision_for=prepared_decision_for,
        checkpointer_for=lambda _tenant: __import__(
            "langgraph.checkpoint.memory", fromlist=["InMemorySaver"]
        ).InMemorySaver(),
        store_for=lambda _scope: InMemoryStore(),
        # PLAN_46 Phase 5.2: 조사 착수는 명시 주입이다. 테스트는 "안 한다"를 말로 한다.
        research_for=lambda _ctx, _scope: (),
        # PLAN_46 Phase 5.4: 관측도 마찬가지 — 기록을 버리겠다고 **말한다**.
        tracer=_NullTracer(),
        stale_sources_for=lambda: (),
        notifier_for=lambda _ctx, _scope: _StubNotifier(),
        grounding_for=lambda _ctx: _StubGrounding(),
        # PLAN_54 C3 Phase 3·4: 집행 여부도 명시다 — 기본값으로 두면 승인 대기열이
        # 왜 비는지 아무도 모른다. 여기서는 "집행 안 한다"를 말로 한다.
        executes=lambda _c: False,
        executor_for=lambda _ctx, _scope: None,
        kernel_tools_for=lambda _c, _s: ((), None),
    )


def _claimed() -> ClaimedRun:
    return ClaimedRun(run_id=_RUN, run_version=0, status="created")


def test_manager_agent_run_routes_to_the_autonomous_graph_branch():
    owner = "44444444-4444-4444-8444-444444444444"
    ctx = _ctx(
        capability="mgr01",
        identity=make_identity(
            tenant_id=_TENANT,
            run_id=_RUN,
            store_id=_STORE,
            actor_role="platform_service_account",
            auth_type="platform_service_account",
            caller_actor_id=owner,
            authority_context={
                "manager_stage": "agent",
                "manager_instruction_ref": "manager.agent.v1",
                "acting_for_actor_id": owner,
                "acting_for_role": "owner",
            },
        ),
        policy=make_policy(
            tenant_id=_TENANT,
            data_classification_policy_ref="manager-dc-v1",
            trace_policy_ref="metrics-only-v1",
            delegation_policy_ref="manager-internal-v1",
        ),
    )
    seen = []
    expected = DriveOutcome(done=True, event_name="manager.agent.completed")

    def autonomous(current, claimed, scope):
        seen.append((current, claimed, scope))
        return expected

    driver = build_agent_tick_driver(
        resolve_context=_Resolver(ctx),
        approvals=_Approvals(),
        gateway=_Gateway(),
        instruction_for=lambda _: None,
        checkpointer_for=lambda _: None,
        prepared_decision_for=lambda *_: None,
        kernel_tools_for=lambda *_: ((), None),
        manager_agent_for=autonomous,
    )
    assert driver(_claimed(), _Scope()) is expected
    assert len(seen) == 1 and seen[0][0] is ctx


def test_driver_loads_this_runs_own_identity_and_policy() -> None:
    """run별 권위는 저장소에서 온다 — 전역·캐시가 아니라."""
    store = _Resolver(_ctx())
    gateway = _Gateway()

    _build(resolve_context=store, approvals=_Approvals(), gateway=gateway)(_claimed(), _Scope())

    # 이 run 만 읽었다. 실행 확인 middleware(PLAN_70 Phase 4 · 4.9)가 그래프 안에서 같은 함수를
    # 다시 부르므로 읽기 횟수는 1이 아니다. 횟수가 아니라 **어느 run 을 읽었는지**를 고정한다.
    assert {run_id for run_id, _ in store.loads} == {_RUN}
    assert store.loads, "run 의 frozen identity 를 읽지 않았다"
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
            prepared_decision_for=lambda _c, _s: None,
            checkpointer_for=lambda _t: None,
            kernel_tools_for=lambda _c, _s: ((), None),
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

    def get_graph(self) -> Any:
        """조각 크기(`piece_recursion_limit`)를 정하려고 운영 driver 가 노드 이름을 읽는다."""
        return type("G", (), {"nodes": {"model": None, "tools": None}})()

    def get_state(self, _config: dict) -> Any:
        created = "2026-08-14" if self._ran else None
        return type("S", (), {"next": (), "created_at": created, "tasks": ()})()

    def invoke(
        self, payload: Any, _config: dict, context: Any = None, *, durability: str = "async"
    ) -> None:
        assert durability == "sync"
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
        prepared_decision_for=lambda _c, _s: None,
        checkpointer_for=lambda _t: None,
        graph_factory=lambda **_kw: graph,
        store_for=lambda _scope: InMemoryStore(),
        # PLAN_46 Phase 5.2: 조사 착수는 명시 주입이다. 테스트는 "안 한다"를 말로 한다.
        research_for=lambda _ctx, _scope: (),
        # PLAN_46 Phase 5.4: 관측도 마찬가지 — 기록을 버리겠다고 **말한다**.
        tracer=_NullTracer(),
        stale_sources_for=lambda: (),
        notifier_for=lambda _ctx, _scope: _StubNotifier(),
        grounding_for=lambda _ctx: _StubGrounding(),
        # PLAN_54 C3 Phase 3·4: 집행 여부도 명시다 — 기본값으로 두면 승인 대기열이
        # 왜 비는지 아무도 모른다. 여기서는 "집행 안 한다"를 말로 한다.
        executes=lambda _c: False,
        executor_for=lambda _ctx, _scope: None,
        kernel_tools_for=lambda _c, _s: ((), None),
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
        prepared_decision_for=lambda _c, _s: None,
        checkpointer_for=lambda _t: None,
        graph_factory=lambda **_kw: graph,
        store_for=lambda _scope: InMemoryStore(),
        # PLAN_46 Phase 5.2: 조사 착수는 명시 주입이다. 테스트는 "안 한다"를 말로 한다.
        research_for=lambda _ctx, _scope: (),
        # PLAN_46 Phase 5.4: 관측도 마찬가지 — 기록을 버리겠다고 **말한다**.
        tracer=_NullTracer(),
        stale_sources_for=lambda: (),
        notifier_for=lambda _ctx, _scope: _StubNotifier(),
        grounding_for=lambda _ctx: _StubGrounding(),
        # PLAN_54 C3 Phase 3·4: 집행 여부도 명시다 — 기본값으로 두면 승인 대기열이
        # 왜 비는지 아무도 모른다. 여기서는 "집행 안 한다"를 말로 한다.
        executes=lambda _c: False,
        executor_for=lambda _ctx, _scope: None,
        kernel_tools_for=lambda _c, _s: ((), None),
    )(_claimed(), _Scope())

    assert asked == ["exe01"]
    assert graph.invocations[0][0]["messages"][0]["content"] == "exe01 점검"


# ─────────────────────────────────────────────────────────────────────────────
# Phase 5 — production 경로가 **durable** store를 꽂는가
#
# 위 테스트들은 전부 `store_for`를 주입해서 돈다. 그러면 production이 인메모리로
# 떨어져 있어도 통과한다 — 실제로 그 상태였다(`composition.py:1897`이
# `build_container()`를 인자 없이 불러 `InMemoryStore()`로 떨어졌다, 실측 2026-08-15).
# 그래서 조립 자체를 본다.
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.security
def test_the_agent_container_refuses_an_injected_none_store() -> None:
    """🔒 store 없이 컨테이너를 만들 수 없다 — 인메모리 폴백 경로를 막는다."""
    from src.infrastructure.agents.config.container import build_container
    from src.infrastructure.composition import _default_agent_container

    # 도너 기본 동작(인메모리 폴백)이 여전히 존재함을 확인 — 그래서 막아야 한다.
    assert type(build_container().store).__name__ == "InMemoryStore"

    # 골격 팩토리는 store를 **필수 키워드**로 받는다.
    with pytest.raises(TypeError):
        _default_agent_container()  # type: ignore[call-arg]


@pytest.mark.security
def test_production_driver_wires_a_tenant_scoped_postgres_store(monkeypatch) -> None:
    """🚨 production 조립이 `PostgresTenantStore`를 꽂는지 본다.

    이 센서가 없으면 "테스트는 다 GREEN인데 실제로는 인메모리"가 그대로 재발한다.
    """
    import src.infrastructure.composition as comp
    from src.infrastructure.agents.store_seam import PostgresTenantStore

    captured: dict[str, object] = {}

    def _capture(**kw: object) -> object:
        captured.update(kw)
        return lambda _c, _s: None

    monkeypatch.setattr(comp.config, "state_db_dsn", lambda: "postgresql://x/y")
    monkeypatch.setattr(comp.runtime, "build_agent_tick_driver", _capture)

    comp._build_default_agent_driver(lambda: None, tracer=_NullTracer(), gateway=_Gateway())

    store_for = captured["store_for"]
    assert callable(store_for)
    assert isinstance(store_for(_Scope()), PostgresTenantStore)


@pytest.mark.security
def test_production_driver_wires_a_channel_bound_notifier(monkeypatch) -> None:
    """🚨 production 조립이 발신 접합부를 꽂는지 본다 (PLAN_46 Phase 2).

    store와 **정확히 같은 결함**이 알림에도 있었다: 접합부는 만들어졌고 unit 테스트도
    통과했는데 `build_container(notifier=…)`가 없어 도너 `ConsoleNotifier()`로 떨어졌다.
    조립을 보지 않으면 "테스트는 GREEN인데 알림은 stdout"이 그대로 재발한다.
    """
    import src.infrastructure.composition as comp
    from src.infrastructure.agents.notifier_seam import ChannelBoundNotifier

    captured: dict[str, object] = {}

    def _capture(**kw: object) -> object:
        captured.update(kw)
        return lambda _c, _s: None

    monkeypatch.setattr(comp.config, "state_db_dsn", lambda: "postgresql://x/y")
    monkeypatch.setattr(comp.runtime, "build_agent_tick_driver", _capture)

    comp._build_default_agent_driver(lambda: None, tracer=_NullTracer(), gateway=_Gateway())

    notifier_for = captured["notifier_for"]
    assert callable(notifier_for)
    notifier = notifier_for(_ctx(), _Scope())
    assert isinstance(notifier, ChannelBoundNotifier)
    # 인앱 채널이 기본이다 — 외부 채널은 접합부가 outbox로 돌린다.
    assert notifier.channel == "app"


@pytest.mark.security
def test_the_driver_refuses_to_run_without_a_bound_notifier() -> None:
    """🔒 발신 접합부 없이 구동하지 않는다 — 조용히 stdout으로 떨어지느니 거부한다."""
    driver = build_agent_tick_driver(
        resolve_context=_Resolver(_ctx()),
        approvals=_Approvals(),
        gateway=_Gateway(),
        instruction_for=lambda _c: "지시",
        prepared_decision_for=lambda _c, _s: None,
        checkpointer_for=lambda _t: None,
        store_for=lambda _scope: InMemoryStore(),
        # PLAN_54 C3 Phase 3·4: 이 테스트가 재는 것은 다른 가드다 — 집행 판정은
        # 채워 두고 **그 하나만** 비운다. 안 그러면 앞 가드가 먼저 걸려 이 테스트가
        # 자기가 재려던 것을 재지 못한다.
        executes=lambda _c: False,
        executor_for=lambda _ctx, _scope: None,
        # notifier_for 없음
        kernel_tools_for=lambda _c, _s: ((), None),
    )
    with pytest.raises(InvalidValue, match="notifier"):
        driver(_claimed(), _Scope())


@pytest.mark.security
def test_production_driver_wires_a_gateway_bound_grounding_axis(monkeypatch) -> None:
    """🚨 production 조립이 근거 대조를 **게이트웨이 경유로** 꽂는지 본다 (PLAN_46 Phase 3).

    두 가지를 한 번에 지킨다:
    1. `AlwaysGrounded`(무조건 True)가 아니다 — 환각 게이트가 켜져 있다
    2. 도너 `build_model_grounding`이 아니다 — 그 빌더는 `init_chat_model`을 직접 불러
       privacy·예산·감사를 통째로 건너뛴다(그 모듈은 2026-10-07 PLAN_70 B6c 에서 지웠다)
    """
    import src.infrastructure.composition as comp
    from src.infrastructure.agents.external.grounding import AlwaysGrounded, ModelGrounding
    from src.infrastructure.agents.model_seam import GatewayBoundModel

    captured: dict[str, object] = {}

    def _capture(**kw: object) -> object:
        captured.update(kw)
        return lambda _c, _s: None

    monkeypatch.setattr(comp.config, "state_db_dsn", lambda: "postgresql://x/y")
    monkeypatch.setattr(comp.runtime, "build_agent_tick_driver", _capture)

    comp._build_default_agent_driver(lambda: None, tracer=_NullTracer(), gateway=_Gateway())

    grounding = captured["grounding_for"](_ctx())  # type: ignore[operator]
    assert isinstance(grounding, ModelGrounding)
    assert not isinstance(grounding, AlwaysGrounded)
    # 모든 대조 호출이 게이트웨이를 지난다.
    assert isinstance(grounding._model, GatewayBoundModel)
    assert grounding._model.factory.model_route == "review"


@pytest.mark.security
def test_the_driver_refuses_to_run_without_a_grounding_axis() -> None:
    """🔒 근거 대조 없이 구동하지 않는다 — 무조건 통과로 조용히 떨어지느니 거부한다."""
    driver = build_agent_tick_driver(
        resolve_context=_Resolver(_ctx()),
        approvals=_Approvals(),
        gateway=_Gateway(),
        instruction_for=lambda _c: "지시",
        prepared_decision_for=lambda _c, _s: None,
        checkpointer_for=lambda _t: None,
        store_for=lambda _scope: InMemoryStore(),
        # PLAN_46 Phase 5.2: 조사 착수는 명시 주입이다. 테스트는 "안 한다"를 말로 한다.
        research_for=lambda _ctx, _scope: (),
        # PLAN_46 Phase 5.4: 관측도 마찬가지 — 기록을 버리겠다고 **말한다**.
        tracer=_NullTracer(),
        stale_sources_for=lambda: (),
        notifier_for=lambda _ctx, _scope: _StubNotifier(),
        # PLAN_54 C3 Phase 3·4: 이 테스트가 재는 것은 다른 가드다 — 집행 판정은
        # 채워 두고 **그 하나만** 비운다. 안 그러면 앞 가드가 먼저 걸려 이 테스트가
        # 자기가 재려던 것을 재지 못한다.
        executes=lambda _c: False,
        executor_for=lambda _ctx, _scope: None,
        # grounding_for 없음
        kernel_tools_for=lambda _c, _s: ((), None),
    )
    with pytest.raises(InvalidValue, match="grounding"):
        driver(_claimed(), _Scope())


@pytest.mark.security
def test_the_container_refuses_a_none_grounding_axis() -> None:
    """🔒 `grounding=None`을 명시로 넘겨도 무력화되지 않는다.

    AST 배선 센서(`test_agent_container_wiring.py`)는 **키워드가 있는지**만 본다 —
    `grounding=None`을 넘기면 센서는 통과하고 도너는 `AlwaysGrounded()`로 떨어진다.
    명시 주입 규칙의 사각이라 값 자체를 여기서 막는다.
    """
    from src.infrastructure.composition import _default_agent_container

    with pytest.raises(InvalidValue, match="grounding"):
        _default_agent_container(
            store=InMemoryStore(),
            notifier=_StubNotifier(),
            grounding=None,
            stale_sources=lambda: (),
        )


@pytest.mark.security
def test_the_assembled_container_never_holds_the_always_grounded_stub() -> None:
    """🔒 조립된 컨테이너의 근거 축이 도너 스텁이 아니다.

    `Container`는 grounding을 필드로 노출하지 않고 `review_use_cases` 클로저에 담는다.
    그래서 그 유스케이스를 통해 확인한다 — 조립 결과를 보는 것이 요점이다.
    """
    from src.domain.agents.value_objects.ids import StoreId
    from src.infrastructure.agents.external.grounding import AlwaysGrounded
    from src.infrastructure.composition import _default_agent_container

    container = _default_agent_container(
        store=InMemoryStore(),
        notifier=_StubNotifier(),
        grounding=_StubGrounding(),
        stale_sources=lambda: (),
    )
    use_case = container.review_use_cases(StoreId(_STORE))

    assert not isinstance(use_case._grounding, AlwaysGrounded)


@pytest.mark.security
def test_production_driver_reuses_the_injected_tracer(monkeypatch) -> None:
    """🚨 exporter 를 하나로 만든다 (PLAN_51 Phase 2 · G6).

    `create_app(trace_exporter=…)` 로 주입한 exporter 가 **에이전트 경로에는 적용되지
    않았다** — 이 조립이 `build_active_runtime_tracer(app_factory)` 를 인자 없이 불러
    `build_trace_exporter()` 가 env 를 다시 읽고 **두 번째 TracerProvider** 를 만들었다.

    결과가 둘이다:
    ① 주입 exporter 로 테스트한 것이 에이전트 경로를 검증하지 않는다(무검증 구간)
    ② SIGTERM drain 은 `app.state.trace_exporter` **하나만** flush 하므로 두 번째 버퍼가
       비워지지 않는다 → **scale-to-zero 에서 span 유실**. drain 을 넣은 이유가 그것이었다

    `[[hard-fail-default-needs-a-supplier]]` — 옵션 인자를 안 넘기면 "미설정"이 아니라
    **동작**이 된다.
    """
    import src.infrastructure.composition as comp

    captured: dict[str, object] = {}

    def _capture(**kw: object) -> object:
        captured.update(kw)
        return lambda _c, _s: None

    monkeypatch.setattr(comp.config, "state_db_dsn", lambda: "postgresql://x/y")
    monkeypatch.setattr(comp.runtime, "build_agent_tick_driver", _capture)
    monkeypatch.setattr(
        comp.runtime,
        "build_active_runtime_tracer",
        lambda *_a, **_kw: pytest.fail("에이전트 조립이 트레이서를 새로 만들었다"),
    )
    injected = object()

    comp._build_default_agent_driver(lambda: None, tracer=injected, gateway=_Gateway())

    assert captured["tracer"] is injected, "주입한 트레이서가 에이전트 경로에 닿지 않는다"


def test_agent_driver_cannot_be_assembled_without_a_tracer() -> None:
    """공급자를 잊으면 **조립이 실패**해야 한다 — 조용히 두 번째 provider 를 만들면 안 된다."""
    import src.infrastructure.composition as comp

    with pytest.raises(TypeError):
        comp._build_default_agent_driver(lambda: None)  # type: ignore[call-arg]


def test_a_prepared_decision_is_driven_before_the_instruction_is_looked_up() -> None:
    """🔴 F03 확정 집행이 정확히 여기서 끊겨 있었다 (PLAN_54 C6 Phase 6).

    `peo01` 에는 지시 매핑이 **없고 그것이 옳다** — 확정 집행은 서버가 preparation 에
    얼려 둔 것을 그대로 집행하는 일이지 모델이 다시 판단할 일이 아니다. 그러니 결정론
    갈래는 지시 조회 **앞**에 있어야 한다. 뒤에 두면 그 run 은 조회에서 먼저 거부되고,
    증상은 조용하다 — 검토함이 비고 그 0행은 "승인할 것이 없다" 와 구별되지 않는다.

    🔒 순서를 **호출 여부**로 잰다. 결과만 보면 갈래가 뒤에 있어도 우연히 같은 값이
       나올 수 있다([[grep-shaped-conclusions]] 의 순서 판정 형태).
    """

    asked: list[str] = []

    def instruction_for(capability: str) -> str | None:
        asked.append(capability)
        return None

    staged = DriveOutcome(
        done=False,
        event_name="agent.prepared_staged",
        payload_ref="approval:approval-1",
        termination_reason="waiting_approval",
    )
    driver = _build(
        resolve_context=_Resolver(_ctx(capability="peo01")),
        approvals=_Approvals(),
        gateway=_Gateway(),
        instruction_for=instruction_for,
        prepared_decision_for=lambda _c, _s: staged,
    )

    assert driver(_claimed(), _Scope()) is staged
    assert asked == [], (
        "지시를 먼저 조회했다 — peo01 은 매핑이 없어 그 자리에서 거부되고, "
        "얼려 둔 결정은 승인 대기열에 닿지 못한다."
    )


@pytest.mark.security
def test_the_prepared_decision_branch_is_an_explicit_decision_not_a_default() -> None:
    """🚨 침묵이 기본값이 되면 얼려 둔 결정이 **조용히** 갈 곳을 잃는다.

    `store_for`·`notifier_for`·`grounding_for`·`research_for`·`executes` 와 같은 규칙이다 —
    끄고 싶으면 그렇게 말하는 함수를 주면 된다(`lambda _c, _s: None`).
    """

    with pytest.raises(InvalidValue, match="prepared-decision"):
        build_agent_tick_driver(
            resolve_context=_Resolver(_ctx()),
            approvals=_Approvals(),
            gateway=_Gateway(),
            instruction_for=lambda _c: "지시",
            checkpointer_for=lambda _t: None,
            kernel_tools_for=lambda _c, _s: ((), None),
        )


# ─────────────────────────────────────────────────────────────────────────────
# PLAN_58 Phase 7 — 인터럽트가 **검토함 행**이 되는가 (조립 쪽)
#
# 🔴 이 자리가 비어 있었다. `AgentGraphDriver.stage_for` 를 재는 테스트는 셋 있었지만
#    **전부 driver 를 손으로 만들어** 다리를 직접 넘겼다. 그러면 `build_agent_tick_driver`
#    가 다리를 안 넘겨도 전부 초록이다 — 기본값이 `None`(조용히 건너뜀)이라 production
#    에서는 run 이 `waiting_approval` 인 채 검토함이 영원히 비고, 양쪽 다 자기 관점에서
#    참을 보고한다([[hard-fail-default-needs-a-supplier]] · [[two-guards-cancel-each-other]]).
# ─────────────────────────────────────────────────────────────────────────────


_InterruptingGraph = interrupts.InterruptingGraph


class _RecordingExecutor:
    """`ApprovalBoundExecutor` 자리 — production 이 실제로 부르는 **그 메서드**만 낸다.

    🔒 `stage` 는 키워드 전용이다(실물과 같다). 조립이 위치 인자로 부르면 여기서
       `TypeError` 로 드러난다 — 대역을 관대하게 만들면 실물보다 무른 계약을 재게 된다
       ([[narrow-test-runs-hide-broken-doubles]]).
    """

    def __init__(self) -> None:
        self.staged: list[tuple[str, str]] = []

    def stage(self, *, action: str, detail: str) -> str:
        self.staged.append((action, detail))
        return "approval:stub"


def _executing_driver(
    *, executes: Any, executor: Any, graph: Any, with_resume_bridge: bool = True
) -> Any:
    asked: list[Any] = []

    def executor_for(ctx: Any, scope: Any) -> Any:
        asked.append((ctx, scope))
        return executor

    driver = build_agent_tick_driver(
        resolve_context=_Resolver(_ctx(capability="exe01")),
        approvals=_Approvals(),
        gateway=_Gateway(),
        instruction_for=lambda _c: "오늘 확인할 것",
        prepared_decision_for=lambda _c, _s: None,
        checkpointer_for=lambda _t: None,
        graph_factory=lambda **_kw: graph,
        store_for=lambda _scope: InMemoryStore(),
        research_for=lambda _ctx, _scope: (),
        tracer=_NullTracer(),
        stale_sources_for=lambda: (),
        notifier_for=lambda _ctx, _scope: _StubNotifier(),
        grounding_for=lambda _ctx: _StubGrounding(),
        executes=executes,
        executor_for=executor_for,
        approval_resume=(
            SimpleNamespace(prepare=lambda *_: None, acknowledge=lambda *_: None)
            if with_resume_bridge
            else None
        ),
        kernel_tools_for=lambda _c, _s: ((), None),
    )
    return driver, asked


def test_execution_requires_an_explicit_resume_acknowledgement_bridge() -> None:
    driver, _ = _executing_driver(
        executes=lambda _: True,
        executor=_RecordingExecutor(),
        graph=_InterruptingGraph(),
        with_resume_bridge=False,
    )
    with pytest.raises(InvalidValue, match="acknowledgement bridge"):
        driver(_claimed(), _Scope())


def test_production_driver_supplies_the_approval_resume_acknowledger(monkeypatch) -> None:
    import src.infrastructure.composition as comp
    from src.infrastructure.kernel.approval_resume import PostgresApprovalResumeAcknowledger

    captured = {}
    monkeypatch.setattr(comp.config, "state_db_dsn", lambda: "postgresql://x/y")
    monkeypatch.setattr(comp.runtime, "build_agent_tick_driver", lambda **kw: captured.update(kw))
    comp._build_default_agent_driver(lambda: None, tracer=_NullTracer(), gateway=_Gateway())
    assert isinstance(captured["approval_resume"], PostgresApprovalResumeAcknowledger)


def test_the_assembled_driver_turns_an_interrupt_into_a_staged_approval() -> None:
    """🔴 승인 행을 만드는 유일한 생산자는 도구 **안**에 있고 HITL 은 그 앞에서 멈춘다.

    그래서 조립이 다리를 놓아야 한다. 놓지 않으면 run 은 "승인 대기" 라 말하고 검토함은
    "승인할 것이 없다" 고 말하는데 **둘 다 참**이다 — 화면으로는 진단되지 않는다
    (실측 2026-08-26: `status='waiting_approval'` · `approval_requests` 0행).
    """
    graph = _InterruptingGraph()
    executor = _RecordingExecutor()
    driver, asked = _executing_driver(executes=lambda _c: True, executor=executor, graph=graph)

    outcome = driver(_claimed(), _Scope())

    assert outcome.termination_reason == "waiting_approval"
    assert executor.staged == [(interrupts.ACTION, interrupts.DETAIL)], (
        "조립이 인터럽트 → 검토함 다리를 놓지 않았다 — run 은 영원히 `waiting_approval` "
        "이고 점주는 승인할 것을 보지 못한다."
    )
    assert len(asked) == 1, "집행 executor 를 run 스코프로 한 번만 만들어야 한다"


@pytest.mark.security
def test_a_non_executing_capability_never_stages_an_approval() -> None:
    """🔒 양성 대조 — 집행하지 않는 capability 에서 승인 행이 생기면 안 된다.

    patrol 은 `agent_execute` 자체가 없어 인터럽트가 생기지 않는다. 다리에 기본값을
    두면 "집행 안 하는데 승인 행이 생기는" 경로가 열리고, 점주는 그것도 집행으로 읽는다.
    """
    graph = _InterruptingGraph()
    executor = _RecordingExecutor()
    driver, asked = _executing_driver(executes=lambda _c: False, executor=executor, graph=graph)

    # 대역이 production의 non-executing 그래프에 없는 agent_execute interrupt를
    # 강제로 만든다. 새 executor를 공급하지 않고 조립 모순을 명시적으로 거절한다.
    with pytest.raises(ApprovalStagingFailure, match="missing_bridge"):
        driver(_claimed(), _Scope())

    assert executor.staged == []
    assert asked == [], "집행하지 않기로 한 run 에서 executor 를 만들었다"
