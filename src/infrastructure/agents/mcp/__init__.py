"""MCP 서버 어댑터.

조회·집행 툴을 MCP 서버로 노출한다. 에이전트는 `MultiServerMCPClient`로 이 툴을
로드해 `create_deep_agent(tools=...)`에 넣는다(ToolNode 대신 MCP가 통합 도구 노드).

미들웨어(TenantScope/ReviewGate/Guardrail)는 **에이전트 측** `wrap_tool_call`에서
감싸므로, 툴이 MCP 프로세스 뒤에 있어도 스코프·게이트 보장은 유지된다(spike 실측).
서버와 에이전트는 **공유 Postgres**로 상태를 나눈다 — 그래서 6A는 7A(Postgres) 뒤다.
"""
