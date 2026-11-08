"""Authenticated workflow authoring, shared with the manager's typed tools."""

import logging
from collections.abc import Callable
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.entities.store_workflow import (
    WorkflowConflict,
    WorkflowNotFound,
    WorkflowUnavailable,
)
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.store_workflows")


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateWorkflowDTO(_Body):
    command_id: UUID
    definition: dict[str, Any]
    layout: dict[str, Any] = Field(default_factory=lambda: {"positions": []})


class SaveWorkflowDraftDTO(_Body):
    command_id: UUID
    expected_revision: Annotated[int, Field(strict=True, ge=1)]
    definition: dict[str, Any]


class SaveWorkflowLayoutDTO(_Body):
    command_id: UUID
    expected_revision: Annotated[int, Field(strict=True, ge=1)]
    layout: dict[str, Any]


class ValidateWorkflowDTO(_Body):
    draft_revision: Annotated[int, Field(strict=True, ge=1)]


class ActivateWorkflowDTO(ValidateWorkflowDTO):
    command_id: UUID
    expected_active_revision: Annotated[int, Field(strict=True, ge=1)] | None
    expected_control_version: Annotated[int, Field(strict=True, ge=0)]


class ControlWorkflowDTO(_Body):
    command_id: UUID
    expected_active_revision: Annotated[int, Field(strict=True, ge=1)] | None
    action: Literal["pause", "resume", "stop"]
    expected_control_version: Annotated[int, Field(strict=True, ge=0)]
    expected_draft_revision: Annotated[int, Field(strict=True, ge=1)] | None = None


class RunWorkflowDTO(ValidateWorkflowDTO):
    command_id: UUID


class TrialWorkflowDTO(RunWorkflowDTO):
    business_date: date
    synthetic_inputs: dict[str, Any]


class CheckWorkflowDTO(ValidateWorkflowDTO):
    business_date: date


class CloseWorkflowChangeDTO(_Body):
    command_id: UUID


class WorkflowIssueDTO(BaseModel):
    code: str
    path: str
    message: str


class WorkflowValidationDTO(BaseModel):
    valid: bool
    issues: list[WorkflowIssueDTO]


class WorkflowDTO(BaseModel):
    workflow_id: str
    store_id: str
    draft_revision: int
    active_revision: int | None
    layout_revision: int
    state: Literal["draft", "active", "paused", "stopped"]
    title: str
    definition: dict[str, Any]
    layout: dict[str, Any]
    semantic_digest: str
    validation: WorkflowValidationDTO
    updated_at: str
    control_version: int
    cancellation_epoch: int
    schedule: dict[str, Any]


class WorkflowPageDTO(BaseModel):
    workflows: list[WorkflowDTO]


def _invoke(operation: Callable[[], Any]) -> Any:
    try:
        return operation()
    except (PermissionDenied, CrossTenantAccess) as exc:
        raise HTTPException(
            403, detail={"code": "forbidden", "message": "현재 매장에 접근할 수 없습니다."}
        ) from exc
    except WorkflowNotFound as exc:
        raise HTTPException(
            404, detail={"code": "workflow_not_found", "message": str(exc)}
        ) from exc
    except WorkflowConflict as exc:
        raise HTTPException(409, detail={"code": "workflow_conflict", "message": str(exc)}) from exc
    except InvalidValue as exc:
        raise HTTPException(422, detail={"code": "invalid_workflow", "message": str(exc)}) from exc
    except WorkflowUnavailable as exc:
        raise HTTPException(
            503, detail={"code": "workflow_unavailable", "message": str(exc)}
        ) from exc
    except DatabaseError as exc:
        _log.warning("workflow database unavailable", exc_info=True)
        raise HTTPException(
            503,
            detail={"code": "workflow_unavailable", "message": "업무 저장소에 연결할 수 없습니다."},
        ) from exc


def create_store_workflows_router(
    *, service: StoreWorkflowService | None, identity_resolver: IdentityResolver | None
) -> APIRouter:
    def identity(request: Request, response: Response) -> ProductIdentity:
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Vary"] = "Authorization"
        if identity_resolver is None:
            raise HTTPException(503, detail="identity_not_configured")
        current = resolve_http_product_identity(
            request, identity_resolver, _log, "workflow identity unavailable"
        )
        if current.role not in {"owner", "hq_admin", "store_manager"}:
            raise HTTPException(403, detail="forbidden")
        if service is None:
            raise HTTPException(503, detail="workflows_not_configured")
        if set(request.query_params) - {"store_id"}:
            raise HTTPException(422, detail="invalid_workflow_query")
        return current

    router = APIRouter(prefix="/v1/manager", dependencies=[Depends(identity)])

    @router.get("/workflow-capabilities")
    def capabilities(store_id: UUID, current: Annotated[ProductIdentity, Depends(identity)]) -> Any:
        assert service is not None
        return _invoke(lambda: service.capabilities(current, str(store_id)))

    @router.get("/workflows", response_model=WorkflowPageDTO)
    def page(store_id: UUID, current: Annotated[ProductIdentity, Depends(identity)]) -> Any:
        assert service is not None
        return {"workflows": _invoke(lambda: service.list(current, str(store_id)))}

    @router.post("/workflows", response_model=WorkflowDTO)
    def create(
        body: CreateWorkflowDTO,
        store_id: UUID,
        current: Annotated[ProductIdentity, Depends(identity)],
    ) -> Any:
        assert service is not None
        return _invoke(
            lambda: service.create(
                current,
                str(store_id),
                command_id=str(body.command_id),
                definition=body.definition,
                layout=body.layout,
            )
        )

    @router.get("/workflows/{workflow_id}", response_model=WorkflowDTO)
    def get(
        workflow_id: UUID, store_id: UUID, current: Annotated[ProductIdentity, Depends(identity)]
    ) -> Any:
        assert service is not None
        return _invoke(lambda: service.get(current, str(store_id), str(workflow_id)))

    @router.patch("/workflows/{workflow_id}/draft", response_model=WorkflowDTO)
    def draft(
        workflow_id: UUID,
        store_id: UUID,
        body: SaveWorkflowDraftDTO,
        current: Annotated[ProductIdentity, Depends(identity)],
    ) -> Any:
        assert service is not None
        return _invoke(
            lambda: service.save_draft(
                current,
                str(store_id),
                str(workflow_id),
                command_id=str(body.command_id),
                expected_revision=body.expected_revision,
                definition=body.definition,
            )
        )

    @router.patch("/workflows/{workflow_id}/layout", response_model=WorkflowDTO)
    def layout(
        workflow_id: UUID,
        store_id: UUID,
        body: SaveWorkflowLayoutDTO,
        current: Annotated[ProductIdentity, Depends(identity)],
    ) -> Any:
        assert service is not None
        return _invoke(
            lambda: service.save_layout(
                current,
                str(store_id),
                str(workflow_id),
                command_id=str(body.command_id),
                expected_revision=body.expected_revision,
                layout=body.layout,
            )
        )

    @router.post("/workflows/{workflow_id}/validate")
    def validate(
        workflow_id: UUID,
        store_id: UUID,
        body: ValidateWorkflowDTO,
        current: Annotated[ProductIdentity, Depends(identity)],
    ) -> Any:
        assert service is not None
        return _invoke(
            lambda: service.validate(
                current, str(store_id), str(workflow_id), draft_revision=body.draft_revision
            )
        )

    @router.post("/workflows/{workflow_id}/activate", response_model=WorkflowDTO)
    def activate(
        workflow_id: UUID,
        store_id: UUID,
        body: ActivateWorkflowDTO,
        current: Annotated[ProductIdentity, Depends(identity)],
    ) -> Any:
        assert service is not None
        return _invoke(
            lambda: service.activate(
                current,
                str(store_id),
                str(workflow_id),
                command_id=str(body.command_id),
                draft_revision=body.draft_revision,
                expected_active_revision=body.expected_active_revision,
                expected_control_version=body.expected_control_version,
            )
        )

    @router.post("/workflows/{workflow_id}/control", response_model=WorkflowDTO)
    def control(
        workflow_id: UUID,
        store_id: UUID,
        body: ControlWorkflowDTO,
        current: Annotated[ProductIdentity, Depends(identity)],
    ) -> Any:
        assert service is not None
        return _invoke(
            lambda: service.control(
                current,
                str(store_id),
                str(workflow_id),
                command_id=str(body.command_id),
                expected_active_revision=body.expected_active_revision,
                action=body.action,
                expected_control_version=body.expected_control_version,
                expected_draft_revision=body.expected_draft_revision,
            )
        )

    @router.get("/workflows/{workflow_id}/revisions")
    def revisions(
        workflow_id: UUID, store_id: UUID, current: Annotated[ProductIdentity, Depends(identity)]
    ) -> Any:
        assert service is not None
        return {
            "revisions": _invoke(
                lambda: service.revisions(current, str(store_id), str(workflow_id))
            )
        }

    @router.get("/workflows/{workflow_id}/runs")
    def runs(
        workflow_id: UUID, store_id: UUID, current: Annotated[ProductIdentity, Depends(identity)]
    ) -> Any:
        assert service is not None
        return {"runs": _invoke(lambda: service.runs(current, str(store_id), str(workflow_id)))}

    @router.post("/workflows/{workflow_id}/runs", status_code=202)
    def run(
        workflow_id: UUID,
        store_id: UUID,
        body: RunWorkflowDTO,
        current: Annotated[ProductIdentity, Depends(identity)],
    ) -> Any:
        assert service is not None
        return _invoke(
            lambda: service.submit_run(
                current,
                str(store_id),
                str(workflow_id),
                command_id=str(body.command_id),
                draft_revision=body.draft_revision,
            )
        )

    @router.post("/workflows/{workflow_id}/check")
    def check(
        workflow_id: UUID,
        store_id: UUID,
        body: CheckWorkflowDTO,
        current: Annotated[ProductIdentity, Depends(identity)],
    ) -> Any:
        assert service is not None
        return _invoke(
            lambda: service.check(
                current,
                str(store_id),
                str(workflow_id),
                draft_revision=body.draft_revision,
                business_date=body.business_date,
            )
        )

    @router.get("/workflows/{workflow_id}/changes")
    def changes(
        workflow_id: UUID, store_id: UUID, current: Annotated[ProductIdentity, Depends(identity)]
    ) -> Any:
        assert service is not None
        return {
            "changes": _invoke(lambda: service.changes(current, str(store_id), str(workflow_id)))
        }

    @router.post("/workflows/{workflow_id}/changes/{change_id}/{action}")
    def close_change(
        workflow_id: UUID,
        change_id: UUID,
        action: Literal["undo", "cancel"],
        store_id: UUID,
        body: CloseWorkflowChangeDTO,
        current: Annotated[ProductIdentity, Depends(identity)],
    ) -> Any:
        assert service is not None
        handler = service.undo_change if action == "undo" else service.cancel_change
        return _invoke(
            lambda: handler(
                current,
                str(store_id),
                str(workflow_id),
                str(change_id),
                command_id=str(body.command_id),
            )
        )

    @router.get("/workflows/{workflow_id}/trials")
    def trials(
        workflow_id: UUID, store_id: UUID, current: Annotated[ProductIdentity, Depends(identity)]
    ) -> Any:
        assert service is not None
        return {"trials": _invoke(lambda: service.trials(current, str(store_id), str(workflow_id)))}

    @router.post("/workflows/{workflow_id}/trials")
    def trial(
        workflow_id: UUID,
        store_id: UUID,
        body: TrialWorkflowDTO,
        current: Annotated[ProductIdentity, Depends(identity)],
    ) -> Any:
        assert service is not None
        return _invoke(
            lambda: service.submit_trial(
                current,
                str(store_id),
                str(workflow_id),
                command_id=str(body.command_id),
                draft_revision=body.draft_revision,
                business_date=body.business_date,
                synthetic_inputs=body.synthetic_inputs,
            )
        )

    return router
