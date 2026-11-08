"""H8: 기존 서울 기억 HTTP API를 사용합니다. 업무 DB나 Cloud store에 접속하지 않습니다."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.memory_selection import MEMORY_CONTEXT_BUDGET_BYTES
from src.infrastructure.api.manager_memory import ManagerMemoryContextDTO, ManagerMemoryDTO


def validate_seoul_client(client: httpx.Client) -> None:
    url = client.base_url
    if url.scheme != "https" and not (
        url.scheme == "http" and url.host in {"127.0.0.1", "::1", "localhost"}
    ):
        raise ValueError("Seoul memory requires HTTPS or explicit loopback testing")
    if url.username or url.password:
        raise ValueError("credentials belong in the trusted HTTP client, not its URL")


class HttpManagerMemory:
    def __init__(
        self,
        client: httpx.Client,
        *,
        access: ConversationAccess,
        store_id: str,
        assert_current: Callable[[], None],
    ) -> None:
        validate_seoul_client(client)
        self._client, self._access, self._store_id = client, access, store_id
        self._assert_current = assert_current

    def _check(self, access: ConversationAccess, store_id: str) -> None:
        self._assert_current()
        if (
            access.tenant_id != self._access.tenant_id
            or access.actor_id != self._access.actor_id
            or access.role != self._access.role
            or store_id != self._store_id
            or store_id not in access.authorized_store_ids
        ):
            raise PermissionDenied("memory request differs from its authenticated scope")

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, path, follow_redirects=False, **kwargs)
        except httpx.HTTPError:
            raise RuntimeError("Seoul memory transport unavailable") from None
        if response.status_code in (401, 403, 404):
            raise PermissionDenied("Seoul memory authority rejected")
        if response.status_code == 409:
            raise ManagerContractConflict("Seoul memory version conflict")
        if response.status_code == 422:
            raise InvalidValue("Seoul memory request rejected")
        if response.status_code != 200:
            raise RuntimeError("Seoul memory unavailable")
        return response.json()

    def save(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        category: str,
        text: str,
        idempotency_key: str,
        memory_id: str | None = None,
        expected_version: int = 0,
    ) -> ManagerMemoryDTO:
        self._check(access, store_id)
        body: dict[str, Any] = {"store_id": store_id, "category": category, "text": text}
        path = "/v1/manager/memories"
        method = "POST"
        if memory_id is not None:
            from src.domain.entities.manager_memory import memory_uuid

            memory_uuid(memory_id, "memory_id")
            body["expected_version"] = expected_version
            path += f"/{memory_id}"
            method = "PATCH"
        return ManagerMemoryDTO.model_validate(
            self._request(
                method,
                path,
                json=body,
                headers={"Idempotency-Key": idempotency_key},
            )
        )

    def forget(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        memory_id: str,
        expected_version: int,
        idempotency_key: str,
    ) -> ManagerMemoryDTO:
        self._check(access, store_id)
        from src.domain.entities.manager_memory import memory_uuid

        memory_uuid(memory_id, "memory_id")
        return ManagerMemoryDTO.model_validate(
            self._request(
                "DELETE",
                f"/v1/manager/memories/{memory_id}",
                params={"store_id": store_id, "expected_version": expected_version},
                headers={"Idempotency-Key": idempotency_key},
            )
        )

    def context(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        query: str | None = None,
        budget_bytes: int = MEMORY_CONTEXT_BUDGET_BYTES,
    ) -> str:
        self._check(access, store_id)
        params: dict[str, Any] = {"store_id": store_id, "budget_bytes": budget_bytes}
        if query is not None:
            params["query"] = query
        return ManagerMemoryContextDTO.model_validate(
            self._request(
                "GET",
                "/v1/manager/memories/context",
                params=params,
            )
        ).context
