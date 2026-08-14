"""Searcher subagent.

설계서 §5: 내부에 답이 없거나 낡았을 때만 외부를 탐색한다. 탐색은 컨텍스트를 크게
먹으므로 subagent로 격리하고, 세 가지를 두른다 —

1. **미들웨어**(마스킹·예산·출처등급): 식별정보 유출·비용 폭발·약한 출처를 코드로 막는다.
   무엇이 반드시 일어나야 하는지는 프롬프트가 아니라 미들웨어가 정한다.
2. **permissions**: `/shared/` 캐시만 쓸 수 있다. 원장·매장 데이터는 못 쓴다.
3. **response_format**: 확인됨/미확인 + 근거. 억지로 확인됨을 만들지 않는다.

미들웨어는 조립 방식(민감 용어·상한 값)이 composition root의 몫이므로 인자로 받는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

from deepagents import SubAgent
from langchain.agents.middleware import AgentMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool

from src.infrastructure.agents.persistence.backend import searcher_permissions
from src.infrastructure.agents.schemas import SEARCH_RESULT_SCHEMA
from src.infrastructure.agents.subagent_authority import seal_subagent

SEARCHER_NAME: Final = "searcher"

SEARCHER_DESCRIPTION: Final = (
    "내부에 답이 없거나 낡았을 때만 외부를 탐색한다. 상한에 닿으면 미확인을 반환한다."
)

SEARCHER_PROMPT: Final = """\
당신은 내부에 답이 없을 때만 외부를 탐색하는 검색자입니다.

## 하는 일

주어진 검색 툴로 웹을 찾아, 신뢰할 만한 출처로 뒷받침되는 사실만 근거로 정리합니다.
찾지 못했거나 약한 출처(언론·블로그·커뮤니티)뿐이면 **미확인**으로 답합니다.

## 하지 말 것

- 검색어에 매장 식별정보(상호·상세주소·사업자번호)를 넣지 마십시오. 마스킹에 걸립니다.
- 상한(호출 수·토큰)에 닿으면 미확인이 돌아옵니다. 억지로 반복하지 마십시오.
- 근거 없이 확인됨으로 올리지 마십시오. 근거 하나는 source_uri·anchor·quote를 모두 갖춥니다.

## 캐시

이미 찾은 것은 `/shared/`에 남습니다. 같은 질문은 다시 검색하지 말고 캐시를 쓰십시오.
"""


def build_searcher(
    *,
    model: str | BaseChatModel,
    tools: Sequence[BaseTool],
    middleware: Sequence[AgentMiddleware[Any, Any]],
) -> SubAgent:
    """Searcher subagent 사양.

    Args:
        model: searcher 슬롯 모델.
        tools: 노출할 툴(검색·캐시). 여기 넣은 것이 Searcher가 할 수 있는 전부다.
        middleware: 마스킹·예산·출처등급·요약. 값(민감 용어·상한)은 composition root가 정한다.
    """
    # 봉인은 조립 지점에서 한다 — 호출자가 기억해야 하는 규칙은 언젠가 잊힌다.
    return seal_subagent(
        {
            "name": SEARCHER_NAME,
            "description": SEARCHER_DESCRIPTION,
            "system_prompt": SEARCHER_PROMPT,
            "tools": list(tools),
            "middleware": list(middleware),
            "permissions": searcher_permissions(),
            "response_format": SEARCH_RESULT_SCHEMA,
            "model": model,
        }
    )  # type: ignore[return-value]
