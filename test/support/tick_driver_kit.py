"""`build_agent_tick_driver` 를 시험에서 조립하는 도구 모음 (PLAN_70 Phase 4).

`/tick` 에이전트 driver 는 침묵 기본값을 금지해서 거의 모든 의존을 **명시 주입**으로 받는다.
그 결과 driver 를 조립하는 시험마다 같은 대역 15개를 되풀이해 적게 된다. 이 모듈은 그 대역과
조립 함수를 한 곳에 두어, 매장 범위 시험(4.3)과 실행 확인 시험(4.9)이 같은 모양을 쓰게 한다.

각 대역은 '이 시험은 조립을 보지, 대역의 동작을 보지 않는다'는 뜻으로 일부러 비어 있다.
"""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from src.domain.interfaces.ports import (
    ModelToolCall,
    RunContext,
    RuntimeControlKnobs,
    TokenBudget,
)
from src.infrastructure.composition import build_agent_tick_driver
from src.infrastructure.kernel.run_queue import ClaimedRun

from test.builders import make_identity, make_policy

TENANT = "11111111-1111-4111-8111-111111111111"
RUN = "22222222-2222-4222-8222-222222222222"
STORE = "33333333-3333-4333-8333-333333333333"


class Scope:
    tenant_id = TENANT


class Approvals:
    def decision_for_run(self, run_id: str, _scope: Any) -> str | None:
        return None


class Notifier:
    def send(self, _store_id: Any, _case_id: Any, _candidate: Any) -> None:
        return None


class Grounding:
    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool:
        return True


class RecordingTracer:
    """기록을 버리지 않고 남긴다. '부수 효과가 없었다'는 단언에 쓴다."""

    def __init__(self) -> None:
        self.records: list[Any] = []

    def record(self, *args: Any, **_kw: Any) -> None:
        self.records.append(args)

    def record_guarded(self, *args: Any, **_kw: Any) -> None:
        self.records.append(args)

    def record_many_guarded(self, *args: Any, **_kw: Any) -> None:
        self.records.append(args)

    def check_terminal_coverage(self, *_a: Any, **_kw: Any) -> None:
        return None


class ScriptedGateway:
    """모델 게이트웨이 대역. `tool_call_script` 의 도구 호출을 차례로 내고 그 뒤엔 최종 문장을 낸다.

    호출마다 요청을 `calls` 에 남긴다. 모델이 몇 번 불렸는지가 곧 `len(calls)` 이다.
    """

    def __init__(self, tool_call_script: tuple[tuple[str, dict[str, Any]], ...] = ()) -> None:
        self.calls: list[Any] = []
        self._script = tool_call_script

    def complete(self, request: Any, _policy: Any, _budget: Any) -> Any:
        index = len(self.calls)
        self.calls.append(request)
        calls: tuple[ModelToolCall, ...] = ()
        if index < len(self._script):
            name, arguments = self._script[index]
            calls = (ModelToolCall(name=name, arguments=arguments, call_id=f"call-{index}"),)
        fields = {"decision": "EXECUTE", "output_ref": "확인했습니다", "tool_calls": calls}
        return type("R", (), fields)()


class RecordingGraph:
    """실 그래프 자리. invoke 가 받은 컨텍스트와 입력을 남긴다."""

    def __init__(self) -> None:
        self.invocations: list[tuple[Any, Any]] = []
        self._ran = False

    def get_graph(self) -> Any:
        """조각 크기(`piece_recursion_limit`)를 정하려고 운영 driver 가 노드 이름을 읽는다."""
        return type("G", (), {"nodes": {"model": None, "tools": None}})()

    def get_state(self, _config: dict[str, Any]) -> Any:
        created = "2026-10-08" if self._ran else None
        return type("S", (), {"next": (), "created_at": created, "tasks": ()})()

    def invoke(
        self, payload: Any, _config: dict[str, Any], context: Any = None, *, durability: str = ""
    ) -> None:
        self._ran = True
        self.invocations.append((payload, context))


def make_ctx(*, store_id: Any = STORE, capability: str = "mon03") -> RunContext:
    return RunContext(
        identity=make_identity(tenant_id=TENANT, run_id=RUN, store_id=store_id),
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
        capability=capability,
    )


class FixedResolver:
    """`RunContextResolver.resolve` 자리. 항상 같은 컨텍스트를 돌려준다."""

    def __init__(self, ctx: RunContext) -> None:
        self.ctx = ctx

    def __call__(self, run_id: str, scope: Any, **kw: Any) -> RunContext:
        return self.ctx


def claimed_run() -> ClaimedRun:
    return ClaimedRun(run_id=RUN, run_version=0, status="created")


def build_driver(*, resolve_context: Any, gateway: Any, **overrides: Any) -> Any:
    """명시 주입이 필요한 인자를 모두 채워 driver 를 조립한다. `overrides` 로 일부를 바꾼다."""
    params: dict[str, Any] = {
        "resolve_context": resolve_context,
        "approvals": Approvals(),
        "gateway": gateway,
        "instruction_for": lambda _c: "오늘 확인할 것",
        "prepared_decision_for": lambda _c, _s: None,
        "checkpointer_for": lambda _tenant: InMemorySaver(),
        "store_for": lambda _scope: InMemoryStore(),
        "research_for": lambda _ctx, _scope: (),
        "tracer": RecordingTracer(),
        "stale_sources_for": lambda: (),
        "notifier_for": lambda _ctx, _scope: Notifier(),
        "grounding_for": lambda _ctx: Grounding(),
        "executes": lambda _c: False,
        "executor_for": lambda _ctx, _scope: None,
        "kernel_tools_for": lambda _c, _s: ((), None),
    }
    params.update(overrides)
    return build_agent_tick_driver(**params)
