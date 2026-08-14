"""외부 검색 툴 — `web_search`.

Tavily의 네이티브 툴 이름은 `tavily_search`라서 그대로 쓰면 마스킹·예산·출처등급
미들웨어(모두 `web_search`로 매칭)를 우회한다. 그래서 `SearchPort`를 감싼 `web_search`
툴로 노출한다. 이름·인자를 여기 한 곳에 고정해 미들웨어와 어긋나지 않게 한다.

툴은 결과를 `{"results":[{"url","title","content"}]}` JSON으로 낸다 —
`SourceTierMiddleware`가 이 형태에서 url을 읽어 출처 등급을 매긴다.
"""

from __future__ import annotations

import json
from typing import Any, Final

from langchain_core.tools import BaseTool, StructuredTool

from src.domain.agents.interfaces.search import SearchPort

SEARCH_TOOL: Final = "web_search"
"""외부 웹 검색 툴 이름. 마스킹·예산 미들웨어가 이 이름으로 대상을 고른다."""

SEARCH_QUERY_ARG: Final = "query"
"""검색어 인자 이름. 마스킹이 이 인자를 읽어 식별정보를 검사한다."""

_DESCRIPTION = """\
내부에 답이 없거나 낡았을 때만 외부를 검색합니다.

검색어에 매장 식별정보(상호·상세주소·사업자번호)를 넣지 마십시오 — 마스킹에 걸려
차단됩니다. 일반화된 질의를 쓰십시오. 신뢰할 만한 출처(정부·법령·공공기관)가 없으면
결과가 미확인으로 돌아옵니다. 상한에 닿아도 미확인이 돌아오니 억지로 반복하지 마십시오.
"""


def build_web_search_tool(searcher: SearchPort, *, max_results: int = 5) -> BaseTool:
    """`SearchPort`를 `web_search` 툴로 감싼다. 결과를 미들웨어가 아는 JSON으로 낸다."""

    def web_search(query: str) -> str:
        hits = searcher.search(query, max_results=max_results)
        payload: dict[str, Any] = {
            "results": [
                {"url": hit.url, "title": hit.title, "content": hit.content} for hit in hits
            ]
        }
        return json.dumps(payload, ensure_ascii=False)

    return StructuredTool.from_function(
        func=web_search,
        name=SEARCH_TOOL,
        description=_DESCRIPTION,
    )
