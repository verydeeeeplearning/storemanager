"""실 DB 에서 조각 한도는 대기이고, run 전체 한도가 끝을 정한다. PLAN_70 Phase 4 (4.5, 4.10, 4.15).

단위 시험(`test/unit/agents/test_run_limits.py`)은 큐와 DB 를 대역으로 둔다. 이 파일은 `run_tick` 과
`PostgresRunQueue.settle` 을 **실물**로 두고, 같은 run 을 `/tick` 여러 번에 걸쳐 구동한다.
확인할 것은 DB 에 남는 값이다: `graph_runs.status`, `termination_reason`,
`outer_failure_count`, lease 해제, 그리고 감사 경계 `graph_checkpoints.event_name`.

확인하는 것:
1. 조각 한도에 닿은 run 은 상태가 종료로 바뀌지 않고, `outer_failure_count` 가 늘지 않고, lease 가
   풀리고, `agent.piece_limit` 경계가 남는다. 다음 `/tick` 이 같은 run 을 이어 받아 끝낸다.
2. run 전체 모델 호출 상한은 tick 을 건너 누적된다. 닿으면 `budget_exhausted` 로 끝나고
   `agent.limit.model_calls` 경계가 남는다. 재시도 실패 횟수는 늘지 않는다.
3. 폭주 제동도 tick 을 건너 누적된다. 닿으면 `failed` 로 끝나고
   `agent.limit.repeated_tool_calls` 경계가 남는다. 재시도 실패 횟수는 늘지 않는다.

체크포인터는 `InMemorySaver` 를 tick 사이에 공유한다. 체크포인터의 영속성 자체는
`test_agent_recovery_pg.py` 가 다룬다. 이 파일이 재는 것은 큐가 조각 대기를 실패로 세지 않는다는
점이다.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from src.application.run_context import RunContextResolver
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.apps import build_patrol_agent
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.middleware.runaway_brake import RunawayBrakeMiddleware
from src.infrastructure.agents.tick_driver import AgentGraphDriver, piece_recursion_limit
from src.infrastructure.kernel.run_queue import CLAIMABLE_STATES, PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.runtime.tick import run_tick

from test.builders import make_identity
from test.conftest import DB_STORE_A
from test.support.models import ScriptedChatModel, final_message, tool_call_message
from test.support.static_policy_provider import StaticPolicyProvider

pytestmark = pytest.mark.integration

_MAX_TICKS = 12


def _create_run(factory: Any, scope: Any) -> str:
    run_id = str(uuid4())
    identity = make_identity(
        tenant_id=scope.tenant_id,
        store_id=DB_STORE_A,
        run_id=run_id,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    PostgresRunStateStore(factory).create(
        identity, StaticPolicyProvider().snapshot_for(identity), scope, capability="mon03"
    )
    return run_id


def _row(admin: Any, run_id: str) -> dict[str, Any]:
    return admin.execute(  # type: ignore[no-any-return]
        "SELECT status, termination_reason, outer_failure_count, lease_owner "
        "FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()


def _events(admin: Any, run_id: str) -> dict[str, int]:
    rows = admin.execute(
        "SELECT event_name, count(*) AS n FROM graph_checkpoints WHERE run_id=%s "
        "GROUP BY event_name",
        (run_id,),
    ).fetchall()
    return {row["event_name"]: row["n"] for row in rows}


def _looping_model(turns: int) -> ScriptedChatModel:
    """`retrieve_criteria` 를 같은 인자로 `turns` 번 부른 뒤 끝나는 모델. 호출 id 는 모두 다르다."""
    calls = [
        tool_call_message("retrieve_criteria", {"store_id": "x"}, f"call-{n}") for n in range(turns)
    ]
    return ScriptedChatModel(responses=[*calls, final_message("끝")], calls=[])


class _Run:
    """같은 run 을 `/tick` 여러 번에 걸쳐 구동한다. 체크포인터와 모델은 tick 사이에 공유한다."""

    def __init__(
        self,
        *,
        app_conn_factory: Any,
        scope: Any,
        run_id: str,
        model: ScriptedChatModel,
        max_model_calls: int = 400,
        brake: RunawayBrakeMiddleware | None = None,
    ) -> None:
        self._factory = app_conn_factory
        self._scope = scope
        self.run_id = run_id
        self._model = model
        self._max_model_calls = max_model_calls
        self._brake = brake
        self._checkpointer = InMemorySaver()
        self._store = InMemoryStore()

    def tick(self) -> Any:
        run_states = PostgresRunStateStore(self._factory)
        resolver = RunContextResolver(run_store=run_states)

        def driver(claimed: Any, drive_scope: Any) -> Any:
            guard = RunAuthorityMiddleware(
                assert_runnable=lambda: resolver.resolve(
                    claimed.run_id,
                    drive_scope,
                    lease_owner=claimed.lease_owner or None,
                    run_version=claimed.run_version,
                )
            )
            container = build_container(
                store=self._store, run_guard=guard, runaway_brake=self._brake
            )
            graph = build_patrol_agent(
                container,
                model=self._model,
                max_model_calls=self._max_model_calls,
                checkpointer=self._checkpointer,
            )
            return AgentGraphDriver(
                graph=graph,
                context_for=lambda *_: StoreOsContext(store_id=StoreId(DB_STORE_A)),
                initial_input=lambda *_: {"messages": [{"role": "user", "content": "점검"}]},
                piece_limit=piece_recursion_limit(graph),
            )(claimed, drive_scope)

        return run_tick(
            queue=PostgresRunQueue(self._factory),
            run_store=run_states,
            outbox=OutboxService(self._factory),
            driver=driver,
            dispatcher=lambda _ref: "synthetic:unused",
            scope=self._scope,
            worker_id="piece-worker",
            limit=1,
        )


def test_a_piece_limit_hit_leaves_the_run_pending_and_the_next_tick_finishes_it(
    seed_tenants: Any, pg_admin: Any, app_conn_factory: Any, scope_a: Any
) -> None:
    """조각 한도는 실패가 아니다: 상태 유지, 실패 횟수 0, lease 해제, 다음 tick 이 이어 받는다."""
    run_id = _create_run(app_conn_factory, scope_a)
    model = _looping_model(10)
    run = _Run(app_conn_factory=app_conn_factory, scope=scope_a, run_id=run_id, model=model)

    pending_ticks = 0
    for _ in range(_MAX_TICKS):
        report = run.tick()
        row = _row(pg_admin, run_id)
        assert row["outer_failure_count"] == 0, "조각 대기가 재시도 실패로 세어졌다"
        assert report.failed == () and report.retry_scheduled == ()
        if report.completed:
            break
        pending_ticks += 1
        assert report.advanced == (run_id,)
        assert row["status"] in CLAIMABLE_STATES, row
        assert row["lease_owner"] is None, "조각 대기가 lease 를 쥐고 있다"
    else:
        raise AssertionError(f"{_MAX_TICKS} tick 안에 끝나지 않았다")

    assert pending_ticks >= 2, "11번 모델을 부르는 run 이 조각 하나에 끝났다 - 조각이 너무 크다"
    assert _row(pg_admin, run_id)["status"] == "completed"
    assert len(model.calls) == 11, "조각을 건너 이어 가도 모델 호출이 중복되지 않는다"
    assert _events(pg_admin, run_id).get("agent.piece_limit") == pending_ticks


def test_the_model_call_cap_counts_across_ticks_and_ends_the_run_as_budget_exhausted(
    seed_tenants: Any, pg_admin: Any, app_conn_factory: Any, scope_a: Any
) -> None:
    """run 전체 모델 호출 상한은 tick 을 건너 누적된다. 닿으면 실패가 아니라 예산 소진이다."""
    run_id = _create_run(app_conn_factory, scope_a)
    model = _looping_model(40)
    run = _Run(
        app_conn_factory=app_conn_factory,
        scope=scope_a,
        run_id=run_id,
        model=model,
        max_model_calls=6,
    )

    first = run.tick()
    assert first.completed == (), "상한(6)보다 작은 조각(4)에서 끝났다"
    assert _row(pg_admin, run_id)["status"] in CLAIMABLE_STATES

    second = run.tick()

    assert second.completed == (run_id,)
    row = _row(pg_admin, run_id)
    assert row["status"] == "budget_exhausted"
    assert row["termination_reason"] == "budget_exhausted"
    assert row["outer_failure_count"] == 0
    assert len(model.calls) == 6, "상한을 넘어 모델이 불렸다"
    events = _events(pg_admin, run_id)
    assert events.get("agent.limit.model_calls") == 1
    assert events.get("agent.piece_limit") == 1


def test_the_runaway_brake_counts_across_ticks_and_ends_the_run_as_failed(
    seed_tenants: Any, pg_admin: Any, app_conn_factory: Any, scope_a: Any
) -> None:
    """같은 호출의 반복은 tick 을 건너 센다. 7번째 같은 호출 요청(허용 6번)에서 멈춘다."""
    run_id = _create_run(app_conn_factory, scope_a)
    model = _looping_model(40)
    run = _Run(
        app_conn_factory=app_conn_factory,
        scope=scope_a,
        run_id=run_id,
        model=model,
        brake=RunawayBrakeMiddleware(max_repeated_tool_calls=6, max_no_progress_turns=20),
    )

    first = run.tick()
    assert first.completed == (), "허용 횟수(6)보다 작은 조각(4)에서 끝났다"

    second = run.tick()

    assert second.completed == (run_id,)
    row = _row(pg_admin, run_id)
    assert row["status"] == "failed"
    assert row["termination_reason"] == "failed"
    assert row["outer_failure_count"] == 0, "폭주 제동이 재시도 실패로 세어졌다"
    assert len(model.calls) == 7
    assert _events(pg_admin, run_id).get("agent.limit.repeated_tool_calls") == 1
