"""실 DB 의 중지 요청이 그래프 실행 중에 다음 호출을 막는다. PLAN_70 Phase 4 (4.4, 4.9).

단위 시험(`test/integration/agents/test_run_authority_middleware.py`)은 중지 스위치를 대역으로
둔다. 이 파일은 확인 함수를 **실물**로 둔다: `RunContextResolver.resolve` 가 실 Postgres 의
`graph_runs` 행을 읽고, 점주 업무 중지(`manager_case_control._stop_runs`)가 쓰는 것과 같은
문장으로 중지를 요청한다.

그 문장은 `stop_requested_*` 네 열을 쓰고 **`run_version` 을 1 올린다**. 그래서 확인 함수는
중지를 run 버전보다 먼저 봐야 한다(`run_context.py` 의 순서). 먼저 보지 않으면 중지가
'낡은 claim'(`VersionUnavailable`) 으로 오인된다.

확인하는 것:
1. 도구가 실행되는 동안 중지가 요청되면 다음 모델 호출이 일어나지 않는다.
2. 그 run 은 `cancelled` 로 닫히고 `stop_consumed_at` 이 채워진다(`run_tick` 의 소비 경로).
3. 그래프를 멈춘 예외는 `RunStopRequested` 이고 `VersionUnavailable` 이 아니다.
4. run 버전만 올라간 경우(재claim 흉내)는 `VersionUnavailable` 로 멈추고 완료로 만들지 않는다.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import psycopg
import pytest
from deepagents import create_deep_agent
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from src.application.run_context import RunContextResolver
from src.domain.errors import RunStopRequested
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.tick_driver import AgentGraphDriver
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.runtime.tick import run_tick

from test.builders import make_identity
from test.conftest import _ADMIN_DSN, DB_STORE_A
from test.support.models import ScriptedChatModel, final_message, tool_call_message
from test.support.static_policy_provider import StaticPolicyProvider

pytestmark = [pytest.mark.integration, pytest.mark.security]

_STOP_AS_OPERATOR = (
    "UPDATE graph_runs SET stop_requested_at=now(), stop_reason='runtime.test.stop', "
    "stop_requested_by='runtime-test-operator', stop_requested_run_version=run_version, "
    "run_version=run_version+1 WHERE run_id=%s"
)
_BUMP_VERSION_ONLY = "UPDATE graph_runs SET run_version=run_version+1 WHERE run_id=%s"
_CHANGE_NOTHING = "SELECT %s::text"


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
        "SELECT status, termination_reason, run_version, stop_requested_at, stop_consumed_at "
        "FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()


def _script() -> list[Any]:
    return [tool_call_message("request_changes", {}), final_message("끝")]


def _tick(
    *,
    app_conn_factory: Any,
    scope: Any,
    run_id: str,
    sql_on_tool_call: str,
    model: ScriptedChatModel,
) -> tuple[Any, list[Exception]]:
    """`request_changes` 도구가 `sql_on_tool_call` 을 실행하는 그래프로 run 1개를 tick 한다.

    그래프를 멈춘 예외를 `run_tick` 이 삼키기 전에 `raised` 에 남긴다.
    """
    run_states = PostgresRunStateStore(app_conn_factory)
    resolver = RunContextResolver(run_store=run_states)
    raised: list[Exception] = []

    @tool
    def request_changes() -> str:
        """시험용 도구. 운영자가 run 상태를 바꾼 것처럼 DB 를 갱신한다."""
        with psycopg.connect(_ADMIN_DSN, autocommit=True) as admin:
            admin.execute(sql_on_tool_call, (run_id,))
        return "ok"

    def driver(claimed: Any, drive_scope: Any) -> Any:
        guard = RunAuthorityMiddleware(
            assert_runnable=lambda: resolver.resolve(
                claimed.run_id,
                drive_scope,
                lease_owner=claimed.lease_owner or None,
                run_version=claimed.run_version,
            )
        )
        graph = create_deep_agent(
            model=model,
            tools=[request_changes],
            middleware=[guard],
            checkpointer=InMemorySaver(),
        )
        agent_driver = AgentGraphDriver(
            graph=graph,
            context_for=lambda *_: None,
            initial_input=lambda *_: {"messages": [{"role": "user", "content": "점검"}]},
        )
        try:
            return agent_driver(claimed, drive_scope)
        except Exception as exc:
            raised.append(exc)
            raise

    report = run_tick(
        queue=PostgresRunQueue(app_conn_factory),
        run_store=run_states,
        outbox=OutboxService(app_conn_factory),
        driver=driver,
        dispatcher=lambda _ref: "synthetic:unused",
        scope=scope,
        worker_id="authority-worker",
        limit=1,
    )
    return report, raised


def test_a_stop_requested_during_a_tool_call_blocks_the_next_model_call_and_cancels_the_run(
    seed_tenants: Any, pg_admin: Any, app_conn_factory: Any, scope_a: Any
) -> None:
    run_id = _create_run(app_conn_factory, scope_a)
    model = ScriptedChatModel(responses=_script(), calls=[])

    report, raised = _tick(
        app_conn_factory=app_conn_factory,
        scope=scope_a,
        run_id=run_id,
        sql_on_tool_call=_STOP_AS_OPERATOR,
        model=model,
    )

    assert len(model.calls) == 1, "중지 요청 뒤에 모델이 다시 호출됐다"
    assert len(raised) == 1 and isinstance(raised[0], RunStopRequested), raised
    assert report.completed == (run_id,)
    row = _row(pg_admin, run_id)
    assert row["status"] == "cancelled"
    assert row["termination_reason"] == "cancelled"
    assert row["stop_consumed_at"] is not None


def test_without_a_stop_request_the_same_run_completes(
    seed_tenants: Any, pg_admin: Any, app_conn_factory: Any, scope_a: Any
) -> None:
    """대조군: DB 를 바꾸지 않는 도구로 같은 대본을 돌리면 모델이 두 번 불리고 완료된다."""
    run_id = _create_run(app_conn_factory, scope_a)
    model = ScriptedChatModel(responses=_script(), calls=[])

    report, raised = _tick(
        app_conn_factory=app_conn_factory,
        scope=scope_a,
        run_id=run_id,
        sql_on_tool_call=_CHANGE_NOTHING,
        model=model,
    )

    assert raised == []
    assert len(model.calls) == 2
    assert report.completed == (run_id,)
    assert _row(pg_admin, run_id)["status"] == "completed"


def test_a_run_version_bump_alone_stops_the_graph_without_completing_the_run(
    seed_tenants: Any, pg_admin: Any, app_conn_factory: Any, scope_a: Any
) -> None:
    """재claim 흉내: run 버전만 올라가면 낡은 claim 으로 멈추고, 완료로 기록되지 않는다."""
    run_id = _create_run(app_conn_factory, scope_a)
    model = ScriptedChatModel(responses=_script(), calls=[])

    report, raised = _tick(
        app_conn_factory=app_conn_factory,
        scope=scope_a,
        run_id=run_id,
        sql_on_tool_call=_BUMP_VERSION_ONLY,
        model=model,
    )

    assert len(model.calls) == 1
    assert len(raised) == 1 and isinstance(raised[0], VersionUnavailable), raised
    assert report.completed == ()
    assert _row(pg_admin, run_id)["status"] not in {"completed", "cancelled"}
