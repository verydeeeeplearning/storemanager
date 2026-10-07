"""Analyst의 구조화 출력을 **프로덕션 조립으로** 검증한다 (PLAN_46 F-12 재작성).

    STORE_OS_LIVE_TESTS=1 uv run pytest test/e2e/agents/test_analyst_structured_output_live.py

## 왜 다시 썼나 (2026-08-15)

이전 판은 이렇게 조립했다:

    create_deep_agent(model=container.settings.analyst_model, ...)   # ← 모델 **문자열**

그리고 300초를 넘겨도 수렴하지 않았다. 그것을 F-12("DeepSeek가 response_format을
지원하지 않는다")의 증거로 읽었는데, **틀린 읽기였다.** 이 조립은 프로덕션이
절대 만들지 않는 객체를 만든다:

| 조립 | 모델 객체 | instance `.profile` | `AutoStrategy` 입력 |
|---|---|---|---|
| 이전 테스트 | raw `ChatDeepSeek` | **dict** | 채워진 프로필 |
| **프로덕션** | `GatewayBoundModel` | **None** | 빈 프로필 → `ToolStrategy` |

프로덕션은 `build_agent_subagents` → `build_analyst(model=GatewayBoundModel)`이다.
게이트웨이 wrapper의 `.profile`은 `None`이라 `AutoStrategy`가 `ToolStrategy`로 떨어지고,
그 경로는 C2에서 실 DeepSeek로 동작이 확인됐다(`test_gateway_tool_calls_live.py`).

즉 이전 테스트는 **모델의 능력이 아니라 자기 조립의 성질**을 재고 있었다.
이 세션에서 반복해 만난 형태다 — *접합부는 양쪽에서 검증한다. 손조립 전에
기존 빌더를 찾는다.* 그래서 여기서는 게이트웨이와 `build_analyst`를 **둘 다** 쓴다.

## 다시 쓰고 나서 실제로 무엇이 나왔나

프로덕션 조립으로 돌리자 게이트웨이 관문을 순서대로 지나갔다 —
`model … not allowed` → `identity model not allowed` → **그리고 실제 루프에 도달했다.**
관문에서 막힌 것들은 정책을 선언해 통과시켰다(게이트 약화가 아니라 선언).

거기서 진짜 결함이 나왔다: `KeyError: 'tool_call_id'` (**F-13**).
`_messages_payload`가 메시지를 `{"role","content"}`로 납작하게 만들며 `tool_call_id`와
`tool_calls`를 버려서, 툴을 부른 뒤 **두 번째 모델 호출**이 죽는다.
→ `test/unit/agents/test_message_roundtrip.py`가 API 없이 재현한다. PLAN_46 Phase 9 소유.

**F-13을 먼저 고쳤다**(같은 세션). `_messages_payload`와 `_to_messages` 양쪽이 도구
필드를 보존하고, 게이트웨이 스캐너가 도구 인자를 보도록 넓혔다.
그 위에서 이 테스트가 F-12를 묻는다 — 이제야 **답할 수 있는 질문**이 됐다.

## 실측 결과 (2026-08-15) — "풀렸다"가 아니라 "대체로 된다"

| recursion_limit | 결과 |
|---|---|
| 12 | 상한 초과 실패 — 조회 툴 5개를 한 턴에 부르니 빠듯했다(결함 신호 아님) |
| 30 | **5 pass / 1 fail** — 구조화 출력이 나오지만 **항상은 아니다** |

이전 판의 300초 초과는 F-13이었다. 다만 F-12가 완전히 사라진 것은 아니다 —
`ToolStrategy` + DeepSeek 조합이 **간헐적으로** 구조화 출력에 도달하지 못한다.
그래서 이 파일은 차단 게이트가 아니라 `capability`(능력 측정)다.
"""

from __future__ import annotations

import os
from dataclasses import replace
from typing import Any

import pytest
from langgraph.store.memory import InMemoryStore
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.mappers import parse_candidate_args
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory
from src.infrastructure.agents.subagents.analyst import build_analyst
from src.infrastructure.composition import build_model_gateway

from test.builders import make_policy, make_run_context

pytestmark = [
    pytest.mark.live,
    # `capability` = 능력 측정(비차단). 확률적 시스템이라 **불변식이 아니다** —
    # 실측 5 pass / 1 fail(recursion_limit=30). 한 번 실패를 결함으로 읽지 않고,
    # 비율이 떨어지는 것을 신호로 읽는다. 차단 게이트로 쓰면 CI가 무작위로 빨개진다.
    pytest.mark.capability,
    pytest.mark.skipif(
        not os.environ.get("DEEPSEEK_API_KEY"),
        reason="DEEPSEEK_API_KEY가 없습니다",
    ),
]


def _production_model() -> Any:
    """프로덕션과 **같은 경로**로 모델을 만든다 — 게이트웨이 뒤의 wrapper.

    🔒 `provider_allowlist`·`allowed_models`는 frozen 보안 게이트다. 여기서 값을 채우는 것은
    게이트를 **약화**하는 것이 아니라 이 run이 무엇을 쓰는지 **선언**하는 것이다.
    기본값(`provider=openai`, `models=("claude",)`)을 그대로 두면 게이트웨이가 정당하게
    차단한다 — 실제로 처음 실행에서 `model deepseek-chat not allowed`로 막혔고,
    그것이 게이트가 살아 있다는 증거다.
    """
    model_string = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
    # 신원의 model_name도 정책 허용목록에 있어야 한다(게이트웨이가 둘 다 본다 — 실측).
    ctx = make_run_context(provider_allowlist=("deepseek",), model_name=model_string)
    ctx = replace(
        ctx,
        policy=make_policy(provider_allowlist=("deepseek",), allowed_models=(model_string,)),
    )
    return GatewayBoundModelFactory(ctx=ctx, gateway=build_model_gateway())(model_string)


def test_the_production_analyst_assembly_honours_the_judgment_schema() -> None:
    """🔒 F-12 — 프로덕션 조립(`build_analyst` + 게이트웨이 모델)에서 스키마가 지켜진다.

    ⚠️ **F-13이 먼저다.** 지금 돌리면 두 번째 모델 호출에서 `KeyError: tool_call_id`로
    죽으므로 구조화 출력이 나올 기회가 없다 — 이 테스트가 실패해도 그것은 F-12의
    증거가 **아니다**. Phase 9가 왕복을 고친 뒤 마커를 제거한다.
    """
    from deepagents import create_deep_agent

    container = build_container(store=InMemoryStore())
    spec = build_analyst(model=_production_model(), tools=list(container.retrieval_tools))

    # subagent 사양을 그대로 단일 에이전트로 세운다 — task 위임을 거치지 않아
    # 실패 지점이 "이 사양이 수렴하는가"로 좁혀진다. 사양 자체는 프로덕션 것이다.
    agent = create_deep_agent(
        model=spec["model"],
        tools=list(spec["tools"]),
        system_prompt=spec["system_prompt"],
        response_format=spec["response_format"],
        backend=container.backend,
        permissions=container.permissions,
        context_schema=StoreOsContext,
        store=container.store,
    )

    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": "매장 기준집합을 조회하고 판정 후보를 만드세요. "
                    "근거를 못 찾으면 evidence를 빈 배열로 두세요.",
                }
            ]
        },
        context=StoreOsContext(store_id=StoreId("store-001")),
        # 상한 근거: 조회 툴이 5개고 모델이 한 턴에 여러 개를 동시에 부른다(실측).
        # 한 라운드 = 모델 턴 + 툴 실행들 + 미들웨어 노드들. 12는 실제로 빠듯해서
        # **같은 코드로 통과/실패가 갈렸다** — 결함 신호가 아니라 한계값 문제였다.
        # 30이면 여유 라운드가 있고, 그래도 안 끝나면 그것은 진짜 비수렴이다.
        # ⚠️ 확률적 시스템이라 이 테스트는 완전히 결정론일 수 없다. **반복** 실패가 신호다.
        config={"recursion_limit": 30},
    )

    structured = result.get("structured_response")
    assert structured is not None, (
        "프로덕션 조립에서도 structured_response가 없습니다 — F-12가 살아 있다는 뜻입니다. "
        "게이트웨이 경로(ToolStrategy)는 C2에서 동작이 확인됐으므로, "
        "이 실패는 스키마·프롬프트·수렴 쪽을 봐야 합니다."
    )
    # 후보 한 건씩 매퍼(운영 경로 `parse_candidate_args`)를 통과하면 계약이 지켜진 것이다.
    candidates = structured["candidates"]
    assert isinstance(candidates, list), f"candidates는 배열이어야 합니다: {candidates!r}"
    for candidate in candidates:
        parse_candidate_args(candidate)


def test_the_analyst_spec_carries_the_gateway_model_not_a_raw_string() -> None:
    """🔒 조립이 다시 갈라지지 않게 고정한다 — 문자열이면 게이트웨이를 우회한 것이다.

    이 테스트가 없으면 누군가 편의상 `model="deepseek-chat"`으로 되돌려도 조용히 지나간다.
    그러면 예산·인가·감사가 전부 빠진 경로로 모델이 호출된다.
    """
    from src.infrastructure.agents.model_seam import GatewayBoundModel

    container = build_container(store=InMemoryStore())
    spec = build_analyst(model=_production_model(), tools=list(container.retrieval_tools))
    assert isinstance(spec["model"], GatewayBoundModel), (
        f"analyst 사양의 모델이 {type(spec['model']).__name__}입니다 — "
        "게이트웨이 뒤가 아니면 예산·인가·감사를 지나지 않습니다."
    )
    assert spec["model"].profile is None, (
        "게이트웨이 모델의 profile이 채워졌습니다 — `AutoStrategy`가 ToolStrategy가 아닌 "
        "다른 전략을 고를 수 있고, 그 경로는 검증되지 않았습니다(F-12)."
    )
