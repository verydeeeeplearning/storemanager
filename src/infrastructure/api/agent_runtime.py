"""Agent 서비스 전용 모델·도구 RPC. 일반 로그인으로 실행할 수 없습니다."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.agent_execution.port_service import (
    CallPayloadGone,
    CallUnconfirmed,
    RuntimePortService,
)


class RuntimeScopeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: UUID
    actor_id: UUID
    run_id: UUID


class RuntimeReceiptBody(RuntimeScopeBody):
    operation_ref: UUID
    call_id: str = Field(min_length=1, max_length=200)
    method: Literal[
        "model.complete", "model.classify", "model.embed", "tool", "store.batch", "notify.signal"
    ]


class RuntimeCallBody(RuntimeReceiptBody):
    payload: dict[str, Any]
    tool_name: str | None = Field(default=None, max_length=200)
    tool_schemas: list[dict[str, Any]] = Field(default_factory=list, max_length=300)
    model_route: Literal["identity", "review", "embedding"] = "identity"
    purpose: str = Field(default="store_monitor", max_length=100)


class RuntimeHeartbeatBody(RuntimeScopeBody):
    operation_ref: UUID


def create_agent_runtime_router(*, service: RuntimePortService | None) -> APIRouter:
    router = APIRouter(prefix="/v1/agent-runtime")

    def configured(request: Request, response: Response) -> RuntimePortService:
        response.headers["Cache-Control"] = "private, no-store"
        if service is None:
            raise HTTPException(503, "agent_runtime_not_configured")
        if not service.executions.service_token(request.headers.get("x-storeos-agent-service", "")):
            raise HTTPException(401, "agent_service_rejected")
        return service

    @router.post("/calls")
    def invoke(body: RuntimeCallBody, request: Request, response: Response) -> Any:
        current = configured(request, response)
        try:
            return current.invoke(body)
        except PermissionDenied:
            raise HTTPException(403, "runtime_authority_rejected") from None
        except CallPayloadGone:
            raise HTTPException(410, "runtime_response_gone") from None
        except CallUnconfirmed:
            raise HTTPException(409, "runtime_call_unconfirmed") from None
        except InvalidValue:
            raise HTTPException(409, "runtime_call_conflict") from None
        except Exception:
            raise HTTPException(503, "runtime_call_unconfirmed") from None

    @router.post("/receipts")
    def read(body: RuntimeReceiptBody, request: Request, response: Response) -> Any:
        current = configured(request, response)
        try:
            return current.read(body)
        except (PermissionDenied, InvalidValue):
            raise HTTPException(404, "runtime_receipt_unavailable") from None

    @router.post("/catalog")
    def catalog(body: RuntimeScopeBody, request: Request, response: Response) -> Any:
        current = configured(request, response)
        try:
            return current.catalog(body)
        except (PermissionDenied, InvalidValue):
            raise HTTPException(403, "runtime_authority_rejected") from None

    @router.post("/heartbeat")
    def heartbeat(body: RuntimeHeartbeatBody, request: Request, response: Response) -> Any:
        current = configured(request, response)
        try:
            current.heartbeat(body)
            return {"current": True}
        except PermissionDenied:
            raise HTTPException(403, "runtime_authority_rejected") from None

    return router
