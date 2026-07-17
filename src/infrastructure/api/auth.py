from __future__ import annotations

from collections.abc import Callable
from logging import Logger

import jwt
from fastapi import HTTPException, Request

from src.application.use_cases.product_actions import ProductIdentity

IdentityResolver = Callable[[str], object]


class MissingBearerToken(jwt.InvalidTokenError):
    pass


class UnverifiedProductIdentity(jwt.InvalidTokenError):
    pass


def resolve_product_identity(
    request: Request, resolver: IdentityResolver
) -> ProductIdentity:
    authorization = request.headers.get("Authorization", "")
    token = authorization[7:] if authorization.startswith("Bearer ") else ""
    if not token:
        raise MissingBearerToken("bearer token required")
    identity = resolver(token)
    if not isinstance(identity, ProductIdentity):
        raise UnverifiedProductIdentity("verified ProductIdentity required")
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
        raise HTTPException(
            status_code=503, detail="identity_verification_unavailable"
        ) from exc
