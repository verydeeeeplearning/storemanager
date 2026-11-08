"""Synthetic P0 tenants only; production identity belongs to later PLAN76 phases."""

import hmac
import json
import os
from typing import Any, cast

from langgraph_sdk import Auth

TOKENS_ENV = "P0_PROBE_TENANT_TOKENS"
auth = Auth()


def _tenant_for(token: str) -> str | None:
    try:
        table = json.loads(os.environ.get(TOKENS_ENV, ""))
    except ValueError:
        return None
    if not isinstance(table, dict) or not table:
        return None
    for known, tenant in table.items():
        if (
            isinstance(known, str)
            and known
            and isinstance(tenant, str)
            and tenant.strip()
            and hmac.compare_digest(known.encode(), token.encode())
        ):
            return tenant
    return None


@auth.authenticate
async def authenticate(authorization: str | None) -> Auth.types.MinimalUserDict:
    scheme, _, token = (authorization or "").partition(" ")
    tenant = _tenant_for(token) if scheme.lower() == "bearer" and token else None
    if tenant is None:
        raise Auth.exceptions.HTTPException(status_code=401, detail="unauthorized")
    return cast(Auth.types.MinimalUserDict, {"identity": "p0:" + tenant, "tenant_id": tenant})


@auth.on
async def deny_everything_else(ctx: Auth.types.AuthContext, value: Any) -> None:
    raise Auth.exceptions.HTTPException(status_code=403, detail="not exposed")


async def same_tenant(ctx: Auth.types.AuthContext, value: Any) -> dict[str, str]:
    tenant = getattr(ctx.user, "tenant_id", None)
    if not isinstance(tenant, str) or not tenant.strip():
        raise Auth.exceptions.HTTPException(status_code=401, detail="unauthorized")
    scope = {"tenant_id": tenant}
    if isinstance(value, dict):
        metadata = value.get("metadata")
        if metadata is None:
            metadata = {}
            value["metadata"] = metadata
        if not isinstance(metadata, dict):
            raise Auth.exceptions.HTTPException(status_code=403, detail="invalid metadata")
        metadata.update(scope)
    return scope


@auth.on.threads.create_run
async def thread_run(ctx: Auth.types.AuthContext, value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or not value.get("thread_id"):
        raise Auth.exceptions.HTTPException(status_code=403, detail="thread required")
    return await same_tenant(ctx, value)


async def assistants_read_only(ctx: Auth.types.AuthContext, value: Any) -> dict[str, str]:
    return {}


for _action in ("create", "read", "update", "search", "delete"):
    getattr(auth.on.threads, _action)(same_tenant)
for _action in ("read", "search"):
    getattr(auth.on.assistants, _action)(assistants_read_only)
