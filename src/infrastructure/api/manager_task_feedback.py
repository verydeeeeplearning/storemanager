"""Optional artifact feedback has a separate product contract from facts replies."""

import logging
from dataclasses import asdict
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_task_feedback import ManagerTaskFeedbackService
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.manager_agent_questions import ManagerQuestionReplyDTO

_log = logging.getLogger("storeos.api.manager_task_feedback")


class TaskFeedbackDTO(BaseModel):
    note_id: str
    case_id: str
    store_id: str
    artifact_ref: str
    interaction_version: int
    body: str
    created_at: datetime
    expires_at: datetime
    artifact_body: str
    artifact_created_at: datetime


class TaskFeedbackPageDTO(BaseModel):
    items: list[TaskFeedbackDTO]


class TaskFeedbackReplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    body: str = Field(min_length=1, max_length=2000, strict=True)
    artifact_ref: str = Field(min_length=1, max_length=512)
    expected_interaction_version: int = Field(gt=0, strict=True)
    conversation_id: UUID | None = None


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"


def create_manager_task_feedback_router(
    *,
    service: ManagerTaskFeedbackService | None,
    identity_resolver: IdentityResolver | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager/feedback", dependencies=[Depends(_private)])

    def invoke(request: Request, action):
        if service is None or identity_resolver is None:
            raise HTTPException(503, detail="feedback_not_configured")
        try:
            identity = resolve_http_product_identity(
                request, identity_resolver, _log, "feedback identity unavailable"
            )
            return action(service, identity)
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except (IllegalTransition, ManagerContractConflict) as exc:
            raise HTTPException(409, detail="feedback_changed") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_feedback") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="feedback_unavailable") from exc

    @router.get("", response_model=TaskFeedbackPageDTO)
    def list_feedback(
        request: Request,
        store_id: Annotated[UUID, Query()],
        case_id: Annotated[UUID | None, Query()] = None,
    ):
        def read(manager, identity):
            items = manager.list(
                identity, store_id=str(store_id), case_id=str(case_id) if case_id else None
            )
            return {
                "items": [
                    {
                        **asdict(item.binding),
                        "body": item.body,
                        "created_at": item.created_at,
                        "artifact_body": item.artifact_body,
                        "artifact_created_at": item.artifact_created_at,
                    }
                    for item in items
                ]
            }

        return invoke(request, read)

    @router.post("/{note_id}/reply", response_model=ManagerQuestionReplyDTO)
    def reply(
        note_id: UUID,
        body: TaskFeedbackReplyBody,
        request: Request,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
    ):
        return invoke(
            request,
            lambda manager, identity: asdict(
                manager.reply(
                    identity,
                    note_id=str(note_id),
                    store_id=str(body.store_id),
                    body=body.body,
                    artifact_ref=body.artifact_ref,
                    expected_interaction_version=body.expected_interaction_version,
                    conversation_id=str(body.conversation_id) if body.conversation_id else None,
                    idempotency_key=idempotency_key,
                )
            ),
        )

    return router
