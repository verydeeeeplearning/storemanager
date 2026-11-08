"""P3 제품 접수와 내부 인가 API. client는 입력·모델·도구·재개 명령을 정하지 않습니다."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.agent_execution.registry import ExecutionRegistry


class StartExecutionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_run_id: UUID


class ResumeExecutionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_id: UUID


class ExecutionResult(BaseModel):
    model_config = ConfigDict(extra="allow")
    run_id: str


class AuthorityBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["authenticate", "current", "validate", "consume", "replay"]
    run_id: UUID
    tenant_id: UUID | None = None
    actor_id: UUID | None = None
    operation_ref: UUID | None = None
    ticket: str | None = Field(default=None, max_length=4096)
    bearer: str | None = Field(default=None, max_length=16384)
    action: str | None = None
    payload: dict[str, Any] | None = None
    native_run_id: UUID | None = None


def create_agent_execution_router(*, registry: ExecutionRegistry | None) -> APIRouter:
    router = APIRouter(prefix="/v1/manager/agent-executions")

    def configured() -> ExecutionRegistry:
        if registry is None:
            raise HTTPException(503, "agent_execution_not_configured")
        return registry

    def invoke(request: Request, callback: Callable[[Any, Any, str], Any], run_id: str) -> Any:
        reg = configured()
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        try:
            who = reg.user(token)
        except PermissionDenied:
            raise HTTPException(401, "execution_identity_required") from None
        try:
            return callback(reg.service(who, run_id), who, token)
        except PermissionDenied:
            raise HTTPException(404, "execution_unavailable") from None
        except InvalidValue:
            raise HTTPException(409, "execution_conflict") from None
        except ValueError:
            raise HTTPException(422, "invalid_execution_cursor") from None

    @router.post("", response_model=ExecutionResult, status_code=202)
    def start(body: StartExecutionBody, request: Request) -> Any:
        key = request.headers.get("idempotency-key", "")
        if not key or len(key) > 200 or any(ord(c) < 32 for c in key):
            raise HTTPException(422, "idempotency_key_required")
        return invoke(
            request,
            lambda svc, who, token: svc.start(who, str(body.source_run_id), key, token),
            str(body.source_run_id),
        )

    @router.get("/{run_id}", response_model=ExecutionResult)
    def view(run_id: UUID, request: Request, response: Response) -> Any:
        response.headers["Cache-Control"] = "private, no-store"
        return invoke(
            request, lambda svc, who, token: svc.view(who, str(run_id), token), str(run_id)
        )

    @router.post("/{run_id}/stop", response_model=ExecutionResult)
    def stop(run_id: UUID, request: Request) -> Any:
        return invoke(
            request, lambda svc, who, token: svc.stop(who, str(run_id), token), str(run_id)
        )

    @router.post("/{run_id}/resume", response_model=ExecutionResult, status_code=202)
    def resume(run_id: UUID, body: ResumeExecutionBody, request: Request) -> Any:
        return invoke(
            request,
            lambda svc, who, token: svc.resume(who, str(run_id), str(body.approval_id), token),
            str(run_id),
        )

    @router.get("/{run_id}/events")
    def stream(run_id: UUID, request: Request) -> Any:
        # Validate ownership now, before committing streaming response headers.
        def events(svc: Any, who: Any, token: str) -> StreamingResponse:
            svc.record(who, str(run_id))
            return StreamingResponse(
                svc.stream(who, str(run_id), token, request.headers.get("last-event-id")),
                media_type="text/event-stream",
                headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"},
            )

        return invoke(request, events, str(run_id))

    @router.post("/internal/authority", include_in_schema=False)
    def authority(body: AuthorityBody, request: Request) -> Any:
        reg = configured()
        if not reg.service_token(request.headers.get("x-storeos-agent-service", "")):
            raise HTTPException(401, "agent_service_rejected")
        try:
            if body.mode == "authenticate":
                return reg.authenticate(str(body.run_id), ticket=body.ticket, bearer=body.bearer)
            if body.mode == "current":
                if body.tenant_id is None or body.actor_id is None:
                    raise PermissionDenied("scope missing")
                return reg.current(
                    str(body.run_id),
                    str(body.tenant_id),
                    str(body.actor_id),
                    str(body.operation_ref) if body.operation_ref else None,
                )
            if body.mode == "replay":
                if not body.tenant_id or not body.actor_id or not body.ticket:
                    raise PermissionDenied("replay authority missing")
                if body.action not in {"check", "consume"}:
                    raise PermissionDenied("replay action missing")
                reg.current(str(body.run_id), str(body.tenant_id), str(body.actor_id))
                svc = reg.for_run(str(body.tenant_id), str(body.actor_id), str(body.run_id))
                if svc.replay is None:
                    raise PermissionDenied("replay owner unavailable")
                return svc.replay.validate(
                    svc.ledger.record(str(body.run_id)),
                    body.ticket,
                    consume=body.action == "consume",
                )
            if (
                body.mode == "consume"
                and body.operation_ref
                and body.tenant_id
                and body.actor_id
                and body.action
            ):
                return reg.native(
                    str(body.run_id),
                    str(body.tenant_id),
                    str(body.actor_id),
                    str(body.operation_ref),
                    body.action,
                    body.payload,
                    str(body.native_run_id) if body.native_run_id else None,
                )
            if body.ticket is None or body.action is None:
                raise PermissionDenied("operation missing")
            return reg.validate(
                str(body.run_id),
                body.ticket,
                body.action,
                body.payload,
                native_run_id=str(body.native_run_id) if body.native_run_id else None,
                consume=body.mode == "consume",
            )
        except (PermissionDenied, InvalidValue, LookupError, ValueError):
            raise HTTPException(403, "execution_authority_rejected") from None

    return router
