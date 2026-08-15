"""MCP 툴이 실 HTTP를 넘어 테넌트 경계를 지키는가 (PLAN_45 Phase 5.2b).

§2.7에서 제외한 도너 `test_mcp_tools` 3건의 Store OS판이다. 도너 원본은 전 모듈 live에
제외된 `postgres_store`를 쓰므로 그대로 되살릴 수 없었다(Phase 5 부채). 여기서는
**테넌시를 아는 store 위에서** 동등 커버리지를 세우고, 도너에 없던 축을 하나 더 건다:
**크로스테넌트 시도**.

핵심: 도너 툴은 `store_id`를 **인자로** 받는다. MCP 너머에서는 호출자가 그 값을 준다.
그러니 테넌트는 인자가 아니라 **인증된 요청**에서 와야 하고, 그 뒤를 RLS가 받쳐야 한다.
"""

from __future__ import annotations

import anyio
import pytest
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]

_PORT = 8932


def _resolver(header_to_tenant: dict[str, str]):
    """테스트용 인증 — 실제로는 골격 `api.auth`가 담당한다."""

    def resolve(request):
        token = request.headers.get("authorization", "")
        tenant = header_to_tenant.get(token)
        if tenant is None:
            from src.infrastructure.agents.mcp_seam import McpTenantUnresolved

            raise McpTenantUnresolved("unknown MCP caller")
        return GucTenantScope(tenant)

    return resolve


def _build_server(conn_factory, resolve):
    """읽기/쓰기 툴 한 쌍만 노출한다 — 격리 축만 본다."""
    from mcp.server.fastmcp import FastMCP
    from src.infrastructure.agents.mcp_seam import RequestScopedTenantStore, tenant_scoped

    store = RequestScopedTenantStore(conn_factory)

    def remember(store_id: str, text: str) -> dict[str, str]:
        store.put(("store", store_id), "note", {"text": text})
        return {"ok": "1"}

    def recall(store_id: str) -> dict[str, str]:
        item = store.get(("store", store_id), "note")
        return {"text": "" if item is None else item.value["text"]}

    mcp = FastMCP("storeos-test", stateless_http=True)
    mcp.add_tool(tenant_scoped(remember, resolve), name="remember")
    mcp.add_tool(tenant_scoped(recall, resolve), name="recall")
    return mcp


async def _call(port: int, token: str, tool: str, args: dict) -> str:
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async with streamablehttp_client(
        f"http://127.0.0.1:{port}/mcp", headers={"Authorization": token}
    ) as (r, w, _):
        async with ClientSession(r, w) as session:
            await session.initialize()
            result = await session.call_tool(tool, args)
            return result.content[0].text


def _serve(mcp, port: int, body):
    """서버를 **별도 스레드의 자체 루프**에서 띄우고 `body(port)`를 실행한 뒤 내린다.

    서버와 클라이언트를 한 루프에 두면 툴이 이벤트 루프를 막는 순간 응답이 오지 않아
    테스트가 데드락한다 — 실제로 그렇게 멈췄다(2026-08-15). 스레드를 갈라두면 테스트가
    프로덕션 배포(별도 프로세스)와 같은 모양이 되고, 블로킹은 서버 쪽에서만 드러난다.
    """
    import threading
    import time

    import uvicorn

    server = uvicorn.Server(
        uvicorn.Config(mcp.streamable_http_app(), host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started, "MCP 테스트 서버가 뜨지 않았다"
    try:
        return anyio.run(body, port)
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.mark.security
def test_two_tenants_calling_the_same_store_id_do_not_see_each_other(
    seed_tenants, app_conn_factory
):
    """🚨 같은 `store_id` 인자를 줘도 서로의 데이터를 못 본다.

    도너 툴은 `store_id`를 인자로 받으므로 두 테넌트가 **글자 그대로 같은 인자**를 줄 수
    있다. 격리는 그 인자가 아니라 요청 인증 + RLS에서 나온다.
    """
    tokens = {"Bearer a": seed_tenants["tenant_a"], "Bearer b": seed_tenants["tenant_b"]}
    mcp = _build_server(app_conn_factory, _resolver(tokens))

    async def body(port):
        await _call(port, "Bearer a", "remember", {"store_id": "shared-id", "text": "A의 비밀"})
        await _call(port, "Bearer b", "remember", {"store_id": "shared-id", "text": "B의 비밀"})
        return (
            await _call(port, "Bearer a", "recall", {"store_id": "shared-id"}),
            await _call(port, "Bearer b", "recall", {"store_id": "shared-id"}),
        )

    seen_a, seen_b = _serve(mcp, _PORT, body)

    assert "A의 비밀" in seen_a and "B의 비밀" not in seen_a
    assert "B의 비밀" in seen_b and "A의 비밀" not in seen_b


@pytest.mark.security
def test_an_unauthenticated_caller_gets_nothing(seed_tenants, app_conn_factory):
    """🔒 테넌트를 해석하지 못하면 저장소를 열지 않는다 — 기본 테넌트로 떨어지지 않는다."""
    tokens = {"Bearer a": seed_tenants["tenant_a"]}
    mcp = _build_server(app_conn_factory, _resolver(tokens))

    async def body(port):
        await _call(port, "Bearer a", "remember", {"store_id": "s-1", "text": "A의 것"})
        return await _call(port, "Bearer nope", "recall", {"store_id": "s-1"})

    text = _serve(mcp, _PORT + 1, body)

    assert "A의 것" not in text  # 남의 데이터가 새지 않았다


def test_the_wrapper_keeps_the_donor_tool_schema(app_conn_factory):
    """FastMCP는 서명을 읽어 스키마를 만든다 — 래퍼가 원래 인자를 지우면 툴이 깨진다."""
    from src.infrastructure.agents.mcp_seam import tenant_scoped

    def recall(store_id: str, limit: int = 5) -> dict[str, str]:
        return {}

    wrapped = tenant_scoped(recall, lambda _r: None)
    import inspect

    params = inspect.signature(wrapped).parameters
    assert list(params) == ["store_id", "limit", "ctx"]
    assert params["limit"].default == 5


def test_store_access_without_a_resolved_scope_is_refused(app_conn_factory):
    """🔒 스코프 없이 프록시를 쓰면 실패한다 — 배선이 어긋나도 조용히 열리지 않는다."""
    from src.infrastructure.agents.mcp_seam import (
        McpTenantUnresolved,
        RequestScopedTenantStore,
    )

    store = RequestScopedTenantStore(app_conn_factory)

    with pytest.raises(McpTenantUnresolved):
        store.get(("store", "s-1"), "note")


@pytest.mark.security
def test_the_wrapper_is_async_so_a_blocking_tool_cannot_stall_the_loop() -> None:
    """🚨 동기 툴은 FastMCP가 **이벤트 루프 위에서 직접** 호출한다.

    실측(2026-08-15): `FuncMetadata.call_fn_with_arg_validation`은 `fn_is_async`가
    아니면 `return fn(**kw)`다. 도너 툴은 전부 동기이고 store는 이제 Postgres라, 래퍼가
    동기이면 툴 호출 하나가 DB 왕복 동안 서버 루프 전체를 막는다 — api 프로세스는 전
    테넌트를 받으므로 한 요청이 나머지를 세운다.
    """
    import inspect as _inspect

    from src.infrastructure.agents.mcp_seam import tenant_scoped

    wrapped = tenant_scoped(lambda store_id: {}, lambda _r: None)

    assert _inspect.iscoroutinefunction(wrapped)


@pytest.mark.security
def test_the_resolved_scope_reaches_the_worker_thread(seed_tenants, app_conn_factory):
    """🔒 ContextVar가 워커 스레드까지 전파되는지 **직접** 본다.

    래퍼는 스코프를 세운 뒤 도너 핸들러를 `to_thread`로 보낸다. 전파가 끊기면 스레드에서
    `current_scope()`가 비어 거부되거나 — 더 나쁘게 — 엉뚱한 스코프를 볼 수 있다.
    격리의 전제라 별도로 못박는다.
    """
    from src.infrastructure.agents.mcp_seam import current_scope, tenant_scoped

    seen: list[str] = []

    def tool(store_id: str) -> dict[str, str]:
        seen.append(current_scope().tenant_id)
        return {}

    tokens = {"Bearer a": seed_tenants["tenant_a"]}
    wrapped = tenant_scoped(tool, _resolver(tokens))

    class _Req:
        headers = {"authorization": "Bearer a"}

    class _Ctx:
        request_context = type("RC", (), {"request": _Req()})()

    anyio.run(lambda: wrapped(store_id="s-1", ctx=_Ctx()))

    assert seen == [seed_tenants["tenant_a"]]


@pytest.mark.security
def test_a_transport_without_an_http_request_is_refused() -> None:
    """🔒 HTTP가 아닌 전송(stdio 등)에는 요청 인증이 없다 — 테넌트를 지어내지 않는다.

    도너 서버는 stdio로도 뜰 수 있다. 그 경로에서 `request`는 `None`이고, 가드가 없으면
    resolver가 `None`을 받는다 — resolver가 관대하면 조용히 어떤 테넌트로 열린다.
    (뮤테이션 실측: 이 가드를 지워도 나머지 테스트가 전부 통과했다.)
    """
    from src.infrastructure.agents.mcp_seam import McpTenantUnresolved, tenant_scoped

    resolved: list[object] = []

    def too_permissive_resolver(request):
        resolved.append(request)
        return GucTenantScope("00000000-0000-4000-8000-000000000000")

    wrapped = tenant_scoped(lambda store_id: {}, too_permissive_resolver)

    class _Ctx:
        request_context = type("RC", (), {"request": None})()

    with pytest.raises(McpTenantUnresolved):
        anyio.run(lambda: wrapped(store_id="s-1", ctx=_Ctx()))

    assert resolved == []  # resolver가 호출되지도 않았다


# ─────────────────────────────────────────────────────────────────────────────
# 5.2c — 실 도너 서버 조립 + 골격 인증 결속
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.security
def test_every_donor_tool_is_tenant_scoped_no_exceptions(app_conn_factory):
    """🔒 도너가 등록하는 툴이 **하나도 빠짐없이** 스코프에 들어간다.

    한 개라도 감싸이지 않으면 그 툴은 테넌트 없이 저장소를 연다. 목록을 손으로 적지
    않고 도너 등록 경로(`register_tools`)의 `wrap` 훅을 쓰는 이유가 이것이다 —
    도너가 툴을 늘려도 자동으로 들어온다.
    """
    import inspect as _inspect
    from datetime import timedelta

    from src.infrastructure.agents.mcp_seam import build_tenant_scoped_mcp

    mcp = build_tenant_scoped_mcp(
        conn_factory=app_conn_factory,
        resolve_scope=lambda _r: None,
        freshness=timedelta(days=1),
        # 신선도 프로브는 이 테스트의 주제가 아니다(그건 test_observation_repo가 소유한다).
        # 다만 빈 튜플 대신 **정지한 소스가 있는 상태**로 조립한다 — "설정이 없다"와
        # "위반이 없다"를 구별하기 위해서다. 어느 쪽이든 툴은 전부 스코프 안이어야 한다.
        stale_sources=lambda: ("bizinfo",),
    )
    tools = anyio.run(mcp.list_tools)

    assert len(tools) >= 2  # 도너 조회 카탈로그 + emit_signal
    for tool in tools:
        fn = mcp._tool_manager._tools[tool.name].fn
        assert _inspect.iscoroutinefunction(fn), f"{tool.name}이 동기다 — 루프를 막는다"
        assert "ctx" in _inspect.signature(fn).parameters, f"{tool.name}이 스코프 밖이다"


@pytest.mark.security
def test_the_scope_resolver_uses_the_product_identity_path(seed_tenants):
    """🔒 MCP 전용 인증을 새로 만들지 않는다 — 제품 라우터와 같은 경로를 쓴다.

    인증이 두 벌이 되면 한쪽만 고쳐지고, 고쳐지지 않은 쪽이 우회로가 된다.
    """
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.agents.mcp_seam import (
        McpTenantUnresolved,
        product_identity_scope_resolver,
    )

    tenant = seed_tenants["tenant_a"]
    identity = ProductIdentity(tenant_id=tenant, actor_id="a", role="owner")
    resolve = product_identity_scope_resolver(lambda token: identity if token == "ok" else None)

    class _Req:
        def __init__(self, auth):
            self.headers = {"Authorization": auth}

    assert resolve(_Req("Bearer ok")).tenant_id == tenant

    # 검증되지 않은 토큰 · 토큰 없음 — 둘 다 거부된다.
    with pytest.raises(McpTenantUnresolved):
        resolve(_Req("Bearer bad"))
    with pytest.raises(McpTenantUnresolved):
        resolve(_Req(""))


@pytest.mark.security
def test_a_verified_identity_without_a_tenant_is_refused():
    """🚨 인증은 통과했는데 테넌트가 비어 있으면 거부한다.

    앞의 테스트는 **인증 실패**만 덮는다 — 그 경로와 이 경로는 다른 가드다.
    (뮤테이션 실측: 이 가드를 하드코딩 테넌트로 바꿔도 나머지가 전부 통과했다.
    즉 검증된 identity가 테넌트 없이 들어오면 아무 테넌트로나 열릴 수 있었다.)
    """
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.agents.mcp_seam import (
        McpTenantUnresolved,
        product_identity_scope_resolver,
    )

    blank = ProductIdentity(tenant_id="", actor_id="a", role="owner")
    resolve = product_identity_scope_resolver(lambda _t: blank)

    class _Req:
        headers = {"Authorization": "Bearer ok"}

    with pytest.raises(McpTenantUnresolved, match="no tenant"):
        resolve(_Req())
