"""PLAN68 private durable conversation HTTP boundary; business execution stays separate."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, Literal, NoReturn, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import (
    ManagerConversation,
    MessageAcceptedReceipt,
    MessageProcessingStatus,
)
from src.domain.entities.manager_conversation_activity import ConversationActivity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.redacted_summary import MAX_SUMMARY_BYTES
from src.domain.entities.store_workflow import validate_workflow_selection
from src.domain.errors import (
    AgentRuntimeUnavailable,
    IllegalTransition,
    InvalidValue,
    PermissionDenied,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.manager_conversations")
_INITIAL_ROLES = frozenset({"owner", "hq_admin", "store_manager"})


class ManagerConversationService(Protocol):
    """The service owns current authorization, privacy preparation and atomic persistence."""

    def create(
        self, identity: ProductIdentity, *, store_ids: tuple[str, ...], idempotency_key: str
    ) -> ManagerConversation: ...

    def get(self, identity: ProductIdentity, conversation_id: str) -> ManagerConversation: ...

    def activities(
        self, identity: ProductIdentity, conversation_id: str, *, cursor: str | None, limit: int
    ) -> dict[str, Any]: ...

    def conversations(
        self, identity: ProductIdentity, *, cursor: str | None, limit: int
    ) -> dict[str, Any]: ...

    def append(
        self,
        identity: ProductIdentity,
        conversation_id: str,
        *,
        client_message_id: str,
        message: str,
        expected_version: int,
        idempotency_key: str,
        selected_store_id: str | None = None,
        interaction_mode: str | None = None,
        interaction_choice_required: bool = False,
        target_case_id: str | None = None,
        selected_workflow_id: str | None = None,
        expected_workflow_revision: int | None = None,
    ) -> MessageAcceptedReceipt: ...

    def messages(
        self,
        identity: ProductIdentity,
        conversation_id: str,
        *,
        cursor: str | None,
        limit: int,
        latest: bool = False,
        before_sequence: int | None = None,
        anchor_message_id: str | None = None,
    ) -> dict[str, Any]: ...


class ManagerConversationCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    store_ids: list[UUID] = Field(min_length=1, max_length=100)

    @field_validator("store_ids")
    @classmethod
    def unique_stores(cls, values: list[UUID]) -> list[UUID]:
        if len(values) != len(set(values)):
            raise ValueError("store_ids must be unique")
        return values


class ManagerConversationMessageBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selected_store_id: UUID | None = None
    interaction_mode: Literal["autonomous", "collaborative"] | None = None
    interaction_choice_required: bool = Field(default=False, strict=True)
    target_case_id: UUID | None = None
    selected_workflow_id: UUID | None = None
    expected_workflow_revision: int | None = Field(default=None, gt=0, le=2147483647, strict=True)

    client_message_id: UUID
    message: str = Field(min_length=1, max_length=MAX_SUMMARY_BYTES)
    expected_version: int = Field(gt=0, strict=True)

    @model_validator(mode="after")
    def distinct_task_target(self) -> ManagerConversationMessageBody:
        try:
            validate_workflow_selection(
                str(self.selected_workflow_id) if self.selected_workflow_id else None,
                self.expected_workflow_revision,
                selected_store_id=str(self.selected_store_id) if self.selected_store_id else None,
                target_case_id=str(self.target_case_id) if self.target_case_id else None,
                interaction_mode=self.interaction_mode,
                interaction_choice_required=self.interaction_choice_required,
            )
        except InvalidValue as exc:
            raise ValueError(str(exc)) from exc
        if self.target_case_id is not None and (
            self.interaction_mode is not None or self.interaction_choice_required
        ):
            raise ValueError("an existing Task message cannot declare a new Task choice")
        return self

    @field_validator("message")
    @classmethod
    def bounded_message(cls, value: str) -> str:
        if not value.strip() or len(value.encode("utf-8")) > MAX_SUMMARY_BYTES:
            raise ValueError("message must be nonblank and within the UTF-8 byte limit")
        # The service applies privacy preparation; validation is not a redaction proof.
        return value


class ManagerConversationCreatedDTO(BaseModel):
    conversation_id: str
    version: int
    last_sequence: int


class ManagerConversationDetailDTO(ManagerConversationCreatedDTO):
    store_ids: list[str]
    status: Literal["active", "archived"]
    created_at: datetime
    updated_at: datetime
    expires_at: datetime


class ManagerConversationPageDTO(BaseModel):
    items: list[ManagerConversationDetailDTO]
    next_cursor: str | None


class ManagerMessageProcessingDTO(BaseModel):
    status: MessageProcessingStatus
    result_message_id: str | None
    error_code: str | None


class ManagerMessageAcceptedDTO(BaseModel):
    message_id: str
    client_message_id: str
    conversation_id: str
    sequence: int
    conversation_version: int
    accepted_at: datetime
    processing: ManagerMessageProcessingDTO


class ManagerConversationMessageDTO(BaseModel):
    message_id: str
    client_message_id: str | None = None
    target_case_id: str | None = None
    selected_workflow_id: str | None = None
    expected_workflow_revision: int | None = None
    workflow_run_id: str | None = None
    sequence: int
    role: Literal["user", "assistant"]
    text: str
    created_at: datetime
    processing: ManagerMessageProcessingDTO | None = None
    agent_running: bool = False


class ManagerConversationMessagePageDTO(BaseModel):
    items: list[ManagerConversationMessageDTO]
    next_cursor: str | None
    has_previous: bool = False
    # PLAN68 D68-17: true when a message here still waits and the tick has not succeeded
    # recently. It describes the worker, not the message, so it never marks a message failed.
    processing_delayed: bool = False


class ManagerConversationActivityPageDTO(BaseModel):
    items: list[ConversationActivity]
    next_cursor: str | None
    as_of: datetime


def _idempotency_key(value: str) -> str:
    if not value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise InvalidValue("idempotency key must be nonblank printable text")
    return value


def _created(conversation: ManagerConversation) -> ManagerConversationCreatedDTO:
    return ManagerConversationCreatedDTO(
        conversation_id=conversation.conversation_id,
        version=conversation.version,
        last_sequence=conversation.last_sequence,
    )


def _detail(conversation: ManagerConversation) -> ManagerConversationDetailDTO:
    return ManagerConversationDetailDTO.model_validate(
        {
            **_created(conversation).model_dump(),
            "store_ids": list(conversation.store_ids),
            "status": conversation.status,
            "created_at": conversation.created_at,
            "updated_at": conversation.updated_at,
            "expires_at": conversation.expires_at,
        }
    )


def _accepted(receipt: MessageAcceptedReceipt) -> ManagerMessageAcceptedDTO:
    return ManagerMessageAcceptedDTO(
        message_id=receipt.message_id,
        client_message_id=receipt.client_message_id,
        conversation_id=receipt.conversation_id,
        sequence=receipt.sequence,
        conversation_version=receipt.conversation_version,
        accepted_at=receipt.accepted_at,
        processing=ManagerMessageProcessingDTO(
            status=receipt.processing.status,
            result_message_id=receipt.processing.result_message_id,
            error_code=receipt.processing.error_code,
        ),
    )


def _private_response_headers(response: Response) -> None:
    """Do not let a response cache outlive server retention or owner authorization."""
    response.headers["Cache-Control"] = "private, no-store"
    vary = response.headers.get("Vary", "")
    if "authorization" not in {part.strip().lower() for part in vary.split(",")}:
        response.headers["Vary"] = f"{vary}, Authorization" if vary else "Authorization"


def create_manager_conversations_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: ManagerConversationService | None,
    processing_configured: Callable[[], bool] | None = None,
    processing_delayed: Callable[[], bool] | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager", dependencies=[Depends(_private_response_headers)])

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        resolved = resolve_http_product_identity(
            request, identity_resolver, _log, "manager identity verification unavailable"
        )
        if resolved.role not in _INITIAL_ROLES:
            raise HTTPException(status_code=403, detail="forbidden")
        return resolved

    def configured() -> ManagerConversationService:
        if service is None:
            raise HTTPException(status_code=503, detail="manager_conversations_not_configured")
        return service

    def require_processing() -> None:
        try:
            ready = processing_configured is not None and processing_configured() is True
        except Exception:  # noqa: BLE001 — a failed readiness probe cannot open intake.
            _log.warning("manager message processor readiness unavailable")
            ready = False
        if not ready:
            raise HTTPException(status_code=503, detail="manager_message_processing_not_configured")

    def worker_delayed() -> bool:
        if processing_delayed is None:
            return False
        try:
            return processing_delayed() is True
        except Exception as exc:  # noqa: BLE001 — an unknown liveness is not reported as healthy.
            _log.warning("manager worker liveness unavailable (%s)", type(exc).__name__)
            return True

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, DatabaseError):
            # PostgreSQL diagnostics can contain the rejected private row.
            _log.warning("manager conversation database failure (%s)", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail="manager_conversation_unavailable"
            ) from None
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=404, detail="conversation_not_found") from exc
        if isinstance(exc, (ManagerContractConflict, IllegalTransition)):
            raise HTTPException(status_code=409, detail="manager_conversation_conflict") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_conversation_request") from exc
        if isinstance(exc, AgentRuntimeUnavailable):
            raise HTTPException(status_code=503, detail="manager_conversation_unavailable") from exc
        raise exc

    @router.post("/conversations", response_model=ManagerConversationCreatedDTO, status_code=201)
    def create_conversation(
        body: ManagerConversationCreateBody,
        request: Request,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
    ) -> ManagerConversationCreatedDTO:
        try:
            caller = identity(request)
            key = _idempotency_key(idempotency_key)
            return _created(
                configured().create(
                    caller,
                    store_ids=tuple(str(value) for value in body.store_ids),
                    idempotency_key=key,
                )
            )
        except Exception as exc:
            translate(exc)

    @router.get("/conversations", response_model=ManagerConversationPageDTO)
    def list_conversations(
        request: Request,
        cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> ManagerConversationPageDTO:
        try:
            caller = identity(request)
            page = configured().conversations(caller, cursor=cursor, limit=limit)
            return ManagerConversationPageDTO(
                items=[_detail(item) for item in page["items"]], next_cursor=page["next_cursor"]
            )
        except Exception as exc:
            translate(exc)

    @router.get("/conversations/{conversation_id}", response_model=ManagerConversationDetailDTO)
    def get_conversation(conversation_id: UUID, request: Request) -> ManagerConversationDetailDTO:
        try:
            caller = identity(request)
            return _detail(configured().get(caller, str(conversation_id)))
        except Exception as exc:
            translate(exc)

    @router.post(
        "/conversations/{conversation_id}/messages",
        response_model=ManagerMessageAcceptedDTO,
        status_code=201,
    )
    def append_message(
        conversation_id: UUID,
        body: ManagerConversationMessageBody,
        request: Request,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
    ) -> ManagerMessageAcceptedDTO:
        try:
            caller = identity(request)
            key = _idempotency_key(idempotency_key)
            current_service = configured()
            require_processing()
            options: dict[str, Any] = {}
            if body.selected_store_id is not None:
                options["selected_store_id"] = str(body.selected_store_id)
            if body.interaction_mode is not None:
                options["interaction_mode"] = body.interaction_mode
            if body.interaction_choice_required:
                options["interaction_choice_required"] = True
            if body.target_case_id is not None:
                options["target_case_id"] = str(body.target_case_id)
            if body.selected_workflow_id is not None:
                options["selected_workflow_id"] = str(body.selected_workflow_id)
                options["expected_workflow_revision"] = body.expected_workflow_revision
            return _accepted(
                current_service.append(
                    caller,
                    str(conversation_id),
                    client_message_id=str(body.client_message_id),
                    message=body.message,
                    expected_version=body.expected_version,
                    idempotency_key=key,
                    **options,
                )
            )
        except Exception as exc:
            translate(exc)

    @router.get(
        "/conversations/{conversation_id}/messages",
        response_model=ManagerConversationMessagePageDTO,
    )
    def list_messages(
        conversation_id: UUID,
        request: Request,
        cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        latest: bool = False,
        before_sequence: Annotated[int | None, Query(ge=1, le=2147483647)] = None,
        anchor_message_id: UUID | None = None,
    ) -> ManagerConversationMessagePageDTO:
        try:
            caller = identity(request)
            options: dict[str, Any] = {}
            if latest:
                options["latest"] = True
            if before_sequence is not None:
                options["before_sequence"] = before_sequence
            if anchor_message_id is not None:
                options["anchor_message_id"] = str(anchor_message_id)
            page = configured().messages(
                caller, str(conversation_id), cursor=cursor, limit=limit, **options
            )
            dto = ManagerConversationMessagePageDTO.model_validate(page)
            waiting = any(
                item.agent_running
                or (
                    item.processing is not None
                    and item.processing.status in {"pending", "processing"}
                )
                for item in dto.items
            )
            return dto.model_copy(update={"processing_delayed": waiting and worker_delayed()})
        except Exception as exc:
            translate(exc)

    @router.get(
        "/conversations/{conversation_id}/activity",
        response_model=ManagerConversationActivityPageDTO,
    )
    def list_activity(
        conversation_id: UUID,
        request: Request,
        response: Response,
        cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "private, no-store"
        try:
            return configured().activities(
                identity(request), str(conversation_id), cursor=cursor, limit=limit
            )
        except Exception as exc:
            translate(exc)

    return router
