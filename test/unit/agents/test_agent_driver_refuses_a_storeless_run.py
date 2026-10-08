"""driver 는 매장 ID 없는 run 을 아무것도 시작하기 전에 거부한다. PLAN_70 Phase 4 (4.3, 4.8).

결함과 배경은 `test_agent_run_requires_a_store.py` 의 머리말에 있다. 이 파일은 그중
driver 쪽을 잰다. 매장 ID 가 없는 run 은 조사 착수(`research_for`, 부수 효과 있음), 추적 시작
기록, 체크포인터 연결, 그래프 조립이 일어나기 **전에** `TenantScopeViolationError` 로
거부되어야 한다. 변환 지점(`parts._agent_context`)의 검사는 `AgentGraphDriver` 가 뒤늦게
부르므로 그 시점에는 이미 위 부수 효과가 끝나 있다. 그래서 같은 검사를 driver 에서 한 번 더
앞서 부른다.

⚠️ 검사 위치는 '명시 주입 필수' 검사들 뒤, `research_for` 앞이다.
`test_agent_app_selection.py` 의 `execution decision` 시험이 매장 없는 기본 identity 를
쓰므로, 그보다 앞에 두면 그 시험이 다른 메시지로 실패한다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.agents.errors import TenantScopeViolationError
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.context import StoreOsContext

from test.support.tick_driver_kit import (
    STORE,
    FixedResolver,
    RecordingGraph,
    RecordingTracer,
    Scope,
    ScriptedGateway,
    build_driver,
    claimed_run,
    make_ctx,
)

pytestmark = pytest.mark.security

_SENTINELS = ["None", "none", "NONE", "null", "Null", "undefined", "UNDEFINED"]


class _Harness:
    """driver 를 조립하고, 어떤 부수 효과가 일어났는지 기록한다."""

    def __init__(self, *, store_id: Any) -> None:
        self.researched: list[Any] = []
        self.checkpointers_requested: list[str] = []
        self.graphs_built: list[Any] = []
        self.graph = RecordingGraph()
        self.tracer = RecordingTracer()
        self.driver = build_driver(
            resolve_context=FixedResolver(make_ctx(store_id=store_id)),
            gateway=ScriptedGateway(),
            checkpointer_for=self._checkpointer_for,
            graph_factory=self._graph_factory,
            research_for=self._research_for,
            tracer=self.tracer,
        )

    def _checkpointer_for(self, tenant_id: str) -> None:
        self.checkpointers_requested.append(tenant_id)

    def _research_for(self, ctx: Any, scope: Any) -> tuple[()]:
        self.researched.append((ctx, scope))
        return ()

    def _graph_factory(self, **kwargs: Any) -> RecordingGraph:
        self.graphs_built.append(kwargs)
        return self.graph

    def run(self) -> Any:
        return self.driver(claimed_run(), Scope())


def test_a_run_without_a_store_is_refused_before_anything_starts() -> None:
    harness = _Harness(store_id=None)

    with pytest.raises(TenantScopeViolationError, match="store"):
        harness.run()

    assert harness.researched == [], "조사 착수가 이미 일어났다"
    assert harness.tracer.records == [], "추적 시작 기록이 이미 남았다"
    assert harness.checkpointers_requested == [], "체크포인터가 이미 연결됐다"
    assert harness.graphs_built == [], "그래프가 이미 조립됐다"
    assert harness.graph.invocations == [], "그래프가 이미 구동됐다"


@pytest.mark.parametrize("store_id", [*_SENTINELS, "", "   "])
def test_a_run_whose_store_is_a_placeholder_string_is_refused_too(store_id: str) -> None:
    harness = _Harness(store_id=store_id)

    with pytest.raises(TenantScopeViolationError, match="store"):
        harness.run()

    assert harness.researched == []
    assert harness.graph.invocations == []


def test_a_run_with_a_real_store_still_drives_and_carries_that_store() -> None:
    """양성 대조군: 거부가 정상 run 까지 막지 않는다."""
    harness = _Harness(store_id=STORE)

    harness.run()

    assert len(harness.researched) == 1
    _payload, context = harness.graph.invocations[0]
    assert context == StoreOsContext(store_id=StoreId(STORE))
