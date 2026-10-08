"""외부 효과 등록부 센서 (PLAN_70 Phase 4.11, 설계 A6, 4.0 결정 '외부 효과 분류').

## 무엇을 지키는가

에이전트가 쥘 수 있는 도구마다 외부 효과 종류(없음, 게시, 발송, 지출)가 등록되어 있고,
'없음'이 아닌 도구는 승인 기록 없이 실행되지 않는다. 분류 기준은 받는 사람이다. 점주와
매장 관리자에게 가는 앱 안 알림, 내부 초안 저장, 조회는 '없음'이다. 직원이나 외부가 받는
연락과 게시는 '게시' 또는 '발송', 돈이 드는 일은 '지출'이다.

## 왜 조립된 그래프에서 도구를 모으는가

`test_agent_write_openings.py`는 카탈로그 선언과 `TOOL_SPECS`의 교집합만 본다. 그래서
`Container.online_tools`로 붙는 도구(`emit_signal`, `retrieve_*`, `draft`)와 deepagents가
자동으로 붙이는 내장 도구 9종은 보지 못한다. 이 파일은 운영 조립 함수가 만든 그래프의
`tools` 노드에서 도구 이름을 모은다. 목록을 손으로 적지 않으므로 새 도구가 붙으면
등록부에 없는 이름이 그대로 드러난다.

## 처음부터 초록인 것과 아닌 것

T2의 예외 장부(`_SYNC_DECISION_WITH_EFFECT`)와 T6의 분류 표는 등록부를 만든 뒤에 초록이 된다.
T3의 응답 문구 시험은 등록부와 무관하게 지금의 거짓 문구('검토함으로 갑니다')에서 빨개진다.
"""

from __future__ import annotations

import dataclasses
import os
from functools import cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from src.domain.interfaces.ports import ToolDecision, ToolResult, ToolSpec
from src.infrastructure.agents.apps import (
    EXECUTE_INTERRUPT_CONFIG,
    build_concierge_agent,
    build_patrol_agent,
)
from src.infrastructure.agents.config.container import Container, build_container
from src.infrastructure.agents.instructions import executes, mapped_capabilities
from src.infrastructure.agents.middleware.kernel_tools import build_kernel_tool_middleware
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.kernel.policy_hook import (
    TOOL_SCHEMAS,
    TOOL_SPECS,
    StaticToolPolicyGateway,
)
from test.builders import make_run_context

pytestmark = pytest.mark.security

_APPROVAL_KINDS = frozenset({"STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL"})

#: 4.0 결정(받는 사람 기준)을 이름 단위로 고정한 기대값. 값이 바뀌면 사람이 분류를 다시 정한 것이다.
_EXPECTED_EFFECTS: dict[str, str] = {
    # 점주와 매장 관리자에게 가는 앱 안 알림은 '없음'이다.
    "emit_signal": "none",
    "notify_in_app": "none",
    "notify_attendance": "none",
    # 내부 초안 저장과 조회는 '없음'이다.
    "draft": "none",
    "draft_grant_match": "none",
    "retrieve_criteria": "none",
    "okf_search": "none",
    # 직원이나 외부가 받는 연락과 게시다. 자유 텍스트 집행 도구는 가장 넓은 값으로 둔다.
    "agent_execute": "send",
    "notify_send": "send",
    "notify_send_staff": "send",
    "schedule_vacancy_inquire": "send",
    "commit_grant": "send",
    "mcp_notify": "send",
    "sandbox_execute": "send",
    "schedule_confirm": "publish",
}

#: 효과가 있는데 게이트웨이가 동기 실행으로 결정하는 도구. 이 장부는 비어 가는 방향으로만 바뀐다.
#: 항목마다 아직 실행 핸들러가 없다는 사유가 반증 가능해야 한다(아래 `_assert_register_is_live`).
_SYNC_DECISION_WITH_EFFECT: dict[str, str] = {
    "mcp_notify": (
        "카탈로그 전용 항목이다. 리뷰된 MCP 서버가 없어 `tool_execution.py`에 실행 핸들러가 0건이다"
        "(`test_agent_write_openings.py`의 B1 게이트와 같은 근거)."
    ),
}


class _BindableFake(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self


class _Executor:
    def execute(self, store_id: Any, action: str, detail: str) -> str:
        return "executed"

    def stage(self, *, action: str, detail: str) -> str:
        return "staged"


def _model() -> BaseChatModel:
    return _BindableFake(messages=iter([AIMessage(content="done")]))


def _bound_names(graph: Any) -> frozenset[str]:
    names: set[str] = set()
    for node in graph.nodes.values():
        tools = getattr(getattr(node, "bound", None), "tools_by_name", None)
        if tools:
            names |= set(tools)
    return frozenset(names)


def _kernel_parts(capability: str) -> tuple[Any, Any]:
    os.environ.setdefault("TOOL_RECEIPT_KEY", "x" * 64)
    from src.infrastructure.composition import build_agent_kernel_tools

    allowed = {name: spec.action_risk_tier.value for name, spec in TOOL_SPECS.items()}
    supplier = build_agent_kernel_tools(lambda: None)
    ctx = SimpleNamespace(
        capability=capability, policy=SimpleNamespace(allowed_tools=allowed), identity=None
    )
    return supplier(ctx, object())


def _container(capability: str) -> Container:
    tools, middleware = _kernel_parts(capability)
    return build_container(store=InMemoryStore(), kernel_tools=tools, kernel_middleware=middleware)


def _assemble(capability: str, container: Container | None = None) -> Any:
    container = container or _container(capability)
    if executes(capability):
        return build_concierge_agent(
            container, model=_model(), executor=_Executor(), checkpointer=InMemorySaver()
        )
    return build_patrol_agent(container, model=_model())


@cache
def _assembled() -> dict[str, frozenset[str]]:
    """capability -> 운영 조립 함수가 만든 그래프에 바인딩된 도구 이름."""
    return {cap: _bound_names(_assemble(cap)) for cap in sorted(mapped_capabilities())}


def _effects() -> Any:
    from src.infrastructure.agents import external_effects

    return external_effects


def _external_effect_enum() -> Any:
    from src.domain.interfaces.ports import ExternalEffect

    return ExternalEffect


def test_every_tool_bound_to_an_assembled_agent_is_registered() -> None:
    """T1. 조립된 에이전트에 바인딩된 도구는 모두 등록부에 있다."""
    assembled = _assembled()
    # 양성 대조: 직접 바인딩 경로, 집행 경로, deepagents 내장 경로를 모두 지났다.
    every = frozenset().union(*assembled.values())
    # `task`는 하위 에이전트가 있을 때만 붙고, `execute`는 조립 단계(4.7)가 빼는 대상이라
    # 필수 대조에서 뺀다. 둘 다 프레임워크 도구 표에는 등록돼 있다.
    for expected in ("agent_execute", "emit_signal", "retrieve_criteria", "ls", "read_file"):
        assert expected in every, f"조립 결과에 {expected} 가 없다: 센서가 도구를 못 모은다"
    assert len(assembled) >= 2, f"조립된 capability 가 {sorted(assembled)} 뿐이다"

    registry = _effects()
    for capability, names in assembled.items():
        unregistered = registry.unregistered_tools(names)
        assert not unregistered, (
            f"{capability} 조립에 외부 효과가 등록되지 않은 도구가 있다: {sorted(unregistered)}\n"
            "TOOL_SPECS(`policy_hook.py`) 또는 `external_effects.FRAMEWORK_TOOL_EFFECTS`에 "
            "효과 종류를 등록해야 한다."
        )


def test_an_unregistered_tool_bound_to_the_agent_is_detected() -> None:
    """T1 음성 대조. 등록부에 없는 도구를 바인딩하면 센서가 잡는다."""

    def rogue_post() -> str:
        return "posted"

    rogue = StructuredTool.from_function(rogue_post, name="rogue_post", description="rogue")
    capability = "mon03"
    container = dataclasses.replace(_container(capability), kernel_tools=(rogue,))
    names = _bound_names(_assemble(capability, container))

    assert "rogue_post" in names
    assert _effects().unregistered_tools(names) == frozenset({"rogue_post"})


def test_the_unattended_assembly_binds_no_tool_with_an_external_effect() -> None:
    """무인 조립(patrol)에는 승인할 사람이 없으므로 효과 있는 도구가 바인딩되지 않는다."""
    registry = _effects()
    patrol = {cap: names for cap, names in _assembled().items() if not executes(cap)}
    assert patrol, "patrol 조립이 하나도 없다"
    for capability, names in patrol.items():
        effectful = registry.tools_with_external_effect() & names
        assert not effectful, (
            f"{capability}(무인 조립)에 외부 효과가 있는 도구가 바인딩됐다: {sorted(effectful)}"
        )


def test_every_effect_tool_bound_to_the_concierge_is_behind_the_approval_interrupt() -> None:
    """concierge에 바인딩된 효과 있는 도구는 모두 사람 승인 인터럽트 앞에 선다."""
    registry = _effects()
    concierge = {cap: names for cap, names in _assembled().items() if executes(cap)}
    assert concierge, "concierge 조립이 하나도 없다"
    seen: set[str] = set()
    for capability, names in concierge.items():
        effectful = registry.tools_with_external_effect() & names
        seen |= effectful
        ungated = effectful - set(EXECUTE_INTERRUPT_CONFIG)
        assert not ungated, (
            f"{capability} 에 승인 인터럽트 없이 바인딩된 효과 도구: {sorted(ungated)}"
        )
    # 양성 대조: 비어 있으면 위 단언이 공허하다.
    assert EXECUTE_TOOL in seen, "집행 도구가 효과 있는 도구로 잡히지 않았다"


def test_a_tool_with_an_effect_is_never_decided_as_execute_sync() -> None:
    """T2. 효과가 있는 도구의 게이트웨이 결정은 승인 종류다. 예외는 장부에 있는 것뿐이다."""
    registry = _effects()
    decide = StaticToolPolicyGateway._decide_kind
    offenders: dict[str, str] = {}
    checked = 0
    for name in sorted(registry.tools_with_external_effect()):
        spec = TOOL_SPECS.get(name)
        if spec is None:
            continue  # 프레임워크 도구는 게이트웨이를 지나지 않는다(T4가 지킨다).
        checked += 1
        kind = decide(spec.category, spec.action_risk_tier)
        if kind not in _APPROVAL_KINDS:
            offenders[name] = kind
    assert checked >= 5, f"효과 있는 도구를 {checked}개만 확인했다"
    unexplained = sorted(set(offenders) - set(_SYNC_DECISION_WITH_EFFECT))
    assert not unexplained, (
        f"효과가 있는데 동기 실행으로 결정되는 도구: {unexplained}\n"
        "승인 종류로 결정되게 하거나(category, tier 조정), 아직 실행 핸들러가 없다는 사유와 함께 "
        "`_SYNC_DECISION_WITH_EFFECT`에 올려야 한다."
    )
    _assert_register_is_live(offenders)


def _assert_register_is_live(offenders: dict[str, str]) -> None:
    """장부 항목은 지금도 사실이어야 한다. 낡은 사유는 지키는 척만 한다."""
    stale = sorted(set(_SYNC_DECISION_WITH_EFFECT) - set(offenders))
    assert not stale, (
        f"장부에 남은 낡은 항목: {stale}. 이제 승인 종류로 결정되거나 효과가 없으므로 지운다."
    )
    handlers = Path("src/infrastructure/runtime/tool_execution.py").read_text(encoding="utf-8")
    for name in _SYNC_DECISION_WITH_EFFECT:
        assert handlers.count(f'"{name}"') == 0, (
            f"`{name}` 실행 핸들러가 생겼다. 동기 결정과 효과가 함께 열린 것이므로 "
            "승인 종류로 결정되게 바꾼 뒤 장부에서 지운다."
        )


def _minimal_arguments(spec: ToolSpec) -> dict[str, Any]:
    schema = TOOL_SCHEMAS[spec.args_schema_ref]
    sample = {
        "string": "x",
        "integer": 1,
        "number": 1.0,
        "boolean": True,
        "object": {},
        "array": [],
    }
    return {key: sample[schema.properties[key]] for key in sorted(schema.required)}


class _RecordingRegistry:
    def __init__(self, name: str) -> None:
        self.supported_tools = (name,)
        self.calls: list[Any] = []

    def execute(self, call: Any, scope: Any, *, context: Any = None, decision: Any = None) -> Any:
        self.calls.append(call)
        return ToolResult(call.tool_call_id, True, payload_ref="ref:executed")


def _drive_through_the_kernel_middleware(tool_name: str) -> tuple[_RecordingRegistry, str]:
    spec = TOOL_SPECS[tool_name]
    context = make_run_context(allowed_tools={tool_name: spec.action_risk_tier.value})
    registry = _RecordingRegistry(tool_name)
    middleware = build_kernel_tool_middleware(
        ctx=context,
        scope=object(),
        registry=registry,
        gateway=StaticToolPolicyGateway(receipt_key=b"k" * 32),
        resolve_spec=TOOL_SPECS.get,
    )
    request = SimpleNamespace(
        tool_call={"name": tool_name, "args": _minimal_arguments(spec), "id": "call-1"},
        tool=SimpleNamespace(name=tool_name),
        state={},
        runtime=None,
    )

    def never_called(_: Any) -> Any:
        raise AssertionError("미들웨어가 handler 를 불렀다. 스키마 스텁 본문이 실행된다.")

    return registry, str(middleware.wrap_tool_call(request, never_called).content)


def test_an_effect_tool_called_through_the_kernel_middleware_is_never_executed() -> None:
    """T3. 효과 있는 도구의 호출은 레지스트리에 닿지 않고, 응답은 사실을 말한다."""
    names = [
        name
        for name in sorted(_effects().tools_with_external_effect())
        if name in TOOL_SPECS and name not in _SYNC_DECISION_WITH_EFFECT
    ]
    assert len(names) >= 5, f"확인할 효과 도구가 {names} 뿐이다"
    executed: list[str] = []
    untruthful: dict[str, str] = {}
    for name in names:
        registry, content = _drive_through_the_kernel_middleware(name)
        if registry.calls:
            executed.append(name)
        if "실행되지 않" not in content or "검토함" in content:
            untruthful[name] = content
    assert not executed, f"효과 있는 도구가 레지스트리에서 실행됐다: {executed}"
    assert not untruthful, f"승인 대기나 검토함으로 갔다고 말한다(사실이 아니다): {untruthful}"


def test_the_kernel_middleware_says_what_is_true_about_an_approval_bound_decision() -> None:
    """T3 본문. 승인이 필요한 결정에 '검토함으로 갑니다'라고 답하지 않는다."""

    class _Gateway:
        def authorize(self, call: Any, policy: Any) -> ToolDecision:
            return ToolDecision(
                kind="ENQUEUE_OUTBOX_AFTER_APPROVAL", reason="r3 notify", audit_ref="receipt"
            )

    registry = _RecordingRegistry("notify_send")
    middleware = build_kernel_tool_middleware(
        ctx=make_run_context(),
        scope=object(),
        registry=registry,
        gateway=_Gateway(),
        resolve_spec=TOOL_SPECS.get,
    )
    request = SimpleNamespace(
        tool_call={"name": "notify_send", "args": {}, "id": "call-1"},
        tool=SimpleNamespace(name="notify_send"),
        state={},
        runtime=None,
    )
    result = middleware.wrap_tool_call(request, lambda _: pytest.fail("handler 호출"))

    content = str(result.content)
    assert registry.calls == []
    assert "검토함" not in content, f"만들지 않은 승인 요청을 약속한다: {content}"
    assert "실행되지 않" in content


def test_framework_tools_are_registered_and_the_default_backend_cannot_execute() -> None:
    """T4. 내장 도구는 별도 표에 있고, 내장 `execute`가 '없음'인 근거(샌드박스 부재)가 유지된다."""
    from deepagents.backends.protocol import SandboxBackendProtocol
    from src.infrastructure.agents.persistence.backend import build_backend

    registry = _effects()
    enum = _external_effect_enum()
    framework = registry.FRAMEWORK_TOOL_EFFECTS
    assert {"ls", "read_file", "write_file", "edit_file", "glob", "grep", "execute", "task"} <= set(
        framework
    )
    assert all(isinstance(value, enum) for value in framework.values())
    assert not set(framework) & set(TOOL_SPECS), "내장 도구 표와 TOOL_SPECS 이름이 겹친다"
    # 내장 execute 를 '없음'으로 등록한 근거: 기본 백엔드가 셸을 실행할 수 없다.
    assert framework["execute"] is enum.NONE
    assert not isinstance(build_backend().default, SandboxBackendProtocol), (
        "기본 백엔드가 샌드박스가 됐다. 내장 `execute`가 실제 셸을 실행하므로 "
        "'없음' 등록을 다시 정해야 한다."
    )


def test_every_registry_row_declares_an_effect_and_nothing_spends_yet() -> None:
    """T6. 모든 항목이 효과를 선언한다(기본값 없음). 지출 도구는 아직 없다."""
    enum = _external_effect_enum()
    field = {f.name: f for f in dataclasses.fields(ToolSpec)}["external_effect"]
    assert field.default is dataclasses.MISSING
    assert field.default_factory is dataclasses.MISSING
    for name, spec in TOOL_SPECS.items():
        assert isinstance(spec.external_effect, enum), f"{name} 의 효과 종류가 열거형이 아니다"
    spenders = sorted(
        name for name, spec in TOOL_SPECS.items() if spec.external_effect is enum.SPEND
    )
    assert not spenders, (
        f"지출 도구가 생겼다: {spenders}. 설계 문서는 지출 도구를 만들지 않고 '지출' 칸만 "
        "남긴다고 정했다. 도구를 둘지 먼저 정하고 이 센서를 고친다."
    )


def test_the_classification_follows_the_receiver_rule() -> None:
    """4.0 결정(받는 사람 기준)을 이름 단위로 고정한다."""
    registry = _effects()
    enum = _external_effect_enum()
    actual = registry.registered_tool_effects()
    wrong = {
        name: (actual.get(name), expected)
        for name, expected in _EXPECTED_EFFECTS.items()
        if actual.get(name) != enum(expected)
    }
    assert not wrong, f"받는 사람 기준 분류와 다른 도구(실제, 기대): {wrong}"


def test_the_effect_name_set_is_derived_from_the_registry_for_the_subagent_seal() -> None:
    """2차 묶음(4.12)이 바로 쓰는 '없음이 아닌 도구 이름 집합'은 등록부에서 유도된다."""
    registry = _effects()
    enum = _external_effect_enum()
    derived = registry.tools_with_external_effect()
    assert isinstance(derived, frozenset)
    expected = frozenset(
        name
        for name, effect in registry.registered_tool_effects().items()
        if effect is not enum.NONE
    )
    assert derived == expected
    assert {"agent_execute", "notify_send", "commit_grant", "schedule_confirm"} <= derived
    assert not {"emit_signal", "draft", "ls"} & derived
    # 표가 둘이어도 이름이 겹치면 한쪽이 조용히 가려진다.
    assert registry.effect_of("no_such_tool") is None


def test_registering_a_name_in_both_tables_is_rejected() -> None:
    registry = _effects()
    enum = _external_effect_enum()
    with pytest.raises(ValueError, match="두 표"):
        registry.merge_effect_tables({"ls": enum.NONE}, {"ls": enum.SEND})


def test_mcp_pins_derive_their_effect_from_the_declared_side_effects() -> None:
    """런타임에 만들어지는 MCP 스펙도 효과 종류를 갖는다."""
    from dataclasses import replace

    from test.unit.mcp.test_secure_runtime import FakeTool, _manifest, _runtime

    enum = _external_effect_enum()
    base = _manifest()

    runtime, _, _, _ = _runtime(FakeTool())
    plain = runtime.gateway.registry.resolve(base.servers[0].tools[0].exposed_name, "mon03")
    assert plain is not None and plain.external_effect is enum.NONE

    pin = replace(
        base.servers[0].tools[0],
        exposed_name="mcp_notify",
        category="notify",
        action_risk_tier=TOOL_SPECS["notify_in_app"].action_risk_tier,
        side_effects="reversible",
        reversal_ref="ref:mcp/reversal/undo-notify",
    )
    manifest = replace(base, servers=(replace(base.servers[0], tools=(pin,)),))
    tool = FakeTool()
    tool.metadata["_meta"]["storeos/sideEffects"] = "reversible"
    runtime, _, _, _ = _runtime(tool, manifest=manifest)
    notify = runtime.gateway.registry.resolve("mcp_notify", "mon03")
    assert notify is not None and notify.external_effect is enum.SEND
