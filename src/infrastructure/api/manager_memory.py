"""Owner memory HTTP surface; immutable approval decisions remain in the Inbox."""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Annotated, Literal, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.application.use_cases.manager_memory import ManagerMemoryService
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_memory import MAX_MEMORY_BYTES, ManagerMemory
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.memory_selection import (
    MEMORY_CONTEXT_BUDGET_BYTES,
    MEMORY_QUERY_BUDGET_BYTES,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.manager_memory")


class MemoryWriteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    store_id: UUID
    category: Literal["store_fact", "owner_preference", "behavior_rule"]
    text: str = Field(min_length=1, max_length=MAX_MEMORY_BYTES)

    @field_validator("text")
    @classmethod
    def bounded_text(cls, value: str) -> str:
        if not value.strip() or len(value.encode()) > MAX_MEMORY_BYTES:
            raise ValueError("memory text exceeds the bounded UTF-8 limit")
        return value


class MemoryEditBody(MemoryWriteBody):
    expected_version: int = Field(gt=0, strict=True)


class ManagerMemoryDTO(BaseModel):
    memory_id: str
    store_id: str
    category: Literal["store_fact", "owner_preference", "behavior_rule"]
    text: str
    version: int
    status: Literal["active", "pending_approval", "forgotten"]
    expires_at: str
    approval_id: str | None
    preview_hash: str | None
    review_status: Literal["not_required", "pending", "approved", "rejected", "stale"]


class ManagerMemoryPageDTO(BaseModel):
    items: list[ManagerMemoryDTO]


class ManagerMemoryContextDTO(BaseModel):
    context: str


def memory_dto(memory: ManagerMemory | ManagerMemoryDTO) -> ManagerMemoryDTO:
    if isinstance(memory, ManagerMemoryDTO):
        return memory
    payload = asdict(memory)
    payload["expires_at"] = memory.expires_at.isoformat()
    return ManagerMemoryDTO.model_validate(payload)


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"


def _fail(exc: Exception) -> NoReturn:
    if isinstance(exc, PermissionDenied):
        raise HTTPException(403, detail="forbidden") from exc
    if isinstance(exc, ManagerContractConflict):
        raise HTTPException(409, detail="memory_conflict") from exc
    if isinstance(exc, InvalidValue):
        raise HTTPException(422, detail="invalid_memory") from exc
    raise HTTPException(503, detail="memory_unavailable") from exc


def create_manager_memory_router(
    *,
    service: ManagerMemoryService | None,
    identity_resolver: IdentityResolver | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager/memories", dependencies=[Depends(_private)])

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(503, detail="identity_not_configured")
        value = resolve_http_product_identity(
            request, identity_resolver, _log, "memory identity verification unavailable"
        )
        if value.role not in {"owner", "hq_admin"}:
            raise HTTPException(403, detail="forbidden")
        return value

    def configured() -> ManagerMemoryService:
        if service is None:
            raise HTTPException(503, detail="memory_not_configured")
        return service

    def access(value: ProductIdentity, store_id: str) -> ConversationAccess:
        # This bounded lookup scope grants nothing; the repository checks the
        # current membership and canonical store on every transaction/replay.
        return ConversationAccess(
            value.tenant_id, value.actor_id, frozenset({store_id}), value.role
        )

    @router.get("/context", response_model=ManagerMemoryContextDTO)
    def memory_context(
        store_id: Annotated[UUID, Query()],
        request: Request,
        query: Annotated[str | None, Query(max_length=200)] = None,
        budget_bytes: Annotated[
            int, Query(ge=1, le=MEMORY_QUERY_BUDGET_BYTES)
        ] = MEMORY_CONTEXT_BUDGET_BYTES,
    ) -> ManagerMemoryContextDTO:
        try:
            owner = identity(request)
            return ManagerMemoryContextDTO(
                context=configured().context(
                    access(owner, str(store_id)),
                    store_id=str(store_id),
                    query=query,
                    budget_bytes=budget_bytes,
                )
            )
        except (PermissionDenied, InvalidValue, ManagerContractConflict, DatabaseError) as exc:
            _fail(exc)

    @router.get("", response_model=ManagerMemoryPageDTO)
    def list_memories(
        store_id: Annotated[UUID, Query()],
        request: Request,
    ) -> ManagerMemoryPageDTO:
        try:
            owner = identity(request)
            manager = configured()
            items = manager.list(access(owner, str(store_id)), store_id=str(store_id))
            return ManagerMemoryPageDTO(items=[memory_dto(item) for item in items])
        except (PermissionDenied, InvalidValue, ManagerContractConflict, DatabaseError) as exc:
            _fail(exc)

    @router.post("", response_model=ManagerMemoryDTO)
    def write_memory(
        body: MemoryWriteBody,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
        request: Request,
    ) -> ManagerMemoryDTO:
        try:
            owner = identity(request)
            manager = configured()
            return memory_dto(
                manager.save(
                    access(owner, str(body.store_id)),
                    store_id=str(body.store_id),
                    category=body.category,
                    text=body.text,
                    idempotency_key=idempotency_key,
                )
            )
        except (PermissionDenied, InvalidValue, ManagerContractConflict, DatabaseError) as exc:
            _fail(exc)

    @router.patch("/{memory_id}", response_model=ManagerMemoryDTO)
    def edit_memory(
        memory_id: UUID,
        body: MemoryEditBody,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
        request: Request,
    ) -> ManagerMemoryDTO:
        try:
            owner = identity(request)
            manager = configured()
            return memory_dto(
                manager.save(
                    access(owner, str(body.store_id)),
                    store_id=str(body.store_id),
                    category=body.category,
                    text=body.text,
                    idempotency_key=idempotency_key,
                    memory_id=str(memory_id),
                    expected_version=body.expected_version,
                )
            )
        except (PermissionDenied, InvalidValue, ManagerContractConflict, DatabaseError) as exc:
            _fail(exc)

    @router.delete("/{memory_id}", response_model=ManagerMemoryDTO)
    def forget_memory(
        memory_id: UUID,
        store_id: Annotated[UUID, Query()],
        expected_version: Annotated[int, Query(gt=0)],
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
        request: Request,
    ) -> ManagerMemoryDTO:
        try:
            owner = identity(request)
            manager = configured()
            return memory_dto(
                manager.forget(
                    access(owner, str(store_id)),
                    store_id=str(store_id),
                    memory_id=str(memory_id),
                    expected_version=expected_version,
                    idempotency_key=idempotency_key,
                )
            )
        except (PermissionDenied, InvalidValue, ManagerContractConflict, DatabaseError) as exc:
            _fail(exc)

    return router
