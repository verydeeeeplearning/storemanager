"""Private review/confirm API. Acceptance receipt is distinct from current execution/head."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Any, Literal, NoReturn, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentKind,
    ManagerIntentPrivateReviewDetails,
)
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    ManagerIntentKind,
    intent_preview_hash,
)
from src.domain.entities.manager_intent_acceptance import (
    IntentAcceptanceStatus,
    IntentReviewState,
    ManagerIntentAcceptedReview,
    ManagerIntentCommandReceipt,
    ManagerIntentDismissal,
    ManagerIntentDismissRequest,
    ManagerIntentItemOutcome,
    ManagerIntentReview,
    ManagerIntentReviewItem,
)
from src.domain.entities.manager_recurring_acceptance import ManagerRecurringItemOutcome
from src.domain.entities.manager_recurring_intent import (
    ManagerRecurringIntentPayload,
    ResponsibilityRestartMode,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import (
    AgentRuntimeUnavailable,
    IllegalTransition,
    InvalidValue,
    PermissionDenied,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.manager_intents")


class ManagerIntentService(Protocol):
    def review_drafts(
        self, identity: ProductIdentity, message_id: str
    ) -> tuple[ManagerIntentReviewItem, ...]: ...

    def accepted_reviews(
        self, identity: ProductIdentity, items: tuple[ManagerIntentReviewItem, ...]
    ) -> tuple[ManagerIntentAcceptedReview, ...]: ...

    def dismiss(
        self,
        identity: ProductIdentity,
        request: ManagerIntentDismissRequest,
        *,
        idempotency_key: str,
    ) -> ManagerIntentDismissal: ...

    def confirm(
        self,
        identity: ProductIdentity,
        reviews: tuple[ManagerIntentReview, ...],
        *,
        idempotency_key: str,
    ) -> ManagerIntentCommandReceipt: ...


class IntentReviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft_version: int = Field(gt=0, strict=True)
    expected_version: int = Field(gt=0, strict=True)
    preview_hash: str = Field(pattern="^[0-9a-f]{64}$")
    resolved_target_refs: list[str] = Field(max_length=100)
    interaction_mode: Literal["autonomous", "collaborative"] | None = None

    def review(self, intent_id: str) -> ManagerIntentReview:
        return ManagerIntentReview(
            intent_id,
            self.draft_version,
            self.expected_version,
            self.preview_hash,
            tuple(self.resolved_target_refs),
            self.interaction_mode,
        )


class IntentBatchItem(IntentReviewBody):
    intent_id: UUID


class IntentBatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[IntentBatchItem] = Field(min_length=1, max_length=20)

    @field_validator("items")
    @classmethod
    def unique_items(cls, items: list[IntentBatchItem]) -> list[IntentBatchItem]:
        if len({item.intent_id for item in items}) != len(items):
            raise ValueError("intent items must be unique")
        return items


class IntentDismissBody(BaseModel):
    """Exact current review only; dismissal resolves no target and grants nothing."""

    model_config = ConfigDict(extra="forbid")
    intent_id: UUID
    draft_version: int = Field(gt=0, strict=True)
    expected_version: int = Field(gt=0, strict=True)
    preview_hash: str = Field(pattern="^[0-9a-f]{64}$")

    def request(self) -> ManagerIntentDismissRequest:
        return ManagerIntentDismissRequest(
            intent_id=str(self.intent_id),
            draft_version=self.draft_version,
            expected_version=self.expected_version,
            preview_hash=self.preview_hash,
        )


class IntentDismissalDTO(BaseModel):
    intent_id: str
    draft_version: int
    review_state: Literal["dismissed"] = "dismissed"
    dismissal_id: str
    dismissed_at: datetime


class ResponsibilityScheduleDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starts_at: datetime
    ends_at: datetime
    recurrence_seconds: int = Field(ge=300, le=31622400, strict=True)
    restart_mode: ResponsibilityRestartMode


class IntentDraftDTO(BaseModel):
    intent_state: Literal["draft"] = "draft"
    intent_id: str
    conversation_id: str
    source_message_id: str
    draft_version: int
    preview_hash: str
    kind: ManagerIntentKind | AutonomousIntentKind
    store_id: str | None
    feature_id: str
    work_summary: str
    goal_id: str | None = None
    goal_title: str | None = None
    declared_completion_conditions: list[str] | None = None
    producer_run_id: str | None = None
    schedule: ResponsibilityScheduleDTO | None = None
    completion_contract: dict[str, Any]
    target_refs: list[str]
    ambiguity_codes: list[str]
    due_at: datetime | None
    expires_at: datetime


class IntentReviewItemDTO(IntentDraftDTO):
    review_state: IntentReviewState
    dismissed_at: datetime | None
    business_date: date | None


class IntentDraftListDTO(BaseModel):
    items: list[IntentReviewItemDTO]
    accepted_outcomes: list[IntentOutcomeDTO]


class IntentOutcomeDTO(BaseModel):
    intent_id: str
    draft_version: int
    status: IntentAcceptanceStatus
    intent_state: Literal["draft", "accepted"]
    reason_code: str | None
    command_receipt_id: str | None
    accepted_at: datetime | None
    case_ids: list[str]
    responsibility_ids: list[str]
    snapshot_id: str | None
    # Immutable acceptance provenance; this is NOT the current selected decision head.
    acceptance_decision_id: str | None
    goal_id: str | None = None
    producer_run_id: str | None = None


class IntentCommandDTO(BaseModel):
    command_receipt_id: str
    created_at: datetime
    outcomes: list[IntentOutcomeDTO]


def _draft(
    draft: ManagerIntentDraft, details: ManagerIntentPrivateReviewDetails | None = None
) -> IntentDraftDTO:
    payload = draft.payload
    kind: ManagerIntentKind | AutonomousIntentKind = payload.kind
    declaration = (payload.tool_arguments or {}).get("autonomous_declaration")
    if (
        draft.producer_run_id is not None
        and isinstance(declaration, dict)
        and declaration.get("kind") == AutonomousIntentKind.CHECK.value
    ):
        if payload.kind is not ManagerIntentKind.TASK or payload.due_at is None:
            raise InvalidValue("native check review requires its stored task and explicit time")
        kind = AutonomousIntentKind.CHECK
    completion = {
        key: sorted(value) if isinstance(value, frozenset) else value
        for key, value in asdict(payload.completion_contract).items()
    }
    return IntentDraftDTO(
        intent_id=draft.intent_id,
        conversation_id=draft.conversation_id,
        source_message_id=draft.source_message_id,
        draft_version=draft.version,
        preview_hash=intent_preview_hash(draft),
        kind=kind,
        store_id=payload.scope.store_id,
        feature_id=payload.feature_id,
        work_summary=payload.work_summary,
        goal_id=draft.goal_id,
        goal_title=details.goal_title if details else None,
        declared_completion_conditions=list(details.declared_completion_conditions)
        if details and details.declared_completion_conditions is not None
        else None,
        producer_run_id=draft.producer_run_id,
        schedule=ResponsibilityScheduleDTO(**asdict(payload.schedule))
        if isinstance(payload, ManagerRecurringIntentPayload)
        else None,
        completion_contract=completion,
        target_refs=list(payload.target_refs),
        ambiguity_codes=list(payload.ambiguity_codes),
        due_at=payload.due_at,
        expires_at=draft.expires_at,
    )


def _review_item(
    item: ManagerIntentReviewItem, details: ManagerIntentPrivateReviewDetails | None = None
) -> IntentReviewItemDTO:
    return IntentReviewItemDTO(
        **_draft(item.draft, details).model_dump(),
        review_state=item.state,
        dismissed_at=item.dismissed_at,
        business_date=item.business_date,
    )


def _outcome(item: ManagerIntentItemOutcome, command_receipt_id: str) -> IntentOutcomeDTO:
    accepted = item.status is IntentAcceptanceStatus.ACCEPTED
    return IntentOutcomeDTO(
        intent_id=item.intent_id,
        draft_version=item.draft_version,
        status=item.status,
        intent_state="accepted" if accepted else "draft",
        reason_code=item.reason_code,
        command_receipt_id=command_receipt_id if accepted else None,
        accepted_at=item.accepted_at,
        case_ids=[item.case_id] if item.case_id else [],
        responsibility_ids=[item.responsibility_id]
        if isinstance(item, ManagerRecurringItemOutcome)
        else [],
        snapshot_id=item.snapshot_id,
        acceptance_decision_id=item.decision_id,
        goal_id=item.goal_id,
        producer_run_id=item.producer_run_id,
    )


def _command(receipt: ManagerIntentCommandReceipt) -> IntentCommandDTO:
    return IntentCommandDTO(
        command_receipt_id=receipt.command_receipt_id,
        created_at=receipt.created_at,
        outcomes=[_outcome(item, receipt.command_receipt_id) for item in receipt.outcomes],
    )


def _private_review_details(
    service: ManagerIntentService, identity: ProductIdentity, drafts: tuple[ManagerIntentDraft, ...]
) -> Mapping[str, ManagerIntentPrivateReviewDetails]:
    loader = getattr(service, "review_details", None)
    return loader(identity, drafts) if callable(loader) else {}


def create_manager_intents_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: ManagerIntentService | None,
) -> APIRouter:
    def no_store(response: Response) -> None:
        response.headers["Cache-Control"] = "no-store"

    router = APIRouter(prefix="/v1/manager/intents", dependencies=[Depends(no_store)])

    def identify(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        identity = resolve_http_product_identity(
            request, identity_resolver, _log, "manager intent identity verification failed"
        )
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise HTTPException(status_code=403, detail="manager_intent_role_forbidden")
        return identity

    def configured() -> ManagerIntentService:
        if service is None:
            raise HTTPException(status_code=503, detail="manager_intents_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, DatabaseError):
            _log.warning("manager intent database failure (%s)", type(exc).__name__)
            raise HTTPException(status_code=503, detail="manager_intent_unavailable") from None
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=404, detail="intent_not_found") from exc
        if isinstance(exc, (ManagerContractConflict, IllegalTransition)):
            raise HTTPException(status_code=409, detail="manager_intent_conflict") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_intent_request") from exc
        if isinstance(exc, AgentRuntimeUnavailable):
            raise HTTPException(status_code=503, detail="manager_intent_unavailable") from exc
        raise exc

    @router.get("", response_model=IntentDraftListDTO)
    def list_message_intents(
        request: Request, message_id: Annotated[UUID, Query()]
    ) -> IntentDraftListDTO:
        identity = identify(request)
        try:
            drafts = configured().review_drafts(identity, str(message_id))
            accepted = configured().accepted_reviews(identity, drafts)
            details = _private_review_details(
                configured(), identity, tuple(item.draft for item in drafts)
            )
            return IntentDraftListDTO(
                items=[_review_item(item, details.get(item.draft.intent_id)) for item in drafts],
                accepted_outcomes=[
                    _outcome(saved.outcome, saved.command_receipt_id) for saved in accepted
                ],
            )
        except Exception as exc:
            translate(exc)

    @router.post("/dismiss", response_model=IntentDismissalDTO)
    def dismiss_intent(
        body: IntentDismissBody,
        request: Request,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
    ) -> IntentDismissalDTO:
        identity = identify(request)
        try:
            record = configured().dismiss(identity, body.request(), idempotency_key=idempotency_key)
        except Exception as exc:
            translate(exc)
        return IntentDismissalDTO(
            intent_id=record.intent_id,
            draft_version=record.draft_version,
            dismissal_id=record.dismissal_id,
            dismissed_at=record.dismissed_at,
        )

    @router.post("/confirm", response_model=IntentCommandDTO)
    def confirm_batch(
        body: IntentBatchBody,
        request: Request,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
    ) -> IntentCommandDTO:
        identity = identify(request)
        try:
            reviews = tuple(item.review(str(item.intent_id)) for item in body.items)
            return _command(
                configured().confirm(identity, reviews, idempotency_key=idempotency_key)
            )
        except Exception as exc:
            translate(exc)

    return router
