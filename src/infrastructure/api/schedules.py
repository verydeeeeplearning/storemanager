"""F03 schedule/vacancy local proposal API; no confirm, share, or contact effect."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal, NoReturn, Protocol
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query, Request, Response
from psycopg import Connection
from psycopg.errors import LockNotAvailable
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.schedule_acknowledgement import (
    ScheduleAcknowledgementCommand,
    ScheduleAcknowledgementConflict,
    ScheduleObjectionCommand,
    ScheduleObjectionResponseCommand,
)
from src.domain.entities.shift import BlockingInputCode, Shift, StaffProfile
from src.domain.entities.source_event_receipt import SCHEDULE_VACANCY_SOURCE
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ScheduleAcknowledgementPort
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.case_ownership import resolve_case_ownership
from src.domain.services.korea_time import KST
from src.domain.services.labor_constraints import (
    check_labor_constraints,
    detect_conflicts,
)
from src.domain.services.manager_case_projection import (
    FeatureCaseProjection,
    project_feature_case,
)
from src.domain.services.staffing_coverage import DemandSlot, find_shortfalls, validate_demand
from src.domain.services.vacancy_candidates import (
    RankedVacancyCandidate,
    VacancyCandidateInput,
    rank_vacancy_candidates,
)
from src.domain.value_objects.approval import ApprovalContract, canonical_payload_hash
from src.domain.value_objects.approval_saga import (
    aggregate_payload_hash,
    aggregate_steps_payload,
    canonicalize_aggregate_steps,
)
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.dashboard import PostgresDashboardService
from src.infrastructure.api.manager_contracts import (
    FeatureEnvelopeDTO,
    FreshnessDTO,
    SourceEvidenceDTO,
)
from src.infrastructure.persistence.manager_case_projector import (
    PostgresFeatureCaseProjector,
)
from src.infrastructure.persistence.source_event_receipts import (
    insert_source_receipt,
    vacancy_reply_receipt_payload,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.vacancy_seat import VacancySeatTaken, claim_vacancy_seat
from src.infrastructure.runtime.schedule_approval import (
    cancel_schedule_queued_notifications,
    current_schedule_input_watermark,
    current_schedule_vacancy_replies,
)

_log = logging.getLogger("storeos.api.schedules")
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
#: 결원 선택에서 만든 개정 초안의 멱등 키 접두사. 초안과 결원의 연결을 이 키가 담는다.
_REVISION_KEY_PREFIX = "vacancy-revision:"
_MAX_RANGE_DAYS = 31
_FRESHNESS = timedelta(days=14)
_RUNTIME_LINKAGE_REASON = (
    "no durable graph run owns this product preparation; approval and outbox were not created"
)

ConnFactory = Callable[[], Connection]
Clock = Callable[[], datetime]


class ScheduleApprovalRuntimeGateway(Protocol):
    def create_product_workflow(
        self,
        identity: ProductIdentity,
        *,
        capability: str,
        store_id: str,
        session_id: str,
        idempotency_key: str,
        authority_context: Mapping[str, str | int],
    ) -> dict[str, object]: ...


class ScheduleVersionConflict(InvalidValue):
    """The caller edited a stale immutable draft version."""


class _ScheduleModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _aware(value: datetime, field: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return value


class ScheduleAssignmentDTO(_ScheduleModel):
    assignment_id: str = Field(min_length=1, max_length=120)
    staff_id: str = Field(min_length=1, max_length=120)
    start_at: datetime
    end_at: datetime
    break_minutes: int = Field(default=0, ge=0, le=24 * 60)
    role: str | None = Field(default=None, max_length=120)
    availability_basis: Literal["employee_submission", "manager_attestation", "missing"] = "missing"
    availability_ref: str | None = Field(default=None, max_length=300)

    # ── 사람 정보 (PLAN_56 Phase 7 · 읽기 전용) ───────────────────────────────
    #
    # 🔴 **근무표가 `staff_id` 를 화면에 그대로 띄우고 있었다.** 누가 언제 일하는가가 이
    #    화면의 전부인데, 점주는 `a7f3…` 를 보고 누구인지 알 수 없다.
    #
    # 🔒 **쓰기에서는 받지 않는다.** 저장된 jsonb 에는 `staff_id` 만 있고, 이 세 칸은
    #    읽을 때 `staff` 에서 조인해 채운다 — 그래야 이름을 고치면 옛 근무표에도 반영되고,
    #    브라우저가 이름을 지어내 보낼 수도 없다.
    #
    # ⚠️ **모르는 사람은 `None` 이다.** `staff` 에 없는 id 를 빈 문자열이나 id 자체로
    #    채우면 화면이 그것을 이름으로 그린다.
    staff_name: str | None = Field(default=None, max_length=120)
    staff_role: str | None = Field(default=None, max_length=120)
    is_minor: bool | None = None

    @field_validator("start_at", "end_at")
    @classmethod
    def timestamps_are_aware(cls, value: datetime, info: Any) -> datetime:
        return _aware(value, info.field_name)

    @model_validator(mode="after")
    def valid_interval_and_availability_ref(self) -> ScheduleAssignmentDTO:
        if self.end_at <= self.start_at:
            raise ValueError("assignment end_at must be after start_at")
        if self.availability_basis == "missing" and self.availability_ref is not None:
            raise ValueError("missing availability cannot carry a reference")
        if self.availability_basis != "missing" and not (self.availability_ref or "").strip():
            raise ValueError("availability evidence reference is required")
        return self


class UncoveredSlotDTO(_ScheduleModel):
    start_at: datetime
    end_at: datetime
    shortfall: int = Field(gt=0, le=100)
    role: str | None = Field(default=None, max_length=120)

    @field_validator("start_at", "end_at")
    @classmethod
    def timestamps_are_aware(cls, value: datetime, info: Any) -> datetime:
        return _aware(value, info.field_name)

    @model_validator(mode="after")
    def valid_interval(self) -> UncoveredSlotDTO:
        if self.end_at <= self.start_at:
            raise ValueError("uncovered slot end_at must be after start_at")
        return self


class HardViolationDTO(_ScheduleModel):
    code: str
    staff_id: str
    detail: str
    rule_ref: str | None = None


class ConfirmedShiftDTO(_ScheduleModel):
    id: str
    staff_id: str
    start_at: datetime
    end_at: datetime
    break_minutes: int
    role: str | None = None
    status: Literal["committed"] = "committed"


class ScheduleCycleDTO(_ScheduleModel):
    id: str
    store_id: str
    week_start: date
    timezone: str
    status: Literal["planning", "draft_ready", "approval_required", "confirmed", "cancelled"]
    current_draft_version: int
    confirmed_version: int | None = None
    input_deadline: datetime | None = None
    planning_deadline: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ScheduleDraftVersionDTO(_ScheduleModel):
    id: str
    cycle_id: str
    store_id: str
    version: int
    base_version: int
    assignments: tuple[ScheduleAssignmentDTO, ...]
    uncovered_slots: tuple[UncoveredSlotDTO, ...]
    hard_violations: tuple[HardViolationDTO, ...]
    soft_tradeoffs: tuple[str, ...]
    diff: dict[str, Any]
    input_watermark: str
    current_input_watermark: str | None = None
    input_stale: bool = False
    ruleset_version: str
    blocking_inputs: tuple[str, ...]
    approval_ready: bool
    source_mode: Literal["USER_INPUT"] = "USER_INPUT"
    effect_capability: Literal["PROPOSAL_ONLY"] = "PROPOSAL_ONLY"
    approval_contract: Literal["A1"] = "A1"
    execution_status: Literal["approval_required"] = "approval_required"
    payload_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime

    # ── 인건비 추정 (PLAN_56 Phase 7 · D4a) ──────────────────────────────────
    #
    # 🔒 **합계만 낸다 — 개인 시급은 응답에 싣지 않는다.** 화면이 필요로 하는 것은
    #    *"이 주 인건비가 얼마인가"* 이고, 그것은 개인 값을 브라우저로 내보내지 않고도
    #    낼 수 있다. 한 번 내보내면 그 뒤로 누가 보는지 통제할 수 없다(§0.5.2).
    #
    # 🔴 **시급을 안 적은 직원은 0원이 아니라 미상이다.** 0으로 채우면 추정이 실제보다
    #    작아지고, 점주는 그 숫자를 믿고 근무표를 확정한다. 그래서 몇 명이 빠졌는지를
    #    `labor_cost_missing_staff_count` 로 **함께** 낸다.
    estimated_labor_cost_krw: int | None = None
    labor_cost_missing_staff_count: int = 0
    external_effect_count: Literal[0] = 0


class ScheduleReadModelDTO(_ScheduleModel):
    store_id: str
    date_from: date
    date_to: date
    cycles: tuple[ScheduleCycleDTO, ...]
    current_drafts: tuple[ScheduleDraftVersionDTO, ...]
    confirmed_shifts: tuple[ConfirmedShiftDTO, ...]
    excluded_invalid_shift_count: int = 0
    manager_case_refs: tuple[str, ...] = ()
    execution_status: Literal["approval_required", "not_executed"]
    approval_contract: Literal["A1"] = "A1"
    static_prototype: Literal[False] = False
    external_effect_count: Literal[0] = 0


class ScheduleDetailDTO(_ScheduleModel):
    cycle: ScheduleCycleDTO
    versions: tuple[ScheduleDraftVersionDTO, ...]
    manager_case_refs: tuple[str, ...] = ()
    external_effect_count: Literal[0] = 0


class ScheduleReadEnvelopeDTO(FeatureEnvelopeDTO):
    data: ScheduleReadModelDTO  # type: ignore[assignment]


class ScheduleDetailEnvelopeDTO(FeatureEnvelopeDTO):
    data: ScheduleDetailDTO  # type: ignore[assignment]


class VacancyDTO(_ScheduleModel):
    id: str
    store_id: str
    affected_shift_id: str
    attendance_record_id: str
    absence_evidence_ref: str
    staff_id: str
    shift_start_at: datetime
    shift_end_at: datetime
    reason: Literal["confirmed_absence"] = "confirmed_absence"
    state: Literal["detected"] = "detected"
    candidate_order: tuple[str, ...] = ()
    candidate_snapshot_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    contact_state: Literal["not_prepared"] = "not_prepared"
    blocking_inputs: tuple[str, ...]
    effect_capability: Literal["PROPOSAL_ONLY"] = "PROPOSAL_ONLY"
    approval_contract: Literal["A1"] = "A1"
    execution_status: Literal["approval_required"] = "approval_required"
    payload_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    detected_at: datetime
    external_effect_count: Literal[0] = 0


class VacancyReadModelDTO(_ScheduleModel):
    store_id: str
    date_from: date
    date_to: date
    items: tuple[VacancyDTO, ...]
    manager_case_refs: tuple[str, ...] = ()
    neutral_record_missing_ignored: int = 0
    external_effect_count: Literal[0] = 0


class VacancyEnvelopeDTO(FeatureEnvelopeDTO):
    data: VacancyReadModelDTO  # type: ignore[assignment]


class AvailabilityWindowDTO(_ScheduleModel):
    start_at: datetime
    end_at: datetime

    @field_validator("start_at", "end_at")
    @classmethod
    def timestamps_are_aware(cls, value: datetime, info: Any) -> datetime:
        return _aware(value, info.field_name)

    @model_validator(mode="after")
    def valid_interval(self) -> AvailabilityWindowDTO:
        if self.end_at <= self.start_at:
            raise ValueError("availability window end_at must be after start_at")
        return self


class AvailabilitySubmissionDTO(_ScheduleModel):
    id: str
    cycle_id: str
    store_id: str
    staff_id: str
    version: int
    available_windows: tuple[AvailabilityWindowDTO, ...]
    unavailable_windows: tuple[AvailabilityWindowDTO, ...]
    preferred_windows: tuple[AvailabilityWindowDTO, ...]
    avoid_windows: tuple[AvailabilityWindowDTO, ...]
    source: Literal["employee_self"] = "employee_self"
    payload_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime
    external_effect_count: Literal[0] = 0


class CandidateEvidenceDTO(_ScheduleModel):
    code: str
    kind: Literal["hard", "soft"]
    outcome: Literal["pass", "fail", "info"]
    detail: str


class VacancyCandidateDTO(_ScheduleModel):
    staff_id: str
    eligible: bool
    rank: int | None
    recent_burden_minutes: int
    burden_delta_from_least: int | None
    hard_evidence: tuple[CandidateEvidenceDTO, ...]
    soft_evidence: tuple[CandidateEvidenceDTO, ...]


class VacancyCandidateSnapshotDTO(_ScheduleModel):
    ordered_candidates: tuple[VacancyCandidateDTO, ...]
    input_watermark: str
    fairness_audit: dict[str, Any]
    payload_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: datetime


class VacancyArtifactDTO(_ScheduleModel):
    id: str
    artifact_kind: Literal[
        "candidate_snapshot",
        "candidate_response",
        "withdrawal",
        "employee_objection",
        "fairness_review",
        "contact_bundle",
        "selection_proposal",
    ]
    subject_staff_id: str | None = None
    payload: dict[str, Any]
    payload_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    risk_tier: Literal["R1", "R2", "R3"]
    approval_contract: Literal["NONE", "A1"]
    effect_capability: Literal["PROPOSAL_ONLY"] = "PROPOSAL_ONLY"
    created_at: datetime
    external_effect_count: Literal[0] = 0


class VacancyRevisionDraftPointerDTO(_ScheduleModel):
    """결원 선택에서 만든 근무표 개정 초안. 초안만으로는 확정 근무가 바뀌지 않는다."""

    draft_id: str
    cycle_id: str
    version: int
    selection_proposal_id: str


class VacancyDetailDTO(_ScheduleModel):
    vacancy: VacancyDTO
    coordination_state: Literal[
        "detected",
        "candidate_available",
        "selection_proposed",
        "reopened",
        "fairness_review_required",
    ]
    candidate_snapshot: VacancyCandidateSnapshotDTO | None = None
    responses: tuple[VacancyArtifactDTO, ...] = ()
    withdrawals: tuple[VacancyArtifactDTO, ...] = ()
    objections: tuple[VacancyArtifactDTO, ...] = ()
    fairness_reviews: tuple[VacancyArtifactDTO, ...] = ()
    approval_previews: tuple[VacancyArtifactDTO, ...] = ()
    selection_proposals: tuple[VacancyArtifactDTO, ...] = ()
    revision_draft: VacancyRevisionDraftPointerDTO | None = None
    external_effect_count: Literal[0] = 0


class VacancyDetailEnvelopeDTO(FeatureEnvelopeDTO):
    data: VacancyDetailDTO  # type: ignore[assignment]


class VacancyReviewRequestDTO(_ScheduleModel):
    id: str
    created_at: datetime
    outcome: Literal["confirmed_fair", "adjustment_required"] | None = None
    review_ref: str | None = None


class VacancyReviewStatusDTO(_ScheduleModel):
    id: str
    store_id: str
    shift_start_at: datetime
    shift_end_at: datetime
    requests: tuple[VacancyReviewRequestDTO, ...] = ()
    available_review_outcomes: tuple[Literal["confirmed_fair", "adjustment_required"], ...] = ()
    external_effect_count: Literal[0] = 0


class VacancyReviewEnvelopeDTO(FeatureEnvelopeDTO):
    data: VacancyReviewStatusDTO  # type: ignore[assignment]


class VacancyCoordinationResponseDTO(_ScheduleModel):
    staff_id: str
    display_name: str
    response_state: Literal[
        "not_responded",
        "available",
        "partially_available",
        "unavailable",
        "question",
        "withdrawn",
    ]
    available_windows: tuple[AvailabilityWindowDTO, ...] = ()
    response_ref: str | None = None


class VacancyCoordinationStatusDTO(_ScheduleModel):
    id: str
    store_id: str
    shift_start_at: datetime
    shift_end_at: datetime
    responses: tuple[VacancyCoordinationResponseDTO, ...] = ()
    external_effect_count: Literal[0] = 0


class VacancyCoordinationEnvelopeDTO(FeatureEnvelopeDTO):
    data: VacancyCoordinationStatusDTO  # type: ignore[assignment]


class VacancyContactMessageDTO(_ScheduleModel):
    id: str
    phase: Literal["initial", "followup"]
    message: str
    channel: Literal["app"] = "app"
    sender_label: Literal["점주 요청"] = "점주 요청"
    published_at: datetime
    availability_state: Literal["available"] = "available"


class VacancySelfStatusDTO(_ScheduleModel):
    id: str
    vacancy_ref: str
    shift_ref: str
    shift_start_at: datetime
    shift_end_at: datetime
    relations: tuple[Literal["affected_staff", "candidate"], ...]
    candidate_eligible: bool | None = None
    candidate_snapshot_ref: str | None = None
    response_state: Literal[
        "not_responded",
        "available",
        "partially_available",
        "unavailable",
        "question",
        "withdrawn",
    ]
    latest_response_ref: str | None = None
    contact_messages: tuple[VacancyContactMessageDTO, ...] = Field(default=(), max_length=2)
    available_windows: tuple[AvailabilityWindowDTO, ...] = ()
    objection_state: Literal["none", "pending", "reviewed"] = "none"
    latest_objection_ref: str | None = None
    latest_review_outcome: Literal["confirmed_fair", "adjustment_required"] | None = None
    latest_review_ref: str | None = None
    available_response_options: tuple[
        Literal["available", "partially_available", "unavailable", "question"], ...
    ] = ()
    external_effect_count: Literal[0] = 0


class VacancySelfEnvelopeDTO(FeatureEnvelopeDTO):
    data: VacancySelfStatusDTO  # type: ignore[assignment]


class ScheduleParticipantShiftDTO(_ScheduleModel):
    assignment_id: str
    start_at: datetime
    end_at: datetime
    break_minutes: int = Field(ge=0)
    role: str | None = None


class ScheduleAcknowledgementReceiptDTO(_ScheduleModel):
    receipt_id: str
    confirmation_id: str
    cycle_id: str
    store_id: str
    draft_version: int = Field(ge=1)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    acknowledged_at: datetime


class ScheduleParticipantPublicationDTO(_ScheduleModel):
    confirmation_id: str
    cycle_id: str
    store_id: str
    week_start: date
    draft_version: int = Field(ge=1)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    own_shifts: tuple[ScheduleParticipantShiftDTO, ...]
    acknowledgement: ScheduleAcknowledgementReceiptDTO | None = None


class ScheduleParticipantPublicationsDTO(_ScheduleModel):
    items: tuple[ScheduleParticipantPublicationDTO, ...]


class ScheduleObjectionBody(_ScheduleModel):
    expected_draft_version: int = Field(strict=True, ge=1)
    expected_content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    assignment_id: str | None = Field(default=None, min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=1000)
    idempotency_key: str = Field(min_length=1, max_length=200)


class ScheduleObjectionResponseBody(_ScheduleModel):
    outcome: Literal["noted_no_change", "revision_planned"]
    note: str = Field(min_length=1, max_length=1000)
    idempotency_key: str = Field(min_length=1, max_length=200)


class ScheduleObjectionResponseDTO(_ScheduleModel):
    response_id: str
    objection_id: str
    outcome: str
    note: str
    created_at: datetime


class ScheduleObjectionDTO(_ScheduleModel):
    """An objection is a statement, not an approval; it never changes the schedule."""

    objection_id: str
    confirmation_id: str
    cycle_id: str
    store_id: str
    draft_version: int
    staff_id: str
    assignment_id: str | None = None
    reason: str
    created_at: datetime
    # False when a newer version has been published since the objection was made.
    current: bool
    state: Literal["open", "answered"]
    response: ScheduleObjectionResponseDTO | None = None


class ScheduleObjectionsDTO(_ScheduleModel):
    items: tuple[ScheduleObjectionDTO, ...]


def _objection_dto(objection: Any) -> ScheduleObjectionDTO:
    response = objection.response
    return ScheduleObjectionDTO(
        objection_id=objection.objection_id,
        confirmation_id=objection.confirmation_id,
        cycle_id=objection.cycle_id,
        store_id=objection.store_id,
        draft_version=objection.draft_version,
        staff_id=objection.staff_id,
        assignment_id=objection.assignment_id,
        reason=objection.reason,
        created_at=objection.created_at,
        current=objection.current,
        state="open" if response is None else "answered",
        response=None
        if response is None
        else ScheduleObjectionResponseDTO(
            response_id=response.response_id,
            objection_id=response.objection_id,
            outcome=response.outcome,
            note=response.note,
            created_at=response.created_at,
        ),
    )


class RecipientAcknowledgementDTO(_ScheduleModel):
    staff_id: str
    acknowledged: bool
    acknowledged_at: datetime | None = None


class ScheduleAcknowledgementStatusDTO(_ScheduleModel):
    """Who confirmed the current published schedule. A receipt is not an approval."""

    confirmation_id: str
    cycle_id: str
    store_id: str
    week_start: str
    draft_version: int
    acknowledged_count: int
    pending_count: int
    recipients: tuple[RecipientAcknowledgementDTO, ...]


class ScheduleAcknowledgeBody(_ScheduleModel):
    expected_draft_version: int = Field(strict=True, ge=1)
    expected_content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    idempotency_key: str = Field(min_length=1, max_length=200)


class SelfShiftDTO(_ScheduleModel):
    """직원 **본인**의 확정 시프트 한 건."""

    shift_id: str
    start_at: datetime
    end_at: datetime
    break_minutes: int
    role: str | None = None


class SelfVacancyDTO(_ScheduleModel):
    """직원이 지원 여부를 판단할 수 있는 최소 정보.

    🔒 **결근자·후보 순위를 싣지 않는다.** `schedule_vacancies` 에는 `staff_id`(결근한
    사람)와 `candidate_order`(순위)가 있지만 둘 다 다른 직원이 알 일이 아니다 — 전자는
    동료의 결근 사유를 알리는 것이고, 후자는 공정성 심사 결과다.
    """

    vacancy_id: str
    shift_start_at: datetime
    shift_end_at: datetime


class SelfAvailabilityDTO(_ScheduleModel):
    """직원이 **지금 근무 가능 입력을 낼 수 있는 창** (PLAN_54 C6 Phase 3).

    🔴 이것이 없어서 `PUT /v1/schedules/cycles/{cycle_id}/availability/me` 는 **부를 수
       없는 문**이었다. 그 문은 `_self_access` 를 지나니 직원 전용인데, 경로의 `cycle_id`
       와 본문의 CAS `expected_version` 을 알려 주는 읽기가 한 곳도 없었다 — 스케줄 읽기
       5종은 `_DASHBOARD_ROLES` 라 403 이고, 직원 창은 `schedule_cycles` 를 읽으면서도
       **id 를 버리고** 3-상태 라벨만 남겼다. 그 사이 점주 초안은 *"근무가능 미제출"* 로
       막혀 있었다.

    🔒 `version` 은 **그대로** `expected_version` 에 넣는 값이다. 아직 낸 적이 없으면 0 이다.
    ⚠️ `input_deadline` 은 **안내**다 — `put_availability` 는 이 시각을 강제하지 않는다.
       화면이 이것을 잠금으로 그리면 백엔드가 받는 것을 막는 것처럼 보인다.
    """

    cycle_id: str
    week_start: date
    timezone: str
    input_deadline: datetime | None = None
    version: int = Field(ge=0)
    available_windows: tuple[AvailabilityWindowDTO, ...] = ()
    unavailable_windows: tuple[AvailabilityWindowDTO, ...] = ()
    preferred_windows: tuple[AvailabilityWindowDTO, ...] = ()
    avoid_windows: tuple[AvailabilityWindowDTO, ...] = ()


class SelfScheduleDTO(_ScheduleModel):
    """`F3` 직원 근무표 — 결정 D-E.

    🔴 **초안을 보여주지 않는다.** 대신 `cycle_state` 로 *"근무표 구성 중입니다"* 를 말한다.
    초안에는 타인의 `staff_id`·후보 순위·공정성 심사가 섞여 있고, 그것을 직원에게 열려면
    권한을 넓혀야 하는데 그 대가가 너무 크다(`SPEC_화면_배선` §4).

    `cycle_state`:
    - `published` — 확정됐다. `shifts` 가 채워진다.
    - `in_progress` — 만드는 중이다. 확정되면 알림이 간다.
    - `none` — 이 주간의 근무표가 아직 시작되지 않았다.
    """

    store_id: str
    date_from: date
    date_to: date
    cycle_state: Literal["published", "in_progress", "none"]
    shifts: tuple[SelfShiftDTO, ...]
    vacancies: tuple[SelfVacancyDTO, ...]
    #: 🔒 **낼 수 있는 창만** 담는다. 비어 있으면 `available_actions` 도 비어야 한다 —
    #:    낼 곳이 없는데 행동을 알리면 화면이 누를 수 없는 버튼을 만든다.
    availability: tuple[SelfAvailabilityDTO, ...] = ()


class SelfScheduleEnvelopeDTO(FeatureEnvelopeDTO):
    data: SelfScheduleDTO  # type: ignore[assignment]


class ScheduleApprovalPreparationDTO(_ScheduleModel):
    id: str
    store_id: str
    cycle_id: str
    draft_id: str
    draft_version: int
    draft_payload_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_watermark: str
    recipient_ids: tuple[str, ...]
    channel: Literal["app", "kakao_alimtalk"]
    expected_cost_krw: int
    execute_before: datetime
    step_payloads: tuple[dict[str, Any], ...]
    aggregate_steps: tuple[dict[str, Any], ...]
    aggregate_payload_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    risk_tier: Literal["R3"] = "R3"
    approval_contract: Literal["A1"] = "A1"
    runtime_linkage_status: Literal[
        "unavailable",
        "blocked",
        "queued",
        "awaiting_approval",
        "approved",
        "executing",
        "completed",
        "cancelled",
        "failed",
        "stale",
    ] = "unavailable"
    runtime_linkage_reason: str
    usable: bool
    approval_executable: bool = False
    run_id: str | None = None
    approval_request_id: str | None = None
    outbox_id: str | None = None
    effect_capability: Literal["PROPOSAL_ONLY"] = "PROPOSAL_ONLY"
    created_at: datetime
    external_effect_count: Literal[0] = 0


class CreateScheduleCycleBody(_ScheduleModel):
    store_id: UUID
    week_start: date
    timezone: str = Field(default="Asia/Seoul", min_length=1, max_length=100)
    input_deadline: datetime | None = None
    planning_deadline: datetime | None = None
    idempotency_key: str = Field(min_length=1, max_length=200)

    @field_validator("input_deadline", "planning_deadline")
    @classmethod
    def deadlines_are_aware(cls, value: datetime | None, info: Any) -> datetime | None:
        return None if value is None else _aware(value, info.field_name)

    @model_validator(mode="after")
    def valid_week_and_timezone(self) -> CreateScheduleCycleBody:
        if self.week_start.isoweekday() != 1:
            raise ValueError("week_start must be Monday")
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("unknown timezone") from exc
        if (
            self.input_deadline is not None
            and self.planning_deadline is not None
            and self.input_deadline > self.planning_deadline
        ):
            raise ValueError("input_deadline must not follow planning_deadline")
        return self


class CreateScheduleDraftBody(_ScheduleModel):
    expected_version: int = Field(ge=0)
    assignments: tuple[ScheduleAssignmentDTO, ...] = ()
    uncovered_slots: tuple[UncoveredSlotDTO, ...] = ()
    soft_tradeoffs: tuple[str, ...] = ()
    # Optional optimistic input binding. The stored watermark is always computed
    # from the latest immutable employee-self versions on the server.
    input_watermark: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    ruleset_version: str = Field(min_length=1, max_length=200)
    idempotency_key: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def contains_a_proposal(self) -> CreateScheduleDraftBody:
        if not self.assignments and not self.uncovered_slots:
            raise ValueError("draft must contain an assignment or uncovered slot")
        if len({item.assignment_id for item in self.assignments}) != len(self.assignments):
            raise ValueError("assignment_id must be unique in one draft")
        return self


class VacancyRevisionDraftBody(_ScheduleModel):
    """선택 제안 하나만 가리킨다. 배정, 직원, 시간은 서버가 확정 근무표에서 가져온다."""

    selection_proposal_id: UUID


class StaffingDemandSlotDTO(_ScheduleModel):
    """한 요일의 시간대와 필요 인원. weekday는 ISO 요일(월=1), 시각은 0시부터의 분이다."""

    weekday: int = Field(ge=1, le=7)
    start_minute: int = Field(ge=0, le=1439)
    end_minute: int = Field(ge=1, le=1440)
    required: int = Field(ge=1, le=100)


class PutStaffingDemandBody(_ScheduleModel):
    store_id: UUID
    expected_version: int = Field(ge=0)
    slots: tuple[StaffingDemandSlotDTO, ...] = Field(max_length=100)
    idempotency_key: str = Field(min_length=1, max_length=200)


class StaffingDemandDTO(_ScheduleModel):
    """점주가 정한 요일별 필요 인원. 아직 입력하지 않은 매장은 version 0과 빈 목록이다."""

    store_id: str
    version: int
    slots: tuple[StaffingDemandSlotDTO, ...]
    created_at: datetime | None = None


class DetectVacanciesBody(_ScheduleModel):
    store_id: UUID
    date_from: date
    date_to: date
    timezone: str = Field(default="Asia/Seoul", min_length=1, max_length=100)

    @field_validator("timezone")
    @classmethod
    def timezone_exists(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("unknown timezone") from exc
        return value


class PutAvailabilityBody(_ScheduleModel):
    expected_version: int = Field(ge=0)
    available_windows: tuple[AvailabilityWindowDTO, ...] = ()
    unavailable_windows: tuple[AvailabilityWindowDTO, ...] = ()
    preferred_windows: tuple[AvailabilityWindowDTO, ...] = ()
    avoid_windows: tuple[AvailabilityWindowDTO, ...] = ()
    idempotency_key: str = Field(min_length=1, max_length=200)


class VacancyResponseBody(_ScheduleModel):
    response: Literal["available", "partially_available", "unavailable", "question"]
    available_windows: tuple[AvailabilityWindowDTO, ...] = Field(default=(), max_length=8)
    note: str | None = Field(default=None, max_length=500)
    idempotency_key: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def partial_times_are_explicit_and_ordered(self) -> VacancyResponseBody:
        if (self.response == "partially_available") != bool(self.available_windows):
            raise ValueError("only a partial response requires explicit available windows")
        if any(
            left.end_at > right.start_at
            for left, right in zip(self.available_windows, self.available_windows[1:], strict=False)
        ):
            raise ValueError("partial response windows must be ordered and non-overlapping")
        return self


class VacancyWithdrawalBody(_ScheduleModel):
    reason: str = Field(min_length=1, max_length=500)
    idempotency_key: str = Field(min_length=1, max_length=200)


class VacancyObjectionBody(_ScheduleModel):
    reason: str = Field(min_length=1, max_length=1000)
    evidence_refs: tuple[str, ...] = Field(default=(), max_length=20)
    idempotency_key: str = Field(min_length=1, max_length=200)


class VacancyFairnessReviewBody(_ScheduleModel):
    objection_id: UUID
    outcome: Literal["confirmed_fair", "adjustment_required"]
    reason: str = Field(min_length=1, max_length=1000)
    idempotency_key: str = Field(min_length=1, max_length=200)


class VacancyApprovalPreviewBody(_ScheduleModel):
    candidate_ids: tuple[str, ...] = Field(min_length=1, max_length=10)
    channel: Literal["app", "kakao_alimtalk"] = "app"
    expected_cost_per_recipient_krw: int = Field(default=0, ge=0, le=100_000)
    execute_before: datetime
    idempotency_key: str = Field(min_length=1, max_length=200)

    @field_validator("execute_before")
    @classmethod
    def deadline_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "execute_before")

    @field_validator("candidate_ids")
    @classmethod
    def candidates_are_unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item.strip() for item in value) or len(set(value)) != len(value):
            raise ValueError("candidate_ids must be unique non-empty staff ids")
        return value


class VacancySelectionProposalBody(_ScheduleModel):
    candidate_id: str = Field(min_length=1, max_length=120)
    idempotency_key: str = Field(min_length=1, max_length=200)


class ScheduleApprovalPreparationBody(_ScheduleModel):
    channel: Literal["app", "kakao_alimtalk"] = "app"
    expected_cost_per_recipient_krw: int = Field(default=0, ge=0, le=100_000)
    execute_before: datetime
    idempotency_key: str = Field(min_length=1, max_length=200)

    @field_validator("execute_before")
    @classmethod
    def deadline_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "execute_before")


def _validate_range(date_from: date, date_to: date) -> None:
    if date_to < date_from or (date_to - date_from).days > _MAX_RANGE_DAYS:
        raise InvalidValue("schedule date range must be ordered and at most 31 days")


def _paid_minutes(assignment: Mapping[str, Any]) -> int:
    """급여를 계산할 근무 분 = 근무 시간 − 휴게.

    ⚠️ **읽을 수 없는 배정은 0분이다.** 시각이 깨진 줄에 시간을 지어내 곱하면 인건비
       추정이 조용히 틀린다 — 틀린 추정은 맞는 추정과 똑같이 생겼다.
    🔒 음수로 내려가지 않는다(휴게가 근무보다 길게 적힌 줄).
    """
    try:
        start = datetime.fromisoformat(str(assignment["start_at"]))
        end = datetime.fromisoformat(str(assignment["end_at"]))
    except (KeyError, TypeError, ValueError):
        return 0
    span = int((end - start).total_seconds() // 60)
    return max(0, span - int(assignment.get("break_minutes") or 0))


def _assignment_payload(item: ScheduleAssignmentDTO) -> dict[str, Any]:
    return item.model_dump(mode="json")


def _schedule_diff(
    previous: Sequence[Mapping[str, Any]], current: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """Stable exact diff bound into the immutable proposal hash."""
    old = {str(item["assignment_id"]): dict(item) for item in previous}
    new = {str(item["assignment_id"]): dict(item) for item in current}
    return {
        "added": [new[key] for key in sorted(new.keys() - old.keys())],
        "removed": [old[key] for key in sorted(old.keys() - new.keys())],
        "changed": [
            {"assignment_id": key, "before": old[key], "after": new[key]}
            for key in sorted(old.keys() & new.keys())
            if old[key] != new[key]
        ],
    }


def _cycle_from_row(row: Mapping[str, Any]) -> ScheduleCycleDTO:
    return ScheduleCycleDTO(
        id=str(row["id"]),
        store_id=str(row["store_id"]),
        week_start=row["week_start"],
        timezone=str(row["timezone"]),
        status=row["status"],
        current_draft_version=int(row["current_draft_version"]),
        confirmed_version=row.get("confirmed_version"),
        input_deadline=row.get("input_deadline"),
        planning_deadline=row.get("planning_deadline"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _draft_from_row(row: Mapping[str, Any]) -> ScheduleDraftVersionDTO:
    current_watermark = row.get("current_input_watermark")
    return ScheduleDraftVersionDTO(
        id=str(row["id"]),
        cycle_id=str(row["cycle_id"]),
        store_id=str(row["store_id"]),
        version=int(row["version"]),
        base_version=int(row["base_version"]),
        assignments=tuple(row["assignments"]),
        uncovered_slots=tuple(row["uncovered_slots"])
        + tuple(row.get("server_uncovered_slots") or ()),
        hard_violations=tuple(row["hard_violations"]),
        soft_tradeoffs=tuple(row["soft_tradeoffs"]),
        diff=dict(row["diff"]),
        input_watermark=str(row["input_watermark"]),
        current_input_watermark=(str(current_watermark) if current_watermark is not None else None),
        input_stale=(
            current_watermark is not None and str(current_watermark) != str(row["input_watermark"])
        ),
        ruleset_version=str(row["ruleset_version"]),
        blocking_inputs=tuple(row["blocking_inputs"]),
        approval_ready=bool(row["approval_ready"]),
        source_mode=row["source_mode"],
        effect_capability=row["effect_capability"],
        approval_contract=row["approval_contract"],
        execution_status=row["execution_status"],
        payload_hash=str(row["payload_hash"]),
        created_at=row["created_at"],
        # 🔴 **매퍼가 버리면 백엔드가 보낸 것이 화면에 닿지 않는다**
        #    (`[[parser-discards-what-backend-sends]]`). `_attach_staff_facts` 가 행에
        #    얹어 놓은 값을 여기서 통과시키지 않으면, 조인은 돌지만 결과가 사라진다 —
        #    그 침묵은 *"인건비를 못 구했다"* 와 구별되지 않는다.
        # ⚠️ `.get()` 이다 — 이 매퍼는 조인을 걸지 **않는** 경로(쓰기 응답·replay)에서도
        #    쓰이고, 거기서는 값이 없는 것이 정상이다.
        estimated_labor_cost_krw=row.get("estimated_labor_cost_krw"),
        labor_cost_missing_staff_count=int(row.get("labor_cost_missing_staff_count") or 0),
    )


def _vacancy_from_row(row: Mapping[str, Any]) -> VacancyDTO:
    snapshot = row.get("candidate_snapshot_payload")
    candidate_order = tuple(row["candidate_order"])
    if isinstance(snapshot, Mapping):
        ranked = snapshot.get("candidates")
        if isinstance(ranked, list):
            candidate_order = tuple(
                str(item["staff_id"])
                for item in ranked
                if isinstance(item, Mapping) and item.get("eligible") is True
            )
    return VacancyDTO(
        id=str(row["id"]),
        store_id=str(row["store_id"]),
        affected_shift_id=str(row["affected_shift_id"]),
        attendance_record_id=str(row["attendance_record_id"]),
        absence_evidence_ref=str(row["absence_evidence_ref"]),
        staff_id=str(row["staff_id"]),
        shift_start_at=row["shift_start_at"],
        shift_end_at=row["shift_end_at"],
        reason=row["reason"],
        state=row["state"],
        candidate_order=candidate_order,
        candidate_snapshot_hash=(
            str(row["candidate_snapshot_hash"])
            if row.get("candidate_snapshot_hash") is not None
            else None
        ),
        contact_state=row["contact_state"],
        blocking_inputs=tuple(row["blocking_inputs"]),
        effect_capability=row["effect_capability"],
        approval_contract=row["approval_contract"],
        execution_status=row["execution_status"],
        payload_hash=str(row["payload_hash"]),
        detected_at=row["detected_at"],
    )


def _availability_from_row(row: Mapping[str, Any]) -> AvailabilitySubmissionDTO:
    preferences = row["preferences"]
    return AvailabilitySubmissionDTO(
        id=str(row["id"]),
        cycle_id=str(row["cycle_id"]),
        store_id=str(row["store_id"]),
        staff_id=str(row["staff_id"]),
        version=int(row["version"]),
        available_windows=tuple(row["available_windows"]),
        unavailable_windows=tuple(row["unavailable_windows"]),
        preferred_windows=tuple(preferences.get("preferred_windows", [])),
        avoid_windows=tuple(preferences.get("avoid_windows", [])),
        source=row["source"],
        payload_hash=str(row["payload_hash"]),
        created_at=row["created_at"],
    )


def _artifact_from_row(row: Mapping[str, Any]) -> VacancyArtifactDTO:
    return VacancyArtifactDTO(
        id=str(row["id"]),
        artifact_kind=row["artifact_kind"],
        subject_staff_id=row.get("subject_staff_id"),
        payload=dict(row["payload"]),
        payload_hash=str(row["payload_hash"]),
        risk_tier=row["risk_tier"],
        approval_contract=row["approval_contract"],
        effect_capability=row["effect_capability"],
        created_at=row["created_at"],
    )


def _ranked_candidate_payload(item: RankedVacancyCandidate) -> dict[str, Any]:
    return {
        "staff_id": item.staff_id,
        "eligible": item.eligible,
        "rank": item.rank,
        "recent_burden_minutes": item.recent_burden_minutes,
        "burden_delta_from_least": item.burden_delta_from_least,
        "hard_evidence": [asdict(evidence) for evidence in item.hard_evidence],
        "soft_evidence": [asdict(evidence) for evidence in item.soft_evidence],
    }


def _preparation_from_row(
    row: Mapping[str, Any], *, current_watermark: str, current_draft_version: int
) -> ScheduleApprovalPreparationDTO:
    return ScheduleApprovalPreparationDTO(
        id=str(row["id"]),
        store_id=str(row["store_id"]),
        cycle_id=str(row["cycle_id"]),
        draft_id=str(row["draft_id"]),
        draft_version=int(row["draft_version"]),
        draft_payload_hash=str(row["draft_payload_hash"]),
        input_watermark=str(row["input_watermark"]),
        recipient_ids=tuple(row["recipient_ids"]),
        channel=row["channel"],
        expected_cost_krw=int(row["expected_cost_krw"]),
        execute_before=row["execute_before"],
        step_payloads=tuple(row["step_payloads"]),
        aggregate_steps=tuple(row["aggregate_steps"]),
        aggregate_payload_hash=str(row["aggregate_payload_hash"]),
        risk_tier=row["risk_tier"],
        approval_contract=row["approval_contract"],
        runtime_linkage_status=row["runtime_linkage_status"],
        runtime_linkage_reason=str(row["runtime_linkage_reason"]),
        usable=(
            str(row["input_watermark"]) == current_watermark
            and int(row["draft_version"]) == current_draft_version
        ),
        effect_capability=row["effect_capability"],
        created_at=row["created_at"],
    )


def _source_evidence(
    *, source_ref: str, observed_at: datetime, watermark: str, as_of: datetime
) -> SourceEvidenceDTO:
    stale_after = observed_at + _FRESHNESS
    return SourceEvidenceDTO(
        source_ref=source_ref,
        source_mode=DataSourceMode.USER_INPUT,
        observed_at=observed_at,
        watermark=watermark,
        freshness=FreshnessDTO(
            source_mode=DataSourceMode.USER_INPUT,
            observed_at=observed_at,
            watermark=watermark,
            stale_after=stale_after,
            is_stale=as_of > stale_after,
            completeness_ratio=1,
        ),
    )


def _vacancy_case_projection(
    identity: ProductIdentity,
    vacancy: Mapping[str, Any],
    *,
    transition_ref: str | None = None,
) -> FeatureCaseProjection:
    observed_at = vacancy["detected_at"]
    shift_end_at = vacancy["shift_end_at"]
    assert isinstance(observed_at, datetime)
    assert isinstance(shift_end_at, datetime)
    ownership = resolve_case_ownership(identity.role, actor_id=identity.actor_id)
    return FeatureCaseProjection(
        tenant_id=identity.tenant_id,
        store_id=str(vacancy["store_id"]),
        feature_id="F03",
        primary_capability_id="peo01",
        source_type="schedule_vacancy",
        source_ref=f"schedule-vacancy:{vacancy['id']}",
        goal_ref="goal:restore-schedule-coverage",
        title="근무 결원 조정 필요",
        kind=ManagerCaseKind.EXCEPTION,
        severity=CaseSeverity.URGENT,
        user_attention=UserAttention.DECISION,
        owner_kind=ownership.kind,
        owner_ref=ownership.ref,
        observed_at=observed_at,
        stale_after=max(shift_end_at + timedelta(days=1), observed_at + timedelta(days=1)),
        source_watermark=(
            f"schedule-vacancy:{vacancy['payload_hash']}"
            + (f":{transition_ref}" if transition_ref is not None else "")
        ),
        confidence=1.0,
        confidence_basis="confirmed_absence_and_committed_shift",
        data_source_mode=DataSourceMode.USER_INPUT,
        effect_capability=EffectCapability.PROPOSAL_ONLY,
        canonical_refs=(
            f"schedule-vacancy:{vacancy['id']}",
            f"shift:{vacancy['affected_shift_id']}",
        ),
        evidence_refs=(str(vacancy["absence_evidence_ref"]),),
        due_at=vacancy["shift_start_at"],
        next_check_at=vacancy["shift_start_at"],
        next_action_kind=NextActionKind.REVIEW,
        next_action_label="결원 후보 검토",
        contributing_capability_refs=(f"peo02:attendance:{vacancy['attendance_record_id']}",),
    )


def _self_vacancy_command_target(
    lifecycle: CaseLifecycle | None,
    *,
    operation: Literal["withdrawal", "objection", "response"],
) -> CaseLifecycle | None:
    """New self commands use existing legal states; terminal work needs a correction route."""
    if lifecycle in {CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED}:
        return None
    if operation == "withdrawal" and lifecycle in {
        None,
        CaseLifecycle.DETECTED,
        CaseLifecycle.ASSESSING,
    }:
        return CaseLifecycle.ASSESSING
    return CaseLifecycle.NEEDS_TAKEOVER


def _self_vacancy_response_state(
    artifacts: Sequence[Mapping[str, Any]],
) -> tuple[
    Literal[
        "not_responded",
        "available",
        "partially_available",
        "unavailable",
        "question",
        "withdrawn",
    ],
    str | None,
    Mapping[str, Any] | None,
]:
    """Fold ordered own history for both the self read model and new withdrawal admission."""
    response_state: Literal[
        "not_responded",
        "available",
        "partially_available",
        "unavailable",
        "question",
        "withdrawn",
    ] = "not_responded"
    latest_response_ref: str | None = None
    latest_candidate_response: Mapping[str, Any] | None = None
    for artifact in artifacts:
        kind = str(artifact["artifact_kind"])
        payload = artifact["payload"] if isinstance(artifact["payload"], Mapping) else {}
        if kind == "candidate_response" and payload.get("response") in {
            "available",
            "partially_available",
            "unavailable",
            "question",
        }:
            response_state = payload["response"]
            latest_response_ref = f"state:schedule_vacancy_artifacts:{artifact['id']}"
            latest_candidate_response = artifact
        elif kind == "withdrawal" and latest_response_ref is not None:
            response_state = "withdrawn"
            latest_response_ref = f"state:schedule_vacancy_artifacts:{artifact['id']}"
    return response_state, latest_response_ref, latest_candidate_response


class PostgresScheduleService:
    """Membership-scoped F03 read/proposal slice over canonical scheduling rows."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        clock: Clock | None = None,
        runtime_gateway: ScheduleApprovalRuntimeGateway | None = None,
        participant_receipts: ScheduleAcknowledgementPort | None = None,
    ) -> None:
        self._connect = conn_factory
        self._clock = clock or (lambda: datetime.now(UTC))
        self._runtime = runtime_gateway
        self.participant_receipts = participant_receipts
        self._case_projector = PostgresFeatureCaseProjector(conn_factory)

    @staticmethod
    def _access(cur: Any, identity: ProductIdentity, store_id: str) -> None:
        PostgresDashboardService._access(cur, identity, store_id)

    @staticmethod
    def _require_write(identity: ProductIdentity) -> None:
        if identity.role not in _WRITE_ROLES:
            raise PermissionDenied("schedule proposal writes require store manager authority")

    @staticmethod
    def _manager_case_refs(cur: Any, identity: ProductIdentity, store_id: str) -> tuple[str, ...]:
        cur.execute(
            "SELECT case_id::text FROM manager_cases WHERE tenant_id=%s AND store_id=%s "
            "AND feature_id='F03' AND lifecycle NOT IN ('resolved','cancelled') "
            "ORDER BY opened_at,case_id",
            (identity.tenant_id, store_id),
        )
        return tuple(str(row["case_id"]) for row in cur.fetchall())

    @staticmethod
    def _self_access(
        cur: Any,
        identity: ProductIdentity,
        store_id: str,
        *,
        hold_authority_until_commit: bool = False,
    ) -> None:
        if identity.role != "staff":
            raise PermissionDenied("employee self endpoint requires the staff role")
        if identity.store_id != store_id:
            raise PermissionDenied("staff requests must remain in the verified store scope")
        query = (
            "SELECT 1 FROM tenant_memberships membership JOIN staff "
            "ON staff.tenant_id=membership.tenant_id "
            "AND staff.staff_id=membership.user_id "
            "WHERE membership.tenant_id=%s AND membership.store_id=%s "
            "AND membership.user_id=%s AND membership.role='staff' "
            "AND membership.status='active' AND staff.employment_status='employed'"
        )
        if hold_authority_until_commit:
            query += " FOR SHARE OF membership, staff NOWAIT"
        try:
            cur.execute(query, (identity.tenant_id, store_id, identity.actor_id))
        except LockNotAvailable as error:
            if not hold_authority_until_commit:
                raise
            raise ScheduleVersionConflict(
                "employee authority changed during the request"
            ) from error
        if cur.fetchone() is None:
            raise PermissionDenied("active employee membership is required")

    def _self_vacancy_relation(
        self, cur: Any, identity: ProductIdentity, vacancy: Mapping[str, Any]
    ) -> tuple[bool, Mapping[str, Any] | None, Mapping[str, Any] | None]:
        """The same current membership and request relation gates every self endpoint."""
        self._self_access(cur, identity, str(vacancy["store_id"]))
        cur.execute(
            "SELECT snapshot_id,candidate_eligible FROM "
            "app.schedule_vacancy_own_candidate(%s::uuid,%s::uuid)",
            (identity.tenant_id, str(vacancy["id"])),
        )
        projection = cur.fetchone()
        snapshot = {"id": projection["snapshot_id"]} if projection is not None else None
        candidate: Mapping[str, Any] | None = (
            {"eligible": projection["candidate_eligible"]} if projection is not None else None
        )
        affected = str(vacancy["staff_id"]) == identity.actor_id
        if not affected and candidate is None:
            raise PermissionDenied("staff may read or change only related schedule vacancies")
        return affected, candidate, snapshot

    @staticmethod
    def _require_current_withdrawal_source(
        cur: Any,
        identity: ProductIdentity,
        vacancy: Mapping[str, Any],
        *,
        response_id: str,
        response_hash: str,
        withdrawal_id: str,
    ) -> None:
        """Recheck this command's exact response after waiting; no writer fence."""
        cur.execute(
            "SELECT id,artifact_kind,payload,payload_hash,created_at "
            "FROM schedule_vacancy_artifacts WHERE tenant_id=%s AND store_id=%s "
            "AND vacancy_id=%s AND subject_staff_id=%s "
            "AND artifact_kind IN ('candidate_response','withdrawal') "
            "ORDER BY created_at,id",
            (
                identity.tenant_id,
                str(vacancy["store_id"]),
                str(vacancy["id"]),
                identity.actor_id,
            ),
        )
        history = [dict(row) for row in cur.fetchall() if str(row["id"]) != withdrawal_id]
        state, _ref, current = _self_vacancy_response_state(history)
        if (
            state not in {"available", "partially_available"}
            or current is None
            or str(current["id"]) != response_id
        ):
            raise ScheduleVersionConflict(
                "current available response changed while withdrawal waited"
            )
        payload = current["payload"]
        if (
            not isinstance(payload, Mapping)
            or canonical_payload_hash(payload) != response_hash
            or current["payload_hash"] != response_hash
        ):
            raise ScheduleVersionConflict(
                "current available response hash changed while withdrawal waited"
            )

    @staticmethod
    def _self_vacancy_case_lifecycle(
        cur: Any,
        identity: ProductIdentity,
        vacancy: Mapping[str, Any],
        *,
        lock_until_commit: bool = False,
    ) -> CaseLifecycle | None:
        """Read a server-derived Case; new response admission can hold an existing lock.

        Partial coordination creates the canonical Case before source insertion.
        GET never creates or transitions a Case.
        """
        projected = project_feature_case(
            _vacancy_case_projection(identity, vacancy),
            actor_type="product_user",
            actor_ref=identity.actor_id,
        ).case
        cur.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND store_id=%s AND case_id=%s"
            + (" FOR UPDATE" if lock_until_commit else ""),
            (identity.tenant_id, str(vacancy["store_id"]), projected.case_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        try:
            return CaseLifecycle(row["lifecycle"])
        except ValueError as exc:
            raise ScheduleVersionConflict(
                "vacancy Case state cannot accept a self command"
            ) from exc

    @staticmethod
    def _latest_availability(
        cur: Any, identity: ProductIdentity, cycle_id: str
    ) -> dict[str, dict[str, Any]]:
        cur.execute(
            "SELECT DISTINCT ON (staff_id) * FROM schedule_availability_versions "
            "WHERE tenant_id=%s AND cycle_id=%s ORDER BY staff_id,version DESC,id DESC",
            (identity.tenant_id, cycle_id),
        )
        return {str(row["staff_id"]): dict(row) for row in cur.fetchall()}

    @staticmethod
    def _attach_staff_facts(
        cur: Any, identity: ProductIdentity, drafts: list[dict[str, Any]]
    ) -> None:
        """배정에 **사람 이름**을 붙이고 초안에 **인건비 추정**을 얹는다 (PLAN_56 Phase 7).

        🔴 종전에는 화면이 `staff_id` 를 그대로 그렸다 — 누가 언제 일하는가가 이 화면의
           전부인데, 점주는 `a7f3…` 를 보고 누구인지 알 수 없다.

        🔒 **개인 시급은 응답에 안 싣는다.** 여기서 곱해서 **합계**로만 낸다(§0.5.2).
           한 번 내보내면 그 뒤로 누가 보는지 통제할 수 없다.

        🔴 **시급 미상은 0원이 아니다.** 0으로 채우면 추정이 실제보다 작아지고, 점주는
           그 숫자를 믿고 근무표를 확정한다. 빠진 사람 수를 함께 낸다.

        ⚠️ 질의는 **RLS 안**에서 돈다(호출자가 `GucTenantScope` 를 건 트랜잭션). 밖으로
           빼면 다른 테넌트의 이름이 섞인다.
        """
        staff_ids = {
            str(item["staff_id"])
            for draft in drafts
            for item in draft["assignments"]
            if item.get("staff_id")
        }
        if not staff_ids:
            return

        cur.execute(
            "SELECT staff_id, name, role, is_minor, hourly_wage_krw FROM staff "
            "WHERE tenant_id=%s AND staff_id=ANY(%s)",
            (identity.tenant_id, sorted(staff_ids)),
        )
        facts = {str(row["staff_id"]): dict(row) for row in cur.fetchall()}

        for draft in drafts:
            minutes_by_staff: dict[str, int] = {}
            enriched: list[dict[str, Any]] = []
            for item in draft["assignments"]:
                assignment = dict(item)
                staff_id = str(assignment.get("staff_id") or "")
                known = facts.get(staff_id)
                if known is not None:
                    assignment["staff_name"] = known["name"]
                    assignment["staff_role"] = known["role"]
                    assignment["is_minor"] = known["is_minor"]
                enriched.append(assignment)
                minutes_by_staff[staff_id] = minutes_by_staff.get(staff_id, 0) + _paid_minutes(
                    assignment
                )
            draft["assignments"] = enriched

            paid = 0
            missing = 0
            for staff_id, minutes in minutes_by_staff.items():
                wage = (facts.get(staff_id) or {}).get("hourly_wage_krw")
                if wage is None:
                    missing += 1
                    continue
                paid += round(int(wage) * minutes / 60)
            draft["estimated_labor_cost_krw"] = None if missing and not paid else paid
            draft["labor_cost_missing_staff_count"] = missing

    @staticmethod
    def _current_input_watermark(
        cur: Any, identity: ProductIdentity, *, cycle_id: str, store_id: str
    ) -> str:
        return current_schedule_input_watermark(
            cur,
            tenant_id=identity.tenant_id,
            cycle_id=cycle_id,
            store_id=store_id,
        )

    @staticmethod
    def _window_items(
        raw: Sequence[Mapping[str, Any]],
    ) -> tuple[AvailabilityWindowDTO, ...]:
        return tuple(AvailabilityWindowDTO.model_validate(item) for item in raw)

    @staticmethod
    def _contains_shift(
        available: Sequence[AvailabilityWindowDTO],
        unavailable: Sequence[AvailabilityWindowDTO],
        *,
        start_at: datetime,
        end_at: datetime,
    ) -> bool:
        contained = any(
            window.start_at <= start_at and end_at <= window.end_at for window in available
        )
        blocked = any(
            window.start_at < end_at and start_at < window.end_at for window in unavailable
        )
        return contained and not blocked

    @staticmethod
    def _artifact_for_key(
        cur: Any, identity: ProductIdentity, idempotency_key: str
    ) -> dict[str, Any] | None:
        # Existing transaction advisory-lock + tenant/key UNIQUE contracts serialize replay.
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"schedule-vacancy-artifact:{identity.tenant_id}:{idempotency_key}",),
        )
        cur.execute(
            "SELECT * FROM schedule_vacancy_artifacts WHERE tenant_id=%s AND idempotency_key=%s",
            (identity.tenant_id, idempotency_key),
        )
        row = cur.fetchone()
        return dict(row) if row is not None else None

    @staticmethod
    def _require_self_command_replay(
        row: Mapping[str, Any],
        identity: ProductIdentity,
        *,
        vacancy: Mapping[str, Any],
        artifact_kind: str,
        command: Mapping[str, Any],
    ) -> None:
        """Bind the immutable receipt to human intent, separate from derived source evidence."""
        payload = row["payload"]
        if (
            str(row["tenant_id"]) != identity.tenant_id
            or str(row["store_id"]) != str(vacancy["store_id"])
            or str(row["vacancy_id"]) != str(vacancy["id"])
            or row["artifact_kind"] != artifact_kind
            or row["subject_staff_id"] != identity.actor_id
            or row["actor_id"] != identity.actor_id
            or row["actor_role"] != identity.role
            or not isinstance(payload, Mapping)
            or canonical_payload_hash({key: payload.get(key) for key in command})
            != canonical_payload_hash(command)
        ):
            raise InvalidValue("vacancy artifact idempotency key changed its binding")

    @staticmethod
    def _insert_artifact(
        cur: Any,
        identity: ProductIdentity,
        *,
        store_id: str,
        vacancy_id: str,
        artifact_kind: str,
        subject_staff_id: str | None,
        payload: Mapping[str, Any],
        risk_tier: str,
        approval_contract: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        payload_hash = canonical_payload_hash(payload)
        replay = PostgresScheduleService._artifact_for_key(cur, identity, idempotency_key)
        if replay is not None:
            if (
                str(replay["vacancy_id"]) != vacancy_id
                or replay["artifact_kind"] != artifact_kind
                or replay["payload_hash"] != payload_hash
                or replay["subject_staff_id"] != subject_staff_id
            ):
                raise InvalidValue("vacancy artifact idempotency key changed its binding")
            return dict(replay)
        cur.execute(
            "INSERT INTO schedule_vacancy_artifacts("
            "id,tenant_id,store_id,vacancy_id,artifact_kind,subject_staff_id,"
            "actor_id,actor_role,payload,payload_hash,risk_tier,approval_contract,"
            "idempotency_key,created_at) VALUES "
            "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,clock_timestamp()) "
            "RETURNING *",
            (
                str(uuid4()),
                identity.tenant_id,
                store_id,
                vacancy_id,
                artifact_kind,
                subject_staff_id,
                identity.actor_id,
                identity.role,
                Jsonb(dict(payload)),
                payload_hash,
                risk_tier,
                approval_contract,
                idempotency_key,
            ),
        )
        row = cur.fetchone()
        assert row is not None
        return dict(row)

    def put_availability(
        self,
        identity: ProductIdentity,
        *,
        cycle_id: str,
        body: PutAvailabilityBody,
    ) -> AvailabilitySubmissionDTO:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_cycles WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, cycle_id),
                )
                cycle = cur.fetchone()
                if cycle is None:
                    raise InvalidValue("schedule cycle not found")
                store_id = str(cycle["store_id"])
                self._self_access(cur, identity, store_id)
                timezone = ZoneInfo(str(cycle["timezone"]))
                cycle_start = datetime.combine(cycle["week_start"], datetime.min.time(), timezone)
                cycle_end = cycle_start + timedelta(days=7)
                windows = (
                    *body.available_windows,
                    *body.unavailable_windows,
                    *body.preferred_windows,
                    *body.avoid_windows,
                )
                if any(
                    item.start_at.astimezone(timezone) < cycle_start
                    or item.end_at.astimezone(timezone) > cycle_end
                    for item in windows
                ):
                    raise InvalidValue("availability windows must stay inside the cycle week")
                if any(
                    available.start_at < unavailable.end_at
                    and unavailable.start_at < available.end_at
                    for available in body.available_windows
                    for unavailable in body.unavailable_windows
                ):
                    raise InvalidValue("available and unavailable windows cannot overlap")
                available = [item.model_dump(mode="json") for item in body.available_windows]
                unavailable = [item.model_dump(mode="json") for item in body.unavailable_windows]
                preferences = {
                    "preferred_windows": [
                        item.model_dump(mode="json") for item in body.preferred_windows
                    ],
                    "avoid_windows": [item.model_dump(mode="json") for item in body.avoid_windows],
                }
                payload = {
                    "tenant_id": identity.tenant_id,
                    "store_id": store_id,
                    "cycle_id": cycle_id,
                    "staff_id": identity.actor_id,
                    "available_windows": available,
                    "unavailable_windows": unavailable,
                    "preferences": preferences,
                    "source": "employee_self",
                }
                payload_hash = canonical_payload_hash(payload)
                cur.execute(
                    "SELECT * FROM schedule_availability_versions WHERE tenant_id=%s "
                    "AND idempotency_key=%s",
                    (identity.tenant_id, body.idempotency_key),
                )
                replay = cur.fetchone()
                if replay is not None:
                    if (
                        str(replay["cycle_id"]) != cycle_id
                        or replay["staff_id"] != identity.actor_id
                        or int(replay["version"]) != body.expected_version + 1
                        or replay["payload_hash"] != payload_hash
                    ):
                        raise InvalidValue("availability idempotency key changed its binding")
                    return _availability_from_row(replay)
                cur.execute(
                    "SELECT COALESCE(max(version),0) AS version "
                    "FROM schedule_availability_versions WHERE tenant_id=%s "
                    "AND cycle_id=%s AND staff_id=%s",
                    (identity.tenant_id, cycle_id, identity.actor_id),
                )
                current = cur.fetchone()
                assert current is not None
                current_version = int(current["version"])
                if current_version != body.expected_version:
                    raise ScheduleVersionConflict("availability version conflict")
                cur.execute(
                    "INSERT INTO schedule_availability_versions("
                    "id,tenant_id,store_id,cycle_id,staff_id,version,available_windows,"
                    "unavailable_windows,preferences,payload_hash,idempotency_key,created_by) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        cycle_id,
                        identity.actor_id,
                        current_version + 1,
                        Jsonb(available),
                        Jsonb(unavailable),
                        Jsonb(preferences),
                        payload_hash,
                        body.idempotency_key,
                        identity.actor_id,
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                cancel_schedule_queued_notifications(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    cycle_id=cycle_id,
                )
                return _availability_from_row(row)

    def create_cycle(
        self, identity: ProductIdentity, body: CreateScheduleCycleBody
    ) -> ScheduleCycleDTO:
        self._require_write(identity)
        store_id = str(body.store_id)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM schedule_cycles WHERE tenant_id=%s AND idempotency_key=%s",
                    (identity.tenant_id, body.idempotency_key),
                )
                existing = cur.fetchone()
                if existing is not None:
                    if (
                        str(existing["store_id"]) != store_id
                        or existing["week_start"] != body.week_start
                        or existing["timezone"] != body.timezone
                    ):
                        raise InvalidValue("cycle idempotency key reused for a different payload")
                    return _cycle_from_row(existing)
                cur.execute(
                    "INSERT INTO schedule_cycles("
                    "id,tenant_id,store_id,week_start,timezone,input_deadline,"
                    "planning_deadline,idempotency_key,created_by) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id,store_id,week_start) DO NOTHING RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        body.week_start,
                        body.timezone,
                        body.input_deadline,
                        body.planning_deadline,
                        body.idempotency_key,
                        identity.actor_id,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        "SELECT * FROM schedule_cycles WHERE tenant_id=%s AND store_id=%s "
                        "AND week_start=%s",
                        (identity.tenant_id, store_id, body.week_start),
                    )
                    row = cur.fetchone()
                assert row is not None
                if row["timezone"] != body.timezone:
                    raise ScheduleVersionConflict("cycle already exists with a different timezone")
                return _cycle_from_row(row)

    def create_draft(
        self,
        identity: ProductIdentity,
        *,
        cycle_id: str,
        body: CreateScheduleDraftBody,
    ) -> ScheduleDraftVersionDTO:
        self._require_write(identity)
        uncovered = [item.model_dump(mode="json") for item in body.uncovered_slots]
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_cycles WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, cycle_id),
                )
                cycle = cur.fetchone()
                if cycle is None:
                    raise InvalidValue("schedule cycle not found")
                store_id = str(cycle["store_id"])
                self._access(cur, identity, store_id)
                input_watermark = self._current_input_watermark(
                    cur, identity, cycle_id=cycle_id, store_id=store_id
                )
                if body.input_watermark is not None and body.input_watermark != input_watermark:
                    raise ScheduleVersionConflict("schedule input watermark changed")
                latest = self._latest_availability(cur, identity, cycle_id)
                normalized: list[ScheduleAssignmentDTO] = []
                availability_violations: list[dict[str, Any]] = []
                histories: dict[tuple[str, str], list[dict[str, Any]]] = {}
                for reply_row in current_schedule_vacancy_replies(
                    cur,
                    tenant_id=identity.tenant_id,
                    cycle_id=cycle_id,
                    store_id=store_id,
                ):
                    histories.setdefault(
                        (
                            str(reply_row["vacancy_id"]),
                            str(reply_row["subject_staff_id"]),
                        ),
                        [],
                    ).append(reply_row)
                for item in body.assignments:
                    related = [
                        history
                        for (_vacancy, staff), history in histories.items()
                        if staff == item.staff_id
                        and history[-1]["shift_start_at"] < item.end_at
                        and item.start_at < history[-1]["shift_end_at"]
                    ]
                    if related:
                        source_refs = []
                        for history in related:
                            state, _response_ref, response = _self_vacancy_response_state(history)
                            current = history[-1]
                            ref = f"state:schedule_vacancy_artifacts:{current['id']}"
                            source_refs.append((current["created_at"], str(current["id"]), ref))
                            raw_windows = (
                                response["payload"].get("available_windows", [])
                                if state == "partially_available" and response is not None
                                else [
                                    {
                                        "start_at": current["shift_start_at"],
                                        "end_at": current["shift_end_at"],
                                    }
                                ]
                                if state == "available"
                                else []
                            )
                            if not self._contains_shift(
                                self._window_items(raw_windows),
                                (),
                                start_at=item.start_at,
                                end_at=item.end_at,
                            ):
                                availability_violations.append(
                                    {
                                        "code": "availability_outside_current_reply",
                                        "staff_id": item.staff_id,
                                        "detail": (
                                            "직원이 현재 응답한 가능 시간에 "
                                            "포함되지 않는 배정입니다."
                                        ),
                                        "rule_ref": ref,
                                    }
                                )
                        ref = max(source_refs)[2]
                        if (
                            item.availability_basis == "employee_submission"
                            and item.availability_ref not in {None, ref}
                        ):
                            raise InvalidValue("employee request response reference is not current")
                        normalized.append(
                            item.model_copy(
                                update={
                                    "availability_basis": "employee_submission",
                                    "availability_ref": ref,
                                }
                            )
                        )
                        continue
                    if item.availability_basis == "manager_attestation":
                        normalized.append(item)
                        continue
                    submission = latest.get(item.staff_id)
                    if submission is None:
                        if item.availability_basis == "employee_submission":
                            raise InvalidValue("employee availability reference does not exist")
                        normalized.append(
                            item.model_copy(
                                update={
                                    "availability_basis": "missing",
                                    "availability_ref": None,
                                }
                            )
                        )
                        continue
                    ref = (
                        f"state:schedule_availability_versions:{submission['id']}:"
                        f"v{submission['version']}"
                    )
                    if item.availability_ref is not None and item.availability_ref != ref:
                        raise InvalidValue("employee availability reference is not current")
                    available = self._window_items(submission["available_windows"])
                    unavailable = self._window_items(submission["unavailable_windows"])
                    normalized.append(
                        item.model_copy(
                            update={
                                "availability_basis": "employee_submission",
                                "availability_ref": ref,
                            }
                        )
                    )
                    if not self._contains_shift(
                        available,
                        unavailable,
                        start_at=item.start_at,
                        end_at=item.end_at,
                    ):
                        availability_violations.append(
                            {
                                "code": "availability_outside_submitted_windows",
                                "staff_id": item.staff_id,
                                "detail": "assignment is outside current employee availability",
                                "rule_ref": ref,
                            }
                        )
                assignments = [_assignment_payload(item) for item in normalized]
                cur.execute(
                    "SELECT * FROM schedule_draft_versions WHERE tenant_id=%s "
                    "AND idempotency_key=%s",
                    (identity.tenant_id, body.idempotency_key),
                )
                replay = cur.fetchone()
                if replay is not None:
                    if (
                        str(replay["cycle_id"]) != cycle_id
                        or int(replay["base_version"]) != body.expected_version
                        or replay["assignments"] != assignments
                        or replay["uncovered_slots"] != uncovered
                        or replay["input_watermark"] != input_watermark
                        or replay["ruleset_version"] != body.ruleset_version
                    ):
                        raise InvalidValue("draft idempotency key reused for a different payload")
                    replay = dict(replay)
                    replay["current_input_watermark"] = input_watermark
                    return _draft_from_row(replay)
                current_version = int(cycle["current_draft_version"])
                if current_version != body.expected_version:
                    raise ScheduleVersionConflict(
                        f"draft version conflict: expected {body.expected_version}, "
                        f"current {current_version}"
                    )
                self._validate_assignments(cur, identity, cycle, normalized)
                previous: Sequence[Mapping[str, Any]] = ()
                if current_version:
                    cur.execute(
                        "SELECT assignments FROM schedule_draft_versions WHERE tenant_id=%s "
                        "AND cycle_id=%s AND version=%s",
                        (identity.tenant_id, cycle_id, current_version),
                    )
                    prior = cur.fetchone()
                    if prior is None:
                        raise ScheduleVersionConflict("cycle draft pointer is missing")
                    previous = prior["assignments"]
                violations = self._hard_violations(
                    cur,
                    identity,
                    normalized,
                    timezone=ZoneInfo(str(cycle["timezone"])),
                )
                violations.extend(availability_violations)
                violations.sort(key=lambda item: (item["staff_id"], item["code"], item["detail"]))
                # 🔒 문자열 리터럴을 쓰지 않는다 — 화면 번역표와의 일치를 센서가
                #    검사할 수 있어야 한다(`BlockingInputCode` 주석 참조).
                demand_version, server_uncovered = self._server_shortfall(
                    cur, identity, cycle, normalized
                )
                blocking: list[str] = []
                if any(item.availability_basis == "missing" for item in normalized):
                    blocking.append(BlockingInputCode.STAFF_AVAILABILITY.value)
                if uncovered or server_uncovered:
                    blocking.append(BlockingInputCode.UNCOVERED_SLOTS.value)
                if violations:
                    blocking.append(BlockingInputCode.HARD_CONSTRAINT_VIOLATIONS.value)
                version = current_version + 1
                diff = _schedule_diff(previous, assignments)
                payload = {
                    "tenant_id": identity.tenant_id,
                    "store_id": store_id,
                    "cycle_id": cycle_id,
                    "version": version,
                    "base_version": current_version,
                    "assignments": assignments,
                    "uncovered_slots": uncovered,
                    "hard_violations": violations,
                    "soft_tradeoffs": list(body.soft_tradeoffs),
                    "diff": diff,
                    "input_watermark": input_watermark,
                    "ruleset_version": body.ruleset_version,
                    "approval_contract": ApprovalContract.A1.value,
                }
                if demand_version is not None:
                    # 필요 인원을 입력한 매장만 해시에 판단 근거를 더한다. 입력하지 않은 매장의
                    # 기존 초안 해시는 바뀌지 않는다.
                    payload["server_uncovered_slots"] = server_uncovered
                    payload["staffing_demand_version"] = demand_version
                cur.execute(
                    "INSERT INTO schedule_draft_versions("
                    "id,tenant_id,store_id,cycle_id,version,base_version,assignments,"
                    "uncovered_slots,hard_violations,soft_tradeoffs,diff,input_watermark,"
                    "ruleset_version,blocking_inputs,approval_ready,payload_hash,"
                    "idempotency_key,created_by,server_uncovered_slots,staffing_demand_version) "
                    "VALUES "
                    "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        cycle_id,
                        version,
                        current_version,
                        Jsonb(assignments),
                        Jsonb(uncovered),
                        Jsonb(violations),
                        Jsonb(list(body.soft_tradeoffs)),
                        Jsonb(diff),
                        input_watermark,
                        body.ruleset_version,
                        blocking,
                        not blocking,
                        canonical_payload_hash(payload),
                        body.idempotency_key,
                        identity.actor_id,
                        Jsonb(server_uncovered),
                        demand_version,
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                cur.execute(
                    "UPDATE schedule_cycles SET current_draft_version=%s,status='draft_ready',"
                    "updated_at=GREATEST(updated_at,%s) WHERE tenant_id=%s AND id=%s "
                    "AND current_draft_version=%s",
                    (
                        version,
                        self._now(),
                        identity.tenant_id,
                        cycle_id,
                        current_version,
                    ),
                )
                if cur.rowcount != 1:
                    raise ScheduleVersionConflict("schedule draft CAS failed")
                cancel_schedule_queued_notifications(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    cycle_id=cycle_id,
                )
                row = dict(row)
                row["current_input_watermark"] = input_watermark
                return _draft_from_row(row)

    @staticmethod
    def _server_shortfall(
        cur: Any,
        identity: ProductIdentity,
        cycle: Mapping[str, Any],
        assignments: Sequence[ScheduleAssignmentDTO],
    ) -> tuple[int | None, list[dict[str, Any]]]:
        """The shortfall the server computes from the store's current required headcount.

        A store that never entered its demand returns (None, []) and keeps the previous
        behaviour. Otherwise the result cannot be hidden by the request body.
        """
        cur.execute(
            "SELECT version,slots FROM store_staffing_demand_versions "
            "WHERE tenant_id=%s AND store_id=%s ORDER BY version DESC LIMIT 1",
            (identity.tenant_id, cycle["store_id"]),
        )
        demand = cur.fetchone()
        if demand is None:
            return None, []
        slots = [
            DemandSlot(
                weekday=int(item["weekday"]),
                start_minute=int(item["start_minute"]),
                end_minute=int(item["end_minute"]),
                required=int(item["required"]),
            )
            for item in demand["slots"]
        ]
        shortfalls = find_shortfalls(
            slots,
            [(item.start_at, item.end_at) for item in assignments],
            week_start=cycle["week_start"],
            tz=ZoneInfo(str(cycle["timezone"])),
        )
        return int(demand["version"]), [
            UncoveredSlotDTO(
                start_at=item.start_at, end_at=item.end_at, shortfall=item.shortfall
            ).model_dump(mode="json")
            for item in shortfalls
        ]

    def staffing_demand(self, identity: ProductIdentity, *, store_id: str) -> StaffingDemandDTO:
        self._require_write(identity)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._access(cur, identity, store_id)
                cur.execute(
                    "SELECT version,slots,created_at FROM store_staffing_demand_versions "
                    "WHERE tenant_id=%s AND store_id=%s ORDER BY version DESC LIMIT 1",
                    (identity.tenant_id, store_id),
                )
                row = cur.fetchone()
                return self._demand_dto(store_id, row)

    @staticmethod
    def _demand_dto(store_id: str, row: Mapping[str, Any] | None) -> StaffingDemandDTO:
        if row is None:
            return StaffingDemandDTO(store_id=store_id, version=0, slots=())
        return StaffingDemandDTO(
            store_id=store_id,
            version=int(row["version"]),
            slots=tuple(StaffingDemandSlotDTO(**item) for item in row["slots"]),
            created_at=row["created_at"],
        )

    def put_staffing_demand(
        self, identity: ProductIdentity, body: PutStaffingDemandBody
    ) -> StaffingDemandDTO:
        self._require_write(identity)
        slots = [
            DemandSlot(item.weekday, item.start_minute, item.end_minute, item.required)
            for item in body.slots
        ]
        validate_demand(slots)
        store_id = str(body.store_id)
        stored = [item.model_dump(mode="json") for item in body.slots]
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._access(cur, identity, store_id)
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"{identity.tenant_id}:{store_id}:staffing-demand",),
                )
                cur.execute(
                    "SELECT version,slots,created_at FROM store_staffing_demand_versions "
                    "WHERE tenant_id=%s AND store_id=%s AND idempotency_key=%s",
                    (identity.tenant_id, store_id, body.idempotency_key),
                )
                replay = cur.fetchone()
                if replay is not None:
                    if replay["slots"] != stored:
                        raise ScheduleVersionConflict(
                            "staffing demand idempotency key reused for a different payload"
                        )
                    return self._demand_dto(store_id, replay)
                cur.execute(
                    "SELECT coalesce(max(version),0) AS current "
                    "FROM store_staffing_demand_versions WHERE tenant_id=%s AND store_id=%s",
                    (identity.tenant_id, store_id),
                )
                current = cur.fetchone()
                assert current is not None
                if int(current["current"]) != body.expected_version:
                    raise ScheduleVersionConflict(
                        f"staffing demand version conflict: expected {body.expected_version}, "
                        f"current {current['current']}"
                    )
                cur.execute(
                    "INSERT INTO store_staffing_demand_versions"
                    "(tenant_id,store_id,version,slots,created_by,idempotency_key) "
                    "VALUES (%s,%s,%s,%s,%s,%s) RETURNING version,slots,created_at",
                    (
                        identity.tenant_id,
                        store_id,
                        body.expected_version + 1,
                        Jsonb(stored),
                        identity.actor_id,
                        body.idempotency_key,
                    ),
                )
                return self._demand_dto(store_id, cur.fetchone())

    @staticmethod
    def _validate_assignments(
        cur: Any,
        identity: ProductIdentity,
        cycle: Mapping[str, Any],
        assignments: Sequence[ScheduleAssignmentDTO],
    ) -> None:
        timezone = ZoneInfo(str(cycle["timezone"]))
        week_start = cycle["week_start"]
        cycle_start = datetime.combine(week_start, datetime.min.time(), timezone)
        cycle_end = cycle_start + timedelta(days=7)
        for item in assignments:
            if (
                item.start_at.astimezone(timezone) < cycle_start
                or item.end_at.astimezone(timezone) > cycle_end
            ):
                raise InvalidValue("assignment must stay inside the schedule cycle week")
        staff_ids = sorted({item.staff_id for item in assignments})
        if not staff_ids:
            return
        cur.execute(
            "SELECT staff_id FROM staff WHERE tenant_id=%s AND staff_id=ANY(%s::text[])",
            (identity.tenant_id, staff_ids),
        )
        registered = {str(row["staff_id"]) for row in cur.fetchall()}
        missing = sorted(set(staff_ids) - registered)
        if missing:
            raise InvalidValue(f"unregistered schedule staff: {','.join(missing)}")
        cur.execute(
            "SELECT user_id FROM tenant_memberships WHERE tenant_id=%s AND store_id=%s "
            "AND status='active' AND user_id=ANY(%s::text[])",
            (identity.tenant_id, str(cycle["store_id"]), staff_ids),
        )
        store_members = {str(row["user_id"]) for row in cur.fetchall()}
        outside_store = sorted(set(staff_ids) - store_members)
        if outside_store:
            raise PermissionDenied(
                f"schedule staff outside active store membership: {','.join(outside_store)}"
            )

    @staticmethod
    def _hard_violations(
        cur: Any,
        identity: ProductIdentity,
        assignments: Sequence[ScheduleAssignmentDTO],
        *,
        timezone: ZoneInfo,
    ) -> list[dict[str, Any]]:
        staff_ids = sorted({item.staff_id for item in assignments})
        profiles: dict[str, StaffProfile] = {}
        if staff_ids:
            # 🔴 `hire_date` 를 싣는다 (2026-08-17). 이전에는 세 곳 전부 이 컬럼을 읽지
            #    않아 `StaffProfile.hire_date` 가 **항상 `None`** 이었고, 그래서
            #    `run_labor_eligibility` 가 *"입사일 미상 — 계속근로기간 산정 불가"* 로
            #    전원 언제나 fail-closed 했다. 안전한 실패라 오류로 보이지 않았다.
            cur.execute(
                "SELECT staff_id,is_minor,hire_date FROM staff WHERE tenant_id=%s "
                "AND staff_id=ANY(%s::text[])",
                (identity.tenant_id, staff_ids),
            )
            profiles = {
                str(row["staff_id"]): StaffProfile(
                    staff_id=str(row["staff_id"]),
                    is_minor=bool(row["is_minor"]),
                    hire_date=row["hire_date"],
                )
                for row in cur.fetchall()
            }
        shifts = [
            Shift(
                shift_id=item.assignment_id,
                staff_id=item.staff_id,
                start_at=item.start_at.astimezone(timezone).replace(tzinfo=None),
                end_at=item.end_at.astimezone(timezone).replace(tzinfo=None),
                break_minutes=item.break_minutes,
            )
            for item in assignments
        ]
        violations: list[dict[str, Any]] = [
            {
                "code": item.code.value,
                "staff_id": item.staff_id,
                "detail": item.detail,
                "rule_ref": item.rule_ref,
            }
            for item in check_labor_constraints(shifts, profiles=profiles)
        ]
        violations.extend(
            {
                "code": item.code.value,
                "staff_id": item.staff_id,
                "detail": item.detail,
                "rule_ref": None,
            }
            for item in detect_conflicts(shifts)
        )
        return sorted(
            violations,
            key=lambda item: (item["staff_id"], item["code"], item["detail"]),
        )

    def schedules(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        date_from: date,
        date_to: date,
    ) -> ScheduleReadEnvelopeDTO:
        _validate_range(date_from, date_to)
        as_of = self._now()
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM schedule_cycles WHERE tenant_id=%s AND store_id=%s "
                    "AND week_start<=%s AND week_start+6>=%s ORDER BY week_start,id",
                    (identity.tenant_id, store_id, date_to, date_from),
                )
                cycle_rows = [dict(row) for row in cur.fetchall()]
                cycle_ids = [str(row["id"]) for row in cycle_rows]
                drafts: list[dict[str, Any]] = []
                if cycle_ids:
                    cur.execute(
                        "SELECT draft.* FROM schedule_draft_versions draft "
                        "JOIN schedule_cycles cycle ON cycle.tenant_id=draft.tenant_id "
                        "AND cycle.id=draft.cycle_id "
                        "WHERE draft.tenant_id=%s AND draft.cycle_id=ANY(%s::uuid[]) "
                        "AND draft.version=cycle.current_draft_version "
                        "AND (cycle.confirmed_version IS NULL "
                        "OR draft.version>cycle.confirmed_version) "
                        "ORDER BY cycle.week_start,draft.id",
                        (identity.tenant_id, cycle_ids),
                    )
                    drafts = [dict(row) for row in cur.fetchall()]
                    cycle_by_id = {str(row["id"]): row for row in cycle_rows}
                    for draft in drafts:
                        owner = cycle_by_id[str(draft["cycle_id"])]
                        draft["current_input_watermark"] = self._current_input_watermark(
                            cur,
                            identity,
                            cycle_id=str(draft["cycle_id"]),
                            store_id=str(owner["store_id"]),
                        )
                    self._attach_staff_facts(cur, identity, drafts)
                cur.execute(
                    "SELECT id::text,COALESCE(staff_id,user_id::text) AS staff_id,"
                    "start_at,end_at,COALESCE(break_minutes,0) AS break_minutes,role,"
                    "'committed' AS status FROM shifts WHERE tenant_id=%s AND store_id=%s "
                    "AND status='committed' AND start_at<%s AND end_at>%s "
                    "ORDER BY start_at,end_at,id",
                    (
                        identity.tenant_id,
                        store_id,
                        datetime.combine(
                            date_to + timedelta(days=1),
                            datetime.min.time(),
                            KST,
                        ),
                        datetime.combine(date_from, datetime.min.time(), KST),
                    ),
                )
                shift_rows = [dict(row) for row in cur.fetchall()]
                valid_shift_rows = [row for row in shift_rows if row["staff_id"] is not None]
                shifts = [ConfirmedShiftDTO(**row) for row in valid_shift_rows]
                invalid_shift_count = len(shift_rows) - len(valid_shift_rows)
                manager_case_refs = self._manager_case_refs(cur, identity, store_id)
        evidence: tuple[SourceEvidenceDTO, ...] = ()
        if cycle_rows:
            observed_at = max(row["updated_at"] for row in cycle_rows)
            watermark = canonical_payload_hash(
                {str(row["id"]): int(row["current_draft_version"]) for row in cycle_rows}
            )
            evidence = (
                _source_evidence(
                    source_ref=f"state:schedule_cycles:{store_id}:{date_from}:{date_to}",
                    observed_at=observed_at,
                    watermark=watermark,
                    as_of=as_of,
                ),
            )
        data = ScheduleReadModelDTO(
            store_id=store_id,
            date_from=date_from,
            date_to=date_to,
            cycles=tuple(_cycle_from_row(row) for row in cycle_rows),
            current_drafts=tuple(_draft_from_row(row) for row in drafts),
            confirmed_shifts=tuple(shifts),
            excluded_invalid_shift_count=invalid_shift_count,
            manager_case_refs=manager_case_refs,
            execution_status=("approval_required" if drafts else "not_executed"),
        )
        return ScheduleReadEnvelopeDTO(
            data=data,
            primary_capability_id="peo01",
            contributing_capability_refs=(),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=evidence,
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=(
                ("create_cycle", "edit_draft") if identity.role in _WRITE_ROLES else ()
            ),
            projection_as_of=as_of,
        )

    def cycle_detail(
        self, identity: ProductIdentity, *, cycle_id: str
    ) -> ScheduleDetailEnvelopeDTO:
        as_of = self._now()
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_cycles WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, cycle_id),
                )
                cycle = cur.fetchone()
                if cycle is None:
                    raise InvalidValue("schedule cycle not found")
                self._access(cur, identity, str(cycle["store_id"]))
                cur.execute(
                    "SELECT * FROM schedule_draft_versions WHERE tenant_id=%s "
                    "AND cycle_id=%s ORDER BY version",
                    (identity.tenant_id, cycle_id),
                )
                versions = [dict(row) for row in cur.fetchall()]
                current_watermark = self._current_input_watermark(
                    cur,
                    identity,
                    cycle_id=cycle_id,
                    store_id=str(cycle["store_id"]),
                )
                for version in versions:
                    version["current_input_watermark"] = current_watermark
                self._attach_staff_facts(cur, identity, versions)
                manager_case_refs = self._manager_case_refs(cur, identity, str(cycle["store_id"]))
        evidence = (
            _source_evidence(
                source_ref=f"state:schedule_cycles:{cycle_id}",
                observed_at=cycle["updated_at"],
                watermark=f"draft-version:{cycle['current_draft_version']}",
                as_of=as_of,
            ),
        )
        return ScheduleDetailEnvelopeDTO(
            data=ScheduleDetailDTO(
                cycle=_cycle_from_row(cycle),
                versions=tuple(_draft_from_row(row) for row in versions),
                manager_case_refs=manager_case_refs,
            ),
            primary_capability_id="peo01",
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=evidence,
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=(("edit_draft",) if identity.role in _WRITE_ROLES else ()),
            projection_as_of=as_of,
        )

    def _rank_candidates(
        self, cur: Any, identity: ProductIdentity, vacancy: Mapping[str, Any]
    ) -> tuple[tuple[RankedVacancyCandidate, ...], str, dict[str, Any]]:
        store_id = str(vacancy["store_id"])
        start_at = vacancy["shift_start_at"]
        end_at = vacancy["shift_end_at"]
        cur.execute(
            "SELECT * FROM schedule_cycles cycle WHERE cycle.tenant_id=%s "
            "AND cycle.store_id=%s "
            "AND cycle.week_start<=timezone(cycle.timezone,%s)::date "
            "AND cycle.week_start+6>=timezone(cycle.timezone,%s)::date "
            "ORDER BY cycle.week_start DESC,cycle.id LIMIT 1",
            (identity.tenant_id, store_id, start_at, start_at),
        )
        cycle = cur.fetchone()
        timezone = ZoneInfo(str(cycle["timezone"])) if cycle is not None else KST
        latest = (
            self._latest_availability(cur, identity, str(cycle["id"])) if cycle is not None else {}
        )
        cur.execute(
            "SELECT staff.staff_id,staff.is_minor,staff.hire_date FROM staff "
            "JOIN tenant_memberships membership "
            "ON membership.tenant_id=staff.tenant_id AND membership.user_id=staff.staff_id "
            "WHERE staff.tenant_id=%s AND membership.store_id=%s "
            "AND membership.role='staff' AND membership.status='active' "
            "AND staff.employment_status='employed' ORDER BY staff.staff_id",
            (identity.tenant_id, store_id),
        )
        staff_rows = [dict(row) for row in cur.fetchall()]
        staff_ids = [str(row["staff_id"]) for row in staff_rows]
        cur.execute(
            "SELECT id::text,COALESCE(staff_id,user_id::text) AS staff_id,start_at,end_at,"
            "COALESCE(break_minutes,0) AS break_minutes FROM shifts "
            "WHERE tenant_id=%s AND store_id=%s AND status='committed' "
            "AND COALESCE(staff_id,user_id::text)=ANY(%s::text[]) "
            "AND start_at<%s AND end_at>%s ORDER BY start_at,id",
            (
                identity.tenant_id,
                store_id,
                staff_ids,
                end_at + timedelta(days=7),
                start_at - timedelta(days=28),
            ),
        )
        shift_rows = [dict(row) for row in cur.fetchall()]
        affected_break = next(
            (
                int(row["break_minutes"])
                for row in shift_rows
                if str(row["id"]) == str(vacancy["affected_shift_id"])
            ),
            0,
        )
        profiles = {
            str(row["staff_id"]): StaffProfile(
                staff_id=str(row["staff_id"]),
                is_minor=bool(row["is_minor"]),
                hire_date=row["hire_date"],
            )
            for row in staff_rows
        }
        inputs: list[VacancyCandidateInput] = []
        availability_sources: list[dict[str, Any]] = []
        for staff_id in staff_ids:
            submission = latest.get(staff_id)
            availability_sources.append(
                {
                    "staff_id": staff_id,
                    "version": int(submission["version"]) if submission is not None else 0,
                    "payload_hash": (
                        str(submission["payload_hash"]) if submission is not None else None
                    ),
                }
            )
            availability_verified = False
            preferred = False
            avoid = False
            if submission is not None:
                available = self._window_items(submission["available_windows"])
                unavailable = self._window_items(submission["unavailable_windows"])
                availability_verified = self._contains_shift(
                    available,
                    unavailable,
                    start_at=start_at,
                    end_at=end_at,
                )
                preferences = submission["preferences"]
                preferred_windows = self._window_items(preferences.get("preferred_windows", []))
                avoid_windows = self._window_items(preferences.get("avoid_windows", []))
                preferred = any(
                    item.start_at < end_at and start_at < item.end_at for item in preferred_windows
                )
                avoid = any(
                    item.start_at < end_at and start_at < item.end_at for item in avoid_windows
                )
            own_shifts = [row for row in shift_rows if row["staff_id"] == staff_id]
            overlap = any(
                row["start_at"] < end_at and start_at < row["end_at"] for row in own_shifts
            )
            burden_start = start_at - timedelta(days=28)
            burden_minutes = round(
                sum(
                    max(
                        0.0,
                        (
                            min(row["end_at"], start_at) - max(row["start_at"], burden_start)
                        ).total_seconds()
                        / 60,
                    )
                    for row in own_shifts
                    if row["start_at"] < start_at and row["end_at"] > burden_start
                )
            )
            relevant = [
                Shift(
                    shift_id=str(row["id"]),
                    staff_id=staff_id,
                    start_at=row["start_at"].astimezone(timezone).replace(tzinfo=None),
                    end_at=row["end_at"].astimezone(timezone).replace(tzinfo=None),
                    break_minutes=int(row["break_minutes"]),
                )
                for row in own_shifts
                if row["start_at"] < end_at + timedelta(days=7)
                and row["end_at"] > start_at - timedelta(days=7)
            ]
            proposed = Shift(
                shift_id=f"vacancy-{vacancy['id']}-{staff_id}",
                staff_id=staff_id,
                start_at=start_at.astimezone(timezone).replace(tzinfo=None),
                end_at=end_at.astimezone(timezone).replace(tzinfo=None),
                break_minutes=affected_break,
            )
            candidate_shifts = [*relevant, proposed]
            labor_codes = tuple(
                sorted(
                    {
                        *(
                            item.code.value
                            for item in check_labor_constraints(
                                candidate_shifts,
                                profiles={staff_id: profiles[staff_id]},
                            )
                        ),
                        *(item.code.value for item in detect_conflicts(candidate_shifts)),
                    }
                )
            )
            inputs.append(
                VacancyCandidateInput(
                    staff_id=staff_id,
                    availability_verified=availability_verified,
                    has_committed_overlap=overlap,
                    labor_violation_codes=labor_codes,
                    recent_burden_minutes=int(burden_minutes),
                    is_affected_staff=staff_id == str(vacancy["staff_id"]),
                    preferred=preferred,
                    avoid=avoid,
                )
            )
        ranked = rank_vacancy_candidates(tuple(inputs))
        watermark = canonical_payload_hash(
            {
                "vacancy_id": str(vacancy["id"]),
                "affected_shift_id": str(vacancy["affected_shift_id"]),
                "availability_sources": availability_sources,
                "candidate_inputs": [asdict(item) for item in inputs],
            }
        )
        fairness = {
            "ordering": "recent_committed_burden_then_preference_then_staff_id",
            "burden_window_days": 28,
            "burden_source": "committed_shifts_only",
            "response_penalty_applied": False,
            "eligible_count": sum(1 for item in ranked if item.eligible),
        }
        return ranked, watermark, fairness

    def _create_candidate_snapshot(
        self, cur: Any, identity: ProductIdentity, vacancy: Mapping[str, Any]
    ) -> dict[str, Any]:
        ranked, watermark, fairness = self._rank_candidates(cur, identity, vacancy)
        payload = {
            "candidates": [_ranked_candidate_payload(item) for item in ranked],
            "input_watermark": watermark,
            "fairness_audit": fairness,
        }
        return self._insert_artifact(
            cur,
            identity,
            store_id=str(vacancy["store_id"]),
            vacancy_id=str(vacancy["id"]),
            artifact_kind="candidate_snapshot",
            subject_staff_id=None,
            payload=payload,
            risk_tier="R1",
            approval_contract="NONE",
            idempotency_key=f"f03:candidate-snapshot:{vacancy['id']}:{watermark}",
        )

    def detect_vacancies(
        self, identity: ProductIdentity, body: DetectVacanciesBody
    ) -> VacancyEnvelopeDTO:
        self._require_write(identity)
        _validate_range(body.date_from, body.date_to)
        store_id = str(body.store_id)
        scope = GucTenantScope(identity.tenant_id)
        projected: list[dict[str, Any]] = []
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._access(cur, identity, store_id)
                cur.execute(
                    "SELECT attendance.id::text AS attendance_record_id,"
                    "attendance.staff_id,shift.id::text AS affected_shift_id,"
                    "shift.start_at AS shift_start_at,shift.end_at AS shift_end_at,"
                    "CASE WHEN verified.event_id IS NOT NULL "
                    "AND verified.resulting_state='approved' "
                    "AND verified.proposed_status='confirmed_absence' "
                    "THEN 'state:attendance_correction_events:'||verified.event_id "
                    "ELSE 'state:attendance_records:'||attendance.id::text END "
                    "AS absence_evidence_ref "
                    "FROM attendance_records attendance JOIN shifts shift "
                    "ON shift.tenant_id=attendance.tenant_id "
                    "AND shift.store_id=attendance.store_id "
                    "AND COALESCE(shift.staff_id,shift.user_id::text)=attendance.staff_id "
                    "AND timezone(%s,shift.start_at)::date=attendance.work_date "
                    "LEFT JOIN LATERAL ("
                    "SELECT latest.id::text AS event_id,latest.resulting_state,"
                    "correction.proposed_change->>'status' AS proposed_status "
                    "FROM attendance_corrections correction "
                    "JOIN LATERAL (SELECT event.id,event.resulting_state "
                    "FROM attendance_correction_events event "
                    "WHERE event.tenant_id=correction.tenant_id "
                    "AND event.correction_id=correction.id "
                    "ORDER BY event.sequence DESC LIMIT 1) latest ON TRUE "
                    "WHERE correction.tenant_id=attendance.tenant_id "
                    "AND correction.store_id=attendance.store_id "
                    "AND correction.original_attendance_id=attendance.id "
                    "ORDER BY correction.created_at DESC,correction.id DESC LIMIT 1"
                    ") verified ON TRUE "
                    "WHERE attendance.tenant_id=%s AND attendance.store_id=%s "
                    "AND attendance.work_date BETWEEN %s AND %s "
                    "AND (attendance.status='confirmed_absence' OR ("
                    "verified.event_id IS NOT NULL AND verified.resulting_state='approved' "
                    "AND verified.proposed_status='confirmed_absence')) "
                    "AND shift.status='committed' ORDER BY shift.start_at,shift.id",
                    (
                        body.timezone,
                        identity.tenant_id,
                        store_id,
                        body.date_from,
                        body.date_to,
                    ),
                )
                detected = [dict(row) for row in cur.fetchall()]
                for item in detected:
                    payload = {
                        "tenant_id": identity.tenant_id,
                        "store_id": store_id,
                        "affected_shift_id": item["affected_shift_id"],
                        "attendance_record_id": item["attendance_record_id"],
                        "absence_evidence_ref": item["absence_evidence_ref"],
                        "staff_id": item["staff_id"],
                        "shift_start_at": item["shift_start_at"].isoformat(),
                        "shift_end_at": item["shift_end_at"].isoformat(),
                        "reason": "confirmed_absence",
                        "candidate_order": [],
                        "approval_contract": ApprovalContract.A1.value,
                    }
                    key = f"f03:vacancy:{item['attendance_record_id']}:{item['affected_shift_id']}"
                    cur.execute(
                        "INSERT INTO schedule_vacancies("
                        "id,tenant_id,store_id,affected_shift_id,attendance_record_id,"
                        "absence_evidence_ref,"
                        "staff_id,shift_start_at,shift_end_at,payload_hash,idempotency_key,"
                        "detected_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                        "ON CONFLICT (tenant_id,store_id,attendance_record_id,affected_shift_id) "
                        "DO NOTHING",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            store_id,
                            item["affected_shift_id"],
                            item["attendance_record_id"],
                            item["absence_evidence_ref"],
                            item["staff_id"],
                            item["shift_start_at"],
                            item["shift_end_at"],
                            canonical_payload_hash(payload),
                            key,
                            identity.actor_id,
                        ),
                    )
                    cur.execute(
                        "SELECT * FROM schedule_vacancies WHERE tenant_id=%s "
                        "AND store_id=%s AND attendance_record_id=%s "
                        "AND affected_shift_id=%s",
                        (
                            identity.tenant_id,
                            store_id,
                            item["attendance_record_id"],
                            item["affected_shift_id"],
                        ),
                    )
                    vacancy = cur.fetchone()
                    assert vacancy is not None
                    self._create_candidate_snapshot(cur, identity, vacancy)
                    projected.append(dict(vacancy))
        for vacancy in projected:
            self._case_projector.project(
                _vacancy_case_projection(identity, vacancy),
                scope,
                actor_type="product_user",
                actor_ref=identity.actor_id,
            )
        return self.vacancies(
            identity,
            store_id=store_id,
            date_from=body.date_from,
            date_to=body.date_to,
        )

    def vacancies(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        date_from: date,
        date_to: date,
    ) -> VacancyEnvelopeDTO:
        _validate_range(date_from, date_to)
        as_of = self._now()
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._access(cur, identity, store_id)
                cur.execute(
                    "SELECT vacancy.*,snapshot.payload AS candidate_snapshot_payload,"
                    "snapshot.payload_hash AS candidate_snapshot_hash "
                    "FROM schedule_vacancies vacancy LEFT JOIN LATERAL ("
                    "SELECT artifact.payload,artifact.payload_hash "
                    "FROM schedule_vacancy_artifacts artifact "
                    "WHERE artifact.tenant_id=vacancy.tenant_id "
                    "AND artifact.vacancy_id=vacancy.id "
                    "AND artifact.artifact_kind='candidate_snapshot' "
                    "ORDER BY artifact.created_at DESC,artifact.id DESC LIMIT 1"
                    ") snapshot ON TRUE WHERE vacancy.tenant_id=%s AND vacancy.store_id=%s "
                    "AND vacancy.shift_start_at<%s AND vacancy.shift_end_at>%s "
                    "ORDER BY vacancy.shift_start_at,vacancy.id",
                    (
                        identity.tenant_id,
                        store_id,
                        datetime.combine(
                            date_to + timedelta(days=1),
                            datetime.min.time(),
                            KST,
                        ),
                        datetime.combine(date_from, datetime.min.time(), KST),
                    ),
                )
                rows = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    "SELECT count(*) AS count FROM attendance_records attendance "
                    "WHERE attendance.tenant_id=%s AND attendance.store_id=%s "
                    "AND attendance.work_date BETWEEN %s AND %s "
                    "AND attendance.status='record_missing' AND NOT COALESCE(("
                    "SELECT latest.resulting_state='approved' AND "
                    "correction.proposed_change->>'status'='confirmed_absence' "
                    "FROM attendance_corrections correction "
                    "JOIN LATERAL (SELECT event.resulting_state "
                    "FROM attendance_correction_events event "
                    "WHERE event.tenant_id=correction.tenant_id "
                    "AND event.correction_id=correction.id "
                    "ORDER BY event.sequence DESC LIMIT 1) latest ON TRUE "
                    "WHERE correction.tenant_id=attendance.tenant_id "
                    "AND correction.store_id=attendance.store_id "
                    "AND correction.original_attendance_id=attendance.id "
                    "ORDER BY correction.created_at DESC,correction.id DESC LIMIT 1"
                    "),false)",
                    (identity.tenant_id, store_id, date_from, date_to),
                )
                count_row = cur.fetchone()
                assert count_row is not None
                neutral = int(count_row["count"])
                manager_case_refs = self._manager_case_refs(cur, identity, store_id)
        evidence: tuple[SourceEvidenceDTO, ...] = ()
        if rows:
            observed = max(row["detected_at"] for row in rows)
            evidence = (
                _source_evidence(
                    source_ref=f"state:schedule_vacancies:{store_id}:{date_from}:{date_to}",
                    observed_at=observed,
                    watermark=canonical_payload_hash(
                        {str(row["id"]): row["payload_hash"] for row in rows}
                    ),
                    as_of=as_of,
                ),
            )
        return VacancyEnvelopeDTO(
            data=VacancyReadModelDTO(
                store_id=store_id,
                date_from=date_from,
                date_to=date_to,
                items=tuple(_vacancy_from_row(row) for row in rows),
                manager_case_refs=manager_case_refs,
                neutral_record_missing_ignored=neutral,
            ),
            primary_capability_id="peo01",
            contributing_capability_refs=("peo02",),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=evidence,
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=(),
            projection_as_of=as_of,
        )

    @staticmethod
    def _lock_vacancy_cycle(
        cur: Any, identity: ProductIdentity, vacancy: Mapping[str, Any]
    ) -> tuple[str, ...]:
        # All new response/withdrawal writers acquire the same cycle prefix
        # before the common Case. This is also the draft/approved-effect fence.
        cur.execute(
            "SELECT id FROM schedule_cycles WHERE tenant_id=%s AND store_id=%s "
            "AND (%s AT TIME ZONE timezone)::date>=week_start "
            "AND (%s AT TIME ZONE timezone)::date<week_start+7 ORDER BY id FOR UPDATE",
            (
                identity.tenant_id,
                str(vacancy["store_id"]),
                vacancy["shift_start_at"],
                vacancy["shift_start_at"],
            ),
        )
        return tuple(str(row["id"]) for row in cur.fetchall())

    @staticmethod
    def _record_staff_reply_source(
        cur: Any, identity: ProductIdentity, vacancy: Mapping[str, Any], row: Mapping[str, Any]
    ) -> None:
        # The receipt and immutable reply share the caller's transaction. Exact
        # historical command replay returns earlier and never creates another receipt.
        insert_source_receipt(
            cur,
            tenant_id=identity.tenant_id,
            store_id=str(vacancy["store_id"]),
            source=SCHEDULE_VACANCY_SOURCE,
            source_row_id=str(row["id"]),
            business_date=vacancy["shift_start_at"].astimezone(KST).date(),
            actor_ref=identity.actor_id,
            payload=vacancy_reply_receipt_payload(
                vacancy_id=str(vacancy["id"]),
                artifact_kind=str(row["artifact_kind"]),
                payload=row["payload"],
            ),
        )

    def submit_vacancy_response(
        self,
        identity: ProductIdentity,
        *,
        vacancy_id: str,
        body: VacancyResponseBody,
    ) -> VacancyArtifactDTO:
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, vacancy_id),
                )
                vacancy = cur.fetchone()
                if vacancy is None:
                    raise InvalidValue("schedule vacancy not found")
                replay = self._artifact_for_key(cur, identity, body.idempotency_key)
                affected, related_candidate, _ = self._self_vacancy_relation(cur, identity, vacancy)
                if affected or related_candidate is None:
                    raise PermissionDenied("only related vacancy candidates may submit a response")
                command: dict[str, Any] = {"response": body.response, "note": body.note}
                windows = [window.model_dump(mode="json") for window in body.available_windows]
                if body.response == "partially_available":
                    command["available_windows"] = windows
                if replay is not None:
                    self._require_self_command_replay(
                        replay,
                        identity,
                        vacancy=vacancy,
                        artifact_kind="candidate_response",
                        command=command,
                    )
                    return _artifact_from_row(replay)
                locked_cycles = self._lock_vacancy_cycle(cur, identity, vacancy)
                if body.response == "partially_available":
                    requested_start, requested_end = (
                        vacancy["shift_start_at"],
                        vacancy["shift_end_at"],
                    )
                    if (
                        any(
                            window.start_at < requested_start or window.end_at > requested_end
                            for window in body.available_windows
                        )
                        or sum(
                            (window.end_at - window.start_at).total_seconds()
                            for window in body.available_windows
                        )
                        >= (requested_end - requested_start).total_seconds()
                    ):
                        raise InvalidValue(
                            "partial windows must be a proper subset of the requested shift"
                        )
                    self._case_projector.project_in_transaction(
                        cur,
                        _vacancy_case_projection(identity, vacancy),
                        scope,
                        actor_type="product_user",
                        actor_ref=identity.actor_id,
                    )
                lifecycle = self._self_vacancy_case_lifecycle(
                    cur, identity, vacancy, lock_until_commit=True
                )
                if _self_vacancy_command_target(lifecycle, operation="response") is None:
                    raise ScheduleVersionConflict(
                        "terminal vacancy work requires a correction route"
                    )
                ranked, watermark, _ = self._rank_candidates(cur, identity, vacancy)
                candidate = next(
                    (item for item in ranked if item.staff_id == identity.actor_id),
                    None,
                )
                if body.response == "available" and (candidate is None or not candidate.eligible):
                    raise InvalidValue("candidate failed full constraint revalidation")
                payload = {
                    **command,
                    "candidate_input_watermark": watermark,
                    "constraint_revalidation": {
                        "status": ("passed" if body.response == "available" else "not_required"),
                        "hard_evidence": (
                            [asdict(item) for item in candidate.hard_evidence]
                            if candidate is not None
                            else []
                        ),
                    },
                    "fairness_penalty_applied": False,
                }
                row = self._insert_artifact(
                    cur,
                    identity,
                    store_id=str(vacancy["store_id"]),
                    vacancy_id=vacancy_id,
                    artifact_kind="candidate_response",
                    subject_staff_id=identity.actor_id,
                    payload=payload,
                    risk_tier="R1",
                    approval_contract="NONE",
                    idempotency_key=body.idempotency_key,
                )
                for locked_cycle in locked_cycles:
                    cancel_schedule_queued_notifications(
                        cur,
                        tenant_id=identity.tenant_id,
                        store_id=str(vacancy["store_id"]),
                        cycle_id=locked_cycle,
                    )
                # A new reply retains the same current positive authority rows
                # until its immutable receipt commits. Replay remains read-only.
                self._record_staff_reply_source(cur, identity, vacancy, row)
                self._self_access(
                    cur,
                    identity,
                    str(vacancy["store_id"]),
                    hold_authority_until_commit=True,
                )
                result = _artifact_from_row(row)
                if body.response == "partially_available":
                    self._case_projector.transition_in_transaction(
                        cur,
                        _vacancy_case_projection(
                            identity,
                            vacancy,
                            transition_ref=f"vacancy-artifact:{result.id}",
                        ),
                        scope,
                        target=(
                            CaseLifecycle.ASSESSING
                            if lifecycle in {CaseLifecycle.DETECTED, CaseLifecycle.ASSESSING}
                            else CaseLifecycle.NEEDS_TAKEOVER
                        ),
                        actor_type="product_user",
                        actor_ref=identity.actor_id,
                        occurred_at=result.created_at,
                    )
                return result

    def withdraw_vacancy_response(
        self,
        identity: ProductIdentity,
        *,
        vacancy_id: str,
        body: VacancyWithdrawalBody,
    ) -> VacancyArtifactDTO:
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, vacancy_id),
                )
                vacancy = cur.fetchone()
                if vacancy is None:
                    raise InvalidValue("schedule vacancy not found")
                replay = self._artifact_for_key(cur, identity, body.idempotency_key)
                self._self_vacancy_relation(cur, identity, vacancy)
                if replay is not None:
                    self._require_self_command_replay(
                        replay,
                        identity,
                        vacancy=vacancy,
                        artifact_kind="withdrawal",
                        command={"reason": body.reason},
                    )
                    return _artifact_from_row(replay)
                locked_cycles = self._lock_vacancy_cycle(cur, identity, vacancy)
                lifecycle = self._self_vacancy_case_lifecycle(cur, identity, vacancy)
                target = _self_vacancy_command_target(lifecycle, operation="withdrawal")
                if target is None:
                    raise ScheduleVersionConflict(
                        "terminal vacancy work requires a correction route"
                    )
                cur.execute(
                    "SELECT id,artifact_kind,payload,created_at "
                    "FROM schedule_vacancy_artifacts WHERE tenant_id=%s "
                    "AND vacancy_id=%s AND subject_staff_id=%s "
                    "AND artifact_kind IN ('candidate_response','withdrawal') "
                    "ORDER BY created_at,id",
                    (identity.tenant_id, vacancy_id, identity.actor_id),
                )
                response_state, _response_ref, response = _self_vacancy_response_state(
                    [dict(row) for row in cur.fetchall()]
                )
                if response_state == "withdrawn":
                    raise ScheduleVersionConflict("the current available response was withdrawn")
                if response_state not in {"available", "partially_available"} or response is None:
                    raise InvalidValue("only an available or partial response can be withdrawn")
                response_hash = canonical_payload_hash(response["payload"])
                row = self._insert_artifact(
                    cur,
                    identity,
                    store_id=str(vacancy["store_id"]),
                    vacancy_id=vacancy_id,
                    artifact_kind="withdrawal",
                    subject_staff_id=identity.actor_id,
                    payload={
                        "reason": body.reason,
                        "withdrawn_response_id": str(response["id"]),
                        "vacancy_reopened": target is CaseLifecycle.ASSESSING,
                        "review_required": target is CaseLifecycle.NEEDS_TAKEOVER,
                        "fairness_penalty_applied": False,
                    },
                    risk_tier="R1",
                    approval_contract="NONE",
                    idempotency_key=body.idempotency_key,
                )
                for locked_cycle in locked_cycles:
                    cancel_schedule_queued_notifications(
                        cur,
                        tenant_id=identity.tenant_id,
                        store_id=str(vacancy["store_id"]),
                        cycle_id=locked_cycle,
                    )
                result = _artifact_from_row(row)
                self._case_projector.transition_in_transaction(
                    cur,
                    _vacancy_case_projection(
                        identity,
                        vacancy,
                        transition_ref=f"vacancy-artifact:{result.id}",
                    ),
                    scope,
                    target=target,
                    actor_type="product_user",
                    actor_ref=identity.actor_id,
                    occurred_at=result.created_at,
                )
                self._record_staff_reply_source(cur, identity, vacancy, row)
                self._self_access(
                    cur,
                    identity,
                    str(vacancy["store_id"]),
                    hold_authority_until_commit=True,
                )
                self._require_current_withdrawal_source(
                    cur,
                    identity,
                    vacancy,
                    response_id=str(response["id"]),
                    response_hash=response_hash,
                    withdrawal_id=result.id,
                )
        return result

    def create_vacancy_objection(
        self,
        identity: ProductIdentity,
        *,
        vacancy_id: str,
        body: VacancyObjectionBody,
    ) -> VacancyArtifactDTO:
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, vacancy_id),
                )
                vacancy = cur.fetchone()
                if vacancy is None:
                    raise InvalidValue("schedule vacancy not found")
                replay = self._artifact_for_key(cur, identity, body.idempotency_key)
                self._self_vacancy_relation(cur, identity, vacancy)
                if replay is not None:
                    self._require_self_command_replay(
                        replay,
                        identity,
                        vacancy=vacancy,
                        artifact_kind="employee_objection",
                        command={
                            "reason": body.reason,
                            "evidence_refs": list(body.evidence_refs),
                        },
                    )
                    return _artifact_from_row(replay)
                lifecycle = self._self_vacancy_case_lifecycle(cur, identity, vacancy)
                target = _self_vacancy_command_target(lifecycle, operation="objection")
                if target is None:
                    raise ScheduleVersionConflict(
                        "terminal vacancy work requires a correction route"
                    )
                row = self._insert_artifact(
                    cur,
                    identity,
                    store_id=str(vacancy["store_id"]),
                    vacancy_id=vacancy_id,
                    artifact_kind="employee_objection",
                    subject_staff_id=identity.actor_id,
                    payload={
                        "reason": body.reason,
                        "evidence_refs": list(body.evidence_refs),
                        "review_required": True,
                    },
                    risk_tier="R2",
                    approval_contract="NONE",
                    idempotency_key=body.idempotency_key,
                )
                result = _artifact_from_row(row)
                self._case_projector.transition_in_transaction(
                    cur,
                    _vacancy_case_projection(
                        identity,
                        vacancy,
                        transition_ref=f"vacancy-artifact:{result.id}",
                    ),
                    scope,
                    target=target,
                    actor_type="product_user",
                    actor_ref=identity.actor_id,
                    occurred_at=result.created_at,
                    evidence_refs=body.evidence_refs,
                )
                self._record_staff_reply_source(cur, identity, vacancy, row)
                self._self_access(
                    cur,
                    identity,
                    str(vacancy["store_id"]),
                    hold_authority_until_commit=True,
                )
        return result

    def review_vacancy_fairness(
        self,
        identity: ProductIdentity,
        *,
        vacancy_id: str,
        body: VacancyFairnessReviewBody,
    ) -> VacancyArtifactDTO:
        self._require_write(identity)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, vacancy_id),
                )
                vacancy = cur.fetchone()
                if vacancy is None:
                    raise InvalidValue("schedule vacancy not found")
                # The existing membership/Store share locks retain current manager
                # authority until this receipt and its Case event commit together.
                self._access(cur, identity, str(vacancy["store_id"]))
                replay = self._artifact_for_key(cur, identity, body.idempotency_key)
                cur.execute(
                    "SELECT * FROM schedule_vacancy_artifacts WHERE tenant_id=%s "
                    "AND vacancy_id=%s AND id=%s AND artifact_kind='employee_objection'",
                    (identity.tenant_id, vacancy_id, str(body.objection_id)),
                )
                objection = cur.fetchone()
                if objection is None:
                    raise InvalidValue("employee objection not found")
                payload = {
                    "objection_id": str(body.objection_id),
                    "outcome": body.outcome,
                    "reason": body.reason,
                    "reviewer_id": identity.actor_id,
                }

                def insert_review() -> dict[str, Any]:
                    return self._insert_artifact(
                        cur,
                        identity,
                        store_id=str(vacancy["store_id"]),
                        vacancy_id=vacancy_id,
                        artifact_kind="fairness_review",
                        subject_staff_id=str(objection["subject_staff_id"]),
                        payload=payload,
                        risk_tier="R2",
                        approval_contract="NONE",
                        idempotency_key=body.idempotency_key,
                    )

                if replay is not None:
                    # Revalidate exact receipt binding, but never reapply its old
                    # transition to work changed or stopped since that receipt.
                    return _artifact_from_row(insert_review())

                projected = project_feature_case(
                    _vacancy_case_projection(identity, vacancy),
                    actor_type="product_user",
                    actor_ref=identity.actor_id,
                ).case
                cur.execute(
                    "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s "
                    "AND store_id=%s AND case_id=%s FOR UPDATE",
                    (identity.tenant_id, str(vacancy["store_id"]), projected.case_id),
                )
                current = cur.fetchone()
                if current is None or current["lifecycle"] in {"resolved", "cancelled"}:
                    raise ScheduleVersionConflict("review requires current active vacancy work")
                if body.outcome == "confirmed_fair" and current["lifecycle"] not in {
                    "detected",
                    "assessing",
                    "needs_takeover",
                }:
                    raise ScheduleVersionConflict("current vacancy work requires a new review")

                # Participating employee commands use this same Case lock. Reread
                # after any wait so an old UI cannot review a newer employee request.
                cur.execute(
                    "SELECT id FROM schedule_vacancy_artifacts WHERE tenant_id=%s "
                    "AND vacancy_id=%s AND subject_staff_id=%s "
                    "AND artifact_kind='employee_objection' "
                    "ORDER BY created_at DESC,id DESC LIMIT 1",
                    (
                        identity.tenant_id,
                        vacancy_id,
                        str(objection["subject_staff_id"]),
                    ),
                )
                latest = cur.fetchone()
                if latest is None or str(latest["id"]) != str(body.objection_id):
                    raise ScheduleVersionConflict("employee review request changed")
                cur.execute(
                    "SELECT 1 FROM schedule_vacancy_artifacts WHERE tenant_id=%s "
                    "AND vacancy_id=%s AND artifact_kind='fairness_review' "
                    "AND payload->>'objection_id'=%s LIMIT 1",
                    (identity.tenant_id, vacancy_id, str(body.objection_id)),
                )
                if cur.fetchone() is not None:
                    raise ScheduleVersionConflict("employee request already has a review receipt")

                result = _artifact_from_row(insert_review())
                self._case_projector.transition_in_transaction(
                    cur,
                    _vacancy_case_projection(
                        identity,
                        vacancy,
                        transition_ref=f"vacancy-artifact:{result.id}",
                    ),
                    scope,
                    target=(
                        CaseLifecycle.ASSESSING
                        if body.outcome == "confirmed_fair"
                        else CaseLifecycle.NEEDS_TAKEOVER
                    ),
                    actor_type="product_user",
                    actor_ref=identity.actor_id,
                    occurred_at=result.created_at,
                )
        return result

    def propose_vacancy_selection(
        self,
        identity: ProductIdentity,
        *,
        vacancy_id: str,
        body: VacancySelectionProposalBody,
    ) -> VacancyArtifactDTO:
        self._require_write(identity)
        scope = GucTenantScope(identity.tenant_id)
        # 자리 점유 장부(RLS)는 로그인한 점주나 점장 이름으로 쓴다.
        seat_scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            seat_scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, vacancy_id),
                )
                vacancy = cur.fetchone()
                if vacancy is None:
                    raise InvalidValue("schedule vacancy not found")
                self._access(cur, identity, str(vacancy["store_id"]))
                self._lock_vacancy_cycle(cur, identity, vacancy)
                cur.execute(
                    "SELECT * FROM schedule_vacancy_artifacts WHERE tenant_id=%s "
                    "AND vacancy_id=%s AND artifact_kind='candidate_response' "
                    "AND subject_staff_id=%s ORDER BY created_at DESC,id DESC LIMIT 1",
                    (identity.tenant_id, vacancy_id, body.candidate_id),
                )
                response = cur.fetchone()
                if response is None or response["payload"].get("response") != "available":
                    raise InvalidValue("candidate has not accepted the vacancy")
                cur.execute(
                    "SELECT 1 FROM schedule_vacancy_artifacts WHERE tenant_id=%s "
                    "AND vacancy_id=%s AND artifact_kind='withdrawal' "
                    "AND subject_staff_id=%s AND created_at>%s LIMIT 1",
                    (
                        identity.tenant_id,
                        vacancy_id,
                        body.candidate_id,
                        response["created_at"],
                    ),
                )
                if cur.fetchone() is not None:
                    raise InvalidValue("candidate withdrew and the vacancy is reopened")
                ranked, watermark, _ = self._rank_candidates(cur, identity, vacancy)
                candidate = next(
                    (item for item in ranked if item.staff_id == body.candidate_id),
                    None,
                )
                if candidate is None or not candidate.eligible:
                    raise InvalidValue("candidate failed full constraint revalidation")
                claim_vacancy_seat(cur, identity, vacancy, response_id=str(response["id"]))
                row = self._insert_artifact(
                    cur,
                    identity,
                    store_id=str(vacancy["store_id"]),
                    vacancy_id=vacancy_id,
                    artifact_kind="selection_proposal",
                    subject_staff_id=body.candidate_id,
                    payload={
                        "candidate_id": body.candidate_id,
                        "response_id": str(response["id"]),
                        "candidate_input_watermark": watermark,
                        "hard_evidence": [asdict(item) for item in candidate.hard_evidence],
                        "state": "approval_required",
                    },
                    risk_tier="R3",
                    approval_contract="A1",
                    idempotency_key=body.idempotency_key,
                )
                result = _artifact_from_row(row)
                self._case_projector.transition_in_transaction(
                    cur,
                    _vacancy_case_projection(
                        identity,
                        vacancy,
                        transition_ref=f"vacancy-artifact:{result.id}",
                    ),
                    scope,
                    target=CaseLifecycle.ASSESSING,
                    actor_type="product_user",
                    actor_ref=identity.actor_id,
                    occurred_at=result.created_at,
                )
        return result

    def create_vacancy_revision_draft(
        self,
        identity: ProductIdentity,
        *,
        vacancy_id: str,
        body: VacancyRevisionDraftBody,
    ) -> ScheduleDraftVersionDTO:
        """Draft a revision of the confirmed schedule that puts the selected candidate on the
        vacated assignment (P71-F019).

        Assignment, staff and times come from the confirmed schedule, never from the caller.
        The draft is only a proposal: the confirmed shifts change when it passes the normal
        schedule approval. Asking again returns the draft already made for the same selection.
        """
        self._require_write(identity)
        selection_id = str(body.selection_proposal_id)
        key = f"{_REVISION_KEY_PREFIX}{vacancy_id}:{selection_id}"
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, vacancy_id),
                )
                vacancy = cur.fetchone()
                if vacancy is None:
                    raise InvalidValue("schedule vacancy not found")
                store_id = str(vacancy["store_id"])
                self._access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM schedule_vacancy_artifacts WHERE tenant_id=%s AND id=%s "
                    "AND vacancy_id=%s AND artifact_kind='selection_proposal'",
                    (identity.tenant_id, selection_id, vacancy_id),
                )
                selection = cur.fetchone()
                if selection is None:
                    raise InvalidValue("selection proposal does not belong to this vacancy")
                cur.execute(
                    "SELECT * FROM schedule_draft_versions WHERE tenant_id=%s "
                    "AND idempotency_key=%s",
                    (identity.tenant_id, key),
                )
                existing = cur.fetchone()
                if existing is not None:
                    replay = dict(existing)
                    replay["current_input_watermark"] = self._current_input_watermark(
                        cur, identity, cycle_id=str(existing["cycle_id"]), store_id=store_id
                    )
                    return _draft_from_row(replay)
                candidate_id = str(selection["subject_staff_id"])
                cur.execute(
                    "SELECT * FROM schedule_vacancy_artifacts WHERE tenant_id=%s "
                    "AND vacancy_id=%s AND artifact_kind='candidate_response' "
                    "AND subject_staff_id=%s ORDER BY created_at DESC,id DESC LIMIT 1",
                    (identity.tenant_id, vacancy_id, candidate_id),
                )
                reply = cur.fetchone()
                if (
                    reply is None
                    or str(reply["id"]) != str(selection["payload"].get("response_id"))
                    or reply["payload"].get("response") != "available"
                ):
                    raise ScheduleVersionConflict("the selected candidate's reply no longer stands")
                cur.execute(
                    "SELECT 1 FROM schedule_vacancy_artifacts WHERE tenant_id=%s "
                    "AND vacancy_id=%s AND artifact_kind='withdrawal' AND subject_staff_id=%s "
                    "AND created_at>%s LIMIT 1",
                    (identity.tenant_id, vacancy_id, candidate_id, reply["created_at"]),
                )
                if cur.fetchone() is not None:
                    raise ScheduleVersionConflict("the selected candidate withdrew")
                cur.execute(
                    "SELECT confirmation.cycle_id,confirmation.draft_id,confirmation.draft_version,"
                    "shift.schedule_assignment_id "
                    "FROM shifts shift JOIN schedule_confirmations confirmation "
                    "ON confirmation.tenant_id=shift.tenant_id "
                    "AND confirmation.id=shift.schedule_confirmation_id "
                    "WHERE shift.tenant_id=%s AND shift.id=%s",
                    (identity.tenant_id, str(vacancy["affected_shift_id"])),
                )
                published = cur.fetchone()
                if published is None or not published["schedule_assignment_id"]:
                    raise InvalidValue("the vacated shift was not published by a schedule approval")
                cycle_id = str(published["cycle_id"])
                cur.execute(
                    "SELECT * FROM schedule_cycles WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, cycle_id),
                )
                cycle = cur.fetchone()
                if cycle is None:
                    raise InvalidValue("schedule cycle not found")
                confirmed = int(published["draft_version"])
                if (
                    int(cycle["current_draft_version"]) != confirmed
                    or cycle["confirmed_version"] != confirmed
                ):
                    raise ScheduleVersionConflict(
                        "the schedule has a newer draft or confirmation than the vacated shift"
                    )
                cur.execute(
                    "SELECT assignments,ruleset_version FROM schedule_draft_versions "
                    "WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, str(published["draft_id"])),
                )
                confirmed_draft = cur.fetchone()
                if confirmed_draft is None:
                    raise InvalidValue("confirmed draft not found")
                target = str(published["schedule_assignment_id"])
                assignments: list[ScheduleAssignmentDTO] = []
                swapped = False
                for stored in confirmed_draft["assignments"]:
                    attested = stored.get("availability_basis") == "manager_attestation"
                    fields: dict[str, Any] = {
                        "assignment_id": stored["assignment_id"],
                        "staff_id": stored["staff_id"],
                        "start_at": stored["start_at"],
                        "end_at": stored["end_at"],
                        "break_minutes": stored.get("break_minutes", 0),
                        "role": stored.get("role"),
                        "availability_basis": "manager_attestation" if attested else "missing",
                        "availability_ref": stored.get("availability_ref") if attested else None,
                    }
                    if stored["assignment_id"] == target:
                        if str(stored["staff_id"]) != str(vacancy["staff_id"]):
                            raise ScheduleVersionConflict(
                                "the vacated assignment now belongs to someone else"
                            )
                        # The candidate's standing reply becomes the availability evidence in
                        # create_draft, so no attestation is carried over.
                        fields.update(
                            staff_id=candidate_id,
                            availability_basis="missing",
                            availability_ref=None,
                        )
                        swapped = True
                    assignments.append(ScheduleAssignmentDTO(**fields))
                if not swapped:
                    raise InvalidValue("the vacated assignment is not in the confirmed schedule")
                current_version = int(cycle["current_draft_version"])
                ruleset_version = str(confirmed_draft["ruleset_version"])
        return self.create_draft(
            identity,
            cycle_id=cycle_id,
            body=CreateScheduleDraftBody(
                expected_version=current_version,
                assignments=tuple(assignments),
                uncovered_slots=(),
                soft_tradeoffs=(f"vacancy:{vacancy_id}:selection:{selection_id}",),
                ruleset_version=ruleset_version,
                idempotency_key=key,
            ),
        )

    def create_vacancy_approval_preview(
        self,
        identity: ProductIdentity,
        *,
        vacancy_id: str,
        body: VacancyApprovalPreviewBody,
    ) -> VacancyArtifactDTO:
        self._require_write(identity)
        if body.execute_before <= self._now():
            raise InvalidValue("vacancy approval preview deadline must be in the future")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, vacancy_id),
                )
                vacancy = cur.fetchone()
                if vacancy is None:
                    raise InvalidValue("schedule vacancy not found")
                self._access(cur, identity, str(vacancy["store_id"]))
                ranked, watermark, fairness = self._rank_candidates(cur, identity, vacancy)
                eligible = {item.staff_id: item for item in ranked if item.eligible}
                if any(candidate not in eligible for candidate in body.candidate_ids):
                    raise InvalidValue("approval preview contains an ineligible candidate")
                cur.execute(
                    "SELECT DISTINCT ON (subject_staff_id) subject_staff_id,artifact_kind,payload "
                    "FROM schedule_vacancy_artifacts WHERE tenant_id=%s AND vacancy_id=%s "
                    "AND subject_staff_id=ANY(%s::text[]) "
                    "AND artifact_kind IN ('candidate_response','withdrawal') "
                    "ORDER BY subject_staff_id,created_at DESC,id DESC",
                    (identity.tenant_id, vacancy_id, list(body.candidate_ids)),
                )
                latest_response = {str(row["subject_staff_id"]): row for row in cur.fetchall()}
                blocked = {
                    staff_id
                    for staff_id, row in latest_response.items()
                    if row["artifact_kind"] == "withdrawal"
                    or row["payload"].get("response") == "unavailable"
                }
                if blocked:
                    raise InvalidValue("withdrawn or unavailable candidates cannot be contacted")
                recipients = sorted(
                    body.candidate_ids,
                    key=lambda staff_id: (eligible[staff_id].rank or 0, staff_id),
                )
                payload = {
                    "bundle_kind": "vacancy_candidate_contact",
                    "vacancy_id": vacancy_id,
                    "affected_shift_id": str(vacancy["affected_shift_id"]),
                    "recipients": recipients,
                    "channel": body.channel,
                    "message": "결원 근무 가능 여부를 앱에서 응답해 주세요.",
                    "expected_cost_krw": (body.expected_cost_per_recipient_krw * len(recipients)),
                    "execute_before": body.execute_before.astimezone(UTC).isoformat(),
                    "candidate_input_watermark": watermark,
                    "fairness_audit": fairness,
                    "approval_contract": "A1",
                    "risk_tier": "R3",
                }
                row = self._insert_artifact(
                    cur,
                    identity,
                    store_id=str(vacancy["store_id"]),
                    vacancy_id=vacancy_id,
                    artifact_kind="contact_bundle",
                    subject_staff_id=None,
                    payload=payload,
                    risk_tier="R3",
                    approval_contract="A1",
                    idempotency_key=body.idempotency_key,
                )
                return _artifact_from_row(row)

    def _prepare_schedule_approval(
        self,
        identity: ProductIdentity,
        *,
        draft_id: str,
        body: ScheduleApprovalPreparationBody,
    ) -> ScheduleApprovalPreparationDTO:
        self._require_write(identity)
        if body.execute_before <= self._now():
            raise InvalidValue("schedule approval deadline must be in the future")
        if body.channel == "app" and body.expected_cost_per_recipient_krw != 0:
            raise InvalidValue("in-app schedule notification cost must be zero")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT draft.*,cycle.current_draft_version,cycle.confirmed_version "
                    "FROM schedule_draft_versions draft "
                    "JOIN schedule_cycles cycle ON cycle.tenant_id=draft.tenant_id "
                    "AND cycle.id=draft.cycle_id WHERE draft.tenant_id=%s AND draft.id=%s "
                    "FOR UPDATE OF cycle",
                    (identity.tenant_id, draft_id),
                )
                draft = cur.fetchone()
                if draft is None:
                    raise InvalidValue("schedule draft not found")
                store_id = str(draft["store_id"])
                cycle_id = str(draft["cycle_id"])
                self._access(cur, identity, store_id)
                current_watermark = self._current_input_watermark(
                    cur, identity, cycle_id=cycle_id, store_id=store_id
                )
                current_version = int(draft["current_draft_version"])
                cur.execute(
                    "SELECT * FROM schedule_approval_preparations WHERE tenant_id=%s "
                    "AND idempotency_key=%s",
                    (identity.tenant_id, body.idempotency_key),
                )
                replay = cur.fetchone()
                if replay is not None:
                    if (
                        str(replay["draft_id"]) != draft_id
                        or replay["channel"] != body.channel
                        or int(replay["expected_cost_krw"])
                        != body.expected_cost_per_recipient_krw * len(replay["recipient_ids"])
                        or replay["execute_before"].astimezone(UTC)
                        != body.execute_before.astimezone(UTC)
                    ):
                        raise InvalidValue("approval preparation idempotency key changed binding")
                    return _preparation_from_row(
                        replay,
                        current_watermark=current_watermark,
                        current_draft_version=current_version,
                    )
                if int(draft["version"]) != current_version:
                    raise ScheduleVersionConflict("draft is no longer the current version")
                if str(draft["input_watermark"]) != current_watermark:
                    raise ScheduleVersionConflict("draft inputs changed after generation")
                if not draft["approval_ready"] or draft["blocking_inputs"]:
                    raise InvalidValue("draft has unresolved approval blockers")
                previous = None
                affected_staff = {str(item["staff_id"]) for item in draft["assignments"]}
                if draft["confirmed_version"] is not None:
                    if int(draft["version"]) <= int(draft["confirmed_version"]):
                        raise ScheduleVersionConflict("draft is already published")
                    cur.execute(
                        "SELECT confirmation.*,old_draft.assignments AS previous_assignments "
                        "FROM schedule_confirmations confirmation JOIN "
                        "schedule_draft_versions old_draft "
                        "ON old_draft.tenant_id=confirmation.tenant_id AND "
                        "old_draft.id=confirmation.draft_id "
                        "WHERE confirmation.tenant_id=%s AND confirmation.store_id=%s "
                        "AND confirmation.cycle_id=%s AND "
                        "confirmation.draft_version=%s",
                        (
                            identity.tenant_id,
                            store_id,
                            cycle_id,
                            draft["confirmed_version"],
                        ),
                    )
                    previous = cur.fetchone()
                    if previous is None:
                        raise ScheduleVersionConflict("prior published schedule receipt is missing")
                    affected_staff.update(
                        str(item["staff_id"]) for item in previous["previous_assignments"]
                    )
                recipients = tuple(sorted(affected_staff))
                if not recipients or len(recipients) > 49:
                    raise InvalidValue("approval preparation requires 1 to 49 recipients")
                preparation_id = str(uuid4())
                deadline = body.execute_before.astimezone(UTC).isoformat()
                step_payloads: list[dict[str, Any]] = [
                    {
                        "kind": "schedule_shift_version_commit",
                        "tenant_id": identity.tenant_id,
                        "store_id": store_id,
                        "cycle_id": cycle_id,
                        "draft_id": draft_id,
                        "draft_version": int(draft["version"]),
                        "draft_payload_hash": str(draft["payload_hash"]),
                        "input_watermark": current_watermark,
                        "assignments": draft["assignments"],
                        "expected_current_draft_version": current_version,
                    }
                ]
                if previous is not None:
                    step_payloads[0].update(
                        previous_confirmation_id=str(previous["id"]),
                        previous_draft_version=int(previous["draft_version"]),
                        previous_aggregate_payload_hash=str(previous["aggregate_payload_hash"]),
                    )
                for staff_id in recipients:
                    step_payloads.append(
                        {
                            "kind": "schedule_staff_notification",
                            "tenant_id": identity.tenant_id,
                            "store_id": store_id,
                            "draft_id": draft_id,
                            "draft_version": int(draft["version"]),
                            "draft_payload_hash": str(draft["payload_hash"]),
                            "recipient_id": staff_id,
                            "channel": body.channel,
                            "message": (
                                "근무표가 변경되었습니다. 바뀐 근무를 앱에서 확인해 주세요."
                                if previous is not None
                                else "근무표가 확정되었습니다. 앱에서 확인해 주세요."
                            ),
                            "expected_cost_krw": body.expected_cost_per_recipient_krw,
                            "execute_before": deadline,
                        }
                    )
                raw_steps = []
                for index, payload in enumerate(step_payloads):
                    is_commit = index == 0
                    raw_steps.append(
                        {
                            "step_kind": "commit" if is_commit else "notify",
                            "tool_name": (
                                "schedule_shift_version_commit"
                                if is_commit
                                else "schedule_staff_notify"
                            ),
                            "tool_schema_hash": (
                                (
                                    "schema:schedule-shift-version-commit:v2"
                                    if previous is not None
                                    else "schema:schedule-shift-version-commit:v1"
                                )
                                if is_commit
                                else "schema:schedule-staff-notification:v1"
                            ),
                            "risk_tier": "R3",
                            "target_ref": (
                                f"schedule-draft:{draft_id}:v{draft['version']}"
                                if is_commit
                                else f"staff:{payload['recipient_id']}"
                            ),
                            "payload_ref": (
                                f"state:schedule_approval_preparations:{preparation_id}:"
                                f"step:{index}"
                            ),
                            "payload_hash": canonical_payload_hash(payload),
                            # Each immutable preparation owns its execution receipt.
                            # The cycle/version CAS still admits only one publication.
                            "idempotency_key": f"f03:{preparation_id}:step:{index}",
                            "execute_before": deadline,
                        }
                    )
                frozen = canonicalize_aggregate_steps(
                    run_id=preparation_id,
                    approval_risk_tier="R3",
                    execute_before=deadline,
                    steps=raw_steps,
                )
                aggregate_steps = aggregate_steps_payload(frozen)
                aggregate_hash = aggregate_payload_hash(frozen)
                cur.execute(
                    # created_at is stamped from the service's authoritative clock,
                    # not the DB wall clock, so the execute_before > created_at
                    # invariant is enforced against the same now() the request was
                    # validated against (keeps an injected clock fully hermetic).
                    "INSERT INTO schedule_approval_preparations("
                    "id,tenant_id,store_id,cycle_id,draft_id,draft_version,"
                    "draft_payload_hash,input_watermark,recipient_ids,channel,"
                    "expected_cost_krw,execute_before,step_payloads,aggregate_steps,"
                    "aggregate_payload_hash,runtime_linkage_reason,idempotency_key,"
                    "prepared_by,created_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "RETURNING *",
                    (
                        preparation_id,
                        identity.tenant_id,
                        store_id,
                        cycle_id,
                        draft_id,
                        int(draft["version"]),
                        str(draft["payload_hash"]),
                        current_watermark,
                        list(recipients),
                        body.channel,
                        body.expected_cost_per_recipient_krw * len(recipients),
                        body.execute_before,
                        Jsonb(step_payloads),
                        Jsonb(aggregate_steps),
                        aggregate_hash,
                        _RUNTIME_LINKAGE_REASON,
                        body.idempotency_key,
                        identity.actor_id,
                        self._now(),
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _preparation_from_row(
                    row,
                    current_watermark=current_watermark,
                    current_draft_version=current_version,
                )

    def prepare_schedule_approval(
        self,
        identity: ProductIdentity,
        *,
        draft_id: str,
        body: ScheduleApprovalPreparationBody,
    ) -> ScheduleApprovalPreparationDTO:
        preparation = self._prepare_schedule_approval(
            identity,
            draft_id=draft_id,
            body=body,
        )
        return self._attach_schedule_runtime(identity, preparation)

    def _attach_schedule_runtime(
        self,
        identity: ProductIdentity,
        preparation: ScheduleApprovalPreparationDTO,
    ) -> ScheduleApprovalPreparationDTO:
        """Idempotently link a committed preparation to one frozen shared-graph run."""

        if preparation.channel != "app":
            return preparation.model_copy(
                update={
                    "runtime_linkage_status": "blocked",
                    "runtime_linkage_reason": (
                        "kakao_alimtalk connector is not bound; no runtime run was created"
                    ),
                }
            )
        existing = self._runtime_link_row(identity, preparation.id)
        if existing is None and preparation.usable and self._runtime is not None:
            try:
                UUID(identity.actor_id)
            except ValueError as exc:
                raise InvalidValue(
                    "runtime approval requester must be a durable UUID subject"
                ) from exc
            try:
                created = self._runtime.create_product_workflow(
                    identity,
                    capability="peo01",
                    store_id=preparation.store_id,
                    session_id=f"f03:schedule-approval:{preparation.id}",
                    idempotency_key=f"f03:schedule-approval:{preparation.id}",
                    authority_context={
                        "authority_kind": "product_preparation",
                        "preparation_kind": "f03_schedule_approval",
                        "preparation_id": preparation.id,
                        "aggregate_payload_hash": preparation.aggregate_payload_hash,
                    },
                )
            except VersionUnavailable:
                # 🔴 **이 배포에 그 아티팩트가 없다고 점주의 요청이 터지면 안 된다**
                #    (실측 2026-08-23). 준비는 이미 커밋됐고 그 자체로 유효하다 — 없는 것은
                #    **집행 연결**뿐이다. 그런데 이 예외를 그대로 려보내면
                #    `500 internal_error` 가 되고,
                #    화면은 *"확정 요청을 보내지 못했습니다"* 로만 적어 점주는 **자기 입력을**
                #    의심하게 된다. 어휘는 이미 있었다 — `unavailable`("실행 연결 없음").
                # 🔒 다른 예외는 샭키지 않는다. 이것만이 *"이 배포가 그 run 을 만들 수 없다"* 를
                #    뜻하고, 나머지는 진짜 장애라 숫자가 보이는 편이 낫다.
                return preparation.model_copy(
                    update={
                        "runtime_linkage_status": "unavailable",
                        "runtime_linkage_reason": (
                            "deployment has no runtime artifact for this capability; "
                            "the request is recorded but nothing will execute it"
                        ),
                    }
                )
            run_id = str(created["run_id"])
            scope = GucTenantScope(identity.tenant_id)
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "INSERT INTO schedule_approval_runtime_links(tenant_id,store_id,"
                        "preparation_id,run_id,aggregate_payload_hash) "
                        "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (tenant_id,preparation_id) "
                        "DO NOTHING",
                        (
                            identity.tenant_id,
                            preparation.store_id,
                            preparation.id,
                            run_id,
                            preparation.aggregate_payload_hash,
                        ),
                    )
                    cur.execute(
                        "SELECT run_id::text,aggregate_payload_hash "
                        "FROM schedule_approval_runtime_links WHERE tenant_id=%s "
                        "AND preparation_id=%s",
                        (identity.tenant_id, preparation.id),
                    )
                    linked = cur.fetchone()
                    if linked is None or (
                        linked["run_id"] != run_id
                        or linked["aggregate_payload_hash"] != preparation.aggregate_payload_hash
                    ):
                        raise InvalidValue(
                            "schedule preparation runtime replay changed its binding"
                        )
            existing = self._runtime_link_row(identity, preparation.id)
        if existing is None:
            return preparation
        run_status = str(existing["run_status"])
        approval_status = existing.get("approval_status")
        outbox_status = existing.get("outbox_status")
        executable = bool(
            preparation.usable and run_status == "waiting_approval" and approval_status == "pending"
        )
        if not preparation.usable:
            linkage_status = "stale"
            reason = "schedule inputs or draft version changed; old approval is not executable"
        elif executable:
            linkage_status = "awaiting_approval"
            reason = "durable LangGraph run is waiting on the exact immutable A1 approval"
        elif approval_status == "approved" and run_status == "resuming":
            linkage_status = "approved"
            reason = "approval and aggregate outbox were created atomically; resume is pending"
        elif run_status == "completed" and outbox_status in {
            "pending",
            "leased",
            "failed",
        }:
            linkage_status = "executing"
            reason = "approved aggregate saga is executing its immutable child steps"
        elif run_status == "completed" and outbox_status == "dispatched":
            linkage_status = "completed"
            reason = "approved aggregate saga completed with durable step receipts"
        elif run_status in {"cancelled", "approval_rejected"}:
            linkage_status = "cancelled"
            reason = "schedule approval runtime was cancelled or rejected"
        elif run_status in {
            "failed",
            "timed_out",
            "budget_exhausted",
            "policy_denied",
            "model_blocked",
            "policy_drift",
        }:
            linkage_status = "failed"
            reason = f"schedule approval runtime terminated as {run_status}"
        else:
            linkage_status = "queued"
            reason = "frozen LangGraph run is queued; approval and outbox do not exist yet"
        return preparation.model_copy(
            update={
                "runtime_linkage_status": linkage_status,
                "runtime_linkage_reason": reason,
                "approval_executable": executable,
                "run_id": str(existing["run_id"]),
                "approval_request_id": (
                    str(existing["approval_request_id"])
                    if existing.get("approval_request_id") is not None
                    else None
                ),
                "outbox_id": (
                    str(existing["outbox_id"]) if existing.get("outbox_id") is not None else None
                ),
            }
        )

    def _runtime_link_row(
        self, identity: ProductIdentity, preparation_id: str
    ) -> dict[str, Any] | None:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT link.run_id::text AS run_id,run.status AS run_status,"
                    "approval.id::text AS approval_request_id,"
                    "approval.status AS approval_status,outbox.id::text AS outbox_id,"
                    "outbox.status AS outbox_status "
                    "FROM schedule_approval_runtime_links link "
                    "JOIN graph_runs run ON run.tenant_id=link.tenant_id "
                    "AND run.run_id=link.run_id "
                    "LEFT JOIN LATERAL (SELECT item.id,item.status "
                    "FROM approval_requests item WHERE item.tenant_id=link.tenant_id "
                    "AND item.run_id=link.run_id ORDER BY item.created_at DESC,item.id DESC "
                    "LIMIT 1) approval ON TRUE "
                    "LEFT JOIN outbox ON outbox.tenant_id=link.tenant_id "
                    "AND outbox.approval_request_id=approval.id "
                    "WHERE link.tenant_id=%s AND link.preparation_id=%s",
                    (identity.tenant_id, preparation_id),
                )
                row = cur.fetchone()
                return dict(row) if row is not None else None

    def vacancy_detail(
        self, identity: ProductIdentity, *, vacancy_id: str
    ) -> VacancyDetailEnvelopeDTO:
        as_of = self._now()
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT vacancy.*,snapshot.payload AS candidate_snapshot_payload,"
                    "snapshot.payload_hash AS candidate_snapshot_hash "
                    "FROM schedule_vacancies vacancy LEFT JOIN LATERAL ("
                    "SELECT artifact.payload,artifact.payload_hash "
                    "FROM schedule_vacancy_artifacts artifact "
                    "WHERE artifact.tenant_id=vacancy.tenant_id "
                    "AND artifact.vacancy_id=vacancy.id "
                    "AND artifact.artifact_kind='candidate_snapshot' "
                    "ORDER BY artifact.created_at DESC,artifact.id DESC LIMIT 1"
                    ") snapshot ON TRUE WHERE vacancy.tenant_id=%s AND vacancy.id=%s",
                    (identity.tenant_id, vacancy_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise InvalidValue("schedule vacancy not found")
                self._access(cur, identity, str(row["store_id"]))
                cur.execute(
                    "SELECT * FROM schedule_vacancy_artifacts WHERE tenant_id=%s "
                    "AND vacancy_id=%s ORDER BY created_at,id",
                    (identity.tenant_id, vacancy_id),
                )
                artifact_rows = [dict(item) for item in cur.fetchall()]
                cur.execute(
                    "SELECT id,cycle_id,version,idempotency_key FROM schedule_draft_versions "
                    "WHERE tenant_id=%s AND idempotency_key LIKE %s "
                    "ORDER BY version DESC,created_at DESC LIMIT 1",
                    (identity.tenant_id, f"{_REVISION_KEY_PREFIX}{vacancy_id}:%"),
                )
                revision_row = cur.fetchone()
        item = _vacancy_from_row(row)
        by_kind: dict[str, list[dict[str, Any]]] = {}
        for artifact in artifact_rows:
            by_kind.setdefault(str(artifact["artifact_kind"]), []).append(artifact)
        snapshot_dto: VacancyCandidateSnapshotDTO | None = None
        snapshots = by_kind.get("candidate_snapshot", [])
        if snapshots:
            latest_snapshot = snapshots[-1]
            payload = latest_snapshot["payload"]
            snapshot_dto = VacancyCandidateSnapshotDTO(
                ordered_candidates=tuple(payload["candidates"]),
                input_watermark=str(payload["input_watermark"]),
                fairness_audit=dict(payload["fairness_audit"]),
                payload_hash=str(latest_snapshot["payload_hash"]),
                created_at=latest_snapshot["created_at"],
            )
        responses = by_kind.get("candidate_response", [])
        withdrawals = by_kind.get("withdrawal", [])
        objections = by_kind.get("employee_objection", [])
        reviews = by_kind.get("fairness_review", [])
        selections = by_kind.get("selection_proposal", [])
        state: Literal[
            "detected",
            "candidate_available",
            "selection_proposed",
            "reopened",
            "fairness_review_required",
        ] = "detected"
        if responses and responses[-1]["payload"].get("response") == "available":
            state = "candidate_available"
        if selections:
            state = "selection_proposed"
        if withdrawals:
            state = "reopened"
        reviewed_ids = {str(review["payload"].get("objection_id")) for review in reviews}
        if any(str(objection["id"]) not in reviewed_ids for objection in objections):
            state = "fairness_review_required"
        return VacancyDetailEnvelopeDTO(
            data=VacancyDetailDTO(
                vacancy=item,
                coordination_state=state,
                candidate_snapshot=snapshot_dto,
                responses=tuple(_artifact_from_row(row) for row in responses),
                withdrawals=tuple(_artifact_from_row(row) for row in withdrawals),
                objections=tuple(_artifact_from_row(row) for row in objections),
                fairness_reviews=tuple(_artifact_from_row(row) for row in reviews),
                approval_previews=tuple(
                    _artifact_from_row(row) for row in by_kind.get("contact_bundle", [])
                ),
                selection_proposals=tuple(_artifact_from_row(row) for row in selections),
                revision_draft=(
                    None
                    if revision_row is None
                    else VacancyRevisionDraftPointerDTO(
                        draft_id=str(revision_row["id"]),
                        cycle_id=str(revision_row["cycle_id"]),
                        version=int(revision_row["version"]),
                        selection_proposal_id=str(revision_row["idempotency_key"]).rsplit(":", 1)[
                            -1
                        ],
                    )
                ),
            ),
            primary_capability_id="peo01",
            contributing_capability_refs=("peo02",),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=(
                _source_evidence(
                    source_ref=f"state:schedule_vacancies:{vacancy_id}",
                    observed_at=row["detected_at"],
                    watermark=item.payload_hash,
                    as_of=as_of,
                ),
            ),
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=(
                (
                    "prepare_candidate_contact",
                    "review_fairness",
                    "propose_selection",
                    *(
                        ("create_revision_draft",)
                        if state == "selection_proposed" and revision_row is None
                        else ()
                    ),
                )
                if identity.role in _WRITE_ROLES
                else ()
            ),
            projection_as_of=as_of,
        )

    def vacancy_review_status(
        self, identity: ProductIdentity, *, vacancy_id: str
    ) -> VacancyReviewEnvelopeDTO:
        """Existing manager access, with current request IDs and outcomes only.

        The persisted artifact remains unchanged. Personal reasons, employee IDs,
        reviewer details and candidate rankings never enter this shared response.
        """
        as_of = self._now()
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, vacancy_id),
                )
                vacancy = cur.fetchone()
                if vacancy is None:
                    raise InvalidValue("schedule vacancy not found")
                self._access(cur, identity, str(vacancy["store_id"]))
                lifecycle = self._self_vacancy_case_lifecycle(cur, identity, vacancy)
                cur.execute(
                    "SELECT id,subject_staff_id,artifact_kind,payload,created_at "
                    "FROM schedule_vacancy_artifacts WHERE tenant_id=%s AND vacancy_id=%s "
                    "AND artifact_kind IN ('employee_objection','fairness_review') "
                    "ORDER BY created_at,id",
                    (identity.tenant_id, vacancy_id),
                )
                artifacts = [dict(row) for row in cur.fetchall()]
        latest_by_staff: dict[str, dict[str, Any]] = {}
        reviews_by_objection: dict[str, dict[str, Any]] = {}
        for artifact in artifacts:
            if artifact["artifact_kind"] == "employee_objection":
                latest_by_staff[str(artifact["subject_staff_id"])] = artifact
            elif isinstance(artifact["payload"], Mapping):
                reviews_by_objection[str(artifact["payload"].get("objection_id"))] = artifact
        requests: list[VacancyReviewRequestDTO] = []
        for objection in latest_by_staff.values():
            review = reviews_by_objection.get(str(objection["id"]))
            result: Literal["confirmed_fair", "adjustment_required"] | None = None
            review_ref: str | None = None
            if review is not None and review["subject_staff_id"] == objection["subject_staff_id"]:
                candidate = review["payload"].get("outcome")
                if candidate in {"confirmed_fair", "adjustment_required"}:
                    result = candidate
                    review_ref = f"state:schedule_vacancy_artifacts:{review['id']}"
            requests.append(
                VacancyReviewRequestDTO(
                    id=str(objection["id"]),
                    created_at=objection["created_at"],
                    outcome=result,
                    review_ref=review_ref,
                )
            )
        outcomes: list[Literal["confirmed_fair", "adjustment_required"]] = []
        if (
            identity.role in _WRITE_ROLES
            and lifecycle is not None
            and lifecycle not in {CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED}
        ):
            if lifecycle in {
                CaseLifecycle.DETECTED,
                CaseLifecycle.ASSESSING,
                CaseLifecycle.NEEDS_TAKEOVER,
            }:
                outcomes.append("confirmed_fair")
            outcomes.append("adjustment_required")
        return VacancyReviewEnvelopeDTO(
            data=VacancyReviewStatusDTO(
                id=vacancy_id,
                store_id=str(vacancy["store_id"]),
                shift_start_at=vacancy["shift_start_at"],
                shift_end_at=vacancy["shift_end_at"],
                requests=tuple(requests),
                available_review_outcomes=tuple(outcomes),
            ),
            primary_capability_id="peo01",
            contributing_capability_refs=("peo02",),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=(
                _source_evidence(
                    source_ref=f"state:schedule_vacancies:{vacancy_id}",
                    observed_at=vacancy["detected_at"],
                    watermark=str(vacancy["payload_hash"]),
                    as_of=as_of,
                ),
            ),
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=(("review_fairness",) if outcomes else ()),
            projection_as_of=as_of,
        )

    def self_schedule(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        date_from: date,
        date_to: date,
    ) -> SelfScheduleEnvelopeDTO:
        """`F3` 직원 근무표 — **본인 확정 시프트 + 자기 관련 공석**만 (결정 D-E).

        ## 🔴 왜 기존 읽기를 열지 않고 새로 만들었나

        스케줄 읽기 5종(`/v1/schedules`·`/schedules/cycles/{id}`·`/schedules/drafts/{id}`·
        `/v1/vacancies`·`/v1/vacancies/{id}`)은 전부 `_access` → `_DASHBOARD_ROLES` 를
        지나고 거기에 `staff` 가 없다. 그것을 넓히면 직원이 **매장 전원의 초안·후보 순위·
        공정성 심사**까지 보게 된다 — 필요한 것은 권한 완화가 아니라 **좁은 창**이다.

        (2026-10-07 PLAN_70 개정: `/schedules/drafts/{id}` 읽기는 호출처가 시험 둘뿐이라 제거했다.
        초안 버전은 `/schedules/cycles/{id}` 의 `versions` 가 계속 돌려준다.)

        ## 🔒 초안을 보여주지 않는다

        대신 `cycle_state='in_progress'` 로 *"근무표 구성 중입니다"* 를 말한다. 제시된 두
        안(확정만 / 초안까지)보다 나은 제3안이다 — 초안에 섞인 타인 정보를 감추면서
        *"다음 주 근무 언제 나와요?"* 를 푼다.

        ## 🔒 공석은 **자기 관련된 것만**

        `vacancy_self_status` 가 이미 *"staff may read only related schedule vacancies"* 로
        막고 있다. 목록이 그보다 넓으면 **목록 자체가 새 노출면**이 된다 — 단건은 막고
        목록은 여는 것은 게이트를 우회로 여는 것과 같다.
        """
        _validate_range(date_from, date_to)
        as_of = self._now()
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._self_access(cur, identity, store_id)
                # 🔒 `confirmed_shifts`(`:1532`)와 **같은 시간대 기준**을 쓴다. 다르면 같은
                #    주를 물어도 점주 화면과 직원 화면의 경계 하루가 어긋난다.
                window_start = datetime.combine(date_from, datetime.min.time(), KST)
                window_end = datetime.combine(date_to + timedelta(days=1), datetime.min.time(), KST)

                # 🔒 `staff_id` 가 비어 있던 시절의 행은 `user_id` 로만 사람을 가리킨다 —
                #    `clock_in` 이 쓰는 것과 **같은 조건**이라야 근무표와 출퇴근이 어긋나지
                #    않는다(`operations.py:580`).
                cur.execute(
                    "SELECT id::text AS id, COALESCE(shift_id, id::text) AS shift_id, "
                    "start_at, end_at, COALESCE(break_minutes,0) AS break_minutes, role "
                    "FROM shifts WHERE tenant_id=%s AND store_id=%s AND status='committed' "
                    "AND (staff_id=%s OR (staff_id IS NULL AND user_id::text=%s)) "
                    "AND start_at >= %s AND start_at < %s ORDER BY start_at, id",
                    (
                        identity.tenant_id,
                        store_id,
                        identity.actor_id,
                        identity.actor_id,
                        window_start,
                        window_end,
                    ),
                )
                shifts = tuple(
                    SelfShiftDTO(
                        shift_id=str(row["shift_id"]),
                        start_at=row["start_at"],
                        end_at=row["end_at"],
                        break_minutes=int(row["break_minutes"]),
                        role=None if row["role"] is None else str(row["role"]),
                    )
                    for row in cur.fetchall()
                )

                cycle_state = self._self_cycle_state(
                    cur,
                    identity,
                    store_id=store_id,
                    window_start=window_start,
                    window_end=window_end,
                )
                vacancies = self._self_vacancies(
                    cur,
                    identity,
                    store_id=store_id,
                    window_start=window_start,
                    window_end=window_end,
                )
                availability = self._self_availability(
                    cur,
                    identity,
                    store_id=store_id,
                    date_from=date_from,
                    date_to=date_to,
                )

        data = SelfScheduleDTO(
            store_id=store_id,
            date_from=date_from,
            date_to=date_to,
            cycle_state=cycle_state,
            shifts=shifts,
            vacancies=vacancies,
            availability=availability,
        )
        return SelfScheduleEnvelopeDTO(
            data=data,
            primary_capability_id="peo01",
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=(),
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            # 🔒 직원은 근무표를 **바꾸지 못한다.** 할 수 있는 것은 공석 응답과 **근무
            #    가능 입력**이고, 앞엣것은 각 공석의 `/me` 엔드포인트가 소유한다.
            # 🔴 이 자리가 오래 무조건 `()` 였다 (PLAN_54 C6 Phase 3 정정). 그래서 직원이
            #    할 수 있는 유일한 쓰기가 계약상 **없는 것**으로 선언돼 있었다.
            available_actions=(("submit_availability",) if availability else ()),
            projection_as_of=as_of,
        )

    @staticmethod
    def _self_cycle_state(
        cur: Any,
        identity: ProductIdentity,
        *,
        store_id: str,
        window_start: datetime,
        window_end: datetime,
    ) -> Literal["published", "in_progress", "none"]:
        """이 기간의 근무표가 어느 단계인가 — **초안 내용은 보지 않는다.**

        🔒 `confirmed` 가 하나라도 있으면 `published` 다. 확정된 주와 만드는 중인 주가
        겹칠 수 있고, 그때 직원에게 정확한 것은 *"확정된 것이 있다"* 이다.
        """
        cur.execute(
            "SELECT status FROM schedule_cycles WHERE tenant_id=%s AND store_id=%s "
            "AND week_start >= (%s::timestamptz - interval '7 days')::date "
            "AND week_start <= %s::date",
            (identity.tenant_id, store_id, window_start, window_end),
        )
        statuses = {str(row["status"]) for row in cur.fetchall()}
        if "confirmed" in statuses:
            return "published"
        if statuses & {"planning", "draft_ready", "approval_required"}:
            return "in_progress"
        return "none"

    def _self_availability(
        self,
        cur: Any,
        identity: ProductIdentity,
        *,
        store_id: str,
        date_from: date,
        date_to: date,
    ) -> tuple[SelfAvailabilityDTO, ...]:
        """이 기간에 **입력을 받고 있는** 주기 + 내가 이미 낸 것.

        🔒 `planning` 만 담는다. `schedule_cycle_cas_only`(0068) 가 `planning →
           draft_ready → confirmed` 순서를 강제하므로 입력 단계는 정확히 `planning` 이다.
           초안이 이미 만들어진 뒤의 제출은 **어디에도 반영되지 않는데** 화면은 성공으로
           보인다 — 그 침묵을 만들지 않으려면 입구를 주지 않는 것이 맞다.
        🔒 낸 것을 **되돌려준다.** 안 그러면 직원은 매번 처음부터 다시 채워 덮어쓸 수밖에
           없고, 그러면 CAS 가 지키려는 것이 사라진다.
        ⚠️ `_latest_availability` 는 **전원**을 돌려준다 — 여기서는 본인 것만 골라야 한다.
           동료가 언제 되는지는 근무표를 짜는 사람의 정보다.

        ## 🔴 여기만 `date` 를 받는다 — 형제 질의들과 다르다

        `shifts`·`cycle_state`·`vacancies` 는 `start_at`(timestamptz)을 자르므로 KST 자정
        **시각**이 필요하다. 그런데 `week_start` 는 `date` 컬럼이고, 시각을 날짜로 되돌리는
        `::date` 는 **세션 TimeZone** 으로 자른다. 세션은 `Etc/UTC` 라(실측) KST 자정이
        전날 15:00 으로 보이고, 상한이 **하루 좁아졌다** — 다음 주 월요일이 늘 빠졌다.
        곧 *"이번 주 화면에서 다음 주 근무가능을 낸다"* 는 정상 경로가 **시계와 무관하게
        항상** 막혀 있었다(`[[timezone-boundary-defects]]`).

        🥇 그래서 시각으로 내려갔다 올라오지 않고 **날짜끼리 센다.** 변환이 없으면
           세션 설정이 답을 바꿀 자리도 없다. 폭은 그대로 앞뒤 한 주다 —
           `[date_from-7, date_to+1]`, 곧 지난주·이번주·다음주 월요일 셋.
        ⚠️ 아래쪽은 고장난 적이 없다. `week_start` 가 늘 월요일이라 일·월 사이에 고를
           것이 없어서였을 뿐이고, 같은 하루만큼 밀려 있던 것은 양쪽이 같다.
        """

        cur.execute(
            "SELECT id::text AS id, week_start, timezone, input_deadline "
            "FROM schedule_cycles WHERE tenant_id=%s AND store_id=%s AND status='planning' "
            "AND week_start >= %s AND week_start <= %s ORDER BY week_start, id",
            (
                identity.tenant_id,
                store_id,
                date_from - timedelta(days=7),
                date_to + timedelta(days=1),
            ),
        )
        cycles = [dict(row) for row in cur.fetchall()]
        windows: list[SelfAvailabilityDTO] = []
        for cycle in cycles:
            mine = self._latest_availability(cur, identity, cycle["id"]).get(identity.actor_id)
            preferences: Mapping[str, Any] = mine["preferences"] if mine else {}
            windows.append(
                SelfAvailabilityDTO(
                    cycle_id=cycle["id"],
                    week_start=cycle["week_start"],
                    timezone=str(cycle["timezone"]),
                    input_deadline=cycle["input_deadline"],
                    version=int(mine["version"]) if mine else 0,
                    available_windows=self._window_items(mine["available_windows"] if mine else []),
                    unavailable_windows=self._window_items(
                        mine["unavailable_windows"] if mine else []
                    ),
                    preferred_windows=self._window_items(preferences.get("preferred_windows", [])),
                    avoid_windows=self._window_items(preferences.get("avoid_windows", [])),
                )
            )
        return tuple(windows)

    @staticmethod
    def _self_vacancies(
        cur: Any,
        identity: ProductIdentity,
        *,
        store_id: str,
        window_start: datetime,
        window_end: datetime,
    ) -> tuple[SelfVacancyDTO, ...]:
        """🔒 `vacancy_self_status` 와 **같은 관련성 규칙**을 쓴다 — 결근 당사자이거나
        후보 스냅샷에 이름이 있는 공석만. 목록이 단건보다 넓으면 게이트가 무의미해진다.
        """
        cur.execute(
            "SELECT id::text AS id, staff_id, shift_start_at, shift_end_at "
            "FROM schedule_vacancies WHERE tenant_id=%s AND store_id=%s "
            "AND shift_start_at >= %s AND shift_start_at < %s ORDER BY shift_start_at, id",
            (identity.tenant_id, store_id, window_start, window_end),
        )
        rows = [dict(row) for row in cur.fetchall()]
        if not rows:
            return ()
        cur.execute(
            "SELECT vacancy.id::text AS vacancy_id FROM schedule_vacancies vacancy "
            "CROSS JOIN LATERAL app.schedule_vacancy_own_candidate("
            "vacancy.tenant_id,vacancy.id) candidate "
            "WHERE vacancy.tenant_id=%s AND vacancy.id=ANY(%s::uuid[])",
            (identity.tenant_id, [row["id"] for row in rows]),
        )
        candidates = {str(row["vacancy_id"]) for row in cur.fetchall()}
        return tuple(
            SelfVacancyDTO(
                vacancy_id=str(row["id"]),
                shift_start_at=row["shift_start_at"],
                shift_end_at=row["shift_end_at"],
            )
            for row in rows
            if str(row["staff_id"]) == identity.actor_id or str(row["id"]) in candidates
        )

    def vacancy_coordination(
        self, identity: ProductIdentity, *, vacancy_id: str
    ) -> VacancyCoordinationEnvelopeDTO:
        self._require_write(identity)
        scope, as_of = GucTenantScope(identity.tenant_id), self._now()
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, vacancy_id),
                )
                vacancy = cur.fetchone()
                if vacancy is None:
                    raise InvalidValue("schedule vacancy not found")
                self._access(cur, identity, str(vacancy["store_id"]))
                cur.execute(
                    "SELECT "
                    "artifact.id,artifact.subject_staff_id,artifact.artifact_kind,"
                    "artifact.payload,artifact.created_at,staff.name "
                    "FROM schedule_vacancy_artifacts artifact JOIN staff ON "
                    "staff.tenant_id=artifact.tenant_id AND "
                    "staff.staff_id=artifact.subject_staff_id "
                    "WHERE artifact.tenant_id=%s AND artifact.store_id=%s AND "
                    "artifact.vacancy_id=%s AND artifact.artifact_kind IN "
                    "('candidate_response','withdrawal') ORDER BY "
                    "artifact.created_at,artifact.id",
                    (identity.tenant_id, str(vacancy["store_id"]), vacancy_id),
                )
                histories: dict[str, list[dict[str, Any]]] = {}
                for row in cur.fetchall():
                    histories.setdefault(str(row["subject_staff_id"]), []).append(dict(row))
                responses = []
                for staff_id, history in sorted(histories.items()):
                    state, ref, response = _self_vacancy_response_state(history)
                    responses.append(
                        VacancyCoordinationResponseDTO(
                            staff_id=staff_id,
                            display_name=str(history[-1]["name"]),
                            response_state=state,
                            response_ref=ref,
                            available_windows=(
                                tuple(response["payload"].get("available_windows", []))
                                if state == "partially_available" and response is not None
                                else ()
                            ),
                        )
                    )
        return VacancyCoordinationEnvelopeDTO(
            data=VacancyCoordinationStatusDTO(
                id=vacancy_id,
                store_id=str(vacancy["store_id"]),
                shift_start_at=vacancy["shift_start_at"],
                shift_end_at=vacancy["shift_end_at"],
                responses=tuple(responses),
            ),
            primary_capability_id="peo01",
            contributing_capability_refs=("peo02",),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=(
                _source_evidence(
                    source_ref=f"state:schedule_vacancies:{vacancy_id}",
                    observed_at=vacancy["detected_at"],
                    watermark=str(vacancy["payload_hash"]),
                    as_of=as_of,
                ),
            ),
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=(),
            projection_as_of=as_of,
        )

    def vacancy_self_status(
        self, identity: ProductIdentity, *, vacancy_id: str
    ) -> VacancySelfEnvelopeDTO:
        """Return only the verified employee's action state for one related vacancy."""
        as_of = self._now()
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, vacancy_id),
                )
                vacancy = cur.fetchone()
                if vacancy is None:
                    raise InvalidValue("schedule vacancy not found")
                affected, candidate, snapshot = self._self_vacancy_relation(cur, identity, vacancy)
                cur.execute(
                    "SELECT id,artifact_kind,payload,created_at "
                    "FROM schedule_vacancy_artifacts WHERE tenant_id=%s "
                    "AND vacancy_id=%s AND subject_staff_id=%s "
                    "AND artifact_kind IN ('candidate_response','withdrawal',"
                    "'employee_objection') ORDER BY created_at,id",
                    (identity.tenant_id, vacancy_id, identity.actor_id),
                )
                own_artifacts = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    "SELECT id,'fairness_review' AS artifact_kind,payload,created_at "
                    "FROM app.schedule_vacancy_own_reviews(%s::uuid,%s::uuid)",
                    (identity.tenant_id, vacancy_id),
                )
                own_artifacts.extend(dict(row) for row in cur.fetchall())
                # Response/objection folds and the review-by-objection map are independent.
                lifecycle = self._self_vacancy_case_lifecycle(cur, identity, vacancy)
                GucTenantScope(identity.tenant_id, identity.actor_id, "staff").apply(conn)
                cur.execute(
                    "SELECT receipt.id,receipt.phase,delivery.body AS message,receipt.published_at "
                    "FROM manager_vacancy_contact_receipts receipt JOIN "
                    "notification_deliveries delivery "
                    "ON delivery.tenant_id=receipt.tenant_id AND "
                    "delivery.id=receipt.notification_id "
                    "WHERE receipt.tenant_id=%s AND receipt.store_id=%s AND receipt.vacancy_id=%s "
                    "AND receipt.recipient_id=%s AND receipt.result='app_available' "
                    "AND delivery.channel='app' AND delivery.status='app_available' "
                    "ORDER BY receipt.published_at,receipt.id",
                    (identity.tenant_id, identity.store_id, vacancy_id, identity.actor_id),
                )
                contact_messages = tuple(
                    VacancyContactMessageDTO(
                        id=str(row["id"]),
                        phase=row["phase"],
                        message=row["message"],
                        published_at=row["published_at"],
                    )
                    for row in cur.fetchall()
                )

        response_state, latest_response_ref, _response = _self_vacancy_response_state(own_artifacts)
        latest_objection: dict[str, Any] | None = None
        reviewed_objections: dict[str, dict[str, Any]] = {}
        for artifact in own_artifacts:
            kind = str(artifact["artifact_kind"])
            payload = artifact["payload"] if isinstance(artifact["payload"], Mapping) else {}
            if kind == "employee_objection":
                latest_objection = artifact
            elif kind == "fairness_review" and payload.get("objection_id") is not None:
                reviewed_objections[str(payload["objection_id"])] = artifact

        actions: list[str] = []
        response_options: tuple[
            Literal["available", "partially_available", "unavailable", "question"], ...
        ] = ()
        if (
            candidate is not None
            and not affected
            and _self_vacancy_command_target(lifecycle, operation="response") is not None
        ):
            response_options = (
                ("available", "partially_available", "unavailable", "question")
                if candidate.get("eligible") is True
                else ("partially_available", "unavailable", "question")
            )
            actions.append("submit_response")
        if (
            response_state in {"available", "partially_available"}
            and _self_vacancy_command_target(lifecycle, operation="withdrawal") is not None
        ):
            actions.append("withdraw_response")
        if _self_vacancy_command_target(lifecycle, operation="objection") is not None:
            actions.append("submit_objection")
        latest_objection_ref = (
            f"state:schedule_vacancy_artifacts:{latest_objection['id']}"
            if latest_objection is not None
            else None
        )
        objection_state: Literal["none", "pending", "reviewed"] = "none"
        if latest_objection is not None:
            objection_state = (
                "reviewed" if str(latest_objection["id"]) in reviewed_objections else "pending"
            )
        latest_review_outcome: Literal["confirmed_fair", "adjustment_required"] | None = None
        latest_review_ref: str | None = None
        if latest_objection is not None:
            review = reviewed_objections.get(str(latest_objection["id"]))
            if review is not None:
                outcome = review["payload"].get("outcome")
                if outcome in {"confirmed_fair", "adjustment_required"}:
                    latest_review_outcome = outcome
                    latest_review_ref = f"state:schedule_vacancy_artifacts:{review['id']}"
        relations: list[Literal["affected_staff", "candidate"]] = []
        if affected:
            relations.append("affected_staff")
        if candidate is not None:
            relations.append("candidate")
        data = VacancySelfStatusDTO(
            id=vacancy_id,
            vacancy_ref=f"state:schedule_vacancies:{vacancy_id}",
            shift_ref=f"state:shifts:{vacancy['affected_shift_id']}",
            shift_start_at=vacancy["shift_start_at"],
            shift_end_at=vacancy["shift_end_at"],
            relations=tuple(relations),
            candidate_eligible=(
                candidate.get("eligible") is True if candidate is not None else None
            ),
            candidate_snapshot_ref=(
                f"state:schedule_vacancy_artifacts:{snapshot['id']}"
                if snapshot is not None and candidate is not None
                else None
            ),
            response_state=response_state,
            available_windows=(
                tuple(_response["payload"].get("available_windows", []))
                if response_state == "partially_available" and _response is not None
                else ()
            ),
            latest_response_ref=latest_response_ref,
            contact_messages=contact_messages,
            objection_state=objection_state,
            latest_objection_ref=latest_objection_ref,
            latest_review_outcome=latest_review_outcome,
            latest_review_ref=latest_review_ref,
            available_response_options=response_options,
        )
        return VacancySelfEnvelopeDTO(
            data=data,
            primary_capability_id="peo01",
            contributing_capability_refs=("peo02",),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=(
                _source_evidence(
                    source_ref=data.vacancy_ref,
                    observed_at=vacancy["detected_at"],
                    watermark=str(vacancy["payload_hash"]),
                    as_of=as_of,
                ),
            ),
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=tuple(actions),
            projection_as_of=as_of,
        )

    def _now(self) -> datetime:
        current = self._clock()
        if current.tzinfo is None or current.utcoffset() is None:
            raise InvalidValue("schedule clock must be timezone-aware")
        return current


def create_schedule_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresScheduleService | None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "schedule identity verification unavailable",
        )

    def configured() -> PostgresScheduleService:
        if service is None:
            raise HTTPException(status_code=503, detail="schedule_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, ManagerContractConflict):
            raise HTTPException(status_code=409, detail="manager_contact_source_conflict") from exc
        if isinstance(exc, ScheduleAcknowledgementConflict):
            raise HTTPException(
                status_code=409, detail="schedule_acknowledgement_conflict"
            ) from exc
        if isinstance(exc, ScheduleVersionConflict):
            raise HTTPException(status_code=409, detail="schedule_version_conflict") from exc
        if isinstance(exc, VacancySeatTaken):
            raise HTTPException(status_code=409, detail="vacancy_seat_taken") from exc
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_schedule_request") from exc
        raise exc

    @router.get("/v1/schedules", response_model=ScheduleReadEnvelopeDTO)
    def schedules(
        request: Request,
        store_id: Annotated[UUID, Query()],
        date_from: Annotated[date, Query()],
        date_to: Annotated[date, Query()],
    ) -> ScheduleReadEnvelopeDTO:
        try:
            actor = identity(request)
            return configured().schedules(
                actor,
                store_id=str(store_id),
                date_from=date_from,
                date_to=date_to,
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/schedules/cycles", response_model=ScheduleCycleDTO, status_code=201)
    def create_cycle(request: Request, body: CreateScheduleCycleBody) -> ScheduleCycleDTO:
        try:
            actor = identity(request)
            return configured().create_cycle(actor, body)
        except Exception as exc:
            translate(exc)

    @router.put("/v1/schedules/staffing-demand", response_model=StaffingDemandDTO)
    def put_staffing_demand(request: Request, body: PutStaffingDemandBody) -> StaffingDemandDTO:
        try:
            actor = identity(request)
            return configured().put_staffing_demand(actor, body)
        except Exception as exc:
            translate(exc)

    @router.get("/v1/schedules/staffing-demand", response_model=StaffingDemandDTO)
    def get_staffing_demand(
        request: Request, store_id: Annotated[UUID, Query()]
    ) -> StaffingDemandDTO:
        try:
            actor = identity(request)
            return configured().staffing_demand(actor, store_id=str(store_id))
        except Exception as exc:
            translate(exc)

    @router.get("/v1/schedules/cycles/{cycle_id}", response_model=ScheduleDetailEnvelopeDTO)
    def cycle_detail(cycle_id: UUID, request: Request) -> ScheduleDetailEnvelopeDTO:
        try:
            actor = identity(request)
            return configured().cycle_detail(actor, cycle_id=str(cycle_id))
        except Exception as exc:
            translate(exc)

    @router.get("/v1/schedules/me", response_model=SelfScheduleEnvelopeDTO)
    def self_schedule(
        request: Request,
        store_id: Annotated[UUID, Query()],
        date_from: Annotated[date, Query()],
        date_to: Annotated[date, Query()],
    ) -> SelfScheduleEnvelopeDTO:
        """`F3` 직원 근무표 — 서비스 docstring 참조.

        ⚠️ **경로 순서에 주의한다.** `/v1/schedules/me` 는 `/v1/schedules/cycles/{id}` 나
        `/v1/schedules/drafts/{id}` 와 겹치지 않지만, 나중에 `/v1/schedules/{id}` 를 만들면
        `me` 가 그 id 로 잡힌다 — 그때는 이 라우트를 **먼저** 등록해야 한다.
        """
        try:
            actor = identity(request)
            return configured().self_schedule(
                actor,
                store_id=str(store_id),
                date_from=date_from,
                date_to=date_to,
            )
        except Exception as exc:
            translate(exc)

    def participant_receipts() -> ScheduleAcknowledgementPort:
        receipts = configured().participant_receipts
        if receipts is None:
            raise HTTPException(status_code=503, detail="schedule_acknowledgement_not_configured")
        return receipts

    @router.get(
        "/v1/schedules/confirmations/me",
        response_model=ScheduleParticipantPublicationsDTO,
    )
    def participant_publications(
        request: Request,
        store_id: Annotated[UUID, Query()],
        date_from: Annotated[date, Query()],
        date_to: Annotated[date, Query()],
    ) -> ScheduleParticipantPublicationsDTO:
        try:
            actor = identity(request)
            _validate_range(date_from, date_to)
            targets = participant_receipts().current_for_participant(
                actor, store_id=str(store_id), date_from=date_from, date_to=date_to
            )
            return ScheduleParticipantPublicationsDTO(
                items=tuple(ScheduleParticipantPublicationDTO(**asdict(row)) for row in targets)
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/schedules/confirmations/{confirmation_id}/objections",
        response_model=ScheduleObjectionDTO,
        status_code=201,
    )
    def object_to_published_schedule(
        confirmation_id: UUID,
        request: Request,
        response: Response,
        body: ScheduleObjectionBody,
    ) -> ScheduleObjectionDTO:
        try:
            actor = identity(request)
            objection, created = participant_receipts().object_to_schedule(
                actor,
                ScheduleObjectionCommand(
                    confirmation_id=str(confirmation_id),
                    expected_draft_version=body.expected_draft_version,
                    expected_content_sha256=body.expected_content_sha256,
                    reason=body.reason,
                    idempotency_key=body.idempotency_key,
                    assignment_id=body.assignment_id,
                ),
            )
            if not created:
                response.status_code = 200
            return _objection_dto(objection)
        except Exception as exc:
            translate(exc)

    @router.get("/v1/schedules/objections/me", response_model=ScheduleObjectionsDTO)
    def my_objections(
        request: Request, store_id: Annotated[UUID, Query()]
    ) -> ScheduleObjectionsDTO:
        try:
            actor = identity(request)
            return ScheduleObjectionsDTO(
                items=tuple(
                    _objection_dto(row)
                    for row in participant_receipts().objections_for_participant(
                        actor, store_id=str(store_id)
                    )
                )
            )
        except Exception as exc:
            translate(exc)

    @router.get("/v1/schedules/cycles/{cycle_id}/objections", response_model=ScheduleObjectionsDTO)
    def cycle_objections(cycle_id: UUID, request: Request) -> ScheduleObjectionsDTO:
        try:
            actor = identity(request)
            return ScheduleObjectionsDTO(
                items=tuple(
                    _objection_dto(row)
                    for row in participant_receipts().objections_for_manager(
                        actor, cycle_id=str(cycle_id)
                    )
                )
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/schedules/objections/{objection_id}/response",
        response_model=ScheduleObjectionResponseDTO,
        status_code=201,
    )
    def answer_objection(
        objection_id: UUID,
        request: Request,
        response: Response,
        body: ScheduleObjectionResponseBody,
    ) -> ScheduleObjectionResponseDTO:
        try:
            actor = identity(request)
            answer, created = participant_receipts().respond_to_objection(
                actor,
                ScheduleObjectionResponseCommand(
                    objection_id=str(objection_id),
                    outcome=body.outcome,
                    note=body.note,
                    idempotency_key=body.idempotency_key,
                ),
            )
            if not created:
                response.status_code = 200
            return ScheduleObjectionResponseDTO(
                response_id=answer.response_id,
                objection_id=answer.objection_id,
                outcome=answer.outcome,
                note=answer.note,
                created_at=answer.created_at,
            )
        except Exception as exc:
            translate(exc)

    @router.get(
        "/v1/schedules/cycles/{cycle_id}/acknowledgements",
        response_model=ScheduleAcknowledgementStatusDTO | None,
    )
    def acknowledgement_status(
        cycle_id: UUID, request: Request
    ) -> ScheduleAcknowledgementStatusDTO | None:
        try:
            actor = identity(request)
            status = participant_receipts().status_for_manager(actor, cycle_id=str(cycle_id))
            if status is None:
                return None
            return ScheduleAcknowledgementStatusDTO(
                confirmation_id=status.confirmation_id,
                cycle_id=status.cycle_id,
                store_id=status.store_id,
                week_start=status.week_start,
                draft_version=status.draft_version,
                acknowledged_count=status.acknowledged_count,
                pending_count=status.pending_count,
                recipients=tuple(
                    RecipientAcknowledgementDTO(
                        staff_id=recipient.staff_id,
                        acknowledged=recipient.acknowledged_at is not None,
                        acknowledged_at=recipient.acknowledged_at,
                    )
                    for recipient in status.recipients
                ),
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/schedules/confirmations/{confirmation_id}/acknowledgements/me",
        response_model=ScheduleAcknowledgementReceiptDTO,
    )
    def acknowledge_participant_schedule(
        confirmation_id: UUID, request: Request, body: ScheduleAcknowledgeBody
    ) -> ScheduleAcknowledgementReceiptDTO:
        try:
            actor = identity(request)
            receipt = participant_receipts().acknowledge(
                actor,
                ScheduleAcknowledgementCommand(
                    confirmation_id=str(confirmation_id),
                    expected_draft_version=body.expected_draft_version,
                    expected_content_sha256=body.expected_content_sha256,
                    idempotency_key=body.idempotency_key,
                ),
            )
            return ScheduleAcknowledgementReceiptDTO(**asdict(receipt))
        except Exception as exc:
            translate(exc)

    @router.put(
        "/v1/schedules/cycles/{cycle_id}/availability/me",
        response_model=AvailabilitySubmissionDTO,
    )
    def put_availability(
        cycle_id: UUID, request: Request, body: PutAvailabilityBody
    ) -> AvailabilitySubmissionDTO:
        try:
            actor = identity(request)
            return configured().put_availability(actor, cycle_id=str(cycle_id), body=body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/schedules/cycles/{cycle_id}/drafts",
        response_model=ScheduleDraftVersionDTO,
        status_code=201,
    )
    def create_draft(
        cycle_id: UUID, request: Request, body: CreateScheduleDraftBody
    ) -> ScheduleDraftVersionDTO:
        try:
            actor = identity(request)
            return configured().create_draft(actor, cycle_id=str(cycle_id), body=body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/schedules/drafts/{draft_id}/approval-request",
        response_model=ScheduleApprovalPreparationDTO,
        status_code=201,
    )
    def prepare_schedule_approval(
        draft_id: UUID, request: Request, body: ScheduleApprovalPreparationBody
    ) -> ScheduleApprovalPreparationDTO:
        try:
            actor = identity(request)
            return configured().prepare_schedule_approval(actor, draft_id=str(draft_id), body=body)
        except Exception as exc:
            translate(exc)

    @router.get("/v1/vacancies", response_model=VacancyEnvelopeDTO)
    def vacancies(
        request: Request,
        store_id: Annotated[UUID, Query()],
        date_from: Annotated[date, Query()],
        date_to: Annotated[date, Query()],
    ) -> VacancyEnvelopeDTO:
        try:
            actor = identity(request)
            return configured().vacancies(
                actor,
                store_id=str(store_id),
                date_from=date_from,
                date_to=date_to,
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/vacancies/detect", response_model=VacancyEnvelopeDTO)
    def detect_vacancies(request: Request, body: DetectVacanciesBody) -> VacancyEnvelopeDTO:
        try:
            actor = identity(request)
            return configured().detect_vacancies(actor, body)
        except Exception as exc:
            translate(exc)

    @router.get("/v1/vacancies/{vacancy_id}", response_model=VacancyDetailEnvelopeDTO)
    def vacancy_detail(vacancy_id: UUID, request: Request) -> VacancyDetailEnvelopeDTO:
        try:
            actor = identity(request)
            return configured().vacancy_detail(actor, vacancy_id=str(vacancy_id))
        except Exception as exc:
            translate(exc)

    @router.get(
        "/v1/vacancies/{vacancy_id}/coordination",
        response_model=VacancyCoordinationEnvelopeDTO,
    )
    def vacancy_coordination(vacancy_id: UUID, request: Request) -> VacancyCoordinationEnvelopeDTO:
        try:
            actor = identity(request)
            return configured().vacancy_coordination(actor, vacancy_id=str(vacancy_id))
        except Exception as exc:
            translate(exc)

    @router.get(
        "/v1/vacancies/{vacancy_id}/me",
        response_model=VacancySelfEnvelopeDTO,
    )
    def vacancy_self_status(vacancy_id: UUID, request: Request) -> VacancySelfEnvelopeDTO:
        try:
            actor = identity(request)
            return configured().vacancy_self_status(actor, vacancy_id=str(vacancy_id))
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/vacancies/{vacancy_id}/responses/me",
        response_model=VacancyArtifactDTO,
        status_code=201,
    )
    def vacancy_response(
        vacancy_id: UUID, request: Request, body: VacancyResponseBody
    ) -> VacancyArtifactDTO:
        try:
            actor = identity(request)
            return configured().submit_vacancy_response(
                actor, vacancy_id=str(vacancy_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/vacancies/{vacancy_id}/withdrawals/me",
        response_model=VacancyArtifactDTO,
        status_code=201,
    )
    def vacancy_withdrawal(
        vacancy_id: UUID, request: Request, body: VacancyWithdrawalBody
    ) -> VacancyArtifactDTO:
        try:
            actor = identity(request)
            return configured().withdraw_vacancy_response(
                actor, vacancy_id=str(vacancy_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/vacancies/{vacancy_id}/objections/me",
        response_model=VacancyArtifactDTO,
        status_code=201,
    )
    def vacancy_objection(
        vacancy_id: UUID, request: Request, body: VacancyObjectionBody
    ) -> VacancyArtifactDTO:
        try:
            actor = identity(request)
            return configured().create_vacancy_objection(
                actor, vacancy_id=str(vacancy_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.get(
        "/v1/vacancies/{vacancy_id}/fairness-reviews",
        response_model=VacancyReviewEnvelopeDTO,
    )
    def vacancy_review_status(vacancy_id: UUID, request: Request) -> VacancyReviewEnvelopeDTO:
        try:
            actor = identity(request)
            return configured().vacancy_review_status(actor, vacancy_id=str(vacancy_id))
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/vacancies/{vacancy_id}/fairness-reviews",
        response_model=VacancyArtifactDTO,
        status_code=201,
    )
    def vacancy_fairness_review(
        vacancy_id: UUID, request: Request, body: VacancyFairnessReviewBody
    ) -> VacancyArtifactDTO:
        try:
            actor = identity(request)
            return configured().review_vacancy_fairness(
                actor, vacancy_id=str(vacancy_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/vacancies/{vacancy_id}/selection-proposals",
        response_model=VacancyArtifactDTO,
        status_code=201,
    )
    def vacancy_selection(
        vacancy_id: UUID, request: Request, body: VacancySelectionProposalBody
    ) -> VacancyArtifactDTO:
        try:
            actor = identity(request)
            return configured().propose_vacancy_selection(
                actor, vacancy_id=str(vacancy_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/vacancies/{vacancy_id}/revision-drafts",
        response_model=ScheduleDraftVersionDTO,
        status_code=201,
    )
    def vacancy_revision_draft(
        vacancy_id: UUID, request: Request, body: VacancyRevisionDraftBody
    ) -> ScheduleDraftVersionDTO:
        try:
            actor = identity(request)
            return configured().create_vacancy_revision_draft(
                actor, vacancy_id=str(vacancy_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/vacancies/{vacancy_id}/approval-previews",
        response_model=VacancyArtifactDTO,
        status_code=201,
    )
    def vacancy_approval_preview(
        vacancy_id: UUID, request: Request, body: VacancyApprovalPreviewBody
    ) -> VacancyArtifactDTO:
        try:
            actor = identity(request)
            return configured().create_vacancy_approval_preview(
                actor, vacancy_id=str(vacancy_id), body=body
            )
        except Exception as exc:
            translate(exc)

    return router


__all__ = [
    "CreateScheduleCycleBody",
    "CreateScheduleDraftBody",
    "DetectVacanciesBody",
    "PostgresScheduleService",
    "ScheduleAssignmentDTO",
    "ScheduleVersionConflict",
    "create_schedule_router",
]
