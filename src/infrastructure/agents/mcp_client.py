"""MCP 툴 로더 — 따로 배포된 store-os MCP 서버에 HTTP로 붙는다.

    tools = await load_store_os_tools(settings.mcp_endpoint)
    agent = create_deep_agent(tools=tools, ...)

서버는 별도 프로세스/컨테이너로 뜨고(streamable-HTTP, stateless), 에이전트는 **URL만**
안다. 로드된 툴은 일반 LangChain 툴이라 에이전트 측 미들웨어가 그대로 감싼다(spike 실측).
"""

from __future__ import annotations

from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

SERVER_KEY = "store-os"


def store_os_http_config(url: str) -> dict[str, Any]:
    """MultiServerMCPClient용 streamable-HTTP 연결 사양."""
    return {SERVER_KEY: {"transport": "streamable_http", "url": url}}


async def load_store_os_tools(
    url: str,
) -> list[BaseTool]:  # pragma: no cover - HTTP 왕복, live 테스트가 검증
    """MCP 서버(URL)에서 조회 툴을 LangChain 툴로 로드한다."""
    client = MultiServerMCPClient(store_os_http_config(url))
    return await client.get_tools()
