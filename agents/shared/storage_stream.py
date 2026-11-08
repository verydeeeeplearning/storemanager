"""인증 후 응답 경계에서 기한을 검사합니다. 기한 후 새 본문을 내보내지 않습니다."""

from __future__ import annotations

import asyncio
import json
import math
from typing import Any

from src.domain.errors import PermissionDenied
from starlette.requests import Request

from agents.shared.payloads import validate_storage_payload
from agents.shared.storage import principal_for_user, require_storage_services


class StorageDeadlineMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or not scope.get("user"):
            await self.app(scope, receive, send)
            return
        user = scope["user"]
        ref = (
            user.get("storage_ref")
            if isinstance(user, dict)
            else getattr(user, "storage_ref", None)
        )
        if ref is None:
            await self.app(scope, receive, send)
            return
        services = require_storage_services()
        principal = principal_for_user(user)
        if principal.cleanup:
            await self.app(scope, receive, send)
            return
        try:
            await asyncio.to_thread(services.assert_current, principal)
        except PermissionDenied:
            await send(
                {
                    "type": "http.response.start",
                    "status": 404,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"cache-control", b"no-store"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": b'{"detail":"storage unavailable"}'})
            return
        path, method = scope.get("path", "").rstrip("/"), scope.get("method")
        if method in {"POST", "PATCH"} and path.startswith("/threads"):
            # Native auth events omit TTL, so normalize the native HTTP payload before validation.
            original_receive = receive
            raw = await Request(scope, receive).body()
            try:
                body = json.loads(raw or b"{}")
            except (ValueError, UnicodeDecodeError):
                body = None  # Preserve the native invalid-JSON response.
            if isinstance(body, dict):
                binding = await asyncio.to_thread(services.assert_current, principal)
                try:
                    validate_storage_payload(body)
                except (ValueError, TypeError, AttributeError):
                    await send(
                        {
                            "type": "http.response.start",
                            "status": 422,
                            "headers": [(b"content-type", b"application/json")],
                        }
                    )
                    await send(
                        {
                            "type": "http.response.body",
                            "body": b'{"detail":"unsupported_storage_payload"}',
                        }
                    )
                    return
                if path == "/threads" or (
                    method == "PATCH" and path == f"/threads/{binding.thread_id}"
                ):
                    remaining = binding.input_expires_at - services.clock()
                    body["ttl"] = {
                        "strategy": "delete",
                        "ttl": max(1, math.ceil(remaining.total_seconds() / 60)),
                    }
                raw = json.dumps(body).encode()
            delivered = False

            async def normalized_receive() -> Any:
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": raw, "more_body": False}
                return await original_receive()

            receive = normalized_receive
            scope = {
                **scope,
                "headers": [
                    (key, value)
                    for key, value in scope.get("headers", [])
                    if key.lower() != b"content-length"
                ],
            }
        started = False
        closed = False

        async def guarded_send(message: Any) -> None:
            nonlocal started, closed
            if closed:
                return
            try:
                await asyncio.to_thread(services.assert_current, principal)
            except PermissionDenied:
                if not started:
                    await send(
                        {
                            "type": "http.response.start",
                            "status": 404,
                            "headers": [
                                (b"content-type", b"application/json"),
                                (b"cache-control", b"no-store"),
                            ],
                        }
                    )
                    await send(
                        {"type": "http.response.body", "body": b'{"detail":"storage unavailable"}'}
                    )
                else:
                    await send({"type": "http.response.body", "body": b"", "more_body": False})
                closed = True
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        await self.app(scope, receive, guarded_send)
