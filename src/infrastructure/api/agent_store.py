"""서울의 tenant store를 제한된 HTTP batch로 노출합니다. 보호 기억은 전용 API만 씁니다."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from langgraph.store.base import BaseStore, GetOp, Item, Op, PutOp, SearchOp
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ManagerConversationAccessPort
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity


class StoreOperationDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: Literal["get", "put", "search"]
    namespace: list[str] = Field(min_length=1, max_length=8)
    key: str | None = Field(default=None, max_length=400)
    value: dict[str, Any] | None = None
    filter: dict[str, Any] | None = None
    limit: int = Field(default=10, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=10000)


class StoreBatchDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    operations: list[StoreOperationDTO] = Field(min_length=1, max_length=100)


class StoreBatchResultDTO(BaseModel):
    results: list[Any]


class AgentStoreService:
    """권한 원천과 RLS 저장소는 Store OS 조립이 제공합니다. payload에 tenant를 받지 않습니다."""

    def __init__(
        self,
        access: ManagerConversationAccessPort,
        store_for: Callable[[ConversationAccess], BaseStore],
    ) -> None:
        self._access, self._store_for = access, store_for

    def batch(self, identity: ProductIdentity, body: StoreBatchDTO) -> list[Any]:
        access = self._access.resolve(identity)
        store_id = str(body.store_id)
        if (
            access.tenant_id != identity.tenant_id
            or access.actor_id != identity.actor_id
            or access.role not in {"owner", "hq_admin"}
            or store_id not in access.authorized_store_ids
        ):
            raise PermissionDenied("agent store requires current owner scope")
        return self._store_for(access).batch(decode_store_operations(store_id, body.operations))


def decode_store_operations(store_id: str, operations: list[StoreOperationDTO]) -> list[Op]:
    ops: list[Op] = []
    for row in operations:
        namespace = tuple(row.namespace)
        shared = namespace == ("shared",)
        if not (
            shared
            or len(namespace) >= 2
            and namespace[0] in {"store", "ledger"}
            and namespace[1] == store_id
        ):
            raise PermissionDenied("agent store namespace is outside the authenticated store")
        if row.op == "put" and shared:
            raise PermissionDenied("agent transport cannot overwrite shared source material")
        if row.op in {"get", "put"} and (not row.key or not row.key.strip()):
            raise ValueError("store operation requires a key")
        if row.op == "get":
            assert row.key is not None
            ops.append(GetOp(namespace, row.key))
        elif row.op == "put":
            assert row.key is not None
            ops.append(PutOp(namespace, row.key, row.value))
        else:
            ops.append(SearchOp(namespace, row.filter, row.limit, row.offset))
    # The HTTP contract already rejects every namespace outside store/ledger/shared.
    # Do not import agent-internal adapters through the API boundary.
    return ops


def _wire(value: Any) -> Any:
    if isinstance(value, Item):
        return {
            "namespace": list(value.namespace),
            "key": value.key,
            "value": value.value,
            "created_at": value.created_at.isoformat(),
            "updated_at": value.updated_at.isoformat(),
            **({"score": value.score} if hasattr(value, "score") else {}),
        }
    if isinstance(value, list):
        return [_wire(item) for item in value]
    return value


def create_agent_store_router(
    *,
    service: AgentStoreService | None,
    identity_resolver: IdentityResolver | None,
) -> APIRouter:
    import logging

    router = APIRouter(prefix="/v1/agent-store")
    log = logging.getLogger(__name__)

    @router.post("/batch", response_model=StoreBatchResultDTO)
    def batch(body: StoreBatchDTO, request: Request, response: Response) -> StoreBatchResultDTO:
        response.headers["Cache-Control"] = "private, no-store"
        if identity_resolver is None or service is None:
            raise HTTPException(503, detail="agent_store_not_configured")
        identity = resolve_http_product_identity(
            request,
            identity_resolver,
            log,
            "agent store identity unavailable",
        )
        try:
            return StoreBatchResultDTO(results=_wire(service.batch(identity, body)))
        except PermissionDenied:
            raise HTTPException(403, detail="forbidden") from None
        except ValueError:
            raise HTTPException(422, detail="invalid_store_operation") from None

    return router
