"""실제 HTTP 연결용 합성 서울 서비스. 모델·업무 DB·외부 효과는 연결하지 않습니다."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from langgraph.store.memory import InMemoryStore
from src.application.use_cases.manager_memory import ManagerMemoryService
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_memory import MemoryStatus
from src.domain.errors import PermissionDenied
from src.infrastructure.api.agent_store import AgentStoreService, create_agent_store_router
from src.infrastructure.api.manager_memory import create_manager_memory_router

from test.support.plan76_graphs import SCOPE

if os.environ.get("STOREOS_P2_SYNTHETIC_SERVER") != "1":
    raise RuntimeError("P2 services require explicit synthetic mode")

SOURCE = Path(os.environ["STOREOS_P2_SOURCE_FILE"])
SCOPES = {
    "a": SCOPE,
    "b": replace(
        SCOPE,
        tenant_id="99999999-9999-4999-8999-999999999999",
        store_id="66666666-6666-4666-8666-666666666666",
        actor_id="55555555-5555-4555-8555-555555555555",
    ),
}


def source() -> dict[str, Any]:
    return json.loads(SOURCE.read_text(encoding="utf-8"))


def now() -> datetime:
    return datetime.fromisoformat(source()["now"])


def identity(token: str) -> ProductIdentity:
    key = token.removeprefix("synthetic-")
    if key not in SCOPES or key in source().get("revoked", []):
        raise PermissionDenied("synthetic membership rejected")
    scope = SCOPES[key]
    return ProductIdentity(scope.tenant_id, scope.actor_id, "owner")


class Access:
    def resolve(self, value: Any) -> ConversationAccess:
        for key, scope in SCOPES.items():
            if scope.tenant_id == value.tenant_id and scope.actor_id == value.actor_id:
                identity("synthetic-" + key)
                return ConversationAccess(
                    scope.tenant_id,
                    scope.actor_id,
                    frozenset({scope.store_id}),
                    "owner",
                )
        raise PermissionDenied("synthetic actor rejected")


class Repository:
    def __init__(self) -> None:
        self.items: dict[str, Any] = {}

    def save(self, memory: Any, access: Any, **kwargs: Any) -> Any:
        Access().resolve(access)
        self.items[memory.memory_id] = memory
        return memory

    def list(self, access: Any, **kwargs: Any) -> Any:
        Access().resolve(access)
        return tuple(
            item
            for item in self.items.values()
            if item.tenant_id == access.tenant_id
            and item.store_id == kwargs["store_id"]
            and item.status is not MemoryStatus.FORGOTTEN
            and item.expires_at > kwargs["now"]
        )

    def forget(self, access: Any, **kwargs: Any) -> Any:
        Access().resolve(access)
        item = self.items[kwargs["memory_id"]]
        if item.tenant_id != access.tenant_id or item.store_id != kwargs["store_id"]:
            raise PermissionDenied("synthetic memory scope rejected")
        self.items[item.memory_id] = replace(
            item,
            text="",
            status=MemoryStatus.FORGOTTEN,
            version=item.version + 1,
        )
        return self.items[item.memory_id]


repository = Repository()
stores = {scope.tenant_id: InMemoryStore() for scope in SCOPES.values()}
app = FastAPI()
app.include_router(
    create_agent_store_router(
        service=AgentStoreService(Access(), lambda access: stores[access.tenant_id]),
        identity_resolver=identity,
    )
)
app.include_router(
    create_manager_memory_router(
        service=ManagerMemoryService(
            repository,
            retention_policy_ref="policy:p2-synthetic",
            retention_seconds=86400,
            clock=now,
        ),
        identity_resolver=identity,
    )
)
