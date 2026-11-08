"""Typed product contracts for the server-owned manager projection."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.domain.entities.provider_connection import ConnectionNextAction
from src.domain.entities.wakeup_commitment import NextCheckState
from src.domain.errors import InvalidValue
from src.domain.services.capability_catalog import require_capability
from src.domain.services.delegation_policy import DelegationScope
from src.domain.services.manager_case_stop_progress import StopDelivery, StopProgressState
from src.domain.services.manager_next_check_display import NextCheckDisplay
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.case_notification import CaseNotification, CaseNotificationReason
from src.domain.value_objects.delivery_stage import DeliveryStage
from src.domain.value_objects.manager import (
    CancelOutcome,
    CaseLifecycle,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    ExecutionStatus,
    NextActionKind,
    RetryState,
    StatusBasis,
    UserAttention,
)

FeatureId = Literal["F01", "F02", "F03", "F04", "F05", "F06", "F07", "F08", "F09", "F10"]


class _ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _aware(value: datetime, field: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return value


class FreshnessDTO(_ContractModel):
    source_mode: DataSourceMode
    observed_at: datetime
    watermark: str | None = None
    stale_after: datetime
    is_stale: bool
    missing_fields: tuple[str, ...] = ()
    completeness_ratio: float = Field(ge=0, le=1)

    @field_validator("observed_at", "stale_after")
    @classmethod
    def timestamps_are_aware(cls, value: datetime, info: Any) -> datetime:
        return _aware(value, info.field_name)


class SourceEvidenceDTO(_ContractModel):
    source_ref: str = Field(min_length=1, max_length=300)
    source_mode: DataSourceMode
    observed_at: datetime
    watermark: str | None = Field(default=None, max_length=500)
    freshness: FreshnessDTO

    @field_validator("observed_at")
    @classmethod
    def observed_at_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "observed_at")


class FeatureEnvelopeDTO(_ContractModel):
    data: dict[str, Any]
    primary_capability_id: str
    contributing_capability_refs: tuple[str, ...] = ()
    delivery_evidence_level: DeliveryEvidenceLevel
    data_source_mode: DataSourceMode
    source_evidence: tuple[SourceEvidenceDTO, ...]
    effect_capability: EffectCapability
    available_actions: tuple[str, ...] = ()
    projection_as_of: datetime

    @field_validator("primary_capability_id")
    @classmethod
    def capability_is_registered(cls, value: str) -> str:
        try:
            require_capability(value)
        except InvalidValue as exc:
            raise ValueError(str(exc)) from exc
        return value

    @field_validator("projection_as_of")
    @classmethod
    def projection_time_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "projection_as_of")

    @model_validator(mode="after")
    def fixture_never_leaves_a_production_contract(self) -> FeatureEnvelopeDTO:
        if self.data_source_mode is DataSourceMode.FIXTURE or any(
            evidence.source_mode is DataSourceMode.FIXTURE for evidence in self.source_evidence
        ):
            raise ValueError("production manager contracts cannot contain fixture data")
        if self.data_source_mode is DataSourceMode.MIXED and len(self.source_evidence) < 2:
            raise ValueError("MIXED data requires at least two source evidence records")
        return self


class NextUserActionDTO(_ContractModel):
    kind: NextActionKind
    label: str = Field(min_length=1, max_length=120)
    choices: tuple[str, ...] = ()
    required_role: str = Field(min_length=1, max_length=64)
    risk_tier: Literal["R0", "R1", "R2", "R3", "R4"]
    approval_contract: ApprovalContract
    preview_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    expires_at: datetime | None = None
    inaction_behavior: str = Field(min_length=1, max_length=500)

    @field_validator("expires_at")
    @classmethod
    def expiry_is_aware(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _aware(value, "expires_at")

    @model_validator(mode="after")
    def approval_is_bound_to_an_immutable_preview(self) -> NextUserActionDTO:
        if self.approval_contract in {ApprovalContract.A1, ApprovalContract.A2} and (
            self.preview_hash is None or self.expires_at is None
        ):
            raise ValueError("A1/A2 actions require preview_hash and expires_at")
        if self.kind is NextActionKind.CHOOSE and not self.choices:
            raise ValueError("CHOOSE actions require choices")
        if self.kind is NextActionKind.NONE and self.choices:
            raise ValueError("NONE actions cannot expose choices")
        return self


class StoreRefDTO(_ContractModel):
    id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)


class CaseNotificationDTO(_ContractModel):
    status: DeliveryStage | Literal["suppressed"]
    delivery_stage: DeliveryStage | None = None
    reason: CaseNotificationReason | None = None
    retry_at: datetime | None = None

    @model_validator(mode="after")
    def actual_notification_evidence(self) -> CaseNotificationDTO:
        CaseNotification(self.status, self.delivery_stage, self.reason, self.retry_at)
        return self


class BriefingItemDTO(_ContractModel):
    id: str
    case_id: str
    feature_id: Literal["F01", "F02", "F03", "F04", "F05", "F06", "F07", "F08", "F09", "F10"]
    primary_capability_id: str
    contributing_capability_refs: tuple[str, ...] = ()
    store: StoreRefDTO | None
    severity: Literal["normal", "info", "attention", "urgent", "critical"]
    user_attention: Literal["none", "digest", "decision", "immediate"]
    state: str
    title: str
    one_line_impact: str
    agent_work_summary: str
    agent_note_delivery_stage: DeliveryStage | None = None
    notification: CaseNotificationDTO | None = None
    """에이전트가 한 말(카드 문구)의 전달 단계. 문구가 없으면 None 이다.

    app_published 는 앱 저장소에 게시되었다는 뜻이며 점주가 보았다는 뜻이 아니다.
    reached 와 read 만 수신자에게 닿았다는 확인이다. unknown 은 결과를 확인하지 못한 상태다.
    """
    next_user_action: NextUserActionDTO | None = None
    due_at: datetime | None = None
    next_check_at: datetime | None = None
    next_check_state: NextCheckState = NextCheckState.NONE
    confidence: float = Field(ge=0, le=1)
    confidence_basis: str = Field(min_length=1, max_length=500)
    freshness: FreshnessDTO
    delivery_evidence_level: DeliveryEvidenceLevel
    data_source_mode: DataSourceMode
    effect_capability: EffectCapability
    execution_status: ExecutionStatus
    status_basis: StatusBasis
    last_receipt_at: datetime | None = None
    retry_state: RetryState
    execution_next_check_at: datetime | None = None
    cancel_outcome: CancelOutcome | None = None
    evidence_count: int = Field(ge=0)
    approval_id: str | None = None
    case_version: int = Field(ge=1)
    updated_at: datetime

    @field_validator("primary_capability_id")
    @classmethod
    def capability_is_registered(cls, value: str) -> str:
        try:
            require_capability(value)
        except InvalidValue as exc:
            raise ValueError(str(exc)) from exc
        return value

    @field_validator(
        "due_at",
        "next_check_at",
        "last_receipt_at",
        "execution_next_check_at",
        "updated_at",
    )
    @classmethod
    def item_times_are_aware(cls, value: datetime | None, info: Any) -> datetime | None:
        return None if value is None else _aware(value, info.field_name)

    @model_validator(mode="after")
    def fixture_and_completion_basis_are_explicit(self) -> BriefingItemDTO:
        if self.data_source_mode is DataSourceMode.FIXTURE:
            raise ValueError("production briefing items cannot contain fixture data")
        if (
            self.execution_status is ExecutionStatus.BUSINESS_COMPLETED
            and self.status_basis is not StatusBasis.COMPLETION_PREDICATE
        ):
            raise ValueError("business_completed requires completion predicate evidence")
        if (
            self.execution_status is ExecutionStatus.MANUAL_ATTESTED
            and self.status_basis is not StatusBasis.MANUAL_ATTESTATION
        ):
            raise ValueError("manual_attested requires manual attestation basis")
        return self


class GrantReadTargetDTO(_ContractModel):
    """Case 없는 알림이 열 수 있는 유일한 목적지: 그 매장의 공고 상세(읽기 전용)."""

    kind: Literal["grant_opportunity"]
    opportunity_id: UUID
    store_id: UUID


class DeadlineNoticeItemDTO(_ContractModel):
    """매니저 없이 보낸 마감 알림(PLAN_70 6.9 fallback)의 읽기 전용 카드.

    🔒 Case가 없으므로 Case ID·버전·실행 버튼을 **타입으로** 가질 수 없다. 가짜 Case ID를
       넣으면 화면이 없는 Case 상세로 보내고, 버전을 넣으면 쓰기 경로가 열린다.
    🔒 저장된 알림 제목·본문을 그대로 내보내지 않는다. 공고 제목은 외부 원문이다.
    """

    id: str = Field(min_length=1, max_length=200)
    case_id: None = None
    case_version: None = None
    next_user_action: None = None
    feature_id: Literal["F06"] = "F06"
    store: StoreRefDTO
    title: str = Field(min_length=1, max_length=120)
    one_line_impact: str = Field(min_length=1, max_length=300)
    deadline: date
    days_left: int = Field(ge=0)
    effect_capability: Literal[EffectCapability.READ_ONLY] = EffectCapability.READ_ONLY
    data_source_mode: Literal[DataSourceMode.LIVE] = DataSourceMode.LIVE
    read_target: GrantReadTargetDTO
    delivered_at: datetime
    delivery_stage: DeliveryStage
    """알림의 전달 단계. `delivered_at` 은 행이 만들어진 시각이며 도달 시각이 아니다."""

    @field_validator("delivered_at")
    @classmethod
    def delivered_at_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "delivered_at")


class NormalStoreMetricsDTO(_ContractModel):
    """정상 운영 요약에 접히는 매장 1곳의 관측 지표."""

    store_id: str
    store_name: str
    metrics: dict[str, float]


class NormalSummaryDTO(_ContractModel):
    """ "정상은 한 줄로 접는다" 구획 (`42` §1.1 · 데모 `W-TODAY`).

    🔒 **이 클래스가 존재하는 이유는 그 자체로 센서이기 때문이다** (PLAN_53 Phase 1).

    이 필드는 오래 `dict[str, Any]` 였고, 그래서 웹이 `normal_summary.auto_closed_count` 를
    읽는데 백엔드가 **한 번도 만들지 않는** 상태가 아무에게도 안 걸렸다. 웹 유닛
    테스트와 E2E fixture 가 그 값을 **스스로 공급**했기 때문에 두 층 모두 영원히 초록이었다
    (`briefing-triage.test.ts:131` · `manager-briefing-e2e.ts:166`).

    표류를 막는 기계는 이미 있었다 — `contract-parity.test.ts` 가 수기 `ManagerBriefing` ↔
    생성 `BriefingDTO` 의 **양방향 할당 호환**을 `tsc` 로 강제한다. 다만 양쪽이 이 자리를
    똑같이 불투명한 자루(`Record<string, unknown>` / `dict[str, Any]`)로 선언하고 있어서
    **다리가 자루 안을 못 봤다.** 자루를 열어 두면 그 다리가 알아서 일한다.

    ⚠️ 그러므로 이 클래스를 다시 `dict` 로 되돌리면 **센서 하나가 조용히 사라진다.**
    필드를 늘릴 일이 생기면 여기에 선언하고 웹을 함께 고친다 — 그것이 이 설계의 요점이다.

    ⚠️ 이름이 같은 다른 `normal_summary` 가 있다 — `operations.py` 의 EXE-01 일일 상태
    (`completed_tasks`·`on_time_attendance`·`manual_evidence_received`). **다른 어휘다.**
    둘을 같은 타입으로 묶지 않는다.
    """

    store_count: int
    metric_count: int
    stores: tuple[NormalStoreMetricsDTO, ...]
    normal_manager_cases_by_feature: dict[str, int]
    suppressed_nonurgent_decision_count: int
    suppressed_redundant_reminder_count: int
    auto_closed_count: int
    """오늘(KST) **사람 판단 없이** 끝난 건수 — L4 투명 노출 (PLAN_53 Phase 2).

    🔒 **선택 필드가 아니다.** `int | None` 으로 두면 백엔드가 값을 못 낼 때 웹이
       그것을 fail-safe 문구로 그리게 되는데, 그 문구가 바로 F1 이 **1년 가까이**
       숨어 있던 자리다. 못 세면 예외가 나야지 조용히 `None` 이 되면 안 된다.
    """


class BriefingDTO(_ContractModel):
    as_of: datetime
    tenant_id: str
    store_scope: tuple[str, ...]
    source_freshness: Literal["fresh", "stale", "updating", "unavailable"]
    decision_items: tuple[BriefingItemDTO, ...]
    in_progress_items: tuple[BriefingItemDTO, ...]
    deadline_notices: tuple[DeadlineNoticeItemDTO, ...]
    normal_summary: NormalSummaryDTO
    connection_warnings: tuple[str, ...]
    next_refresh_at: datetime

    @field_validator("as_of", "next_refresh_at")
    @classmethod
    def briefing_times_are_aware(cls, value: datetime, info: Any) -> datetime:
        return _aware(value, info.field_name)


class ManagerCaseSummaryDTO(_ContractModel):
    case_id: str
    store_id: str | None
    feature_id: FeatureId
    primary_capability_id: str
    kind: Literal["task", "decision", "approval", "exception"]
    title: str
    lifecycle: CaseLifecycle
    severity: CaseSeverity
    user_attention: UserAttention
    confidence: float = Field(ge=0, le=1)
    freshness: FreshnessDTO
    delivery_evidence_level: DeliveryEvidenceLevel
    data_source_mode: DataSourceMode
    effect_capability: EffectCapability
    execution_status: ExecutionStatus
    status_basis: StatusBasis
    retry_state: RetryState
    cancel_outcome: CancelOutcome
    available_actions: tuple[str, ...]
    evidence_count: int = Field(ge=0)
    version: int = Field(ge=1)
    updated_at: datetime

    @field_validator("primary_capability_id")
    @classmethod
    def case_capability_is_registered(cls, value: str) -> str:
        try:
            require_capability(value)
        except InvalidValue as exc:
            raise ValueError(str(exc)) from exc
        return value

    @field_validator("updated_at")
    @classmethod
    def case_updated_at_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "updated_at")


class ManagerCaseListDTO(_ContractModel):
    items: tuple[ManagerCaseSummaryDTO, ...]


class ManagerCaseEventDTO(_ContractModel):
    event_id: str
    event_type: str
    actor_type: str
    actor_ref: str
    source_type: str
    source_ref: str
    occurred_at: datetime
    ingested_at: datetime
    payload_ref: str
    payload_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    evidence_refs: tuple[str, ...]
    runtime_identity_ref: str | None = None
    policy_snapshot_ref: str | None = None
    redaction_profile: str

    @field_validator("occurred_at", "ingested_at")
    @classmethod
    def event_times_are_aware(cls, value: datetime, info: Any) -> datetime:
        return _aware(value, info.field_name)


class ManagerCaseEventsDTO(_ContractModel):
    items: tuple[ManagerCaseEventDTO, ...]
    next_cursor: str | None = None


class CaseStopProgressDTO(_ContractModel):
    state: StopProgressState = StopProgressState.NONE
    delivery: StopDelivery = "none"


class CaseWaitingForDTO(_ContractModel):
    kind: NextActionKind
    label: str
    required_role: str
    expires_at: datetime | None = None
    is_expired: bool = False

    @field_validator("expires_at")
    @classmethod
    def expiry_is_aware(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _aware(value, "expires_at")


class OperationalResultDTO(_ContractModel):
    result_ref: str = Field(pattern=r"^manager-operational-output:[0-9a-f-]{36}$")
    body: str = Field(min_length=1, max_length=8000)
    created_at: datetime

    @field_validator("body")
    @classmethod
    def result_body_is_bounded(cls, value: str) -> str:
        if not value.strip() or len(value.encode()) > 8000:
            raise ValueError("recorded result body must be bounded")
        return value

    @field_validator("created_at")
    @classmethod
    def result_time_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "created_at")


class CaseConversationContextDTO(_ContractModel):
    conversation_id: UUID
    message_id: UUID
    store_id: UUID


class CaseDetailDTO(_ContractModel):
    case: ManagerCaseSummaryDTO
    summary: str
    goal: str
    reviewed_goal: str | None = Field(default=None, max_length=2000)
    conversation_context: CaseConversationContextDTO | None = None
    task_interaction_available: bool = False
    operational_result: OperationalResultDTO | None = None
    notification: CaseNotificationDTO | None = None
    state: str
    state_reason: str
    plan_steps: tuple[dict[str, Any], ...]
    canonical_facts: tuple[dict[str, Any], ...]
    evidence: tuple[dict[str, Any], ...]
    policy_snapshot_summary: dict[str, Any]
    approvals: tuple[dict[str, Any], ...]
    execution_receipts: tuple[dict[str, Any], ...]
    execution_status: ExecutionStatus
    retry_state: RetryState
    execution_next_check_at: datetime | None = None
    # PLAN68 K05: 위 시각이 재개 약속 원장의 active 약속인지 나타낸다.
    # 원장에 없는 시각을 예정으로 보이지 않는다.
    next_check_state: NextCheckState = NextCheckState.NONE
    next_check_commitment_id: str | None = None
    next_check_display: NextCheckDisplay = NextCheckDisplay.NONE
    stop_progress: CaseStopProgressDTO = Field(default_factory=CaseStopProgressDTO)
    due_at: datetime | None = None
    waiting_for: CaseWaitingForDTO | None = None
    reassessment_pending: bool = False
    cancel_outcome: CancelOutcome | None = None
    status_basis: StatusBasis
    last_receipt_at: datetime | None = None
    timeline_cursor: str | None = None
    available_actions: tuple[str, ...]
    privacy_notice: str | None = None
    completion_status: str
    forbidden_claims: tuple[str, ...]
    limitations: tuple[str, ...]

    @field_validator("execution_next_check_at", "last_receipt_at", "due_at")
    @classmethod
    def detail_times_are_aware(cls, value: datetime | None, info: Any) -> datetime | None:
        return None if value is None else _aware(value, info.field_name)


class CaseMutationDTO(_ContractModel):
    expected_case_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=200)
    actor_intent: str = Field(min_length=1, max_length=500)
    client_observed_at: datetime

    @field_validator("client_observed_at")
    @classmethod
    def observed_time_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "client_observed_at")


class CaseAssignMutationDTO(CaseMutationDTO):
    assignee_ref: str = Field(min_length=1, max_length=200)


class CaseReopenMutationDTO(CaseMutationDTO):
    reopen_signal: Literal["new_evidence", "human_dispute", "provider_follow_up"]
    evidence_ref: str = Field(min_length=1, max_length=500)


class CaseManualResultMutationDTO(CaseMutationDTO):
    result: Literal["performed", "not_performed", "unknown"]
    human_attestation_ref: str = Field(
        min_length=1,
        max_length=500,
        pattern=r"^attestation:[A-Za-z0-9._:/-]+$",
    )
    evidence_refs: tuple[str, ...] = Field(default=(), max_length=50)

    @field_validator("evidence_refs")
    @classmethod
    def evidence_is_opaque_and_unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(value) != len(set(value)) or any(not item.strip() for item in value):
            raise ValueError("evidence_refs must contain unique non-empty refs")
        return value


class CasePlanRevisionMutationDTO(CaseMutationDTO):
    superseded_plan_ref: str = Field(
        min_length=1,
        max_length=500,
        pattern=r"^plan:[A-Za-z0-9._:/-]+$",
    )
    replacement_plan_ref: str = Field(
        min_length=1,
        max_length=500,
        pattern=r"^plan:[A-Za-z0-9._:/-]+$",
    )
    evidence_refs: tuple[str, ...] = Field(default=(), max_length=50)

    @field_validator("evidence_refs")
    @classmethod
    def evidence_is_opaque_and_unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(value) != len(set(value)) or any(not item.strip() for item in value):
            raise ValueError("evidence_refs must contain unique non-empty refs")
        return value


class CaseResumeMonitoringMutationDTO(CaseMutationDTO):
    monitoring_ref: str = Field(
        min_length=1,
        max_length=500,
        pattern=r"^monitoring:[A-Za-z0-9._:/-]+$",
    )
    next_check_at: datetime
    evidence_refs: tuple[str, ...] = Field(default=(), max_length=50)

    @field_validator("next_check_at")
    @classmethod
    def next_check_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "next_check_at")

    @field_validator("evidence_refs")
    @classmethod
    def evidence_is_opaque_and_unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(value) != len(set(value)) or any(not item.strip() for item in value):
            raise ValueError("evidence_refs must contain unique non-empty refs")
        return value


class ManagerConnectionDTO(_ContractModel):
    connection_id: str
    connector: Literal["pos", "review"]
    store_id: str
    provider: str
    status: str
    configured_at: datetime
    credential_configured: bool | None
    # P71-F049: 서명 검증을 통과한 수신 기록이 하나라도 있으면 원장 수준이다. 공급자 계정이
    # 지금 연결되어 있는지는 어느 쪽도 증명하지 않으므로 `credential_configured` 는 None 이다.
    data_evidence: Literal["connection_record_only", "webhook_event_ledger"]
    delivery_evidence: Literal["none"]
    effect_evidence: Literal["none"]
    # 서명 검증을 통과해 이 연결에 귀속된 수신 기록만 센다. 수신이 없으면 None 과 0이다.
    last_received_at: datetime | None
    received_event_count: int = Field(ge=0)
    # 품질 기준에 못 미쳐 집계에서 제외된 수신 건수(`downstream_status=user_input_required`).
    quarantined_event_count: int = Field(ge=0)
    # P71-F049 L2: 연결 설정 상태. 외부 번호 원문은 내보내지 않고 설정 여부만 알린다.
    external_ref_set: bool
    status_changed_at: datetime
    revoked_at: datetime | None
    status_reason: str | None
    next_action: ConnectionNextAction

    @field_validator("configured_at")
    @classmethod
    def configured_time_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "configured_at")

    @field_validator("last_received_at")
    @classmethod
    def received_time_is_aware(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _aware(value, "last_received_at")

    @field_validator("status_changed_at")
    @classmethod
    def status_change_time_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "status_changed_at")

    @field_validator("revoked_at")
    @classmethod
    def revoked_time_is_aware(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _aware(value, "revoked_at")

    @model_validator(mode="after")
    def receipt_facts_are_consistent(self) -> ManagerConnectionDTO:
        if self.quarantined_event_count > self.received_event_count:
            raise ValueError("quarantined_event_count cannot exceed received_event_count")
        if (self.received_event_count == 0) != (self.last_received_at is None):
            raise ValueError("last_received_at is present exactly when events were received")
        if (self.data_evidence == "webhook_event_ledger") != (self.received_event_count > 0):
            raise ValueError("data_evidence must match whether events were received")
        if self.revoked_at is not None and self.status != "revoked":
            raise ValueError("revoked_at is present only on a revoked connection")
        return self


class ManagerConnectionListDTO(_ContractModel):
    as_of: datetime
    items: tuple[ManagerConnectionDTO, ...]

    @field_validator("as_of")
    @classmethod
    def connection_time_is_aware(cls, value: datetime) -> datetime:
        return _aware(value, "as_of")


class DelegationPolicyVersionRequestDTO(_ContractModel):
    scope_kind: DelegationScope
    store_id: UUID | None = None
    feature_id: FeatureId | None = None
    expected_version: int = Field(ge=0)
    goal: str = Field(min_length=1, max_length=500)
    thresholds: dict[str, int] = Field(default_factory=dict)
    digest_schedule: tuple[str, ...] = ()
    escalation_chain: tuple[str, ...] = ()
    allowed_a0_actions: tuple[str, ...] = ()
    a1_bundle_limits: dict[str, int] = Field(default_factory=dict)
    forbidden_actions: tuple[str, ...] = ()
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    effective_from: datetime | None = None
    expires_at: datetime | None = None
    idempotency_key: str = Field(min_length=8, max_length=200)

    @field_validator("effective_from", "expires_at")
    @classmethod
    def policy_times_are_aware(cls, value: datetime | None, info: Any) -> datetime | None:
        return None if value is None else _aware(value, info.field_name)

    @model_validator(mode="after")
    def scope_and_limits_match(self) -> DelegationPolicyVersionRequestDTO:
        expected = {
            DelegationScope.TENANT: (False, False),
            DelegationScope.STORE: (True, False),
            DelegationScope.FEATURE: (False, True),
            DelegationScope.STORE_FEATURE: (True, True),
        }[self.scope_kind]
        if (self.store_id is not None, self.feature_id is not None) != expected:
            raise ValueError("delegation policy scope fields do not match scope_kind")
        for values in (self.thresholds, self.a1_bundle_limits):
            if any(not key.strip() or value < 0 for key, value in values.items()):
                raise ValueError("policy limits require named non-negative integers")
        if self.expires_at is not None and self.effective_from is not None:
            if self.expires_at <= self.effective_from:
                raise ValueError("expires_at must follow effective_from")
        return self


class DelegationPolicyVersionDTO(_ContractModel):
    policy_id: str
    scope_kind: DelegationScope
    store_id: str | None
    feature_id: FeatureId | None
    version: int = Field(ge=1)
    goal: str
    thresholds: dict[str, int]
    digest_schedule: tuple[str, ...]
    escalation_chain: tuple[str, ...]
    allowed_a0_actions: tuple[str, ...]
    a1_bundle_limits: dict[str, int]
    forbidden_actions: tuple[str, ...]
    retention_days: int | None
    effective_from: datetime
    expires_at: datetime | None
    created_by: str
    approved_by: str
    supersedes_version: int | None
    canonical_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class DelegationPolicyEffectiveDTO(_ContractModel):
    store_id: str | None
    feature_id: FeatureId
    goal: str
    thresholds: dict[str, int]
    digest_schedule: tuple[str, ...]
    escalation_chain: tuple[str, ...]
    allowed_a0_actions: tuple[str, ...]
    a1_bundle_limits: dict[str, int]
    forbidden_actions: tuple[str, ...]
    retention_days: int | None
    policy_refs: tuple[str, ...]
    delegation_policy_ref: str
    delegation_policy_version: int = Field(ge=1)
    delegation_policy_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    compiled_authorization_digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    revocation_epoch: int = Field(ge=0)
    compiled_diff: dict[str, Any]


class DelegationPolicyListDTO(_ContractModel):
    as_of: datetime
    store_id: str | None
    feature_ids: tuple[FeatureId, ...]
    versions: tuple[DelegationPolicyVersionDTO, ...]
    effective: tuple[DelegationPolicyEffectiveDTO, ...]


class DelegationPolicyMutationResultDTO(_ContractModel):
    version: DelegationPolicyVersionDTO
    effective: tuple[DelegationPolicyEffectiveDTO, ...]
    replayed: bool


class DelegationPolicyActivateDTO(_ContractModel):
    store_id: UUID | None = None
    target_version: int = Field(ge=1)
    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=200)
