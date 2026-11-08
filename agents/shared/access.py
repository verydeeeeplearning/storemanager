"""P2 저장 범위·기한 인가. 검증기·원천 조회 공급자가 없으면 요청을 닫습니다."""

from __future__ import annotations

import asyncio
import math
from collections.abc import Mapping
from typing import Any, cast

from langgraph_sdk import Auth
from src.domain.errors import PermissionDenied

from agents.shared.factory import GraphServerNotConfigured
from agents.shared.storage import (
    StorageBinding,
    StoragePrincipal,
    principal_for_user,
    require_storage_services,
)

auth = Auth()


def _denied() -> Auth.exceptions.HTTPException:
    return Auth.exceptions.HTTPException(status_code=404, detail="storage unavailable")


@auth.authenticate
async def authenticate(
    headers: Mapping[Any, Any] | None = None,
    method: str = "GET",
    path: str = "",
    query_params: Mapping[Any, Any] | None = None,
) -> Auth.types.MinimalUserDict:
    try:
        services = require_storage_services()
        principal = await asyncio.to_thread(services.authenticate, headers or {})
        await asyncio.to_thread(services.binding, principal)
    except (PermissionDenied, GraphServerNotConfigured, KeyError, ValueError):
        raise Auth.exceptions.HTTPException(
            status_code=401, detail="storage identity rejected"
        ) from None
    user = {
        "identity": principal.scope.actor_id,
        "tenant_id": principal.scope.tenant_id,
        "store_id": principal.scope.store_id,
        "actor_id": principal.scope.actor_id,
        "storage_ref": principal.binding_ref,
        "storage_cleanup": principal.cleanup,
        "storage_http_method": method,
        "storage_http_path": path,
        "storage_cancel_action": (query_params or {}).get("action", "interrupt"),
    }
    if principal.replay_grant is not None:
        user["replay_grant"] = principal.replay_grant
    if principal.operation_ref is not None:
        user["execution_operation_ref"] = principal.operation_ref
    return cast(Auth.types.MinimalUserDict, user)


async def _authorize(ctx: Any, event: str, value: Any) -> None:
    services = require_storage_services()
    if services.authorize is None:
        return
    checked = value
    if event == "run":
        # The native API encrypts JSON before its auth event. Use its own decoder.
        from langgraph_api.encryption.middleware import decrypt_response

        kwargs = await decrypt_response(
            value.get("kwargs", {}), "run", ["input", "command", "config", "context"]
        )
        cfg = kwargs.get("config") or {}
        checked = {
            **value,
            "payload": {
                "input": kwargs.get("input"),
                "command": kwargs.get("command"),
                "config": {
                    key: cfg[key] for key in ("recursion_limit", "max_concurrency") if key in cfg
                },
                "context": kwargs.get("context") or {},
            },
        }
    try:
        await asyncio.to_thread(services.authorize, principal_for_user(ctx.user), event, checked)
    except PermissionDenied:
        raise _denied() from None


@auth.on
async def deny_other_resources(ctx: Any, value: Any) -> None:
    raise Auth.exceptions.HTTPException(status_code=403, detail="resource is not exposed")


def _binding(
    ctx: Any, value: Any, *, cleanup: bool = False
) -> tuple[StorageBinding, StoragePrincipal]:
    try:
        services = require_storage_services()
        principal = principal_for_user(ctx.user)
        binding = services.binding(principal)
        thread_id = value.get("thread_id") if isinstance(value, Mapping) else None
        if thread_id is not None and str(thread_id) != binding.thread_id:
            raise PermissionDenied("thread differs from storage source")
        if cleanup and principal.cleanup:
            if services.clock() < binding.input_expires_at:
                raise PermissionDenied("cleanup cannot remove an active source")
        else:
            services.assert_current(principal)
        return binding, principal
    except (PermissionDenied, GraphServerNotConfigured, ValueError):
        raise _denied() from None


def _metadata(binding: StorageBinding) -> dict[str, str]:
    return {
        "storage_ref": binding.ref,
        "tenant_id": binding.scope.tenant_id,
        "store_id": binding.scope.store_id,
        "owner": binding.scope.actor_id,
        "input_expires_at": binding.input_expires_at.isoformat(),
    }


def _filter(binding: StorageBinding, value: Any) -> dict[str, str]:
    metadata = _metadata(binding)
    if isinstance(value, dict):
        # Runtime operations retain the original metadata dict, not this event wrapper.
        target = value.setdefault("metadata", {})
        target.clear()
        target.update(metadata)
    return metadata


@auth.on.threads.create
async def thread_create(ctx: Any, value: Any) -> dict[str, str]:
    await _authorize(ctx, "thread", value)
    binding, _ = await asyncio.to_thread(_binding, ctx, value)
    if not isinstance(value, dict) or str(value.get("thread_id")) != binding.thread_id:
        raise _denied()
    remaining = binding.input_expires_at - require_storage_services().clock()
    value["ttl"] = {"strategy": "delete", "ttl": max(1, math.ceil(remaining.total_seconds() / 60))}
    return _filter(binding, value)


@auth.on.threads.read
async def thread_read(ctx: Any, value: Any) -> dict[str, str]:
    await _authorize(ctx, "read", value)
    method = getattr(ctx.user, "storage_http_method", "")
    cleanup = getattr(ctx.user, "storage_cleanup", False)
    if cleanup and method != "HEAD":
        raise _denied()
    binding, _ = await asyncio.to_thread(_binding, ctx, value, cleanup=cleanup and method == "HEAD")
    return _filter(binding, value)


@auth.on.threads.update
async def thread_update(ctx: Any, value: Any) -> dict[str, str]:
    await _authorize(ctx, "update", value)
    binding, _ = await asyncio.to_thread(_binding, ctx, value)
    if isinstance(value, dict) and "ttl" in value:
        remaining = binding.input_expires_at - require_storage_services().clock()
        value["ttl"] = {
            "strategy": "delete",
            "ttl": max(1, math.ceil(remaining.total_seconds() / 60)),
        }
    return _filter(binding, value)


@auth.on.threads.search
async def thread_search(ctx: Any, value: Any) -> dict[str, str]:
    binding, _ = await asyncio.to_thread(_binding, ctx, value)
    return _filter(binding, value)


@auth.on.threads.delete
async def thread_delete(ctx: Any, value: Any) -> dict[str, str]:
    await _authorize(ctx, "delete", value)
    if (
        getattr(ctx.user, "storage_cleanup", False)
        and getattr(ctx.user, "storage_http_method", "") != "DELETE"
    ):
        raise _denied()
    binding, _ = await asyncio.to_thread(_binding, ctx, value, cleanup=True)
    return _filter(binding, value)


@auth.on.threads.create_run
async def thread_run(ctx: Any, value: Any) -> dict[str, str]:
    await _authorize(ctx, "run", value)
    binding, _ = await asyncio.to_thread(_binding, ctx, value)
    if not isinstance(value, dict) or str(value.get("thread_id")) != binding.thread_id:
        raise _denied()
    value.setdefault("kwargs", {}).setdefault("context", {})["store_id"] = binding.scope.store_id
    filters = _filter(binding, value)
    operation = getattr(ctx.user, "execution_operation_ref", None)
    if operation:
        value["metadata"]["execution_operation_ref"] = operation
    return filters


async def assistant_read(ctx: Any, value: Any) -> dict[str, str]:
    await asyncio.to_thread(_binding, ctx, value)
    return {}


for _action in ("read", "search"):
    getattr(auth.on.assistants, _action)(assistant_read)
