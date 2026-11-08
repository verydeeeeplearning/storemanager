"""커널 도구가 **에이전트에게 실제로 보인다** — A5/A6 결선 (PLAN_60 P2.5).

## 무엇이 끊겨 있었나

`ToolExecutionRegistry` 는 도구 6종을 실행할 줄 안다(`LOCAL_SYNC_TOOL_NAMES`). 카탈로그는
capability 마다 그 도구들을 **선언**한다. 그런데 에이전트가 보는 목록은
`Container.online_tools = retrieval_tools + signal_tool` 뿐이었다 — 진단 A5 의 표현대로
*"선언된 도구가 자리를 못 찾음"* 이다.

🔴 **한때는 이어져 있었다.** `src/infrastructure/agents/inner_agent_tools.py` 가 스키마
전용 스텁 4개를 선언하고 policy middleware 가 실행을 소유했는데, PLAN_44(`d009c83`)가
에이전트 실행 층을 걷어내며 함께 사라졌다. 도너 엔진으로 갈아탄 뒤 그 자리를 아무도
다시 잇지 않았다.

## 🔒 왜 도구 본문에서 레지스트리를 부르지 않는가

부르면 **두 안전장치가 서로를 상쇄한다**([[two-guards-cancel-each-other]]) — HITL 은
도구 실행 *전에* 멈추는데, 인가·집행이 도구 안에 있으면 멈춤이 이미 늦다. 그래서 옛
설계를 그대로 따른다:

| 층 | 책임 |
|---|---|
| 도구(`tools/kernel.py`) | **스키마만** — 본문은 `RuntimeError` 로 fail-closed |
| 미들웨어(`middleware/kernel_tools.py`) | 봉투 조립 → 게이트웨이 인가 → 레지스트리 실행 |

미들웨어가 `handler` 를 부르지 않으므로 스텁 본문은 정상 경로에서 **한 번도 실행되지
않는다.** 실행됐다면 미들웨어가 빠진 것이고, 그때 조용히 성공하는 대신 죽는다.

## 🔒 목록을 손으로 적지 않는다

도구 이름·스키마·티어는 전부 `TOOL_SPECS` 에서 온다. 손으로 옮겨 적으면 목록이 두 벌이
되고, 한쪽만 자란 것을 아무도 못 본다([[sync-list-cannot-count-itself]]).
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.interfaces.ports import ActionRiskTier, ToolResult
from src.infrastructure.agents.middleware.kernel_tools import (
    KernelToolMiddleware,
    build_kernel_tool_middleware,
)
from src.infrastructure.agents.tools.kernel import KERNEL_TOOL_STUB_ERROR, build_kernel_tools
from src.infrastructure.kernel.policy_hook import TOOL_SPECS

from test.builders import make_run_context


def _specs(*names: str) -> list[Any]:
    """이름을 스펙으로 바꾼다 — 도구 조립기는 이제 **스펙**을 받는다.

    🔒 production 은 registry 로 푼다(MCP 도구는 `TOOL_SPECS` 에 없다). 여기서는
    로컬 도구만 다루므로 표에서 바로 꺼내도 같은 객체다.
    """
    return [TOOL_SPECS[name] for name in names]


class _Registry:
    """`ToolExecutionRegistry` 자리 — 무엇이 닿았는지만 기록한다."""

    def __init__(self, tools: tuple[str, ...]) -> None:
        self.supported_tools = tools
        self.calls: list[Any] = []

    def execute(self, call: Any, scope: Any, *, context: Any = None, decision: Any = None) -> Any:
        self.calls.append((call, scope, context, decision))
        return ToolResult(call.tool_call_id, True, payload_ref="ref:ok")


class _Gateway:
    """`ToolPolicyGateway` 자리 — 결정 종류를 시험이 정한다."""

    def __init__(self, kind: str = "EXECUTE_SYNC", reason: str = "ok") -> None:
        self.kind, self.reason = kind, reason
        self.seen: list[Any] = []

    def authorize(self, call: Any, policy: Any) -> Any:
        from src.domain.interfaces.ports import ToolDecision

        self.seen.append((call, policy))
        return ToolDecision(kind=self.kind, reason=self.reason, audit_ref="receipt")


def _request(name: str, args: dict[str, Any] | None = None) -> Any:
    """`ToolCallRequest` 자리 — 미들웨어가 읽는 필드만 갖춘다."""
    from types import SimpleNamespace

    call = {"name": name, "args": args or {"query": "무엇"}, "id": "call-1"}
    return SimpleNamespace(
        tool_call=call,
        tool=SimpleNamespace(name=name),
        state={},
        runtime=None,
        override=lambda **kw: _request(name, args),
    )


def _middleware(
    registry: Any, gateway: Any, *, tools: tuple[str, ...] = ("okf_search",)
) -> KernelToolMiddleware:
    registry.supported_tools = tools
    return build_kernel_tool_middleware(
        ctx=make_run_context(),
        scope=object(),
        registry=registry,
        gateway=gateway,
        resolve_spec=TOOL_SPECS.get,
    )


def test_the_stub_tools_come_from_the_registry_not_a_hand_written_list() -> None:
    """🔒 도구 목록의 출처가 하나다 — `supported_tools`.

    ⚠️ 손으로 적으면 MCP·샌드박스가 붙고 떨어질 때 목록이 따라가지 못한다. 그리고 그
    어긋남은 *"모델이 없는 도구를 고른다"* 로 나타나 원인을 안 닮는다.
    """
    names = ("okf_search", "propose_schedule")
    tools = build_kernel_tools(_specs(*names))
    assert [t.name for t in tools] == list(names)

    # 🔒 양성 대조 — 스키마가 실제로 실려 있다(빈 스키마면 모델이 인자를 못 채운다).
    schema = tools[0].tool_call_schema
    properties = (
        schema["properties"]
        if isinstance(schema, dict)
        else schema.model_json_schema()["properties"]
    )
    assert "query" in properties, f"okf_search 스키마에 query 가 없다: {properties}"


def test_only_registry_resolved_tools_can_be_advertised() -> None:
    """🔒 음성 대조 — 아무 이름이나 도구가 되지 않는다.

    🔴 **이 책임이 옮겨 갔다.** 처음엔 조립기가 `TOOL_SPECS` 로 이름을 검사했는데, 그러면
    MCP 매니페스트가 노출한 도구에서 죽는다 — `exposed_name` 은 이름 규칙만 검사받고 그
    표와는 대조되지 않는다. 이제 **registry 가 authority** 이고, 조립기는 그것이 푼 스펙만
    받는다. 그래서 여기서 확인할 것은 *"registry 가 모르는 이름은 스펙이 없다"* 이다.
    """
    from src.infrastructure.composition import build_runtime_tool_registry

    registry = build_runtime_tool_registry()
    assert registry.resolve("no_such_tool", "") is None
    # 🔒 양성 대조 — 실재하는 도구는 풀린다(위 단언이 *"무엇이든 None"* 이 아니다).
    assert registry.resolve("okf_search", "") is not None


def test_the_stub_body_fails_closed_when_the_middleware_is_missing() -> None:
    """🚨 미들웨어 없이 본문이 불리면 **죽는다** — 조용한 성공이 아니다.

    🔴 이것이 조용한 성공이면 에이전트가 *"조회했습니다"* 라고 말하면서 빈 손으로
    돌아온다. 그 거짓 보고는 인가를 우회한 것이기도 하다.
    """
    tool = build_kernel_tools(_specs("okf_search"))[0]
    with pytest.raises(RuntimeError, match=KERNEL_TOOL_STUB_ERROR):
        tool.func(query="무엇")  # type: ignore[attr-defined]


def test_an_authorized_call_reaches_the_registry_with_frozen_identity() -> None:
    """🚨 **본문** — 모델의 호출이 게이트웨이를 지나 레지스트리에 닿는다.

    🔒 권위는 모델 인자가 아니라 frozen `RunContext.identity` 에서 온다. 봉투의 신원이
    컨텍스트와 다르면 그것은 **모델이 테넌트를 고른 것**이다.
    """
    registry, gateway = _Registry(()), _Gateway()
    ctx = make_run_context()
    middleware = build_kernel_tool_middleware(
        ctx=ctx, scope=object(), registry=registry, gateway=gateway, resolve_spec=TOOL_SPECS.get
    )
    registry.supported_tools = ("okf_search",)

    result = middleware.wrap_tool_call(_request("okf_search"), _never_called)

    assert len(registry.calls) == 1, "레지스트리에 닿지 않았다"
    envelope = registry.calls[0][0]
    assert envelope.identity == ctx.identity, "봉투의 신원이 컨텍스트에서 오지 않았다"
    assert envelope.tool_name == "okf_search"
    assert envelope.category == TOOL_SPECS["okf_search"].category
    assert envelope.action_risk_tier == ActionRiskTier.R1
    assert "ref:ok" in str(result.content)


def test_a_denied_call_never_reaches_the_registry() -> None:
    """🚨 DENY 는 **거절**이지 실행이 아니다.

    ⚠️ 거절 사유를 모델에게 돌려준다 — 침묵하면 모델이 같은 호출을 반복한다.
    """
    registry, gateway = _Registry(()), _Gateway(kind="DENY", reason="not in allowlist")
    middleware = _middleware(registry, gateway)

    result = middleware.wrap_tool_call(_request("okf_search"), _never_called)

    assert registry.calls == [], "거절된 호출이 레지스트리에 닿았다"
    assert "not in allowlist" in str(result.content)
    assert result.status == "error"


@pytest.mark.parametrize("kind", ["STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL"])
def test_an_approval_bound_call_says_it_was_not_executed_and_promises_no_approval(
    kind: str,
) -> None:
    """🔒 승인 종류의 결정을 **성공으로도, 승인 대기로도 말하지 않는다**.

    🔴 이 미들웨어는 승인 행을 만들지 않는다(PLAN_70 Phase 4.11). 그래서 *"승인 요청이
    검토함으로 갑니다"* 는 거짓이다 — 모델은 접수됐다고 믿고 사용자에게 그렇게 전한다.
    `executor_seam` 이 `approval:{id}` 를 돌려주는 것은 승인 행을 실제로 만들기 때문이다.
    """
    registry, gateway = _Registry(()), _Gateway(kind=kind)
    middleware = _middleware(registry, gateway)

    result = middleware.wrap_tool_call(_request("okf_search"), _never_called)

    assert registry.calls == [], "승인이 필요한 호출이 곧바로 실행됐다"
    content = str(result.content)
    assert "실행되지 않" in content, f"실행되지 않았다고 말하지 않는다: {content}"
    assert "검토함" not in content, f"만들지 않은 승인 요청을 약속한다: {content}"
    assert result.status == "error"


def test_tools_this_middleware_does_not_own_pass_through() -> None:
    """🔒 남의 도구는 손대지 않는다 — `agent_execute` 는 HITL 이 소유한다.

    ⚠️ 여기서 가로채면 승인 인터럽트가 **도구 실행 전에** 서지 못한다
    ([[two-guards-cancel-each-other]]).
    """
    registry, gateway = _Registry(()), _Gateway()
    middleware = _middleware(registry, gateway)

    seen: list[Any] = []

    def handler(request: Any) -> Any:
        seen.append(request)
        return "passed-through"

    assert middleware.wrap_tool_call(_request("agent_execute"), handler) == "passed-through"
    assert len(seen) == 1
    assert registry.calls == [], "남의 도구가 커널 경로로 샜다"


def test_mcp_and_sandbox_tools_appear_only_when_their_executors_do() -> None:
    """🚨 **A6** — 플래그를 켜면 도구가 보이고, 끄면 안 보인다.

    🔒 `supported_tools` 가 이미 그 판정을 한다(`sandbox_executor is not None` 등). 그
    성질을 그대로 쓰는 것이 목록을 두 벌로 만들지 않는 유일한 방법이다.
    """
    from src.infrastructure.runtime.tool_execution import (
        LOCAL_SYNC_TOOL_NAMES,
        ToolExecutionRegistry,
    )

    class _Sandbox:
        def execute(self, *a: Any, **k: Any) -> Any:  # pragma: no cover - 광고 여부만 본다
            raise AssertionError

    bare = ToolExecutionRegistry(_repo())
    with_sandbox = ToolExecutionRegistry(_repo(), sandbox_executor=_Sandbox())

    assert "sandbox_execute" not in bare.supported_tools
    assert "sandbox_execute" in with_sandbox.supported_tools
    # 🔒 양성 대조 — 6종은 어느 쪽에서도 그대로 있다(부재 판정이 전부를 지우지 않는다).
    assert set(LOCAL_SYNC_TOOL_NAMES) <= set(bare.supported_tools)


def _repo() -> Any:
    from test.fakes import InMemoryStateRepository

    return InMemoryStateRepository()


def _never_called(request: Any) -> Any:
    raise AssertionError(
        "미들웨어가 `handler` 를 불렀다 — 그러면 스키마 스텁 본문이 실행된다. "
        "커널 도구는 미들웨어가 **직접** 답해야 한다."
    )


def _composition_tree() -> Any:
    """composition root 의 조각 전부를 하나의 트리처럼 순회할 수 있게 모아 준다."""
    import ast

    from test.support.composition_source import composition_trees

    merged = ast.Module(body=[], type_ignores=[])
    for _path, _source, tree in composition_trees():
        merged.body.extend(tree.body)
    return merged


def _refuses_every_call(tree: Any, name: str) -> bool:
    """같은 파일의 함수 `name` 이 문서 문자열 외에 `raise` 한 문장뿐인가(fail-closed 공급자)."""
    import ast

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            body = [
                statement
                for statement in node.body
                if not (
                    isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)
                )
            ]
            return len(body) == 1 and isinstance(body[0], ast.Raise)
    return False


def test_the_fail_closed_exemption_only_accepts_a_supplier_that_always_raises() -> None:
    """센서 자기 검증 — 예외 규칙이 빈 도구 공급자를 통과시키면 A5 를 다시 숨긴다."""
    import ast

    raising = ast.parse("def refuse(*a):\n    'only scoped runs'\n    raise RuntimeError('no')\n")
    empty = ast.parse("def empty(*a):\n    return ((), None)\n")
    guarded = ast.parse(
        "def maybe(*a):\n    if a:\n        raise RuntimeError('no')\n    return ((), None)\n"
    )
    assert _refuses_every_call(raising, "refuse") is True
    assert _refuses_every_call(empty, "empty") is False
    assert _refuses_every_call(guarded, "maybe") is False
    assert _refuses_every_call(raising, "missing") is False


def test_production_binds_a_real_kernel_tool_supplier_not_the_empty_lambda() -> None:
    """🚨 **조립 센서** — 테스트는 전부 *"도구 없음"* 을 넘긴다. production 도 그러면 안 된다.

    🔴 `kernel_tools_for` 를 필수로 만들자 테스트 호출 지점 11곳이 드러났고, 거기엔
    `lambda _c, _s: ((), None)` 을 넣었다 — 그 테스트들은 도구를 시험하지 않기 때문이다.
    ⚠️ 그런데 그러고 나면 **아무 테스트도 production 이 진짜 도구를 준다고 말하지 않는다**
    ([[wiring-exists-vs-wiring-runs]]). 실 조립은 실 모델·실 DB 를 부르므로 여기서는 AST 로
    본다(`test_composition_wraps_the_gateway_for_the_model_boundary` 와 같은 방식).
    """
    import ast

    from test.support.composition_source import composition_trees

    calls = [
        (tree, node)
        for _path, _source, tree in composition_trees()
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "build_agent_tick_driver"
    ]
    assert calls, "센서가 조립 지점을 못 찾았다 — 배선이 바뀌었으면 센서를 먼저 고쳐라"

    for tree, call in calls:
        passed = {kw.arg: kw.value for kw in call.keywords}
        supplier = passed.get("kernel_tools_for")
        assert supplier is not None, (
            "production 조립이 `kernel_tools_for` 를 넘기지 않는다 — driver 가 "
            "fail-closed 하므로 `/tick` 이 통째로 죽는다"
        )
        if isinstance(supplier, ast.Name) and _refuses_every_call(tree, supplier.id):
            # 🔒 Workflow-only worker(PLAN_72): 커널 도구를 쓰는 run 을 받지 않고 예외로 거절한다.
            #    빈 도구 목록을 조용히 돌려주는 것이 아니므로 A5 의 침묵이 아니다.
            continue
        assert isinstance(supplier, ast.Call) and getattr(supplier.func, "id", "") == (
            "build_agent_kernel_tools"
        ), (
            "production 이 커널 도구 공급자를 부르지 않는다: "
            f"{ast.unparse(supplier)}\n"
            "🔴 빈 람다를 넣으면 에이전트가 `okf_search` 조차 못 부르는데 **예외가 나지 "
            "않는다** — 그 침묵이 A5 가 오래 안 보인 이유다."
        )
        # 🔒 A6 — MCP·샌드박스 런타임을 함께 넘겨야 그 도구들이 보인다. 안 넘기면
        #    `supported_tools` 가 로컬 6종만 돌려주고, 플래그를 켜도 에이전트가 못 쓴다.
        supplied = {kw.arg for kw in supplier.keywords}
        missing = {"mcp_runtime", "sandbox_runtime"} - supplied
        assert not missing, (
            f"커널 도구 공급자가 런타임을 못 받는다: {sorted(missing)}\n"
            "진단 A6 — 플래그를 켜도 에이전트가 MCP·샌드박스를 못 쓰게 된다."
        )


def test_each_capability_only_sees_its_own_tools() -> None:
    """🚨 **A5 의 본체** — 광고가 capability 까지 좁혀진다.

    🔴 31개 스펙 중 8개가 capability 로 묶여 있고 그중 5개가 로컬 6종이다. 안 좁히면
    `mon03` run 이 `propose_schedule`(peo01 전용)을 보고 부르고 **거절당한다** — 모델은
    왜 거절인지 모른 채 계속 고른다(`sandbox_execute` 부재에서 배운 두 겹의 앞쪽).

    🔒 판정을 여기서 다시 쓰지 않는다. 공급자가 **게이트웨이가 쓰는 `registry.resolve`**
    를 부르므로, 이 테스트는 그 결과가 capability 마다 실제로 다른지만 본다.
    """
    import os
    from types import SimpleNamespace

    os.environ.setdefault("TOOL_RECEIPT_KEY", "x" * 64)
    from src.infrastructure.composition import build_agent_kernel_tools

    allowed = {name: spec.action_risk_tier.value for name, spec in TOOL_SPECS.items()}
    supplier = build_agent_kernel_tools(lambda: None)

    def _names(capability: str) -> list[str]:
        ctx = SimpleNamespace(
            capability=capability,
            policy=SimpleNamespace(allowed_tools=allowed),
            identity=None,
        )
        tools, _middleware = supplier(ctx, object())
        return [tool.name for tool in tools]

    mon03, peo01 = _names("mon03"), _names("peo01")

    # 🔒 양성 대조 — 둘 다 비어 있으면 아래 차이 단언이 공허하다.
    assert mon03 and peo01, f"어느 capability 도 도구를 못 받았다: {mon03=} {peo01=}"
    assert "draft_grant_match" in mon03, "mon03 이 자기 도구를 못 본다"
    assert "propose_schedule" in peo01, "peo01 이 자기 도구를 못 본다"
    # 🚨 본문 — 남의 도구는 **보이지 않는다**.
    assert "propose_schedule" not in mon03, "mon03 이 peo01 도구를 본다 — 부르면 거절된다"
    assert "draft_grant_match" not in peo01, "peo01 이 mon03 도구를 본다 — 부르면 거절된다"


def test_a_capability_with_no_allowed_tools_gets_no_middleware_either() -> None:
    """🔒 도구가 하나도 없으면 미들웨어도 주지 않는다 — 컨테이너가 짝을 검사한다.

    ⚠️ 한쪽만 주면 조립이 죽는다. 그 죽음은 옳지만, 여기서 미리 갈라 두면 *"이 capability
    에는 커널 도구가 없다"* 가 조립 실패가 아니라 **정상 상태**로 표현된다.
    """
    import os
    from types import SimpleNamespace

    os.environ.setdefault("TOOL_RECEIPT_KEY", "x" * 64)
    from src.infrastructure.composition import build_agent_kernel_tools

    supplier = build_agent_kernel_tools(lambda: None)
    ctx = SimpleNamespace(
        capability="mon03", policy=SimpleNamespace(allowed_tools={}), identity=None
    )
    tools, middleware = supplier(ctx, object())

    assert tools == ()
    assert middleware is None, "도구가 없는데 미들웨어만 준다 — 컨테이너가 조립을 거부한다"
