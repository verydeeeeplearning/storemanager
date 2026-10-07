"""온라인 에이전트 조립 — 미들웨어 순서와 명시적 종료.

설계서 §7: 반드시 일어나야 하는 것은 미들웨어이고 순서가 의미를 가진다. TenantScope가
바깥에 있어야 ReviewGate가 컨텍스트의 매장으로 판정한다. Guardrail은 그 안쪽에 선다.
ReAct 루프가 수렴하지 않으면 무한루프가 아니라 GuardrailError로 명시적으로 끝난다.
"""

from __future__ import annotations

import pytest
from langchain_core.messages import BaseMessage
from langgraph.store.memory import InMemoryStore
from src.domain.agents.errors import GuardrailError
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.apps import build_patrol_agent, online_middleware
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext

from test.support.models import ScriptedChatModel, tool_call_message

STORE_A = StoreId("store-001")


class TestMiddlewareOrder:
    def test_order_is_tenant_scope_then_gate_then_guardrails(self) -> None:
        container = build_container(store=InMemoryStore())
        names = [type(m).__name__ for m in online_middleware(container, max_model_calls=10)]
        assert names == [
            "TenantScopeMiddleware",
            "ReviewGate",
            "ModelCallBudget",
            "IdentityOutputGuard",
        ]


class TestRunawayLoopTerminatesExplicitly:
    def test_non_converging_loop_raises_guardrail_error(self) -> None:
        # 스크립트가 늘 툴을 부르면 루프가 안 끝난다 — 명시적 상한이 없으면 무한이다.
        # 실제 런어웨이처럼 매 턴 다른 메시지를 낸다(같은 객체면 리듀서가 교체해 수가 안 는다).
        container = build_container(store=InMemoryStore())
        runaway: list[BaseMessage] = [
            tool_call_message("retrieve_criteria", {}, call_id=f"c{i}") for i in range(8)
        ]
        agent = build_patrol_agent(
            container,
            model=ScriptedChatModel(responses=runaway, calls=[]),
            max_model_calls=4,
        )
        with pytest.raises(GuardrailError, match="모델 호출"):
            agent.invoke(
                {"messages": [{"role": "user", "content": "go"}]},
                context=StoreOsContext(store_id=STORE_A),
            )
