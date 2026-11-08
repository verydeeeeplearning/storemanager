"""기존 BaseStore 연산을 서울 API로 전달합니다. Cloud의 runtime.store에 낙하하지 않습니다."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import datetime
from typing import Any

import httpx
from langgraph.store.base import BaseStore, GetOp, Item, Op, PutOp, SearchItem, SearchOp
from src.domain.errors import PermissionDenied
from src.infrastructure.agents.config.container import Container, build_container
from src.infrastructure.agents.persistence.backend import build_backend

from agents.shared.factory import GraphServerNotConfigured
from agents.shared.seoul_memory import validate_seoul_client


class SeoulStore(BaseStore):
    def __init__(
        self,
        client: httpx.Client,
        *,
        store_id: str,
        assert_current: Callable[[], None],
        execution_transport: Any = None,
    ) -> None:
        validate_seoul_client(client)
        self._client, self.store_id, self._check = client, store_id, assert_current
        self._execution_transport = execution_transport

    def batch(self, ops: Iterable[Op]) -> list[Any]:
        operations = list(ops)
        if not operations:
            return []
        self._check()
        encoded = []
        for op in operations:
            if isinstance(op, GetOp | PutOp):
                row: dict[str, Any] = {
                    "op": "put" if isinstance(op, PutOp) else "get",
                    "namespace": list(op.namespace),
                    "key": op.key,
                }
                if isinstance(op, PutOp):
                    if op.ttl is not None or op.index is not None:
                        raise ValueError("Seoul store does not support a caller-selected TTL/index")
                    row["value"] = op.value
            elif isinstance(op, SearchOp):
                if op.query is not None:
                    raise ValueError("Seoul agent store uses the existing metadata search contract")
                row = {
                    "op": "search",
                    "namespace": list(op.namespace_prefix),
                    "filter": op.filter,
                    "limit": op.limit,
                    "offset": op.offset,
                }
            else:
                raise PermissionDenied("unscoped namespace enumeration is not exposed")
            encoded.append(row)
        rows = self._request(encoded)
        if len(rows) != len(operations):
            raise RuntimeError("Seoul store returned an incomplete batch")
        return [
            [_item(item, search=True) for item in row]
            if isinstance(op, SearchOp)
            else _item(row)
            if isinstance(op, GetOp) and row is not None
            else None
            for op, row in zip(operations, rows, strict=True)
        ]

    async def abatch(self, ops: Iterable[Op]) -> list[Any]:
        return await asyncio.to_thread(self.batch, list(ops))

    def _request(self, encoded: Any) -> Any:
        if self._execution_transport is not None:
            return self._execution_transport.store_batch(encoded)
        try:
            result = self._client.post(
                "/v1/agent-store/batch",
                json={"store_id": self.store_id, "operations": encoded},
                follow_redirects=False,
            )
        except httpx.HTTPError:
            raise RuntimeError("Seoul store transport unavailable") from None
        if result.status_code in {401, 403, 404}:
            raise PermissionDenied("Seoul store authority rejected")
        if result.status_code != 200:
            raise RuntimeError("Seoul store unavailable")
        return result.json()["results"]


def _item(row: Any, *, search: bool = False) -> Item:
    fields: dict[str, Any] = {
        "namespace": tuple(row["namespace"]),
        "key": row["key"],
        "value": row["value"],
        "created_at": datetime.fromisoformat(row["created_at"]),
        "updated_at": datetime.fromisoformat(row["updated_at"]),
    }
    return SearchItem(**fields, score=row.get("score")) if search else Item(**fields)


def build_seoul_container(*, store: SeoulStore, **ports: Any) -> Container:
    # build_container's retrieval/ledger closures capture this same explicit store. Its native
    # backend default reads runtime.store, so bind that backend explicitly for Agent Server.
    container = build_container(store=store, **ports)
    return replace(container, backend=build_backend(store))


def validate_seoul_container(container: Container, store_id: str) -> None:
    store = container.store
    if not isinstance(store, SeoulStore) or store.store_id != store_id:
        raise GraphServerNotConfigured("Agent Server requires its scoped Seoul HTTP store")
    if any(
        getattr(backend, "_store", None) is not store
        for backend in container.backend.routes.values()
    ):
        raise GraphServerNotConfigured("filesystem backend would fall back to the Cloud store")
