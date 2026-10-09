"""Private review/confirm API. Acceptance receipt is distinct from current execution/head."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Any, Literal, NoReturn, Protocol
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.application.use_cases.manager_intent_families import ManagerIntentFamilies
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import ManagerIntentPrivateReviewDetails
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
from src.domain.entities.manager_intent_family import (
    IntentFamilyState,
    ManagerIntentCorrectionRequest,
    ManagerIntentFamily,
    ManagerIntentFamilyAdoption,
    family_preview_hash,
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
    def get(self, identity: ProductIdentity, intent_id: str) -> ManagerIntentDraft: ...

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

    def review(self, intent_id: str) -> ManagerIntentReview:
        return ManagerIntentReview(
            intent_id,
            self.draft_version,
            self.expected_version,
            self.preview_hash,
            tuple(self.resolved_target_refs),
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
    kind: ManagerIntentKind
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


class IntentCorrectionBody(BaseModel):
    """A complete replacement goal/date; authority and source IDs belong to the server."""

    model_config = ConfigDict(extra="forbid")
    original_intent_id: UUID
    expected_logical_version: int = Field(gt=0, strict=True)
    expected_head_intent_id: UUID
    expected_head_preview_hash: str = Field(pattern="^[0-9a-f]{64}$")
    expected_conversation_version: int = Field(gt=0, strict=True)
    business_date: date
    objective: str = Field(
        min_length=1,
        max_length=2000,
        description=(
            "날짜·대상이 명확한 완전한 업무 목표. 부분 정정이나 대명사 복원은 지원하지 않습니다."
        ),
    )


class IntentFamilyAdoptionBody(BaseModel):
    """Stored candidate review refs; selection grants no operational approval."""

    model_config = ConfigDict(extra="forbid")
    original_intent_id: UUID
    expected_logical_version: int = Field(gt=0, strict=True)
    expected_head_intent_id: UUID
    expected_head_preview_hash: str = Field(pattern="^[0-9a-f]{64}$")
    family_preview_hash: str = Field(pattern="^[0-9a-f]{64}$")
    candidate_intent_id: UUID
    candidate_preview_hash: str = Field(pattern="^[0-9a-f]{64}$")


class IntentFamilyDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    family_id: str
    original_intent_id: str
    logical_version: int
    head_intent_id: str
    head_preview_hash: str
    family_preview_hash: str
    state: IntentFamilyState
    expires_at: datetime


class IntentFamilyReviewDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purpose: Literal["draft_review"] = "draft_review"
    original_intent_id: str
    # Absence records no lineage yet; it does not imply eligibility to correct.
    family: IntentFamilyDTO | None


class IntentCorrectionReceiptDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command_effect: Literal["correction_queued"] = "correction_queued"
    execution_approved: Literal[False] = False
    operationally_accepted: Literal[False] = False
    reservation_id: str
    source_message_id: str
    conversation_version: int
    expires_at: datetime
    family: IntentFamilyDTO


class IntentFamilyAdoptionReceiptDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command_effect: Literal["draft_selected"] = "draft_selected"
    execution_approved: Literal[False] = False
    operationally_accepted: Literal[False] = False
    adoption_id: str
    family_id: str
    # Historical receipt fields, not a claim about the head on a later replay.
    selected_logical_version: int
    candidate_intent_id: str
    candidate_draft_version: Literal[1] = 1
    candidate_preview_hash: str
    adopted_at: datetime


def _family(family: ManagerIntentFamily) -> IntentFamilyDTO:
    return IntentFamilyDTO(
        family_id=family.family_id,
        original_intent_id=family.original.intent_id,
        logical_version=family.logical_version,
        head_intent_id=family.head_intent_id,
        head_preview_hash=family.head_preview_hash,
        family_preview_hash=family_preview_hash(family),
        state=family.state,
        expires_at=family.expires_at,
    )


def _draft(
    draft: ManagerIntentDraft, details: ManagerIntentPrivateReviewDetails | None = None
) -> IntentDraftDTO:
    payload = draft.payload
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
        kind=payload.kind,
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
    families: ManagerIntentFamilies | None = None,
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

    def configured_families() -> ManagerIntentFamilies:
        if families is None:
            raise HTTPException(status_code=503, detail="manager_intent_families_not_configured")
        return families

    def original(
        identity: ProductIdentity, intent_id: UUID
    ) -> tuple[ManagerIntentDraft, ManagerIntentFamily | None]:
        family_service = configured_families()
        value = configured().get(identity, str(intent_id))
        if (
            value.intent_id != str(intent_id)
            or value.owner_actor_id != identity.actor_id
            or value.payload.scope.tenant_id != identity.tenant_id
        ):
            raise HTTPException(status_code=403, detail="manager_intent_origin_forbidden")
        current_family = family_service.get(identity, value.intent_id)
        if current_family is not None:
            if current_family.original.intent_id != value.intent_id:
                raise InvalidValue("family commands require the immutable original URL")
            if current_family.original != value:
                raise ManagerContractConflict("stored family original was rebound")
        return value, current_family

    def origin_body(intent_id: UUID, original_intent_id: UUID) -> None:
        if intent_id != original_intent_id:
            raise InvalidValue("body original must match the immutable original URL")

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

    @router.get("/{intent_id}", response_model=IntentDraftDTO)
    def get_intent(intent_id: UUID, request: Request) -> IntentDraftDTO:
        identity = identify(request)
        try:
            draft = configured().get(identity, str(intent_id))
            details = _private_review_details(configured(), identity, (draft,))
            return _draft(draft, details.get(draft.intent_id))
        except Exception as exc:
            translate(exc)

    @router.get(
        "/{intent_id}/family",
        response_model=IntentFamilyReviewDTO,
        description="원본 초안 계열의 검토 상태입니다. 업무 접수나 실행 승인을 만들지 않습니다.",
    )
    def get_intent_family(intent_id: UUID, request: Request) -> IntentFamilyReviewDTO:
        identity = identify(request)
        try:
            value, current_family = original(identity, intent_id)
            return IntentFamilyReviewDTO(
                original_intent_id=value.intent_id,
                family=_family(current_family) if current_family else None,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/{intent_id}/corrections",
        response_model=IntentCorrectionReceiptDTO,
        status_code=202,
        description=(
            "미접수 TASK 하나의 교정 입력만 접수합니다. 매장·대상·권한 범위는 원본과 같아야 하며 "
            "후보 생성·초안 선택·업무 접수·실행 승인은 별도 단계입니다."
        ),
    )
    def prepare_intent_correction(
        intent_id: UUID,
        body: IntentCorrectionBody,
        request: Request,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
    ) -> IntentCorrectionReceiptDTO:
        identity = identify(request)
        try:
            origin_body(intent_id, body.original_intent_id)
            value, _ = original(identity, intent_id)
            store_id = value.payload.scope.store_id
            if store_id is None:
                raise InvalidValue("correction requires the original store scope")
            command = ManagerIntentCorrectionRequest(
                original_intent_id=value.intent_id,
                expected_logical_version=body.expected_logical_version,
                expected_head_intent_id=str(body.expected_head_intent_id),
                expected_head_preview_hash=body.expected_head_preview_hash,
                expected_conversation_version=body.expected_conversation_version,
                client_message_id=str(uuid5(intent_id, "manager-correction:" + idempotency_key)),
                store_id=store_id,
                business_date=body.business_date,
                target_refs=value.payload.target_refs,
                objective=body.objective,
            )
            saved = configured_families().prepare_correction(
                identity, command, idempotency_key=idempotency_key
            )
            return IntentCorrectionReceiptDTO(
                reservation_id=saved.reservation_id,
                source_message_id=saved.source.message_id,
                conversation_version=saved.conversation_version,
                expires_at=saved.source.expires_at,
                family=_family(saved.family),
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/{intent_id}/family/adoptions",
        response_model=IntentFamilyAdoptionReceiptDTO,
        description=(
            "사람이 검토한 후보 초안을 선택합니다. 실제 업무 접수·실행 승인은 별도 단계입니다."
        ),
    )
    def adopt_intent_family(
        intent_id: UUID,
        body: IntentFamilyAdoptionBody,
        request: Request,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
    ) -> IntentFamilyAdoptionReceiptDTO:
        identity = identify(request)
        try:
            origin_body(intent_id, body.original_intent_id)
            _, current_family = original(identity, intent_id)
            if current_family is None:
                raise PermissionDenied("private intent family is unavailable")
            command = ManagerIntentFamilyAdoption(
                family_id=current_family.family_id,
                expected_logical_version=body.expected_logical_version,
                expected_head_intent_id=str(body.expected_head_intent_id),
                expected_head_preview_hash=body.expected_head_preview_hash,
                family_preview_hash=body.family_preview_hash,
                candidate_intent_id=str(body.candidate_intent_id),
                candidate_preview_hash=body.candidate_preview_hash,
            )
            saved = configured_families().adopt(identity, command, idempotency_key=idempotency_key)
            return IntentFamilyAdoptionReceiptDTO(
                adoption_id=saved.adoption_id,
                family_id=saved.family_id,
                selected_logical_version=saved.logical_version,
                candidate_intent_id=saved.candidate_intent_id,
                candidate_preview_hash=saved.candidate_preview_hash,
                adopted_at=saved.adopted_at,
            )
        except Exception as exc:
            translate(exc)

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

    @router.post("/{intent_id}/confirm", response_model=IntentCommandDTO)
    def confirm_one(
        intent_id: UUID,
        body: IntentReviewBody,
        request: Request,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
    ) -> IntentCommandDTO:
        identity = identify(request)
        try:
            return _command(
                configured().confirm(
                    identity, (body.review(str(intent_id)),), idempotency_key=idempotency_key
                )
            )
        except Exception as exc:
            translate(exc)

    return router
