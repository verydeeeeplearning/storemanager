"""집행 권한이 **앱을 가른다** (PLAN_54 C3 Phase 3·4).

patrol 은 `execute` 툴이 아예 없어 승인 행을 만들 수 없다(도너 설계: *"사람 없는 배치에서
인터럽트는 승인이 아니라 정지"*). concierge 는 `execute` 를 HITL 로 감싸고, Store OS 에서
그 인터럽트는 정지가 아니라 **승인 대기**다 — 검토함이 비동기로 사람을 데려온다.

🔒 갈림의 근거는 조립 실수와 구별돼야 한다. "executor 를 주입했으니 집행한다" 로 두면
   주입 누락과 제품 결정이 같은 모양이 된다. 그래서 `executes(capability)` 매핑이 먼저다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure import composition

from test.builders import make_run_context


def _record(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    seen: dict[str, Any] = {}

    def patrol(container: Any, **kw: Any) -> str:
        seen["app"] = "patrol"
        seen["kwargs"] = kw
        return "patrol-graph"

    def concierge(container: Any, **kw: Any) -> str:
        seen["app"] = "concierge"
        seen["kwargs"] = kw
        return "concierge-graph"

    monkeypatch.setattr("src.infrastructure.agents.apps.build_patrol_agent", patrol)
    monkeypatch.setattr("src.infrastructure.agents.apps.build_concierge_agent", concierge)
    return seen


def test_without_an_executor_the_run_gets_the_patrol_app(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _record(monkeypatch)

    graph = composition._default_agent_graph(
        container=object(), model=object(), checkpointer=object()
    )

    assert graph == "patrol-graph"
    assert seen["app"] == "patrol"
    # 🔒 patrol 에는 executor 를 넘길 자리가 없다 — 넘기면 시그니처가 거부한다.
    assert "executor" not in seen["kwargs"]


def test_with_an_executor_the_run_gets_the_concierge_app(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _record(monkeypatch)
    executor = object()

    graph = composition._default_agent_graph(
        container=object(), model=object(), checkpointer=object(), executor=executor
    )

    assert graph == "concierge-graph"
    assert seen["app"] == "concierge"
    # 🔒 **그 executor 가 그대로 간다.** 여기서 다른 것을 만들면 승인 경계가 두 개가 된다.
    assert seen["kwargs"]["executor"] is executor


def test_the_driver_refuses_to_run_without_an_explicit_execution_decision() -> None:
    """🚨 침묵이 기본값이 되면 승인 대기열이 왜 비는지 아무도 모른다.

    `store`·`notifier`·`grounding`·`research` 가 같은 이유로 명시 주입이다 — 이 레포가
    네 번 겪은 조용한 낙하의 다섯 번째 자리다.
    """

    class _Claimed:
        run_id = "run-1"
        run_version = 0
        lease_owner = ""

    with pytest.raises(InvalidValue, match="execution decision"):
        composition.build_agent_tick_driver(
            resolve_context=lambda *_a, **_k: make_run_context(capability="mon03"),
            approvals=object(),
            gateway=object(),
            instruction_for=lambda _c: "무엇을 하라",
            prepared_decision_for=lambda _c, _s: None,
            checkpointer_for=lambda _t: None,
            store_for=lambda _s: object(),
            notifier_for=lambda _c, _s: object(),
            grounding_for=lambda _c: object(),
            research_for=lambda _c, _s: (),
            tracer=object(),
            stale_sources_for=lambda: (),
            # executes·executor_for 를 일부러 뺀다.
            kernel_tools_for=lambda _c, _s: ((), None),
        )(_Claimed(), object())
