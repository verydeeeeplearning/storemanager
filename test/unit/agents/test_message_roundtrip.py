"""게이트웨이 payload가 **도구 대화를 잃어버린다** (PLAN_46 F-13, 2026-08-15 실측).

## 어떻게 찾았나

프로덕션 조립으로 analyst live 테스트를 다시 쓰다가 실 DeepSeek 호출에서 터졌다:

    KeyError: 'tool_call_id'
    langchain_core/messages/tool.py:130 → tool_call_id = values["tool_call_id"]

체인은 이렇다:

1. 에이전트가 툴을 부르고 히스토리에 `ToolMessage(tool_call_id="call_00_…")`가 쌓인다
2. `_messages_payload`가 **모든** 메시지를 `{"role","content"}`로 납작하게 만든다
   → `tool_call_id`도, AIMessage의 `tool_calls`도 **사라진다**
3. `deepseek_provider._to_messages`가 그 dict를 `ChatDeepSeek.invoke()`에 넘긴다
4. LangChain이 `role="tool"` dict를 `ToolMessage(content=…, **kwargs)`로 되돌리려는데
   `tool_call_id`가 없다 → KeyError

## 왜 지금까지 안 잡혔나

C2(`test_gateway_tool_calls_live.py`)는 **한 턴**만 검증한다 — 사용자 메시지를 보내고
`tool_calls`가 돌아오는 것까지다. ToolMessage를 **되돌려 보내는** 두 번째 턴이 없다.
그래서 "툴이 발화한다"는 참인 채로 "루프가 돈다"는 거짓일 수 있었다.

즉 F-11(툴이 발화하지 않는다)을 고쳤더니 그 **다음** 칸이 비어 있었다.

## 왜 단순히 필드를 추가하면 안 되나

`tool_call_id`는 provider가 만든 불투명 id라 PII가 없다 — 그냥 실으면 된다.
그러나 AIMessage의 `tool_calls`는 **인자(args)** 를 싣고, 인자는 런타임 데이터다.
Phase 3B가 `tool_schemas`를 별도 필드로 뺄 때 명시한 규칙이 여기 걸린다:

    🔒 여기 실리는 값은 **코드에서 파생된 것뿐**이다(도구 정의·도메인 스키마).
       런타임 데이터가 들어오면 PII 스캐너(= `messages`만 본다)를 우회하는 구멍이 된다.

그러므로 `tool_calls`를 그냥 실으면 **인자가 스캔을 우회한다.** 스캐너와 redaction이
인자까지 보도록 넓히는 것이 함께 가야 한다 — 그건 보안 경계 변경이라 별도 Phase다.

지금 상태는 **fail-closed**다(크래시). 조용히 새는 것보다 낫다 — 그래서 급히 때우지 않는다.
"""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from src.infrastructure.agents.model_seam import _messages_payload

_CALL_ID = "call_00_MYxqqE95U8JBZv5ikfpz3629"


def _tool_conversation() -> list[object]:
    """모델이 툴을 부르고 결과가 돌아온 상태 — 실 실행에서 실제로 만들어지는 히스토리."""
    return [
        HumanMessage(content="매장 기준집합을 조회하고 판정 후보를 만드세요."),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "read_criteria",
                    "args": {"store_id": "store-001"},
                    "id": _CALL_ID,
                    "type": "tool_call",
                }
            ],
        ),
        ToolMessage(content="기준집합 3건", tool_call_id=_CALL_ID),
    ]


def test_the_payload_shape_stays_scannable() -> None:
    """상시 GREEN — 스캐너 계약(`{"role","content"}`)은 지금도 지켜진다."""
    payload = _messages_payload(_tool_conversation(), [])
    assert [m["role"] for m in payload["messages"]] == ["user", "assistant", "tool"]
    assert all("content" in m for m in payload["messages"])


def test_a_tool_result_keeps_the_call_it_answers() -> None:
    """🚨 `tool_call_id`가 사라지면 provider가 메시지를 되돌리지 못한다(KeyError)."""
    payload = _messages_payload(_tool_conversation(), [])
    tool_message = payload["messages"][2]
    assert tool_message.get("tool_call_id") == _CALL_ID, (
        "ToolMessage가 어떤 호출에 대한 답인지 잃었습니다 — "
        "`ChatDeepSeek.invoke()`가 dict를 ToolMessage로 되돌릴 때 KeyError로 죽습니다."
    )


def test_an_assistant_turn_keeps_the_calls_it_made() -> None:
    """🚨 요청이 사라지면 결과만 남는다 — 대화가 성립하지 않는다.

    ⚠️ 이 필드를 채울 때 **인자가 PII 스캔을 지나야** 한다. 그냥 실으면
    `messages`만 보는 스캐너를 args가 우회한다(Phase 3B가 명시한 규칙).
    """
    payload = _messages_payload(_tool_conversation(), [])
    assistant = payload["messages"][1]
    calls = assistant.get("tool_calls") or ()
    assert calls, "도구 호출 기록이 사라졌습니다 — 결과만 있고 요청이 없는 대화가 됩니다"
    assert calls[0]["id"] == _CALL_ID
