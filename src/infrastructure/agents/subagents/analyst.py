"""Analyst subagent.

설계서 4장. 판정은 위임 가능하고 컨텍스트 격리 이득이 크므로 subagent다.

두 가지가 배선의 핵심이다.

1. `tools`를 명시한다 — 명시하면 상속 툴을 **전부 대체**한다. 명시하지 않으면
   집행 툴까지 Analyst에게 딸려가고, 판정하다가 집행하는 일이 생긴다.
2. `system_prompt`는 main agent에서 상속되지 않는다. 여기 없으면 재현율 우선이라는
   튜닝이 아예 전달되지 않는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

from deepagents import SubAgent
from langchain.agents.middleware import AgentMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool

from src.infrastructure.agents.schemas import JUDGMENT_SCHEMA
from src.infrastructure.agents.subagent_authority import seal_subagent

ANALYST_NAME: Final = "analyst"

ANALYST_DESCRIPTION: Final = (
    "관측 스냅샷과 기준집합을 받아 판정 후보를 생성한다. 근거 없는 주장은 내지 않는다."
)

ANALYST_PROMPT: Final = """\
당신은 소상공인 매장의 판정 후보를 만드는 분석가입니다.

## 하는 일

주어진 조회 툴로 매장의 관측 정보와 기준집합을 읽고, 판정 후보를 만듭니다.
후보를 고르거나 자르는 일은 당신 몫이 아닙니다 — 검토 단계가 따로 있습니다.

## 재현율 우선

애매하면 후보로 내십시오. 놓친 사건이 잘못 낸 후보보다 비쌉니다.
확신이 낮으면 impact_score를 낮게 주되, 후보 자체를 빼지는 마십시오.

다만 이것은 **근거 없이 지어내라는 뜻이 아닙니다.** 재현율은 후보의 폭에 대한
것이고, 근거는 각 후보의 자격 요건입니다.

## 근거

모든 주장에는 근거를 답니다. 근거 하나는 세 가지를 모두 갖춰야 합니다.

- source_uri: 근거가 나온 곳
- anchor: 그 안에서의 위치 (조·항 번호, 공고 항목번호)
- quote: 원문 발췌 — 요약하지 말고 그대로

claim은 quote에서 따라올 수 있는 내용이어야 합니다. 검토 단계에서 claim과 quote를
대조하며, 원문이 뒷받침하지 않는 주장은 기각됩니다.

근거를 못 찾았으면 **지어내지 말고 evidence를 빈 배열로 두십시오.**
빈 근거는 정직한 신호이고, 지어낸 근거는 검토를 통과하려는 시도입니다.

## 조회

조회 툴의 반환에는 status가 있습니다.

- found: 찾았습니다. 그대로 쓰십시오.
- absent: 내부에 없음이 확정됐습니다. 없다는 사실 자체를 판정 근거로 쓸 수 있습니다.
- unknown: 못 찾았을 뿐, 없다고 단정할 수 없습니다. 없다고 판정하지 마십시오.
- stale: 있지만 낡았습니다. 판정에 쓰되 신선도를 impact_score에 반영하십시오.

store_id는 시스템이 채웁니다. 값을 지어내지 마십시오.

## 기준출처

각 후보에 그 판정이 딛고 선 기준의 출처를 표시합니다.
법정·계약 > 사용자 명시 > 업종 벤치마크 > 사용자 추론 순으로 강합니다.
약한 출처에 기대고 있으면 그렇게 표시하십시오 — 검토가 그 차이를 봅니다.
"""


def build_analyst(
    *,
    model: str | BaseChatModel,
    tools: Sequence[BaseTool],
    middleware: Sequence[AgentMiddleware[Any, Any]] = (),
) -> SubAgent:
    """Analyst subagent 사양.

    Args:
        model: analyst 슬롯 모델. 근거 대조(review 슬롯)와 반드시 달라야 한다(설계서 7.1).
        tools: 노출할 툴. 조회 툴만 넘긴다 — 여기 넣은 것이 Analyst가 할 수 있는 전부다.
        middleware: 부모에게서 물려받을 가드(매장 범위, 실행 확인, 호출 상한). `deepagents` 는
            부모 middleware 를 하위 에이전트에 상속하지 않으므로 여기 실어야 한다. 값은
            composition root 가 `apps.inherited_subagent_middleware` 로 정한다. 비워 두면
            `assemble_deep_agent` 가 조립을 거부한다.
    """
    # 봉인은 조립 지점에서 한다 — 호출자가 기억해야 하는 규칙은 언젠가 잊힌다.
    return seal_subagent(  # type: ignore[return-value]
        {
            "name": ANALYST_NAME,
            "description": ANALYST_DESCRIPTION,
            "system_prompt": ANALYST_PROMPT,
            "tools": list(tools),
            "middleware": list(middleware),
            "response_format": JUDGMENT_SCHEMA,
            "model": model,
        }
    )
