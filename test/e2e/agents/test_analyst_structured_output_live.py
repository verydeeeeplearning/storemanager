"""DeepSeek 구조화 출력 실호출 검증. 기본적으로 실행되지 않는다.

계획서 위험 항목: "DeepSeek 모델이 response_format(structured output) 미지원".
이 위험은 **아직 해소되지 않았다** — 자격증명이 없어 실호출을 못 했다.

`.env`에 DEEPSEEK_API_KEY와 모델 문자열이 들어오면 이렇게 돌린다:

    uv run pytest -m live tests/e2e

여기서 실패하면 폴백은 tool-calling 기반 스키마 강제다(`ToolStrategy`).
Analyst의 `response_format`만 바꾸면 되고 도메인·매퍼는 그대로 쓴다 —
스키마가 도메인에서 파생되므로 표현 방식이 바뀌어도 계약은 같다.
"""

import os

import pytest
from deepagents import create_deep_agent
from langgraph.store.memory import InMemoryStore
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.mappers import parse_judgment_response
from src.infrastructure.agents.subagents.analyst import ANALYST_PROMPT

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not os.environ.get("DEEPSEEK_API_KEY"),
        reason="DEEPSEEK_API_KEY가 없습니다",
    ),
]


def test_analyst_model_honours_the_judgment_schema() -> None:
    """Analyst 슬롯 모델이 JUDGMENT_SCHEMA대로 구조화 출력을 내는가."""
    container = build_container(store=InMemoryStore())

    # subagent가 아니라 단일 에이전트로 스키마만 검증한다 — task 위임을 거치지 않아
    # 실패 지점이 모델의 구조화 출력 능력으로 좁혀진다.
    agent = create_deep_agent(
        model=container.settings.analyst_model,
        tools=list(container.retrieval_tools),
        system_prompt=ANALYST_PROMPT,
        response_format=container_judgment_schema(),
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
    )

    structured = result.get("structured_response")
    assert structured is not None, "모델이 structured_response를 내지 않았습니다"

    # 매퍼를 통과하면 계약이 지켜진 것이다.
    parse_judgment_response(structured)


def container_judgment_schema() -> dict[str, object]:
    from src.infrastructure.agents.schemas import JUDGMENT_SCHEMA

    return JUDGMENT_SCHEMA
