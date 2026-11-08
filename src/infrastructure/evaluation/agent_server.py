"""평가 전용 Agent Server 인증·조립 경계 (PLAN_71 P71-C07).

모든 HTTP 요청에서 서명·기한·원본 신원·현재 멤버십을 검사합니다. 읽기와 상태 갱신은 같은
요청 표로 반복할 수 있고, 실행은 ReplayAuthorizer가 일회용 표를 소비합니다. 스레드는 표별로
격리하며 무상태 실행과 그 밖의 자원은 거절합니다. 실행 매장은 서명된 표에서 고정합니다.

조립은 configure_replay_server로 원본 조회·권한 검사·읽기 전용 그래프를 주입합니다.
기본 공급자는 없으며 운영 그래프를 자동 노출하지 않습니다. 로컬 서버 시험의 모델·원천은 합성,
멤버십과 사용 이력은 평가 전용 PG입니다. 외부 Engine 연결은 별도 조건입니다.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, cast

from langgraph_sdk import Auth
from src.domain.errors import DomainError, InvalidValue, PermissionDenied
from src.infrastructure.evaluation.application_scenarios import AuthenticatedEvalPrincipal
from src.infrastructure.evaluation.replay_auth import (
    MIN_KEY_BYTES,
    ReplayAuthority,
    ReplayAuthorizer,
    ReplayGrant,
    ReplaySource,
    decode_grant,
    verify_grant,
)

GRANT_HEADER = "x-storeos-replay-grant"
KEY_ENV = "STOREOS_REPLAY_GRANT_KEY"

auth = Auth()
_provider: Callable[[Mapping[str, Any]], Any] | None = None
_access_check: Callable[[ReplayGrant], Any] | None = None
_extra_authority: ContextVar[Callable[[], None] | None] = ContextVar(
    "replay_extra_authority", default=None
)


class ReplayServerNotConfigured(DomainError):
    """평가 서버에 그래프 공급자가 설치되지 않았습니다. 그래프를 만들지 않고 닫습니다."""


def _now() -> datetime:
    return datetime.now(UTC)


def _unauthorized() -> Auth.exceptions.HTTPException:
    # 실패 사유(서명 불일치, 만료, 키 누락)는 호출자에게 구분해 알리지 않습니다.
    return Auth.exceptions.HTTPException(status_code=401, detail="replay grant rejected")


def _header(headers: Mapping[Any, Any]) -> str | None:
    for name in (GRANT_HEADER.encode(), GRANT_HEADER):
        value = headers.get(name)
        if value is not None:
            try:
                return value.decode("ascii") if isinstance(value, bytes) else str(value)
            except UnicodeDecodeError:
                return None
    return None


@auth.authenticate
async def authenticate(headers: Mapping[Any, Any]) -> Auth.types.MinimalUserDict:
    text = _header(headers)
    key = os.environ.get(KEY_ENV, "").encode()
    if text is None or len(key) < MIN_KEY_BYTES or _access_check is None:
        raise _unauthorized()
    try:
        grant = verify_grant(key, decode_grant(text), _now())
        await asyncio.to_thread(_access_check, grant)
    except (InvalidValue, PermissionDenied):
        raise _unauthorized() from None
    # 서버는 identity 외의 필드도 사용자 객체에 그대로 실어 준다(공식 custom-auth 예제와 같은 방식).
    user: dict[str, str] = {
        "identity": grant.grant_id,
        "tenant_id": grant.tenant_id,
        "store_id": grant.store_id,
        "actor_id": grant.actor_id,
        "source_run_id": grant.source_run_id,
        "replay_grant": text,
    }
    return cast(Auth.types.MinimalUserDict, user)


@auth.on
async def deny_everything_else(ctx: Auth.types.AuthContext, value: Any) -> None:
    raise Auth.exceptions.HTTPException(
        status_code=403, detail="resource is not exposed by the evaluation server"
    )


async def thread_owner(ctx: Auth.types.AuthContext, value: Any) -> dict[str, str]:
    """스레드를 요청 표 소유로 묶습니다. 요청이 보낸 owner 값은 덮어씁니다."""
    owner = {"owner": ctx.user.identity}
    if isinstance(value, dict):
        value.setdefault("metadata", {}).update(owner)
    return owner


async def assistants_read_only(ctx: Auth.types.AuthContext, value: Any) -> dict[str, str]:
    return {}


@auth.on.threads.create_run
async def thread_run_owner(ctx: Auth.types.AuthContext, value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or value.get("thread_id") is None:
        raise Auth.exceptions.HTTPException(status_code=403, detail="threadless replay is disabled")
    # 설치본 서버는 context를 worker에 전달합니다. 요청이 보낸 매장 범위는 덮어씁니다.
    store_id = getattr(ctx.user, "store_id", None)
    if not isinstance(store_id, str) or not store_id:
        raise Auth.exceptions.HTTPException(status_code=401, detail="replay store is missing")
    value.setdefault("kwargs", {}).setdefault("context", {})["store_id"] = store_id
    return await thread_owner(ctx, value)


for _action in ("create", "read", "update", "search"):
    getattr(auth.on.threads, _action)(thread_owner)
for _action in ("read", "search"):
    getattr(auth.on.assistants, _action)(assistants_read_only)


def configure_replay_graph_provider(provider: Callable[[Mapping[str, Any]], Any] | None) -> None:
    global _provider
    _provider = provider


def configure_replay_server(
    *,
    authorizer: ReplayAuthorizer,
    source_resolver: Callable[[str], ReplaySource],
    graph_provider: Callable[[Mapping[str, Any], ReplayAuthority, Callable[[], None]], Any],
) -> None:
    """조립이 주입한 원본·현재 멤버십으로 검사하고, 실행 때만 일회용 표를 소비합니다."""
    if any(
        os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}
        for name in (
            "LANGSMITH_TRACING",
            "LANGSMITH_TRACING_V2",
            "LANGCHAIN_TRACING",
            "LANGCHAIN_TRACING_V2",
        )
    ):
        raise ReplayServerNotConfigured("automatic tracing bypasses the replay projection boundary")

    def principal(grant: ReplayGrant) -> AuthenticatedEvalPrincipal:
        return AuthenticatedEvalPrincipal(
            principal_ref="principal:replay-server",
            tenant_id=grant.tenant_id,
            authentication_ref="auth:signed-replay-grant",
        )

    def check(grant: ReplayGrant) -> ReplayAuthority:
        return authorizer.check(grant, principal(grant), source_resolver(grant.source_run_id))

    def provide(config: Mapping[str, Any]) -> Any:
        settings = config.get("configurable", {})
        user = settings.get("langgraph_auth_user")
        if user is None:
            raise PermissionDenied("replay graph requires authenticated server identity")
        text = (
            user.get("replay_grant")
            if isinstance(user, dict)
            else getattr(user, "replay_grant", None)
        )
        if not isinstance(text, str):
            raise PermissionDenied("replay graph requires its authenticated grant")
        grant = decode_grant(text)
        authority = (
            authorizer.authorize(grant, principal(grant), source_resolver(grant.source_run_id))
            if settings.get("__is_for_execution__") is True
            else check(grant)
        )
        extra_check = _extra_authority.get()

        def assert_current() -> None:
            if extra_check is not None:
                extra_check()
            authorizer.assert_current(authority)

        return graph_provider(config, authority, assert_current)

    global _access_check
    _access_check = check
    configure_replay_graph_provider(provide)


async def make_graph(
    config: Mapping[str, Any], *, authority_check: Callable[[], None] | None = None
) -> Any:
    if _provider is None:
        raise ReplayServerNotConfigured("no replay graph provider is installed")
    token = _extra_authority.set(authority_check)
    try:
        return await asyncio.to_thread(_provider, config)
    finally:
        _extra_authority.reset(token)
