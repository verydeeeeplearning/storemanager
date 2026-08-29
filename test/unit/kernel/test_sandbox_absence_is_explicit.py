"""`sandbox_execute` — **B2 가 없을 때의 상태가 명시돼 있는가** (PLAN_60 P3.4 · §1 T2·T3).

## 무엇이 지켜지지 않고 있었나

`ToolExecutionRegistry` 는 샌드박스 어댑터가 없으면 `sandbox_adapter_unavailable` 로
거절한다(`tool_execution.py:291`). 옳은 동작이다.

🔴 **그런데 그 줄에 테스트가 0건이었다**(실측 2026-08-29 — 전 트리에서 그 문자열은
production 한 줄뿐). 즉 누가 그 분기를 지우거나, `None` 을 조용히 성공으로 바꾸거나,
예외로 바꿔도 **아무도 말하지 않는다.**

## ⚠️ 세 가지가 서로 다른 결과다

| 어댑터 부재 시 | 제품에서 보이는 것 |
|---|---|
| 🔴 조용한 성공 | 에이전트가 *"실행했습니다"* 라고 말한다 — **거짓 보고** |
| 🔴 예외 | run 이 통째로 죽는다 — 다른 도구까지 못 쓴다 |
| ✅ 명시적 거절 | *"이 도구는 지금 없다"* — 에이전트가 다른 길을 찾거나 사람에게 넘긴다 |

§1 T2 가 요구하는 *"조용한 fail-open 도, 전체 기동 실패도 아닌 명시된 상태"* 가 바로
이 표의 셋째 줄이다. 이 파일이 그것을 고정한다.

🔒 **두 겹을 함께 본다.** 어댑터가 없으면 도구는 ① 애초에 **광고되지 않고**
(`supported_tools`) ② 그래도 불리면 **명시적으로 거절**한다. 앞만 있으면 낡은 계획이
부르는 순간 무슨 일이 날지 모르고, 뒤만 있으면 모델이 없는 도구를 계속 고른다.
"""

from __future__ import annotations

from datetime import date

from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry
from test.builders import _TENANT, make_sync_decision, make_tool_call
from test.fakes import FakeTenantScope, InMemoryStateRepository


def _registry(sandbox: object | None) -> ToolExecutionRegistry:
    return ToolExecutionRegistry(
        InMemoryStateRepository(),
        sandbox_executor=sandbox,
        today=lambda: date(2026, 8, 29),
    )


def _scope() -> FakeTenantScope:
    # 🔴 봉투의 identity 와 **같은 테넌트**여야 한다. 다르면 레지스트리가
    #    `tenant_scope_mismatch` 로 먼저 막아 어댑터 부재 분기에 닿지 못한다 —
    #    그러면 이 파일은 샌드박스가 아니라 스코프 검사를 시험하게 된다.
    return FakeTenantScope(_TENANT)


def _call():
    return make_tool_call("sandbox_execute", category="commit", tier=ActionRiskTier.R3)


class _Sandbox:
    """🔒 양성 대조용 — 어댑터가 **있을 때** 실제로 그쪽으로 간다는 것을 보인다."""

    def __init__(self) -> None:
        self.calls = 0

    def execute(self, call, decision, context, scope):  # noqa: ANN001
        self.calls += 1
        from src.domain.interfaces.ports import ToolResult

        return ToolResult(call.tool_call_id, True)


def test_the_tool_is_not_advertised_without_an_adapter() -> None:
    """① 없으면 **목록에 없다** — 모델이 없는 도구를 고르지 않게."""
    assert "sandbox_execute" not in _registry(None).supported_tools

    # 🔒 양성 대조 — 어댑터가 붙으면 광고된다. 이게 없으면 위 단언은 *"이 이름이 어디에도
    #    없다"* 와 구별되지 않는다(오타 하나로 영원히 통과한다).
    assert "sandbox_execute" in _registry(_Sandbox()).supported_tools


def test_calling_it_without_an_adapter_is_an_explicit_refusal() -> None:
    """② 그래도 불리면 **명시적 거절** — 조용한 성공도, 예외도 아니다.

    🔴 셋 다 여기서 갈린다:
      - 성공으로 바뀌면 `success` 단언이 잡는다 (에이전트의 거짓 보고를 막는다)
      - 예외로 바뀌면 이 테스트가 **에러**로 죽는다 (run 전체 붕괴를 막는다)
      - 사유가 사라지면 `error` 단언이 잡는다 (무엇이 없는지 말해야 고칠 수 있다)
    """
    result = _registry(None).execute(_call(), _scope(), decision=make_sync_decision())
    assert result.success is False, (
        "샌드박스 어댑터가 없는데 성공을 돌려줬다 — 에이전트가 *'실행했습니다'* 라고 "
        "보고하게 된다. 이것이 §1 T2 가 금지하는 조용한 fail-open 이다."
    )
    assert result.error == "sandbox_adapter_unavailable", (
        f"거절 사유가 바뀌었다: {result.error!r}\n"
        "사유가 없거나 뭉뚱그려지면 *'B2 가 아직 없다'* 와 *'권한이 없다'* 가 같은 "
        "화면으로 보인다 — 앞은 기다리면 되고 뒤는 사람이 고쳐야 한다."
    )


def test_the_refusal_is_not_confused_with_an_authorization_failure() -> None:
    """🔒 **두 거절을 구별한다** — 부재 vs 미인가.

    ⚠️ 같은 `success=False` 라도 뜻이 정반대다. 하나는 *"게이트가 열리면 된다"*,
    다른 하나는 *"이 호출은 애초에 허용되지 않는다"* 다. 한 문자열로 접으면
    운영자가 무엇을 해야 할지 알 수 없다([[permanent-block-vs-transient-failure]]).
    """
    unauthorized = _registry(None).execute(_call(), _scope(), decision=None)
    assert unauthorized.success is False
    assert unauthorized.error != "sandbox_adapter_unavailable", (
        "인가 실패가 어댑터 부재와 같은 사유로 보고된다 — 둘은 다른 조치를 요구한다"
    )


def test_the_adapter_is_actually_reached_when_present() -> None:
    """🔒 양성 대조 — 부재 단언들이 *"이 도구는 무엇을 해도 안 된다"* 가 아님을 보인다.

    🔴 이게 없으면 위 테스트들은 도구가 통째로 망가져도 전부 초록이다.
    """
    sandbox = _Sandbox()
    result = _registry(sandbox).execute(_call(), _scope(), decision=make_sync_decision())
    assert sandbox.calls == 1, "어댑터가 있는데 그쪽으로 가지 않았다"
    assert result.success is True
