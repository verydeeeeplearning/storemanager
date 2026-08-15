"""도너 MCP 툴을 요청별 테넌트 경계에 결속하는 접합부.

PLAN: PLAN_45 Phase 5.2b

**문제.** 도너 `register_tools(mcp, store, …)`는 store를 **조립 시점에 한 번 고정**한다.
단일 테넌트 배포에서는 맞지만 Store OS는 한 api 프로세스가 모든 테넌트를 받는다 —
고정 store는 곧 전 테넌트 공용 저장소다.

**게다가 도너 툴은 `store_id`를 인자로 받는다.** MCP 너머에서는 호출자가 그 값을 준다.
따라서 테넌트를 툴 인자에서 얻으면 안 된다 — 반드시 **인증된 요청**에서 와야 하고,
그 뒤를 RLS가 받쳐야 한다(0072).

**실측(2026-08-15).** stateless streamable HTTP에서 `ctx.request_context.request`는
Starlette `Request`이고 `Authorization` 헤더가 그대로 보인다. 그래서 툴에 `Context`를
받아 요청에서 테넌트를 해석할 수 있다.

**설계.** 조립 표면(`register_tools`)은 건드리지 않는다. 대신 store 자리에 **요청 스코프
프록시**를 꽂고, 툴 호출 직전에 해석한 스코프를 ContextVar에 세운다. 스코프가 없으면
프록시가 거부한다 — 배선이 어긋나면 조용히 남의 테넌트를 읽는 대신 실패한다.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Iterable
from contextvars import ContextVar
from functools import wraps
from typing import Any

from langgraph.store.base import BaseStore, Op

from src.domain.errors import PermissionDenied
from src.infrastructure.agents.store_seam import PostgresTenantStore

_CURRENT_SCOPE: ContextVar[Any] = ContextVar("storeos_mcp_tenant_scope")
"""이 요청의 테넌트 스코프. 툴 호출 경계에서만 세팅된다."""


class McpTenantUnresolved(PermissionDenied):
    """요청에서 테넌트를 해석하지 못했다 — 어떤 저장소 접근도 허용하지 않는다."""


class McpDirectExecutionDenied(PermissionDenied):
    """R2+ 도구를 MCP 경계에서 직접 실행하려 했다 (PLAN_46 Phase 7.3).

    권한 오류로 둔다. 전송 오류로 분류되면 클라이언트가 재시도로 뚫는다.
    """


JobIssuer = Callable[[str, dict[str, Any]], str]
"""(tool_name, arguments) -> job handle. 발행은 Store OS 소유(그래프·정책·승인·outbox)."""

_MCP_DIRECT_EXECUTION_TIERS = frozenset({"R0", "R1"})
"""MCP 경계에서 **직접 실행해도 되는** 티어 (PLAN_46 Phase 7.3).

조회·순수계산은 되돌릴 것이 없다. R2+는 다르다 — 외부효과가 나가면 끝이다.
"""


def tier_gated(
    run: Callable[..., Any], tool_name: str, *, issue_job: JobIssuer | None = None
) -> Callable[..., Any]:
    """R2+ 도구를 MCP 경계에서 실행하지 않고 **job으로 미룬다** (PLAN_46 Phase 7.3).

    🚨 **왜 필요한가.** `build_signal_spec`의 주석은 "집행 툴이 MCP 서버에 있어도
    `ReviewGate`가 `case_id`를 주입하므로 게이트 보증이 유지된다"고 말한다. 그것은
    호출자가 **우리 에이전트일 때만** 참이다. MCP 서버는 URL과 인증만 있으면 누구나
    부르고, `ReviewGate`는 에이전트 쪽 미들웨어라 그 경로에 없다. 핸들러는 `case_id`가
    비었는지만 보므로, 아무 값이나 넣은 외부 호출자를 막지 못한다 — 게이트가 돈
    **증거**가 아니라 돌았다는 **주장**을 검사하고 있었다.

    job으로 미루면 실행이 그래프 안에서 일어난다. 그때 비로소 그래프 핀(Phase 7.2)·
    정책 스냅샷·승인·outbox가 붙는다. 기능을 없애는 게 아니라 "지금 실행"을 "나중에
    제대로 실행"으로 바꾼다.

    🔒 **발행기가 없으면 거부한다.** 배선 전 기본값이 "그냥 실행"이면 Phase 5가 배선을
    잊는 순간 R2가 게이트 없이 열린다. 티어를 **모르는** 도구도 같다 — 도너가 툴을
    추가하면 등록 경로 하나로 자동 노출되는데, 위험도를 모르면 열지 않는다.
    """
    from src.infrastructure.kernel.policy_hook import TOOL_SPECS

    spec = TOOL_SPECS.get(tool_name)
    if spec is not None and spec.action_risk_tier.value in _MCP_DIRECT_EXECUTION_TIERS:
        return run

    @wraps(run)
    def deferred(*args: Any, **kwargs: Any) -> Any:
        if args:
            # FastMCP는 검증된 키워드로 부른다. 위치 인자가 오면 어떤 값이 어떤 파라미터인지
            # 모른 채 job에 실어야 하므로, 추측하지 않고 멈춘다.
            raise McpDirectExecutionDenied(
                f"tool {tool_name} must be called with keyword arguments to be deferred"
            )
        if issue_job is None:
            reason = (
                "registered tier is not direct-executable"
                if spec is not None
                else "tool is absent from the canonical registry so its risk tier is unknown"
            )
            raise McpDirectExecutionDenied(
                f"tool {tool_name} may not run at the MCP boundary: {reason}. "
                "발행기를 주입해 run/job으로 미루십시오(PLAN_46 Phase 7.3)."
            )
        return {"status": "queued", "job_handle": issue_job(tool_name, dict(kwargs))}

    return deferred


def current_scope() -> Any:
    """지금 요청의 스코프. 없으면 거부한다(기본 테넌트로 떨어지지 않는다)."""
    try:
        return _CURRENT_SCOPE.get()
    except LookupError:
        raise McpTenantUnresolved(
            "MCP tool ran without a resolved tenant scope — "
            "요청 인증에서 테넌트가 오지 않으면 저장소를 열지 않는다(PLAN_45 Phase 5.2b)"
        ) from None


class RequestScopedTenantStore(BaseStore):
    """`BaseStore` 프록시 — 매 연산마다 **지금 요청의** 테넌트로 위임한다.

    도너 조립 표면은 store 하나를 요구하므로 인스턴스는 하나지만, 실제 접근은 항상
    요청 스코프로 갈린다. 스코프가 없으면 `McpTenantUnresolved`다.
    """

    __slots__ = ("_connect",)

    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory

    def _delegate(self) -> PostgresTenantStore:
        return PostgresTenantStore(self._connect, scope=current_scope())

    def batch(self, ops: Iterable[Op]) -> list[Any]:
        return self._delegate().batch(ops)

    async def abatch(self, ops: Iterable[Op]) -> list[Any]:
        return await self._delegate().abatch(ops)


ScopeResolver = Callable[[Any], Any]
"""(starlette Request) -> TenantScope. 인증은 골격 `api.auth`가 소유한다."""


def product_identity_scope_resolver(identity_resolver: Any) -> ScopeResolver:
    """골격 `api.auth`로 요청을 인증해 테넌트 스코프를 만든다 (PLAN_45 Phase 5.2c).

    MCP 전용 인증 경로를 새로 만들지 **않는다** — 제품 라우터가 쓰는 것과 같은
    `resolve_product_identity`를 쓴다. 인증이 두 벌이 되는 순간 한쪽만 고쳐지고,
    고쳐지지 않은 쪽이 곧 우회로가 된다.
    """
    from src.infrastructure.api.auth import resolve_product_identity
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    def resolve(request: Any) -> Any:
        try:
            identity = resolve_product_identity(request, identity_resolver)
        except Exception as exc:
            # 인증 실패 사유를 MCP 응답에 싣지 않는다 — 토큰 형태를 되비추지 않는다.
            raise McpTenantUnresolved("MCP caller is not an authenticated product identity") from (
                None if isinstance(exc, Exception) else exc
            )
        tenant_id = getattr(identity, "tenant_id", None)
        if not tenant_id:
            raise McpTenantUnresolved("verified identity carries no tenant")
        return GucTenantScope(str(tenant_id))

    return resolve


def tenant_scoped(run: Callable[..., Any], resolve: ScopeResolver) -> Callable[..., Any]:
    """도너 툴 핸들러를 요청 스코프에 묶고, 블로킹을 이벤트 루프 밖으로 내보낸다.

    **동기 툴은 이벤트 루프 위에서 직접 돈다** (실측 2026-08-15:
    `FuncMetadata.call_fn_with_arg_validation`이 `fn_is_async`가 아니면 `return fn(**kw)`).
    도너 툴은 전부 동기이고 이제 store가 Postgres라, 그대로 두면 **툴 호출 하나가 서버
    이벤트 루프를 DB 왕복 동안 막는다** — api 프로세스는 전 테넌트를 받으므로 한 요청이
    다른 모든 요청을 세운다. store가 인메모리일 때는 드러나지 않던 문제다.

    그래서 래퍼를 **async로** 만들어 도너 핸들러를 워커 스레드로 보낸다. ContextVar는
    `to_thread.run_sync`가 현재 컨텍스트를 복사해 넘기므로 스코프가 스레드까지 간다
    (테스트가 이 전파를 직접 확인한다 — 틀리면 남의 테넌트를 읽는다).

    FastMCP는 **함수 서명을 읽어** 툴 스키마를 만든다. `*args` 래퍼로 감싸면 스키마가
    무너지므로 원래 파라미터를 보존한 뒤 `ctx`만 덧붙인다. FastMCP는 `Context` 애노테이션을
    보고 주입하며 스키마에는 넣지 않는다.
    """
    from functools import partial

    import anyio.to_thread
    from mcp.server.fastmcp import Context

    original = inspect.signature(run)
    if "ctx" in original.parameters:
        raise ValueError(f"tool {run!r} already takes a ctx parameter")

    @wraps(run)
    async def wrapper(*args: Any, ctx: Context, **kwargs: Any) -> Any:
        request = getattr(ctx.request_context, "request", None)
        if request is None:
            # 전송이 HTTP가 아니면 요청 인증이 없다 — 테넌트를 지어내지 않는다.
            raise McpTenantUnresolved("MCP tool requires an authenticated HTTP request")
        token = _CURRENT_SCOPE.set(resolve(request))
        try:
            return await anyio.to_thread.run_sync(partial(run, *args, **kwargs))
        finally:
            _CURRENT_SCOPE.reset(token)

    ctx_param = inspect.Parameter("ctx", inspect.Parameter.KEYWORD_ONLY, annotation=Context)
    wrapper.__signature__ = original.replace(  # type: ignore[attr-defined]
        parameters=[*original.parameters.values(), ctx_param]
    )
    # `__signature__`만으로는 부족하다: FastMCP는 **타입 힌트**로 Context 파라미터를 찾고,
    # `@wraps`가 원본의 `__annotations__`를 그대로 물려줘 `ctx`가 없다. 그러면 FastMCP가
    # ctx를 평범한 인자로 보고 스키마에 넣어 "ctx Field required"로 호출이 깨진다(실측).
    # 원본 dict를 공유하므로 **새 dict**로 만든다 — 아니면 도너 함수의 애노테이션을 오염시킨다.
    wrapper.__annotations__ = {**getattr(run, "__annotations__", {}), "ctx": Context}
    return wrapper


def build_tenant_scoped_mcp(
    *,
    conn_factory: Callable[[], Any],
    resolve_scope: ScopeResolver,
    freshness: Any,
    stale_sources: Callable[[], tuple[str, ...]],
    server_name: str = "store-os",
    issue_job: JobIssuer | None = None,
) -> Any:
    """도너 MCP 서버를 **요청 스코프 store 위에** 조립한다 (PLAN_45 Phase 5.2c).

    도너 `register_tools`를 그대로 쓰되 store 자리에 프록시를 꽂고, 등록된 툴을 전부
    `tenant_scoped`로 다시 감싼다. 도너 사양(이름·설명·인자)은 손대지 않는다 — in-process
    경로와 MCP 경로가 같은 핸들러 코어를 쓴다는 도너 불변식을 지켜야 한다.

    🔒 **감싸지 않은 툴이 남으면 안 된다.** 도너 등록 경로가 하나(`register_tools`)이고
    거기에 `wrap` 훅을 주므로, 도너가 툴을 추가해도 자동으로 스코프에 들어온다. 여기서
    툴 목록을 다시 적었다면 도너가 늘렸을 때 조용히 빠졌을 것이다.

    `issue_job`은 R2+ 도구를 run/job으로 미루는 발행기다(PLAN_46 Phase 7.3). 주지 않으면
    R2+는 **거부**된다 — 조회(R0)만 열린 MCP 서버가 된다. 열려면 발행기를 주어야 한다.
    """
    from mcp.server.fastmcp import FastMCP

    from src.infrastructure.agents.mcp.server import register_tools

    mcp = FastMCP(server_name, stateless_http=True)
    register_tools(
        mcp,
        RequestScopedTenantStore(conn_factory),
        freshness=freshness,
        stale_sources=stale_sources,
        wrap=lambda run: tenant_scoped(run, resolve_scope),
        issue_job=issue_job,
    )
    return mcp


def mount_mcp(app: Any, mcp: Any, *, path: str = "/mcp") -> None:
    """MCP를 api 프로세스에 mount한다 (§7 통합 결정 — 별도 Cloud Run을 만들지 않는다).

    FastMCP의 streamable-HTTP 앱은 **자체 lifespan**을 갖는다(session manager). Starlette
    `mount`는 하위 앱 lifespan을 실행하지 않으므로, 부모 앱이 그 lifespan을 이어받지 않으면
    첫 요청에서 죽는다 — 그래서 호출자가 `app.router.lifespan_context`를 합성해야 한다.
    여기서는 mount만 하고 그 요구사항을 계약으로 남긴다.
    """
    app.mount(path, mcp.streamable_http_app())
