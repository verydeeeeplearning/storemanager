"""Retained private questions on the manager conversation surface."""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_agent_questions import ManagerAgentQuestions
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.persistence.manager_case_repository import ManagerCaseConflict

_log = logging.getLogger("storeos.api.manager_questions")


class ManagerAgentQuestionDTO(BaseModel):
    note_id: str
    case_id: str
    store_id: str
    kind: Literal["question"]
    result_ref: str
    body: str
    created_at: datetime
    conflicting_instructions: bool


class ManagerAgentQuestionsPageDTO(BaseModel):
    items: list[ManagerAgentQuestionDTO]


class ManagerQuestionReplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    body: str = Field(strict=True, min_length=1, max_length=2000)
    conversation_id: UUID | None = None


class ManagerQuestionReplyDTO(BaseModel):
    note_id: str
    case_id: str
    store_id: str
    response_ref: str
    case_version: int
    next_check_at: datetime


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"


def create_manager_questions_router(
    *, service: ManagerAgentQuestions | None, identity_resolver: IdentityResolver | None
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager/questions", dependencies=[Depends(_private)])

    @router.get("", response_model=ManagerAgentQuestionsPageDTO)
    def questions(
        request: Request,
        store_id: Annotated[UUID, Query()],
        case_id: Annotated[UUID | None, Query()] = None,
    ) -> ManagerAgentQuestionsPageDTO:
        if identity_resolver is None:
            raise HTTPException(503, detail="identity_not_configured")
        identity = resolve_http_product_identity(
            request, identity_resolver, _log, "question identity unavailable"
        )
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise HTTPException(403, detail="forbidden")
        if service is None:
            raise HTTPException(503, detail="questions_not_configured")
        if set(request.query_params) - {"store_id", "case_id"}:
            raise HTTPException(422, detail="invalid_questions")
        try:
            notes = (
                service.list(identity, store_id=str(store_id), case_id=str(case_id))
                if case_id is not None
                else service.list(identity, store_id=str(store_id))
            )
            return ManagerAgentQuestionsPageDTO(
                items=[ManagerAgentQuestionDTO.model_validate(asdict(note)) for note in notes]
            )
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_questions") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="questions_unavailable") from exc

    @router.post("/{note_id}/reply", response_model=ManagerQuestionReplyDTO)
    def reply(
        request: Request,
        note_id: UUID,
        body: ManagerQuestionReplyBody,
        idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
    ) -> ManagerQuestionReplyDTO:
        if identity_resolver is None or service is None:
            raise HTTPException(503, detail="questions_not_configured")
        identity = resolve_http_product_identity(
            request, identity_resolver, _log, "question reply identity unavailable"
        )
        if request.query_params:
            raise HTTPException(422, detail="invalid_questions")
        try:
            result = service.reply(
                identity,
                note_id=str(note_id),
                store_id=str(body.store_id),
                body=body.body,
                idempotency_key=idempotency_key,
                **({"conversation_id": str(body.conversation_id)} if body.conversation_id else {}),
            )
            return ManagerQuestionReplyDTO.model_validate(asdict(result))
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except (IllegalTransition, ManagerCaseConflict) as exc:
            raise HTTPException(409, detail="question_changed") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_questions") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="questions_unavailable") from exc

    return router
