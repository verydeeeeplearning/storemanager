"""실 provider가 도구 호출을 **만들어내는가** — 접합부의 상류 (PLAN_46 Phase 3B).

**왜 새 파일인가.** `ModelResult.tool_calls` 채널의 하류는 이미 13건이 검증한다
(`test_model_seam.py`·`test_model_tool_calls.py`). 그런데 그 테스트들은 `ModelToolCall`을
**직접 만들어** 게이트웨이에 넣는다. 즉 "채널이 흐르면 무슨 일이 벌어지나"는 알지만
**"채널이 흐르기는 하는가"** 는 아무도 묻지 않았다.

실측 결과 흐르지 않았다 — `grep "ModelToolCall(" src/` = **0건**. production 코드 중
이 채널을 채우는 것이 하나도 없었고, 그래서 실 DeepSeek 경로에서 툴이 한 번도
발화하지 않았다(F-11). fake를 만드는 손이 곧 검증되지 않은 가정이었다.

여기서 고정하는 것:

1. 도구 스키마가 provider까지 **온전히** 도착한다 (이름이 아니라 스키마)
2. provider가 `bind_tools`로 그것을 모델에 건다
3. 모델이 낸 도구 호출이 **3-튜플**로 게이트웨이에 돌아온다
4. 도구가 없으면 기존 2-튜플 경로 그대로다 (ReAct 아닌 호출을 강제하지 않는다)
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.model.deepseek_provider import make_deepseek_provider

_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "retrieve_store_profile",
        "description": "매장 프로필을 조회한다.",
        "parameters": {
            "type": "object",
            "properties": {"store_id": {"type": "string"}},
            "required": ["store_id"],
        },
    },
}


class _Bound:
    """`bind_tools`가 돌려주는 바인딩된 client."""

    def __init__(self, parent: _Client, tools: Any) -> None:
        self.parent = parent
        self.tools = tools

    def invoke(self, messages: Any, **kwargs: Any) -> object:
        self.parent.invoked_bound = True
        return self.parent.invoke(messages, **kwargs)


class _Client:
    def __init__(self, response: object | None = None) -> None:
        self.calls: list[tuple[Any, dict[str, Any]]] = []
        self.bound_with: Any = None
        self.invoked_bound = False
        self.response = response or SimpleNamespace(
            content="",
            tool_calls=[
                {
                    "name": "retrieve_store_profile",
                    "args": {"store_id": "store-1"},
                    "id": "call-1",
                }
            ],
            usage_metadata={"input_tokens": 40, "output_tokens": 6},
        )

    def bind_tools(self, tools: Any, **kwargs: Any) -> _Bound:
        self.bound_with = tools
        return _Bound(self, tools)

    def invoke(self, messages: Any, **kwargs: Any) -> object:
        self.calls.append((messages, kwargs))
        return self.response


def _payload(**extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"messages": [{"role": "user", "content": "매장 상태를 봐"}]}
    base.update(extra)
    return base


def test_tool_schemas_reach_the_model_intact() -> None:
    """🚨 스키마가 **온전히** 도착한다 — 이름만 가면 모델은 도구 호출을 만들 수 없다.

    F-11의 본체가 정확히 여기였다. `_messages_payload`가 `[t.name for t in tools]`로
    이름만 실었고, provider는 그 키를 읽지도 않았다.
    """
    client = _Client()
    provider = make_deepseek_provider(api_key="k", client=client)

    provider(_payload(tools=[_TOOL_SCHEMA]))

    assert client.bound_with == [_TOOL_SCHEMA], (
        "provider가 도구 스키마를 모델에 걸지 않았다 — 이름만 전달되면 "
        "모델이 도구 호출을 만들 근거가 없다(F-11)"
    )
    assert client.invoked_bound, "바인딩된 client가 아니라 맨 client로 호출했다"


def test_the_models_tool_calls_come_back_as_a_three_tuple() -> None:
    """🚨 모델이 낸 도구 호출이 게이트웨이 채널로 **실제로** 돌아온다.

    2-튜플로 돌려주면 `tool_calls`가 `()`가 되고, ReAct 루프는 "모델이 도구를
    안 부르겠다"로 읽고 수렴하지 못한다.
    """
    provider = make_deepseek_provider(api_key="k", client=_Client())

    result = provider(_payload(tools=[_TOOL_SCHEMA]))

    assert len(result) == 3, f"3-튜플이 아니다: {len(result)}개 — 도구 호출이 버려졌다"
    calls = result[2]
    assert calls == (
        ModelToolCall(
            name="retrieve_store_profile",
            arguments={"store_id": "store-1"},
            call_id="call-1",
        ),
    )


def test_a_call_without_tools_keeps_the_two_tuple_path() -> None:
    """도구가 없으면 기존 경로 그대로 — ReAct가 아닌 호출을 3-튜플로 강제하지 않는다."""
    client = _Client(
        response=SimpleNamespace(
            content="판정 결과",
            tool_calls=[],
            usage_metadata={"input_tokens": 10, "output_tokens": 3},
        )
    )
    provider = make_deepseek_provider(api_key="k", client=client)

    result = provider(_payload())

    assert client.bound_with is None, "도구가 없는데 bind_tools를 불렀다"
    assert len(result) == 2
    assert result[0] == "판정 결과"


def test_an_empty_tool_list_does_not_bind() -> None:
    """빈 목록은 "도구 없음"과 같다 — 빈 바인딩으로 provider를 혼란시키지 않는다."""
    client = _Client()
    provider = make_deepseek_provider(api_key="k", client=client)

    provider(_payload(tools=[]))

    assert client.bound_with is None


def test_malformed_provider_tool_calls_do_not_become_silent_text() -> None:
    """🔒 모델이 계약 밖 형태를 돌려주면 **버리지 않는다**.

    조용히 버리면 에이전트가 "모델이 아무것도 안 했다"로 오해하고 루프를 끝낸다.
    게이트웨이 `_validated_tool_calls`가 차단할 수 있도록 **형태를 그대로 올린다**.
    """
    client = _Client(
        response=SimpleNamespace(
            content="",
            tool_calls=[{"name": "", "args": {}, "id": "c1"}],  # 이름이 빈 계약 위반
            usage_metadata={"input_tokens": 10, "output_tokens": 1},
        )
    )
    provider = make_deepseek_provider(api_key="k", client=client)

    result = provider(_payload(tools=[_TOOL_SCHEMA]))

    assert len(result) == 3
    assert result[2] and result[2][0].name == "", (
        "provider가 계약 위반 호출을 조용히 걸러냈다 — 검증은 게이트웨이의 몫이고 "
        "여기서 버리면 차단이 아니라 무음 손실이 된다"
    )
