"""도구 경계가 관측에 남는가 (PLAN_51 Phase 5b).

## 무엇을 고정하나

| 결과 | span |
|---|---|
| 정책 통과 + 성공 | `tool.call` |
| 정책 거부(`ToolPolicyViolation`) | `guardrail.block` — **`tool.call` 없이** |
| 실행 중 예외 | `tool.call` → `guardrail.block` (호출은 있었다) |

🔒 **거부와 실패를 구분한다.** 둘 다 `guardrail.block` 이지만 거부는 도구가 **발화하지 않았고**
실패는 발화했다. 같게 기록하면 커버리지 판정이 "도구를 썼다" 를 잘못 읽는다
(`ACTIVE_TRACE_BASELINE` 의 `policy_deny` 와 `tool_failure` 가 다른 경로다).

## D-7 제약 — ref 만

`ToolResult.payload_ref` 는 드라이버가 채우는 값이고 **자유 문자열이 올 수 있다**
(예전 `notify_boundary.py:136`(2026-10-07 PLAN_70 에서 제거)이 `result.detail` 을 넣었다 —
사람이 읽는 문장이다). 그래서 이 경계도 해싱한다.
`_safe_ref` 가 뒤에서 한 번 더 걸러 주지만 경계에서 먼저 좁힌다.

## 범위 밖 — OKF vision 조립

`composition.py` 의 OKF vision 경로는 `tenant_id=""` 이고 `graph_runs` 행이 없다(X-7). 즉
run 컨텍스트가 없으므로 이 경계를 씌울 수 없다. **열거 하한만 두는 센서로는 그 경로를
깨뜨린다** — 그래서 조립 센서는 tick 경로만 본다.
"""

from __future__ import annotations

import pytest
from src.domain.interfaces.ports import ToolResult
from src.infrastructure.kernel.policy_hook import ToolPolicyViolation
from src.infrastructure.observability.tracing_tools import TracingToolExecutor

pytestmark = [pytest.mark.security]

FREE_TEXT_REF = "발송 실패: 고객 홍길동(010-1234-5678) 번호가 없습니다"


class _Call:
    tool_call_id = "call-1"
    tool_name = "notify_in_app"


class _Executor:
    def __init__(self, *, boom: Exception | None = None, payload_ref: str | None = None) -> None:
        self.calls = 0
        self._boom = boom
        self._payload_ref = payload_ref

    def execute(self, call, policy, handler):  # type: ignore[no-untyped-def]
        self.calls += 1
        if self._boom is not None:
            raise self._boom
        return ToolResult(
            tool_call_id=call.tool_call_id, success=True, payload_ref=self._payload_ref
        )


class _Tracer:
    def __init__(self) -> None:
        self.events: list[tuple[str, str | None]] = []

    def record_guarded(self, _ctx, event_name, _logical_key, **kwargs):  # type: ignore[no-untyped-def]
        self.events.append((event_name, kwargs.get("payload_ref")))
        return None

    def record_many_guarded(self, _ctx, specs):  # type: ignore[no-untyped-def]
        """배치도 순서대로 쌓는다 — 실물과 같은 봉쇄 의미를 갖는다(예외를 삼킨다)."""
        try:
            for event_name, _logical_key, kwargs in specs:
                self.events.append((event_name, kwargs.get("payload_ref")))
        except Exception:  # noqa: BLE001 -- 실물 `record_many_guarded` 와 같은 계약
            return None
        return None


def _wrap(executor: _Executor, tracer: _Tracer) -> TracingToolExecutor:
    return TracingToolExecutor(inner=executor, tracer=tracer, context_for=lambda _c: object())


def test_a_successful_tool_call_leaves_a_span() -> None:
    executor, tracer = _Executor(), _Tracer()

    _wrap(executor, tracer).execute(_Call(), object(), lambda _a: None)

    assert [name for name, _ in tracer.events] == ["tool.call"]
    assert executor.calls == 1, "데코레이터가 실행을 대신하거나 반복하면 안 된다"


def test_a_policy_denial_never_claims_the_tool_ran() -> None:
    """🔒 거부는 `tool.call` 을 내지 않는다 — 냈으면 커버리지가 실행으로 읽는다."""
    executor = _Executor(boom=ToolPolicyViolation("R3 requires approval"))
    tracer = _Tracer()

    with pytest.raises(ToolPolicyViolation):
        _wrap(executor, tracer).execute(_Call(), object(), lambda _a: None)

    names = [name for name, _ in tracer.events]
    assert names == ["guardrail.block"], names


def test_an_execution_failure_records_both() -> None:
    """실패는 발화 뒤에 일어났다 — 흔적 둘을 남긴다."""
    executor = _Executor(boom=RuntimeError("driver down"))
    tracer = _Tracer()

    with pytest.raises(RuntimeError):
        _wrap(executor, tracer).execute(_Call(), object(), lambda _a: None)

    assert [name for name, _ in tracer.events] == ["tool.call", "guardrail.block"]


def test_free_text_never_reaches_the_span_ref() -> None:
    """🔒 D-7 전제 — `ToolResult.payload_ref` 에는 사람이 읽는 문장이 올 수 있다."""
    executor = _Executor(payload_ref=FREE_TEXT_REF)
    tracer = _Tracer()

    _wrap(executor, tracer).execute(_Call(), object(), lambda _a: None)

    refs = [ref for _, ref in tracer.events if ref is not None]
    assert refs, "발화가 ref 를 아예 싣지 않으면 이 검사는 공허하다"
    for ref in refs:
        assert "홍길동" not in ref and "010-1234-5678" not in ref, ref
        assert ref.startswith("tool-result:sha256:")


def test_tool_failure_does_not_swallow_the_product_error() -> None:
    """관측은 실패를 삼키지만 **도구 실패는 삼키지 않는다**."""
    executor = _Executor(boom=RuntimeError("boom"))

    with pytest.raises(RuntimeError, match="boom"):
        _wrap(executor, _Tracer()).execute(_Call(), object(), lambda _a: None)


def test_the_tool_boundary_is_actually_wired() -> None:
    """🚨 데코레이터가 **조립에 꽂혀 있는가** (PLAN_51 Phase 5b).

    이 센서는 처음에 *"호출자 0건"* 을 단언하는 **등재된 공백**으로 태어났다. 죽은 코드를
    초록 테스트와 함께 두면 "됐다" 로 읽히기 때문이다(P0-A·P0-B·읽는 곳 16 쓰는 곳 0).
    배선하는 순간 설계대로 빨개졌고(`composition.py` 지목), 그래서 지금은 **배선 검증**이다.

    ⚠️ **OKF vision 조립은 면제다** — `tenant_id=""` 이고 `graph_runs` 행이 없어 run
    컨텍스트가 없다(검토 X-7). 그 경로까지 요구하면 vision 인입이 깨진다. 그래서 하한은
    "1건 이상" 이지 "모든 도구 조립" 이 아니다.
    """
    import ast
    from pathlib import Path

    src = Path(__file__).resolve().parents[3] / "src"
    callers: list[str] = []
    for path in src.rglob("*.py"):
        if path.name == "tracing_tools.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "TracingToolExecutor"
            ):
                callers.append(path.relative_to(src).as_posix())

    assert callers, (
        "도구 경계가 조립에서 사라졌다 — 데코레이터가 있어도 아무 도구도 관측되지 않는다"
    )
    assert "infrastructure/composition/runtime.py" in callers, callers
