"""도구가 **실제 조립**에서 발화하는가 — 손조립 fake 없이 (PLAN_46 Phase 3B.2).

**왜 이 파일이 Phase 3B의 본체인가.** F-11은 seam 테스트 13건이 전부 GREEN인 채로
production에 살아 있었다. 그 테스트들이 `ModelToolCall`을 **직접 만들어** 넣었기 때문이다 —
하류는 촘촘히 검증되고 상류는 아무도 안 봤다. 접합부 양쪽 규칙의 세 번째 재발이었다.

그래서 여기서는 **체인 어느 지점도 손으로 조립하지 않는다**:

    build_container()            ← 실 컨테이너 (도너 도구가 들어온다)
      → build_patrol_agent()     ← 실 조립 (create_deep_agent)
      → GatewayBoundModel        ← 실 seam
      → StaticModelGateway       ← 실 게이트웨이 (정책·예산·redaction 전부 통과)
      → make_deepseek_provider   ← 실 provider (bind_tools)
      → stub ChatDeepSeek        ← 여기서만 멈춘다 (네트워크 경계)

멈추는 지점은 **HTTP 하나**다. 그 앞의 계약은 전부 실물이므로, 어느 한 곳이 끊기면
이 테스트가 빨개진다 — F-11이 살아 있었다면 여기서 잡혔다.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from src.infrastructure.agents.apps import build_patrol_agent, patrol_tools
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory, ModelCallBlocked
from src.infrastructure.model.deepseek_provider import DEFAULT_MODEL, make_deepseek_provider
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_run_context

# 🔒 프로바이더가 실제로 보고하는 모델과 같아야 한다 — 어긋나면 게이트웨이가
#    "provider usage model mismatch" 로 막는다(리터럴로 두었다가 실제로 그랬다).
_MODEL = DEFAULT_MODEL


class _Bound:
    def __init__(self, parent: _StubChat, tools: Any) -> None:
        self.parent = parent
        self.tools = tools

    def invoke(self, messages: Any, **kwargs: Any) -> object:
        return self.parent.invoke(messages, **kwargs)


class _StubChat:
    """`ChatDeepSeek` 자리 — 네트워크 경계. 여기까지 온 것이 곧 체인이 이어졌다는 증거다."""

    def __init__(self) -> None:
        self.bound_schemas: Any = None

    def bind_tools(self, tools: Any, **kwargs: Any) -> _Bound:
        self.bound_schemas = tools
        return _Bound(self, tools)

    def invoke(self, messages: Any, **kwargs: Any) -> object:
        return SimpleNamespace(
            content="확인했습니다",
            tool_calls=[],
            usage_metadata={"input_tokens": 30, "output_tokens": 4},
        )


def _ctx() -> Any:
    ctx = make_run_context(provider_allowlist=("deepseek",), model_name=_MODEL)
    return replace(ctx, policy=replace(ctx.policy, allowed_models=(_MODEL,)))


def _real_chain(chat: _StubChat) -> Any:
    """실 provider → 실 게이트웨이 → 실 seam. 중간에 손조립이 없다."""
    gateway = StaticModelGateway(
        provider=make_deepseek_provider(api_key="k", client=chat),
        provider_name="deepseek",
        model_name=_MODEL,
    )
    return GatewayBoundModelFactory(ctx=_ctx(), gateway=gateway)(_MODEL)


@pytest.mark.security
def test_patrol_tool_schemas_survive_the_whole_chain_to_the_provider() -> None:
    """🚨 실 조립에서 도구 **스키마**가 provider까지 온전히 도착한다.

    F-11 당시 여기 도착한 것은 `['draft', 'retrieve_...']` 같은 **이름 목록**이었고,
    그래서 모델은 도구 호출을 만들 수 없었다.
    """
    chat = _StubChat()
    container = build_container()
    agent = build_patrol_agent(container, model=_real_chain(chat))

    agent.invoke(
        {"messages": [{"role": "user", "content": "매장 상태를 점검해라"}]},
        {"recursion_limit": 25},
    )

    assert chat.bound_schemas, (
        "provider까지 도구가 도달하지 않았다 — 체인 어딘가가 끊겼다(F-11 회귀)"
    )
    names = {s["function"]["name"] for s in chat.bound_schemas}
    expected = {t.name for t in patrol_tools(container)}
    assert expected <= names, f"누락된 도구: {expected - names}"

    # 🔑 이름이 아니라 **호출 가능한 스키마**여야 한다.
    for schema in chat.bound_schemas:
        assert "parameters" in schema["function"], (
            f"스키마에 parameters가 없다 — 모델이 인자를 채울 수 없다: {schema}"
        )


@pytest.mark.security
def test_the_gateway_stays_on_the_path_when_tools_are_bound() -> None:
    """🔒 도구 바인딩이 게이트웨이 우회로를 만들지 않는다.

    provider까지 도달했다는 것은 게이트웨이의 정책·예산·redaction을 **통과했다**는 뜻이다.
    정책을 막으면 provider가 한 번도 안 불려야 한다 — 그것이 우회 없음의 증거다.
    """
    chat = _StubChat()
    blocked_gateway = StaticModelGateway(
        provider=make_deepseek_provider(api_key="k", client=chat),
        provider_name="not-in-allowlist",  # 🔒 정책 밖
        model_name=_MODEL,
    )
    model = GatewayBoundModelFactory(ctx=_ctx(), gateway=blocked_gateway)(_MODEL)
    agent = build_patrol_agent(build_container(), model=model)

    # ⚠️ 예외 **종류와 사유**를 고정한다. `pytest.raises(Exception)`으로 두면 조립 실패나
    #    엉뚱한 오류도 통과시켜, 정작 "게이트웨이가 막았다"를 증명하지 못한다
    #    (이번 Phase에서 같은 함정에 두 번 걸렸다 — M14·M17/M18).
    with pytest.raises(ModelCallBlocked, match="provider not-in-allowlist not allowed"):
        agent.invoke(
            {"messages": [{"role": "user", "content": "점검"}]},
            {"recursion_limit": 25},
        )

    assert chat.bound_schemas is None, (
        "차단된 호출인데 provider가 도구를 바인딩했다 — 게이트웨이 우회로가 생겼다"
    )
