"""하위 에이전트는 부모의 가드를 상속하고, 부모 권한을 넘지 못한다. PLAN_70 Phase 4 (4.12, 4.12a).

## 결함

`deepagents==0.7.5` 는 부모 `middleware=` 를 이름 있는 하위 에이전트에 상속하지 않는다
(spec 의 `middleware` 만 받는다). 운영 `analyst` 는 `middleware` 키가 없어서 모델이 `retrieve_*`
의 `store_id` 를 정하는 것을 막지 못했고, 모델 호출 상한도 없었다. 조립 함수는 봉인
(`seal_subagent`)을 거치지 않은 spec 도 그대로 받았다.

## 이 파일이 재는 것

1. 운영이 만드는 하위 에이전트 spec 이 부모의 가드(매장 범위, 실행 확인, 호출 상한, 산출물 마스킹)를
   `middleware` 로 싣는다. deepagents 가 처리를 마친 spec 에도 남아 있다.
2. 동작: 하위 에이전트의 모델이 다른 매장 ID 를 넣어도 도구는 컨텍스트의 매장으로 받는다.
3. 동작: 하위 에이전트의 모델 호출이 상한을 넘으면 `GuardrailError` 가 부모 `invoke` 까지 올라온다.
4. 조립 함수는 봉인 규칙을 다시 적용한다. 외부 효과 도구, 등급 초과, 미등록 도구, `tools` 없는
   spec 은 조립이 실패한다. 하위 도구가 부모 도구의 최고 등급을 넘어도 실패한다.
5. 부모 middleware 중 부모 전용으로 분류하지 않은 것은 모두 하위 에이전트가 받아야 한다. 새
   middleware 는 기본이 상속이다.

⚠️ 하위 도구가 부모 도구 이름의 부분집합이라는 기준은 쓰지 않는다. 운영 `searcher` 의
`web_search` 는 부모에 없는 도구이고 검색을 searcher 만 하게 하려는 설계다. 권한은 위험 등급과
외부 효과 종류로 잰다.
"""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest
from deepagents import create_deep_agent
from deepagents.middleware.filesystem import FilesystemPermission
from langchain_core.tools import StructuredTool
from langgraph.store.memory import InMemoryStore
from pydantic import BaseModel
from src.domain.agents.errors import GuardrailError
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import SubagentPolicyError
from src.infrastructure.agents.apps import (
    DEFAULT_MAX_MODEL_CALLS,
    SUBAGENT_MAX_MODEL_CALLS,
    build_patrol_agent,
    inherited_subagent_middleware,
    online_middleware,
)
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.deep_agent_assembly import (
    PARENT_ONLY_MIDDLEWARE,
    assemble_deep_agent,
)
from src.infrastructure.agents.middleware.guardrails import IdentityOutputGuard, ModelCallBudget
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.middleware.runaway_brake import RunawayBrakeMiddleware
from src.infrastructure.agents.middleware.tenant_scope import TenantScopeMiddleware
from src.infrastructure.agents.subagents.analyst import build_analyst
from src.infrastructure.agents.tools.draft import build_draft_tool

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message

pytestmark = pytest.mark.security

_OWN_STORE = "store-001"
_OTHER_STORE = "store-999"
#: 하위 에이전트 한 번의 `task` 호출이 허용하는 모델 호출 수(사용자 결정 2026-10-08). 일부러 상수를
#: 가져다 쓰지 않는다. 값이 바뀌면 이 숫자를 보고 의도한 변경인지 확인하게 하려는 것이다.
_SUBAGENT_CAP = 20
_SEARCH_GUARDS = {"QueryMaskingMiddleware", "SearchBudgetMiddleware", "SourceTierMiddleware"}


class _StoreArg(BaseModel):
    store_id: str


def _recording_retrieval_tool(received: list[str]) -> StructuredTool:
    def _run(store_id: str) -> str:
        received.append(store_id)
        return "ok"

    return StructuredTool.from_function(
        func=_run,
        name="retrieve_store_profile",
        description="매장 프로필을 읽는다",
        args_schema=_StoreArg,
    )


def _guard() -> RunAuthorityMiddleware:
    return RunAuthorityMiddleware(assert_runnable=lambda: None)


def _container(*, guarded: bool = True, retrieval_tools: list[Any] | None = None) -> Any:
    container = build_container(store=InMemoryStore(), run_guard=_guard() if guarded else None)
    if retrieval_tools is not None:
        container = dataclasses.replace(container, retrieval_tools=retrieval_tools)
    return container


def _scripted(*responses: Any) -> ScriptedChatModel:
    return ScriptedChatModel(responses=list(responses), calls=[])


def _names(middleware: Any) -> set[str]:
    return {type(item).__name__ for item in middleware}


def _production_subagents(
    monkeypatch: pytest.MonkeyPatch, container: Any, *, tavily: bool, model: Any | None = None
) -> list[Any]:
    from src.infrastructure.composition.runtime import build_agent_subagents

    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key" if tavily else "")
    return build_agent_subagents(
        ctx=make_run_context(),
        scope=None,
        container=container,
        model=model if model is not None else _scripted(final_message()),
        tracer=None,
    )


def _capture_processed_subagents(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """deepagents 가 상속을 반영해 처리를 마친 spec 목록을 가로챈다."""
    import deepagents.graph as deep_graph

    captured: list[Any] = []
    original = deep_graph.SubAgentMiddleware

    class _Spy(original):  # type: ignore[valid-type,misc]
        def __init__(self, **kwargs: Any) -> None:
            captured.extend(kwargs["subagents"])
            super().__init__(**kwargs)

    monkeypatch.setattr(deep_graph, "SubAgentMiddleware", _Spy)
    return captured


def _task(subagent: str, call_id: str = "task-1") -> Any:
    return tool_call_message("task", {"description": "조사", "subagent_type": subagent}, call_id)


def _invoke(graph: Any) -> Any:
    return graph.invoke(
        {"messages": [{"role": "user", "content": "점검"}]},
        {"recursion_limit": 200},
        context=StoreOsContext(store_id=StoreId(_OWN_STORE)),
    )


# ---------------------------------------------------------------------------
# 1. 운영이 만드는 spec 이 가드를 싣는다
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tavily", [False, True])
def test_the_production_subagents_carry_the_inherited_guards(
    monkeypatch: pytest.MonkeyPatch, tavily: bool
) -> None:
    specs = _production_subagents(monkeypatch, _container(), tavily=tavily)

    by_name = {spec["name"]: spec for spec in specs}
    assert set(by_name) == ({"analyst", "searcher"} if tavily else {"analyst"})
    for name, spec in by_name.items():
        carried = _names(spec.get("middleware", []))
        assert {
            "TenantScopeMiddleware",
            "RunAuthorityMiddleware",
            "ModelCallBudget",
            "IdentityOutputGuard",
        } <= carried, f"{name} 가 부모 가드를 싣지 않았다: {sorted(carried)}"
    if tavily:
        assert _SEARCH_GUARDS <= _names(by_name["searcher"]["middleware"])


def test_without_a_run_guard_the_subagents_do_not_invent_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """부모에 실행 확인이 없으면 하위 에이전트에도 없다. 기본값은 부모를 따른다."""
    specs = _production_subagents(monkeypatch, _container(guarded=False), tavily=False)

    assert "RunAuthorityMiddleware" not in _names(specs[0]["middleware"])
    assert "TenantScopeMiddleware" in _names(specs[0]["middleware"])


def test_each_subagent_has_its_own_smaller_model_call_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    specs = _production_subagents(monkeypatch, _container(), tavily=True)

    assert SUBAGENT_MAX_MODEL_CALLS == _SUBAGENT_CAP
    assert SUBAGENT_MAX_MODEL_CALLS < DEFAULT_MAX_MODEL_CALLS
    for spec in specs:
        budgets = [m for m in spec["middleware"] if isinstance(m, ModelCallBudget)]
        assert [b.max_model_calls for b in budgets] == [SUBAGENT_MAX_MODEL_CALLS], spec["name"]


@pytest.mark.parametrize("tavily", [False, True])
def test_the_processed_specs_keep_the_guards(monkeypatch: pytest.MonkeyPatch, tavily: bool) -> None:
    """deepagents 가 기본 스택을 덧붙여 처리한 뒤에도 가드가 남아 있다."""
    container = _container()
    model = _scripted(final_message())
    subagents = _production_subagents(monkeypatch, container, tavily=tavily, model=model)
    captured = _capture_processed_subagents(monkeypatch)

    build_patrol_agent(container, model=model, subagents=subagents)

    processed = {spec["name"]: spec for spec in captured}
    assert set(processed) == {spec["name"] for spec in subagents}
    for name, spec in processed.items():
        carried = _names(spec["middleware"])
        assert {"TenantScopeMiddleware", "RunAuthorityMiddleware", "ModelCallBudget"} <= carried, (
            name
        )


def test_the_spy_sees_processed_specs_on_a_bare_deep_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """양성 대조군: 가로채기가 눈먼 채 초록이 되지 않는다."""
    captured = _capture_processed_subagents(monkeypatch)
    spec: Any = {"name": "scout", "description": "d", "system_prompt": "p", "tools": []}

    create_deep_agent(model=_scripted(final_message()), subagents=[spec])

    assert "scout" in {item["name"] for item in captured}


# ---------------------------------------------------------------------------
# 2. 동작: 매장 범위와 호출 상한
# ---------------------------------------------------------------------------


def test_a_subagent_cannot_pick_another_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """하위 모델이 다른 매장 ID 를 넣어도 도구는 컨텍스트의 매장으로 받는다."""
    received: list[str] = []
    container = _container(retrieval_tools=[_recording_retrieval_tool(received)])
    analyst_model = _scripted(
        tool_call_message("retrieve_store_profile", {"store_id": _OTHER_STORE}, "r1"),
        final_message("후보 없음"),
    )
    subagents = _production_subagents(monkeypatch, container, tavily=False, model=analyst_model)
    parent = _scripted(_task("analyst"), final_message("끝"))

    _invoke(build_patrol_agent(container, model=parent, subagents=subagents))

    assert received == [_OWN_STORE]


def test_a_subagent_that_loops_is_cut_by_its_own_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    """하위 에이전트의 호출 상한은 자기 그래프에서 세고, 초과는 부모 invoke 까지 올라온다.

    상한은 사용자 결정(2026-10-08)으로 20이다. 모델이 20번 호출된 뒤 21번째 호출 직전에 멈춘다.
    상수를 읽어 쓰지 않고 20을 적어 두므로, 상수만 바꾸면 이 시험이 빨개진다.
    """
    received: list[str] = []
    container = _container(retrieval_tools=[_recording_retrieval_tool(received)])
    looping = [
        tool_call_message("retrieve_store_profile", {"store_id": _OWN_STORE}, f"r{index}")
        for index in range(_SUBAGENT_CAP + 5)
    ]
    analyst_model = _scripted(*looping, final_message("끝"))
    subagents = _production_subagents(monkeypatch, container, tavily=False, model=analyst_model)
    parent = _scripted(_task("analyst"), final_message("끝"))

    with pytest.raises(GuardrailError, match="모델 호출"):
        _invoke(build_patrol_agent(container, model=parent, subagents=subagents))

    assert len(received) == _SUBAGENT_CAP
    assert len(analyst_model.calls) == _SUBAGENT_CAP


# ---------------------------------------------------------------------------
# 3. 일반화된 범위 센서: store_id 를 받는 도구는 모두 그 spec 의 TenantScope 대상이다
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tavily", [False, True])
def test_every_tool_that_takes_a_store_id_is_scoped_in_its_spec(
    monkeypatch: pytest.MonkeyPatch, tavily: bool
) -> None:
    specs = _production_subagents(monkeypatch, _container(), tavily=tavily)

    for spec in specs:
        scopes = [m for m in spec.get("middleware", []) if isinstance(m, TenantScopeMiddleware)]
        scoped = set().union(*(scope.tool_names for scope in scopes))
        for tool in spec["tools"]:
            schema = tool.args_schema
            fields = (
                set(schema.model_fields)
                if hasattr(schema, "model_fields")
                else set((schema or {}).get("properties", {}))
            )
            if "store_id" in fields:
                assert tool.name in scoped, f"{spec['name']} 의 {tool.name} 가 범위 주입 밖이다"


# ---------------------------------------------------------------------------
# 4. 조립 함수가 봉인 규칙을 다시 적용한다
# ---------------------------------------------------------------------------


def _assemble(container: Any, subagents: list[Any], **overrides: Any) -> Any:
    kwargs: dict[str, Any] = {
        "model": _scripted(final_message()),
        "tools": [*container.online_tools, build_draft_tool()],
        "subagents": subagents,
        "middleware": online_middleware(container),
        "backend": container.backend,
        "permissions": container.permissions,
        "context_schema": StoreOsContext,
        "store": container.store,
        "checkpointer": None,
    }
    kwargs.update(overrides)
    return assemble_deep_agent(**kwargs)


def _tool(name: str) -> StructuredTool:
    return StructuredTool.from_function(func=lambda: "ok", name=name, description=f"{name} 도구")


def _unsealed(container: Any, **spec: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "name": "scout",
        "description": "d",
        "system_prompt": "p",
        "tools": [_tool("retrieve_criteria")],
        "model": _scripted(final_message()),
        "middleware": inherited_subagent_middleware(container),
    }
    base.update(spec)
    return base


def test_an_inheriting_spec_assembles() -> None:
    """양성 대조군: 규칙을 지킨 spec 은 조립된다. 거부 시험이 모든 spec 을 막아서 초록이 아니다."""
    container = _container()

    assert _assemble(container, [_unsealed(container)]) is not None


@pytest.mark.parametrize(
    ("label", "tools"),
    [
        ("외부 효과 도구", [_tool("agent_execute")]),
        ("발송 도구", [_tool("notify_send")]),
        ("등급 초과 도구", [_tool("schedule_validate")]),
        ("효과는 없지만 알림을 내는 도구", [_tool("emit_signal")]),
        ("효과는 없지만 초안을 쓰는 도구", [_tool("draft")]),
        ("미등록 도구", [_tool("brand_new_tool")]),
    ],
)
def test_assembly_refuses_a_spec_whose_tools_exceed_the_seal(label: str, tools: list[Any]) -> None:
    container = _container()

    with pytest.raises(SubagentPolicyError):
        _assemble(container, [_unsealed(container, tools=tools)])


def test_assembly_refuses_a_store_scoped_tool_outside_the_tenant_scope() -> None:
    """`store_id` 를 받는 도구가 매장 범위 주입 대상 밖이면 모델이 다른 매장을 고를 수 있다."""
    container = _container()
    tool = _recording_retrieval_tool([])
    covered = _unsealed(container, tools=[tool])
    uncovered = _unsealed(
        container,
        tools=[tool],
        middleware=[
            TenantScopeMiddleware(tool_names=frozenset({"retrieve_criteria"}))
            if isinstance(item, TenantScopeMiddleware)
            else item
            for item in inherited_subagent_middleware(container)
        ],
    )

    assert _assemble(container, [covered]), "대조군: 범위 주입 대상이면 조립된다"
    with pytest.raises(SubagentPolicyError, match="store_id"):
        _assemble(container, [uncovered])


def test_assembly_refuses_a_spec_without_a_tools_key() -> None:
    """`tools` 키가 없으면 하위 에이전트가 부모 도구를 전부 받는다(설치본 실측)."""
    container = _container()
    spec = _unsealed(container)
    del spec["tools"]

    with pytest.raises(SubagentPolicyError, match="tools"):
        _assemble(container, [spec])


@pytest.mark.parametrize("key", ["checkpointer", "runnable"])
def test_assembly_refuses_a_spec_carrying_an_isolation_breaking_key(key: str) -> None:
    """`runnable` 은 deepagents 가 tools 와 middleware 를 무시하게 만들어 봉인을 우회한다."""
    container = _container()

    with pytest.raises(SubagentPolicyError, match=key):
        _assemble(container, [_unsealed(container, **{key: object()})])


def test_assembly_refuses_a_spec_that_drops_a_parent_guard() -> None:
    """HEAD 모양(analyst 처럼 `middleware` 키가 없음)은 조립이 실패한다."""
    container = _container()
    spec = _unsealed(container)
    del spec["middleware"]

    with pytest.raises(SubagentPolicyError, match="TenantScopeMiddleware"):
        _assemble(container, [spec])


@pytest.mark.parametrize(
    "missing", [TenantScopeMiddleware, RunAuthorityMiddleware, ModelCallBudget, IdentityOutputGuard]
)
def test_assembly_names_the_guard_that_a_spec_dropped(missing: type) -> None:
    container = _container()
    kept = [m for m in inherited_subagent_middleware(container) if not isinstance(m, missing)]

    with pytest.raises(SubagentPolicyError, match=missing.__name__):
        _assemble(container, [_unsealed(container, middleware=kept)])


def test_assembly_refuses_a_cap_larger_than_the_parents() -> None:
    container = _container()
    inherited = [
        ModelCallBudget(max_model_calls=DEFAULT_MAX_MODEL_CALLS + 1)
        if isinstance(m, ModelCallBudget)
        else m
        for m in inherited_subagent_middleware(container)
    ]

    with pytest.raises(SubagentPolicyError, match="ModelCallBudget"):
        _assemble(container, [_unsealed(container, middleware=inherited)])


def test_assembly_compares_the_subagent_cap_with_the_actual_parent_cap() -> None:
    """부모 상한을 하위 상한(20) 아래로 내린 조립은 거부되고, 같으면 조립된다.

    `inherited_subagent_middleware` 는 기본 부모 상한(400)과 비교해 `min` 을 취하므로 호출자가
    부모 상한을 낮춰 쓰면 모른 채 하위 상한이 더 커진다. 그 어긋남을 조립 검사가 잡는다
    (닫히는 방향).
    """
    container = _container()
    subagent = _unsealed(container)

    equal = online_middleware(container, max_model_calls=_SUBAGENT_CAP)
    smaller = online_middleware(container, max_model_calls=_SUBAGENT_CAP - 1)

    assert _assemble(container, [subagent], middleware=equal) is not None
    with pytest.raises(SubagentPolicyError, match=f"부모 상한 {_SUBAGENT_CAP - 1}"):
        _assemble(container, [subagent], middleware=smaller)


def test_assembly_refuses_a_subagent_tool_above_the_parents_highest_tier() -> None:
    """부모 도구가 모두 R0 이면 R1 도구(web_search)를 하위 에이전트가 받을 수 없다."""
    container = _container()
    parent_tools = list(container.retrieval_tools)  # 모두 R0
    spec = _unsealed(container, tools=[_tool("web_search")])  # driver/R1

    with pytest.raises(SubagentPolicyError, match="부모"):
        _assemble(container, [spec], tools=parent_tools)


def test_a_tool_the_parent_lacks_is_allowed_when_it_is_within_the_authority() -> None:
    """부분집합 기준이 아님을 고정한다. `web_search` 는 부모에 없지만 R1, 효과 없음이다."""
    container = _container()
    spec = _unsealed(container, tools=[_tool("web_search")])

    assert _assemble(container, [spec]) is not None


def test_a_spec_permission_override_must_keep_the_parents_denials() -> None:
    container = _container()
    lost = [FilesystemPermission(operations=["write"], paths=["/shared/**"], mode="allow")]

    with pytest.raises(SubagentPolicyError, match="permissions"):
        _assemble(container, [_unsealed(container, permissions=lost)])


def test_a_spec_permission_override_that_keeps_the_denials_is_allowed() -> None:
    container = _container()
    from src.infrastructure.agents.persistence.backend import searcher_permissions

    spec = _unsealed(container, permissions=searcher_permissions())

    assert _assemble(container, [spec]) is not None


# ---------------------------------------------------------------------------
# 5. 상속 목록은 부모 목록에서 파생한다
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("guarded", [False, True])
def test_the_inherited_list_is_the_parent_list_minus_the_parent_only_classes(
    guarded: bool,
) -> None:
    """새 middleware 를 부모에 넣으면 기본이 상속이다. 부모 전용은 명시적으로 분류해야 한다."""
    container = _container(guarded=guarded)

    parent = [m for m in online_middleware(container) if not isinstance(m, PARENT_ONLY_MIDDLEWARE)]
    inherited = inherited_subagent_middleware(container)

    assert [type(m) for m in inherited] == [type(m) for m in parent]


def test_the_parent_only_classes_are_the_ones_that_gate_tools_a_subagent_cannot_hold() -> None:
    """부모 전용 분류의 근거를 이름으로 고정한다. 목록이 늘거나 줄면 이유를 여기 적는다."""
    assert {cls.__name__ for cls in PARENT_ONLY_MIDDLEWARE} == {
        "ReviewGate",
        "HumanInTheLoopMiddleware",
        "KernelToolMiddleware",
        # Native manager writes stay on the parent; named children only receive read adapters.
        "ManagerServiceToolMiddleware",
        "OperationalTerminalMiddleware",
        "PublishedAnswerEndMiddleware",
    }


def test_the_analyst_builder_takes_the_inherited_middleware() -> None:
    container = _container()
    inherited = inherited_subagent_middleware(container)

    spec = build_analyst(
        model=_scripted(final_message()),
        tools=list(container.retrieval_tools),
        middleware=inherited,
    )

    assert list(spec["middleware"]) == inherited


def test_the_subagents_inherit_the_brake_too() -> None:
    """이름 있는 하위 에이전트 안의 호출 되풀이도 멈춰야 한다. 부모 목록에서 파생하므로 자동이다."""
    brake = RunawayBrakeMiddleware(max_repeated_tool_calls=3, max_no_progress_turns=3)
    container = build_container(
        store=InMemoryStore(),
        run_guard=RunAuthorityMiddleware(assert_runnable=lambda: None),
        runaway_brake=brake,
    )

    inherited = inherited_subagent_middleware(container)

    assert brake in inherited
    assert [type(m) for m in inherited] == [
        TenantScopeMiddleware,
        RunAuthorityMiddleware,
        RunawayBrakeMiddleware,
        ModelCallBudget,
        IdentityOutputGuard,
    ], "제동은 실행 확인 바로 뒤, 호출 상한 앞에 있어야 한다 (부모와 같은 순서)"
