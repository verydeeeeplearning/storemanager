"""실 DeepSeek가 **도구 호출을 만드는가** — C2 게이트 (PLAN_46 Phase 3B 검증).

    STORE_OS_LIVE_TESTS=1 uv run pytest test/e2e/agents/test_gateway_tool_calls_live.py

## 왜 이 파일이 따로 필요한가

기존 live 테스트 3종은 이 질문에 답하지 못한다:

| 파일 | 무엇을 재나 | C2를 재나 |
|---|---|---|
| `test_grounding_live.py` | review 슬롯 단발 판정 | ✗ 도구 없음 |
| `test_analyst_structured_output_live.py` | 도너 경로(raw 모델 문자열) | ✗ 게이트웨이 우회 |
| `test_tavily_searcher.py` | Tavily 검색 어댑터 | ✗ 모델 경로가 아니다 |

F-11은 **게이트웨이 경로**의 결함이었다 — `ModelRequest.tool_schemas`가 payload로
합류하지 않아 `bind_tools`가 호출되지 않았고, 모델은 도구의 존재를 몰랐다. Phase 3B가
그것을 고쳤다. 그런데 **그 수정이 실 provider에서 동작하는지 재는 테스트가 없었다.**
"채널은 열렸다"까지가 fake로 검증된 전부였다 — 이 세션 내내 지켜온 **착지 ≠ 활성화**다.

## 무엇을 단언하는가

스키마를 걸고 도구가 **필요한** 질문을 던졌을 때 `tool_calls`가 비어 있지 않아야 한다.
비어 있으면 ReAct 루프는 도구 호출을 영원히 기다리다 recursion limit으로 죽는다(F-11).

⚠️ 이것은 확률적 시스템이다. 모델이 도구를 안 부를 수도 있다 — 그래서 도구 없이는
답할 수 없는 질문(실시간 재고 조회)을 쓴다. 그래도 실패하면 그 자체가 정보다:
**DeepSeek로는 ReAct가 성립하지 않는다**는 뜻이고, 그때는 모델 선택을 다시 봐야 한다.
"""

from __future__ import annotations

import os

import pytest
from src.infrastructure.model.deepseek_provider import make_deepseek_provider

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not os.environ.get("DEEPSEEK_API_KEY"),
        reason="DEEPSEEK_API_KEY가 없습니다",
    ),
]

_STOCK_TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_inventory",
        "description": "매장의 특정 품목 현재 재고 수량을 조회한다. 실시간 값이라 추측할 수 없다.",
        "parameters": {
            "type": "object",
            "properties": {
                "item_name": {"type": "string", "description": "품목명"},
            },
            "required": ["item_name"],
        },
    },
}


def _provider():
    return make_deepseek_provider(api_key=os.environ["DEEPSEEK_API_KEY"], timeout_s=60.0)


class TestToolCallsActuallyCrossTheChannel:
    def test_the_model_asks_for_the_tool_it_needs(self) -> None:
        """🔒 C2 — 스키마를 걸면 실 모델이 `tool_calls`를 돌려준다."""
        result = _provider()(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": "우리 매장 아메리카노 원두 재고가 지금 몇 개야?",
                    }
                ],
                "tools": [_STOCK_TOOL],
            }
        )
        assert len(result) == 3, "도구를 건 호출은 3-튜플(text, usage, tool_calls)이어야 한다"
        _text, _usage, tool_calls = result
        assert tool_calls, (
            "실 DeepSeek가 도구 호출을 만들지 않았습니다 — ReAct 루프는 도구 호출을 "
            "영원히 기다리다 recursion limit으로 죽습니다(F-11). "
            "Phase 3B의 `bind_tools` 배선이 실 provider에서 동작하지 않는다는 뜻입니다."
        )
        assert tool_calls[0].name == "lookup_inventory"
        assert "item_name" in tool_calls[0].arguments

    def test_a_call_without_schemas_stays_a_two_tuple(self) -> None:
        """도구를 걸지 않은 경로는 계약이 그대로다 — 단발 판정을 3-튜플로 강제하지 않는다."""
        result = _provider()(
            {"messages": [{"role": "user", "content": "1 더하기 1은? 숫자만 답하세요."}]}
        )
        assert len(result) == 2
