from __future__ import annotations

from collections.abc import Callable
from logging import Logger

import jwt
from fastapi import HTTPException, Request

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity

IdentityResolver = Callable[[str], object]
UserScopeResolver = Callable[[str], object]


class MissingBearerToken(jwt.InvalidTokenError):
    pass


class UnverifiedProductIdentity(jwt.InvalidTokenError):
    pass


class UnverifiedUserScope(jwt.InvalidTokenError):
    """user-scope resolver 가 `UserScopeIdentity` 가 아닌 것을 돌려줬다 — 배선 사고다."""


def _bearer(request: Request) -> str:
    authorization = request.headers.get("Authorization", "")
    token = authorization[7:] if authorization.startswith("Bearer ") else ""
    if not token:
        raise MissingBearerToken("bearer token required")
    return token


def resolve_product_identity(request: Request, resolver: IdentityResolver) -> ProductIdentity:
    identity = resolver(_bearer(request))
    # 🔒 `UserScopeIdentity` 는 `ProductIdentity` 가 **아니므로** 여기서 걸린다.
    #    두 타입을 상속으로 묶으면 이 한 줄이 통째로 무력해진다 (PLAN_49 I-2).
    if not isinstance(identity, ProductIdentity):
        raise UnverifiedProductIdentity("verified ProductIdentity required")
    return identity


def resolve_user_scope_identity(request: Request, resolver: UserScopeResolver) -> UserScopeIdentity:
    """테넌트 이전(user-scope) 신원 해석 (PLAN_49 M1.1 · `23` §2.1).

    🔒 반대 방향도 막는다 — resolver 를 바꿔 끼우는 실수로 `ProductIdentity` 가 오면
    거부한다. 통과시키면 "tenant 있는 토큰만 되는 user-scope 라우트"라는 조용한 회귀가
    생기고, 정작 막아야 할 방향(I-2)만 검사한 채 안심하게 된다.
    """
    identity = resolver(_bearer(request))
    if not isinstance(identity, UserScopeIdentity):
        raise UnverifiedUserScope("verified UserScopeIdentity required")
    return identity


def resolve_http_product_identity(
    request: Request, resolver: IdentityResolver, logger: Logger, message: str
) -> ProductIdentity:
    try:
        return resolve_product_identity(request, resolver)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="unauthorized") from exc
    except Exception as exc:
        logger.exception(message)
        raise HTTPException(status_code=503, detail="identity_verification_unavailable") from exc


def resolve_http_user_scope_identity(
    request: Request, resolver: UserScopeResolver, logger: Logger, message: str
) -> UserScopeIdentity:
    try:
        return resolve_user_scope_identity(request, resolver)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="unauthorized") from exc
    except Exception as exc:
        logger.exception(message)
        raise HTTPException(status_code=503, detail="identity_verification_unavailable") from exc
