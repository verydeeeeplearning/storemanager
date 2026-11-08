"""Retained private draft snapshots; saving one does not submit any work."""

import logging
from dataclasses import asdict
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_conversation_drafts import ManagerConversationDrafts
from src.domain.entities.manager_conversation_draft import (
    ConversationDraft,
    ConversationReplyTarget,
    PendingConversationReply,
    PendingConversationSend,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.manager_drafts")


class PendingDraftBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_message_id: UUID
    idempotency_key: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=2000)
    expected_version: int = Field(gt=0, le=2147483647, strict=True)
    selected_store_id: UUID | None = None
    interaction_mode: Literal["autonomous", "collaborative"] | None = None
    interaction_choice_required: bool = Field(default=False, strict=True)
    target_case_id: UUID | None = None
    selected_workflow_id: UUID | None = None
    expected_workflow_revision: int | None = Field(default=None, gt=0, le=2147483647, strict=True)

    def domain(self) -> PendingConversationSend:
        return PendingConversationSend(
            str(self.client_message_id),
            self.idempotency_key,
            self.message,
            self.expected_version,
            str(self.selected_store_id) if self.selected_store_id else None,
            self.interaction_mode,
            self.interaction_choice_required,
            target_case_id=str(self.target_case_id) if self.target_case_id else None,
            selected_workflow_id=str(self.selected_workflow_id)
            if self.selected_workflow_id
            else None,
            expected_workflow_revision=self.expected_workflow_revision,
        )


class ReplyDraftTargetBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["facts", "feedback"]
    note_id: UUID
    case_id: UUID
    store_id: UUID
    artifact_ref: str | None = Field(default=None, max_length=512)
    interaction_version: int | None = Field(default=None, gt=0, le=2147483647, strict=True)

    def domain(self) -> ConversationReplyTarget:
        return ConversationReplyTarget(
            self.kind,
            str(self.note_id),
            str(self.case_id),
            str(self.store_id),
            self.artifact_ref,
            self.interaction_version,
        )


class PendingReplyDraftBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: ReplyDraftTargetBody
    body: str = Field(min_length=1, max_length=2000, strict=True)
    idempotency_key: str = Field(min_length=1, max_length=200)

    def domain(self) -> PendingConversationReply:
        return PendingConversationReply(self.target.domain(), self.body, self.idempotency_key)


class DraftBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=2000)
    pending: list[PendingDraftBody] = Field(max_length=10)
    selected_store_id: UUID | None = None
    interaction_mode: Literal["autonomous", "collaborative"] | None = None
    expected_version: int = Field(ge=0, le=2147483647, strict=True)
    reply_target: ReplyDraftTargetBody | None = None
    pending_reply: PendingReplyDraftBody | None = None
    target_case_id: UUID | None = None
    selected_workflow_id: UUID | None = None
    expected_workflow_revision: int | None = Field(default=None, gt=0, le=2147483647, strict=True)


class ConversationDraftDTO(BaseModel):
    draft: ConversationDraft | None


def create_manager_conversation_drafts_router(
    *,
    service: ManagerConversationDrafts | None,
    identity_resolver: IdentityResolver | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager/conversations")

    def invoke(
        request: Request,
        response: Response,
        conversation_id: UUID,
        body: DraftBody | None = None,
        key: str = "",
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Vary"] = "Authorization"
        if service is None or identity_resolver is None:
            raise HTTPException(503, detail="draft_not_configured")
        try:
            identity = resolve_http_product_identity(
                request, identity_resolver, _log, "draft identity unavailable"
            )
            if body is None:
                item = service.get(identity, str(conversation_id))
            else:
                options: dict[str, Any] = {}
                if body.target_case_id is not None:
                    options["target_case_id"] = str(body.target_case_id)
                if body.selected_workflow_id is not None:
                    options["selected_workflow_id"] = str(body.selected_workflow_id)
                if body.expected_workflow_revision is not None:
                    options["expected_workflow_revision"] = body.expected_workflow_revision
                item = service.save(
                    identity,
                    str(conversation_id),
                    text=body.text,
                    pending=tuple(value.domain() for value in body.pending),
                    selected_store_id=str(body.selected_store_id)
                    if body.selected_store_id
                    else None,
                    interaction_mode=body.interaction_mode,
                    expected_version=body.expected_version,
                    idempotency_key=key,
                    reply_target=body.reply_target.domain() if body.reply_target else None,
                    pending_reply=body.pending_reply.domain() if body.pending_reply else None,
                    **options,
                )
            return {"draft": asdict(item) if item is not None else None}
        except PermissionDenied as exc:
            raise HTTPException(404, detail="conversation_not_found") from exc
        except ManagerContractConflict as exc:
            raise HTTPException(409, detail="draft_changed") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_draft") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="draft_unavailable") from exc

    @router.get("/{conversation_id}/draft", response_model=ConversationDraftDTO)
    def get(conversation_id: UUID, request: Request, response: Response) -> dict:
        return invoke(request, response, conversation_id)

    @router.put("/{conversation_id}/draft", response_model=ConversationDraftDTO)
    def save(
        conversation_id: UUID,
        body: DraftBody,
        request: Request,
        response: Response,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
    ) -> dict:
        return invoke(request, response, conversation_id, body, idempotency_key)

    return router
