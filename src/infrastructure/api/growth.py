"""PLAN_12~14/17 local growth drafts, consent-filtered previews, and scenarios.

Every handler uses the app role plus a transaction-local tenant GUC and rechecks
the caller's active store membership.  This module intentionally exposes no
Google/Meta/Kakao adapter, OAuth, publish, or send operation.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal, NoReturn, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.application.use_cases.phase2_growth import (
    build_customer_segment,
    draft_review_reply,
    draft_sns_content,
    ingest_reviews,
    schedule_instagram,
    simulate_location_scenario,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.entities.phase2_growth import (
    BrandVoice,
    Campaign,
    Customer,
    LocationBrief,
    LocationFact,
    Review,
    ReviewPlatform,
    SnsDraft,
    make_location_brief,
)
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.services.campaign_opportunity import (
    CampaignOpportunityInputs,
    compose_campaign_opportunity,
)
from src.domain.services.campaign_send_window import (
    CAMPAIGN_CANDIDATE_WINDOW,
    CAMPAIGN_SEND_END_HOUR,
    CAMPAIGN_SEND_START_HOUR,
    hour_is_quiet,
    window_is_quiet_hours_blocked,
)
from src.domain.services.case_ownership import CaseOwnership, resolve_case_ownership
from src.domain.services.korea_time import KST
from src.domain.services.manager_case_projection import FeatureCaseProjection
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.manager import (
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import (
    active_membership_store_ids,
    is_tenant_wide,
    require_store_exists,
)
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.manager_contracts import (
    FeatureEnvelopeDTO,
    FreshnessDTO,
    SourceEvidenceDTO,
)
from src.infrastructure.governance.consent import lock_consent_subject
from src.infrastructure.persistence.manager_case_projector import (
    PostgresFeatureCaseProjector,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.growth")

ConnFactory = Callable[[], Connection]
Clock = Callable[[], datetime]
_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_F10_POLICY_VERSION = "f10.mvp.preview-policy.v1"
_F10_MARGIN_FLOOR = 0.2

#: 🔒 **공급자가 없는 입력**이다 — 값이 아니라 *"왜 True 인가"* 를 이름으로 남긴다.
#:    미리보기는 외부로 나가지 않아 비용이 0이고, 예산 상한은 발송안(`CampaignPlanBody`)
#:    에서야 존재한다. 이 공백은 harness 가 등재한다.
_F10_PREVIEW_BUDGET_AVAILABLE = True

#: 캠페인을 **보낼 수 없는** 고객의 사유. 순서가 곧 판정 순서다(위가 먼저 걸린다).
#:
#: 🔴 밖으로 꺼낸 이유는 화면 번역표와 대조하기 위해서다. 인라인 딕셔너리이던 동안
#:    이 세 코드는 **읽는 곳이 0건**이었고, 점주는 *"동의한 고객이 없습니다"* 만 보고
#:    몇 명이 왜 빠졌는지 알 수 없었다 — 그러면 할 일을 정할 수가 없다.
CAMPAIGN_AUDIENCE_EXCLUSIONS: tuple[str, ...] = (
    "consent_missing_or_revoked",
    "opted_out",
    "frequency_cap_reached",
)
_F10_FREQUENCY_CAP = 1


def _ownership(identity: ProductIdentity) -> CaseOwnership:
    """행위자 역할에서 케이스 소유(종류+참조)를 도메인 정본으로 정한다(진단 #21)."""
    return resolve_case_ownership(identity.role, actor_id=identity.actor_id)


_F10_OPAQUE_REF = re.compile(r"^[A-Za-z][A-Za-z0-9._-]*:[A-Za-z0-9._:/-]+$")


class GrowthConflict(Exception):
    """A request repeats a durable idempotency key."""


class GrowthNotFound(Exception):
    """A local growth record is absent from the caller's tenant scope."""


class BrandVoiceBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    tone: str = Field(min_length=1, max_length=300)
    signature: str = Field(min_length=1, max_length=300)


class ReviewInputBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    source_review_id: str = Field(alias="sourceReviewId", min_length=1, max_length=300)
    platform: Literal["google", "naver", "kakao", "baemin"]
    rating: int = Field(ge=1, le=5)
    text: str = Field(min_length=1, max_length=10_000)
    metadata: dict[str, Any] = Field(default_factory=dict)
    captured_at: datetime | None = Field(default=None, alias="capturedAt")

    @field_validator("captured_at")
    @classmethod
    def _captured_at_is_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("capturedAt must be timezone-aware")
        return value


class ReviewIngestBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    reviews: list[ReviewInputBody] = Field(min_length=1, max_length=100)


class SocialDraftBody(BrandVoiceBody):
    store_id: UUID = Field(alias="storeId")
    subject: str = Field(min_length=1, max_length=1_000)
    hashtags: list[str] = Field(default_factory=list, max_length=30)
    suggested_hour: int = Field(default=18, alias="suggestedHour", ge=0, le=23)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


class SocialScheduleBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    account_id: str = Field(alias="accountId", min_length=1, max_length=300)
    consent_ref: str = Field(alias="consentRef", min_length=1, max_length=500)
    scheduled_at: datetime = Field(alias="scheduledAt")

    @field_validator("scheduled_at")
    @classmethod
    def _scheduled_at_is_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("scheduledAt must be timezone-aware")
        return value


class CustomerBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    customer_ref: str = Field(alias="customerRef", min_length=1, max_length=300)
    visits: int = Field(ge=0)
    consent_id: UUID | None = Field(default=None, alias="consentId")
    opted_out: bool = Field(default=False, alias="optedOut")
    sends_in_period: int = Field(default=0, alias="sendsInPeriod", ge=0)


class CustomerSegmentBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    name: str = Field(min_length=1, max_length=300)
    purpose: str = Field(default="marketing", min_length=1, max_length=100)
    min_visits: int = Field(alias="minVisits", ge=0)
    frequency_cap: int = Field(alias="frequencyCap", ge=1)


class CampaignBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    segment_id: UUID = Field(alias="segmentId")
    name: str = Field(min_length=1, max_length=300)
    template_id: str = Field(alias="templateId", min_length=1, max_length=300)
    message: str = Field(min_length=1, max_length=4_000)
    frequency_cap: int = Field(alias="frequencyCap", ge=1)
    template_approved: bool = Field(default=False, alias="templateApproved")
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


class CampaignOpportunityDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    store_id: str
    business_date: date
    candidate_window: Literal["14:00-17:00 Asia/Seoul"] = "14:00-17:00 Asia/Seoul"
    outcome: Literal[
        "recommend_campaign",
        "observe_only",
        "do_not_campaign",
        "insufficient_data",
    ]
    reasons: tuple[str, ...]
    demand_gap_units: int | None = Field(default=None, ge=0)
    confidence: float = Field(ge=0, le=1)
    facts: dict[str, Any]
    excluded_counts_by_reason: dict[str, int]
    source_watermarks: dict[str, str]
    source_freshness: dict[str, dict[str, Any]]
    causal_claim_allowed: Literal[False] = False
    external_effect_count: Literal[0] = 0
    limitations: tuple[str, ...]


#: 추천과 **함께** 나가는 한계 문구 전체 (PLAN_54 C7 Phase 1).
#:
#: 🔴 이 넷은 *"추천을 어디까지 믿어야 하는지"* 를 말하는 문장이라, 읽히지
#:    않으면 추천만 남고 단서가 사라진다 — 이 제품이 가장 피하려는 모양이다.
#: 🔒 목록을 여기 한 곳에 둔다 — 방출 지점에 직접 적으면 화면 번역표와 대조할
#:    대상 자체가 없어진다(C6 Phase 1 이 일일 예외 kind 에서 겪은 것과 같다).
CAMPAIGN_LIMITATIONS: tuple[str, ...] = (
    "capacity_uses_forecast_peak_units_as_a_local_proxy",
    "direct_cost_margin_is_not_operating_profit",
    "budget_is_revalidated_against_exact_plan_offer_facts",
    "preview_only_no_external_dispatch",
)


class CampaignOpportunityFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: CampaignOpportunityDTO  # type: ignore[assignment]


class CampaignOfferFactsDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    benefit_type: Literal["percent_discount", "amount_discount"]
    benefit_value: int = Field(gt=0)
    message_fact_token: str = Field(min_length=2, max_length=40)
    menu_scope: tuple[str, ...] = Field(min_length=1, max_length=100)
    inventory_cap: int = Field(ge=0)
    valid_from: datetime
    valid_until: datetime
    budget_cap_krw: int = Field(ge=0)
    margin_floor_rate: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def exact_offer_fact_is_bounded(self) -> CampaignOfferFactsDTO:
        for value, field_name in (
            (self.valid_from, "valid_from"),
            (self.valid_until, "valid_until"),
        ):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{field_name} must be timezone-aware")
        if self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")
        expected = (
            f"{self.benefit_value}%"
            if self.benefit_type == "percent_discount"
            else f"{self.benefit_value}원"
        )
        if self.message_fact_token != expected:
            raise ValueError("message_fact_token must exactly match the offer value")
        if (
            len(set(self.menu_scope)) != len(self.menu_scope)
            or any(len(item) > 200 for item in self.menu_scope)
            or any(_F10_OPAQUE_REF.fullmatch(item) is None for item in self.menu_scope)
        ):
            raise ValueError("menu_scope must contain unique opaque menu refs")
        return self


class CampaignPlanBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_id: UUID
    expected_version: int = Field(ge=0)
    template_version: str = Field(min_length=1, max_length=300)
    message_body: str = Field(min_length=1, max_length=4_000)
    offer: CampaignOfferFactsDTO
    scheduled_at: datetime
    expected_cost_krw: int = Field(ge=0)
    status: Literal["preview", "adopted", "held"] = "preview"
    idempotency_key: str = Field(min_length=8, max_length=200)

    @model_validator(mode="after")
    def preview_is_exact_and_non_dispatching(self) -> CampaignPlanBody:
        if self.scheduled_at.tzinfo is None or self.scheduled_at.utcoffset() is None:
            raise ValueError("scheduled_at must be timezone-aware")
        if not self.offer.valid_from <= self.scheduled_at < self.offer.valid_until:
            raise ValueError("scheduled_at must be inside the offer validity window")
        # 🔒 시간 리터럴을 여기 다시 적지 않는다 — 예전에는 `8`·`21` 이 인라인이었고,
        #    읽기 경로는 그 규칙을 **아예 보지 않았다**(`quiet_hours_blocked=False`).
        if hour_is_quiet(self.scheduled_at.astimezone(KST).hour):
            raise ValueError("scheduled_at violates campaign quiet hours")
        if self.expected_cost_krw > self.offer.budget_cap_krw:
            raise ValueError("expected_cost_krw exceeds the frozen budget cap")
        token = re.escape(self.offer.message_fact_token)
        if re.search(rf"(?<!\d){token}(?!\d)", self.message_body) is None:
            raise ValueError("message_body must contain the exact frozen offer fact")
        percent_claims = set(re.findall(r"(?<!\d)\d{1,3}%(?!\d)", self.message_body))
        amount_claims = set(re.findall(r"(?<!\d)\d[\d,]*원(?!\d)", self.message_body))
        exact = (
            percent_claims == {self.offer.message_fact_token} and not amount_claims
            if self.offer.benefit_type == "percent_discount"
            else amount_claims == {self.offer.message_fact_token} and not percent_claims
        )
        if not exact:
            raise ValueError("message_body contains an offer number outside frozen facts")
        return self


class AudienceSnapshotDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_definition_version: str
    eligible_subject_refs: tuple[str, ...]
    excluded_counts_by_reason: dict[str, int]
    consent_watermark: str
    opt_out_watermark: str
    frequency_watermark: str
    generated_at: datetime
    immutable_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class CampaignPlanDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    campaign_id: str
    opportunity_id: str
    store_id: str
    version: int = Field(gt=0)
    audience_snapshot: AudienceSnapshotDTO
    template_version: str
    template_approved: bool
    message_body: str
    offer: CampaignOfferFactsDTO
    scheduled_at: datetime
    expected_cost_krw: int = Field(ge=0)
    preview_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["preview", "adopted", "held"]
    delivery_evidence_level: Literal["LOCAL_INTEGRATED"] = "LOCAL_INTEGRATED"
    effect_capability: Literal["PROPOSAL_ONLY"] = "PROPOSAL_ONLY"
    external_effect_count: Literal[0] = 0
    created_at: datetime


class ManualCampaignResultBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_version_id: UUID
    performed_at: datetime
    observation_start: date
    observation_end: date
    sends: int = Field(ge=0)
    deliveries: int = Field(ge=0)
    opt_outs: int = Field(ge=0)
    complaints: int = Field(ge=0)
    redemptions: int | None = Field(default=None, ge=0)
    observed_sales_krw: int = Field(ge=0)
    measurement_design: Literal["manual_observation", "comparable_baseline", "holdout"] = (
        "manual_observation"
    )
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=100)
    limitations: tuple[str, ...] = Field(min_length=1, max_length=50)
    idempotency_key: str = Field(min_length=8, max_length=200)

    @model_validator(mode="after")
    def result_is_manual_observation_not_causal_receipt(self) -> ManualCampaignResultBody:
        if self.performed_at.tzinfo is None or self.performed_at.utcoffset() is None:
            raise ValueError("performed_at must be timezone-aware")
        if self.observation_end < self.observation_start:
            raise ValueError("observation_end must not precede observation_start")
        if (self.observation_end - self.observation_start).days > 7:
            raise ValueError("manual campaign observations are bounded to one week")
        if any(value > self.sends for value in (self.deliveries, self.opt_outs, self.complaints)):
            raise ValueError("delivery, opt-out, and complaint counts cannot exceed sends")
        for values, field_name in (
            (self.evidence_refs, "evidence_refs"),
            (self.limitations, "limitations"),
        ):
            if len(set(values)) != len(values) or any(not value.strip() for value in values):
                raise ValueError(f"{field_name} must contain unique non-empty values")
        if any(
            len(value) > 500 or _F10_OPAQUE_REF.fullmatch(value) is None
            for value in self.evidence_refs
        ):
            raise ValueError("evidence_refs must contain bounded opaque refs")
        if any(
            len(value) > 500 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", value)
            for value in self.limitations
        ):
            raise ValueError("limitations contain invalid control text")
        return self


class ManualCampaignResultDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    campaign_id: str
    plan_version_id: str
    performed_at: datetime
    observation_start: date
    observation_end: date
    sends: int
    deliveries: int
    opt_outs: int
    complaints: int
    redemptions: int | None
    observed_sales_krw: int
    measurement_design: Literal["manual_observation", "comparable_baseline", "holdout"]
    evidence_refs: tuple[str, ...]
    limitations: tuple[str, ...]
    source_mode: Literal["MANUAL_ATTESTATION"] = "MANUAL_ATTESTATION"
    provider_receipt: Literal[False] = False
    causal_claim_allowed: Literal[False] = False
    effect_capability: Literal["PROPOSAL_ONLY"] = "PROPOSAL_ONLY"
    external_effect_count: Literal[0] = 0
    created_by: str
    created_at: datetime


class CampaignObservationDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    campaign_id: str
    plan_version_id: str
    attestation_id: str
    observation_start: date
    observation_end: date
    sends: int
    deliveries: int
    opt_outs: int
    complaints: int
    redemptions: int | None
    observed_sales_krw: int
    measurement_design: Literal["manual_observation", "comparable_baseline", "holdout"]
    evidence_refs: tuple[str, ...]
    limitations: tuple[str, ...]
    source_mode: Literal["MANUAL_ATTESTATION"] = "MANUAL_ATTESTATION"
    causal_claim_allowed: Literal[False] = False
    created_at: datetime


class CampaignObservationListDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_id: str
    items: tuple[CampaignObservationDTO, ...]
    causal_claim_allowed: Literal[False] = False
    effect_capability: Literal["PROPOSAL_ONLY"] = "PROPOSAL_ONLY"
    limitations: tuple[str, ...] = (
        "observed_sales_has_no_causal_attribution",
        "manual_attestation_is_not_a_provider_receipt",
    )


class LocationFactBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    address: str = Field(min_length=1, max_length=500)
    competitor_count: int = Field(alias="competitorCount", ge=0)
    footfall_per_day: int = Field(alias="footfallPerDay", ge=0)
    households: int = Field(ge=0)
    avg_rent_krw: int = Field(alias="avgRentKrw", ge=0)
    source: str = Field(min_length=1, max_length=300)


class LocationBriefBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    facts: list[LocationFactBody] = Field(min_length=1, max_length=100)


class LocationScenarioBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    conversion_rate: float = Field(alias="conversionRate", ge=0, le=1)
    average_ticket_krw: int = Field(alias="averageTicketKrw", gt=0)
    open_days: int = Field(alias="openDays", gt=0)
    variable_cost_rate: float = Field(alias="variableCostRate", ge=0, le=1)


def _f10_source_mode(raw: object) -> DataSourceMode:
    value = str(raw or "user_input").strip().lower()
    if value == "fixture":
        raise InvalidValue("fixture campaign inputs are prohibited")
    if value in {"pos", "live", "toss", "toss_place", "payhere", "okpos"}:
        return DataSourceMode.LIVE
    if value == "csv":
        return DataSourceMode.CSV
    if value == "manual_attestation":
        return DataSourceMode.MANUAL_ATTESTATION
    return DataSourceMode.USER_INPUT


def _f10_combined_mode(evidence: tuple[SourceEvidenceDTO, ...]) -> DataSourceMode:
    modes = {item.source_mode for item in evidence}
    if not modes:
        return DataSourceMode.USER_INPUT
    if len(modes) == 1:
        return next(iter(modes))
    return DataSourceMode.MIXED


def _f10_evidence(
    *,
    source_ref: str,
    source_mode: DataSourceMode,
    observed_at: datetime,
    watermark: str,
    now: datetime,
    stale_after: timedelta,
    missing_fields: tuple[str, ...] = (),
    completeness_ratio: float = 1.0,
) -> SourceEvidenceDTO:
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise InvalidValue(f"{source_ref} timestamp must be timezone-aware")
    deadline = observed_at + stale_after
    return SourceEvidenceDTO(
        source_ref=source_ref,
        source_mode=source_mode,
        observed_at=observed_at,
        watermark=watermark,
        freshness=FreshnessDTO(
            source_mode=source_mode,
            observed_at=observed_at,
            watermark=watermark,
            stale_after=deadline,
            is_stale=now > deadline,
            missing_fields=missing_fields,
            completeness_ratio=completeness_ratio,
        ),
    )


class PostgresGrowthService:
    """RLS-backed persistence for local-only PLAN_12~14/17 workflows."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        clock: Clock | None = None,
        stale_after: timedelta = timedelta(hours=24),
    ) -> None:
        self._connect = conn_factory
        self._clock = clock or (lambda: datetime.now(UTC))
        self._stale_after = stale_after
        self._case_projector = PostgresFeatureCaseProjector(conn_factory)

    @staticmethod
    def _require_role(identity: ProductIdentity, roles: frozenset[str]) -> None:
        if identity.role not in roles:
            raise PermissionDenied(f"role={identity.role!r} is not permitted")

    @staticmethod
    def _store_access(
        cur: Any, identity: ProductIdentity, requested_store_id: str | None = None
    ) -> tuple[str, ...]:
        allowed = active_membership_store_ids(cur, identity)
        tenant_wide = is_tenant_wide(identity)
        if not tenant_wide and not allowed:
            raise PermissionDenied("active store membership is required")
        if requested_store_id is not None:
            if not tenant_wide and requested_store_id not in allowed:
                raise PermissionDenied("store is outside the active membership scope")
            require_store_exists(cur, identity, requested_store_id)
            return (requested_store_id,)
        if tenant_wide:
            cur.execute(
                "SELECT id::text AS id FROM stores WHERE tenant_id=%s ORDER BY id",
                (identity.tenant_id,),
            )
            return tuple(row["id"] for row in cur.fetchall())
        return allowed

    @staticmethod
    def _review_from_row(row: dict[str, Any]) -> Review:
        return Review(
            str(row["tenant_id"]),
            str(row["store_id"]),
            str(row["source_row_id"] or row["id"]),
            cast(ReviewPlatform, str(row["platform"])),
            int(row["rating"]),
            str(row["body"]),
        )

    @staticmethod
    def _active_customer_rows(
        cur: Any,
        identity: ProductIdentity,
        store_id: str,
        *,
        profile_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        if profile_ids == []:
            return []
        where = "profile.tenant_id=%s AND profile.store_id=%s"
        params: list[Any] = [identity.tenant_id, store_id]
        if profile_ids is not None:
            where += " AND profile.id=ANY(%s::uuid[])"
            params.append(profile_ids)
        cur.execute(
            "SELECT profile.id::text AS profile_id, profile.customer_ref, profile.visits, "
            "profile.opted_out, profile.sends_in_period, profile.updated_at, "
            "CASE WHEN profile.consent_record_id IS NOT NULL AND EXISTS ("
            "SELECT 1 FROM current_consent_records consent "
            "WHERE consent.tenant_id=profile.tenant_id "
            "AND consent.id=profile.consent_record_id "
            "AND consent.subject_id=profile.customer_ref "
            "AND consent.purpose='marketing' "
            "AND consent.channel='kakao_friendtalk' "
            "AND consent.status='granted') "
            "THEN profile.consent_record_id::text ELSE '' END AS consent_ref, "
            "(SELECT consent.recorded_at FROM current_consent_records consent "
            "WHERE consent.tenant_id=profile.tenant_id "
            "AND consent.id=profile.consent_record_id "
            "AND consent.subject_id=profile.customer_ref "
            "AND consent.purpose='marketing' "
            "AND consent.channel='kakao_friendtalk' "
            "AND consent.status='granted') AS consent_recorded_at "
            "FROM customer_profiles profile WHERE " + where + " ORDER BY profile.customer_ref",
            params,
        )
        return [dict(row) for row in cur.fetchall()]

    @staticmethod
    def _customer_from_row(tenant_id: str, row: dict[str, Any]) -> Customer:
        return Customer(
            tenant_id,
            str(row["customer_ref"]),
            int(row["visits"]),
            str(row["consent_ref"]),
            bool(row["opted_out"]),
            int(row["sends_in_period"]),
        )

    def ingest_review_batch(
        self, identity: ProductIdentity, *, reviews: list[ReviewInputBody]
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _WRITE_ROLES)
        parsed = tuple(
            Review(
                identity.tenant_id,
                str(item.store_id),
                item.source_review_id,
                item.platform,
                item.rating,
                item.text,
            )
            for item in reviews
        )
        unique = ingest_reviews(identity.tenant_id, parsed)
        body_by_key = {(item.platform, item.source_review_id): item for item in reviews}
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                persisted: list[dict[str, Any]] = []
                for review in unique:
                    item = body_by_key[(review.platform, review.review_id)]
                    self._store_access(cur, identity, review.store_id)
                    cur.execute(
                        "INSERT INTO reviews("
                        "id, tenant_id, store_id, platform, body, rating, source_row_id, "
                        "captured_at, metadata) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                        "ON CONFLICT ON CONSTRAINT reviews_platform_source_row_id_key "
                        "DO UPDATE SET body=EXCLUDED.body, rating=EXCLUDED.rating, "
                        "captured_at=EXCLUDED.captured_at, metadata=EXCLUDED.metadata "
                        "RETURNING *",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            review.store_id,
                            review.platform,
                            review.text,
                            review.rating,
                            review.review_id,
                            item.captured_at,
                            Jsonb(item.metadata),
                        ),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    persisted.append(_review_item(dict(row)))
                return persisted

    def list_reviews(self, identity: ProductIdentity, *, store_id: str) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM reviews WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY captured_at DESC NULLS LAST, id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_review_item(dict(row)) for row in cur.fetchall()]

    def create_review_reply(
        self, identity: ProductIdentity, *, review_id: str, voice: BrandVoice
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        if voice.tenant_id != identity.tenant_id:
            raise CrossTenantAccess("brand voice tenant mismatch")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM reviews WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, review_id),
                )
                review_row = cur.fetchone()
                if review_row is None:
                    raise GrowthNotFound("review does not exist")
                raw_review = dict(review_row)
                self._store_access(cur, identity, str(raw_review["store_id"]))
                reply = draft_review_reply(
                    identity.tenant_id, self._review_from_row(raw_review), voice
                )
                cur.execute(
                    "INSERT INTO review_replies("
                    "id, tenant_id, store_id, review_id, draft, status, published_at) "
                    "VALUES (%s,%s,%s,%s,%s,'draft',NULL) RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        raw_review["store_id"],
                        review_id,
                        reply.draft,
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _review_reply_item(dict(row))

    def list_review_replies(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM review_replies WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_review_reply_item(dict(row)) for row in cur.fetchall()]

    def create_social_draft(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        voice: BrandVoice,
        subject: str,
        hashtags: list[str],
        suggested_hour: int,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._store_access(cur, identity, store_id)
                    draft = draft_sns_content(
                        identity.tenant_id,
                        voice,
                        subject=subject,
                        hashtags=tuple(hashtags),
                        suggested_hour=suggested_hour,
                    )
                    cur.execute(
                        "INSERT INTO social_posts("
                        "id, tenant_id, store_id, channel, body, status, idempotency_key, "
                        "content_metadata) VALUES (%s,%s,%s,'instagram',%s,'draft',%s,%s) "
                        "RETURNING *",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            store_id,
                            draft.caption,
                            idempotency_key,
                            Jsonb(
                                {
                                    "hashtags": list(draft.hashtags),
                                    "suggested_hour": draft.suggested_hour,
                                }
                            ),
                        ),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    return _social_item(dict(row))
        except UniqueViolation as exc:
            raise GrowthConflict("social draft idempotency key already exists") from exc

    def schedule_social_draft(
        self,
        identity: ProductIdentity,
        *,
        post_id: str,
        account_id: str,
        consent_ref: str,
        scheduled_at: datetime,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM social_posts WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, post_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise GrowthNotFound("social draft does not exist")
                post = dict(row)
                if post["channel"] != "instagram" or post["status"] not in {
                    "draft",
                    "scheduled",
                }:
                    raise InvalidValue("only an Instagram draft can be scheduled")
                if post["store_id"] is None:
                    raise InvalidValue("social draft requires store scope")
                self._store_access(cur, identity, str(post["store_id"]))
                metadata = post["content_metadata"]
                metadata = dict(metadata) if isinstance(metadata, dict) else {}
                draft = SnsDraft(
                    identity.tenant_id,
                    str(post["body"]),
                    tuple(str(tag) for tag in metadata.get("hashtags", [])),
                    int(metadata.get("suggested_hour", 18)),
                )
                schedule_instagram(
                    identity.tenant_id,
                    draft,
                    account_id=account_id,
                    scheduled_at=scheduled_at,
                    consent_ref=consent_ref,
                    idempotency_key=str(post["idempotency_key"]),
                )
                metadata.update({"account_ref": account_id, "consent_ref": consent_ref})
                cur.execute(
                    "UPDATE social_posts SET status='scheduled', scheduled_at=%s, "
                    "content_metadata=%s WHERE tenant_id=%s AND id=%s RETURNING *",
                    (scheduled_at, Jsonb(metadata), identity.tenant_id, post_id),
                )
                updated = cur.fetchone()
                assert updated is not None
                return _social_item(dict(updated))

    def list_social_posts(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM social_posts WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_social_item(dict(row)) for row in cur.fetchall()]

    def save_customer(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        customer_ref: str,
        visits: int,
        consent_id: str | None,
        opted_out: bool,
        sends_in_period: int,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                valid_consent = self._verify_marketing_consent(
                    cur, identity, customer_ref, consent_id
                )
                customer = Customer(
                    identity.tenant_id,
                    customer_ref,
                    visits,
                    valid_consent or "",
                    opted_out,
                    sends_in_period,
                )
                cur.execute(
                    "INSERT INTO customer_profiles("
                    "id, tenant_id, store_id, customer_ref, visits, consent_record_id, "
                    "opted_out, sends_in_period) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id, store_id, customer_ref) DO UPDATE SET "
                    "visits=EXCLUDED.visits, consent_record_id=EXCLUDED.consent_record_id, "
                    "opted_out=EXCLUDED.opted_out, sends_in_period=EXCLUDED.sends_in_period, "
                    "updated_at=now() RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        customer.customer_id,
                        customer.visits,
                        valid_consent,
                        customer.opted_out,
                        customer.sends_in_period,
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _customer_item(dict(row))

    @staticmethod
    def _verify_marketing_consent(
        cur: Any,
        identity: ProductIdentity,
        customer_ref: str,
        consent_id: str | None,
    ) -> str | None:
        if consent_id is None:
            return None
        lock_consent_subject(cur, identity.tenant_id, customer_ref, "marketing", "kakao_friendtalk")
        cur.execute(
            "SELECT id FROM current_consent_records WHERE tenant_id=%s AND id=%s "
            "AND subject_id=%s AND purpose='marketing' AND channel='kakao_friendtalk' "
            "AND status='granted' FOR SHARE",
            (identity.tenant_id, consent_id, customer_ref),
        )
        if cur.fetchone() is None:
            raise InvalidValue("customer marketing consent is not currently granted")
        return consent_id

    def create_customer_segment(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        name: str,
        purpose: str,
        min_visits: int,
        frequency_cap: int,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                customer_rows = self._active_customer_rows(cur, identity, store_id)
                customers = tuple(
                    self._customer_from_row(identity.tenant_id, row) for row in customer_rows
                )
                segment = build_customer_segment(
                    identity.tenant_id,
                    customers,
                    min_visits=min_visits,
                    frequency_cap=frequency_cap,
                )
                member_profile_by_ref = {
                    str(row["customer_ref"]): str(row["profile_id"]) for row in customer_rows
                }
                cur.execute(
                    "INSERT INTO customer_segments("
                    "id, tenant_id, store_id, name, purpose, rule, member_count) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        name,
                        purpose,
                        Jsonb(
                            {
                                "min_visits": min_visits,
                                "frequency_cap": frequency_cap,
                            }
                        ),
                        len(segment.customer_ids),
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                persisted = dict(row)
                for customer_ref in segment.customer_ids:
                    cur.execute(
                        "INSERT INTO customer_segment_members(tenant_id, segment_id, customer_id) "
                        "VALUES (%s,%s,%s)",
                        (
                            identity.tenant_id,
                            persisted["id"],
                            member_profile_by_ref[customer_ref],
                        ),
                    )
                return _segment_item(persisted)

    def list_customer_segments(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM customer_segments WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY created_at DESC, id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_segment_item(dict(row)) for row in cur.fetchall()]

    def create_campaign(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        segment_id: str,
        name: str,
        template_id: str,
        message: str,
        frequency_cap: int,
        template_approved: bool,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        campaign_id = str(uuid4())
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._store_access(cur, identity, store_id)
                    cur.execute(
                        "SELECT id FROM customer_segments WHERE tenant_id=%s AND id=%s "
                        "AND store_id=%s FOR SHARE",
                        (identity.tenant_id, segment_id, store_id),
                    )
                    if cur.fetchone() is None:
                        raise GrowthNotFound("customer segment does not exist")
                    campaign = Campaign(
                        identity.tenant_id,
                        campaign_id,
                        template_id,
                        message,
                        frequency_cap,
                        template_approved,
                    )
                    cur.execute(
                        "INSERT INTO campaigns("
                        "id, tenant_id, store_id, name, kind, status, channel, segment_ref, "
                        "segment_id, template_id, message, frequency_cap, template_approved, "
                        "idempotency_key) VALUES ("
                        "%s,%s,%s,%s,'kakao_friendtalk','draft','kakao_friendtalk',%s,%s,"
                        "%s,%s,%s,%s,%s) RETURNING *",
                        (
                            campaign.campaign_id,
                            identity.tenant_id,
                            store_id,
                            name,
                            f"segment:{segment_id}",
                            segment_id,
                            campaign.template_id,
                            campaign.message,
                            campaign.frequency_cap,
                            campaign.template_approved,
                            idempotency_key,
                        ),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    return _campaign_item(dict(row))
        except UniqueViolation as exc:
            raise GrowthConflict("campaign idempotency key already exists") from exc

    def list_campaigns(self, identity: ProductIdentity, *, store_id: str) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM campaigns WHERE tenant_id=%s AND store_id=%s "
                    "AND kind='kakao_friendtalk' ORDER BY id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_campaign_item(dict(row)) for row in cur.fetchall()]

    def campaign_dispatch_preview(
        self, identity: ProductIdentity, *, campaign_id: str
    ) -> dict[str, Any]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM campaigns WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, campaign_id),
                )
                campaign_row = cur.fetchone()
                if campaign_row is None:
                    raise GrowthNotFound("campaign does not exist")
                campaign_data = dict(campaign_row)
                self._store_access(cur, identity, str(campaign_data["store_id"]))
                segment_id = campaign_data["segment_id"]
                if segment_id is None:
                    raise InvalidValue("campaign has no customer segment")
                cur.execute(
                    "SELECT * FROM customer_segments WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, segment_id),
                )
                segment_row = cur.fetchone()
                if segment_row is None:
                    raise GrowthNotFound("customer segment does not exist")
                segment_data = dict(segment_row)
                rule = segment_data["rule"]
                rule = dict(rule) if isinstance(rule, dict) else {}
                try:
                    min_visits = int(rule["min_visits"])
                    frequency_cap = int(campaign_data["frequency_cap"])
                except (KeyError, TypeError, ValueError) as exc:
                    raise InvalidValue("campaign or segment rule is invalid") from exc
                cur.execute(
                    "SELECT customer_id::text AS customer_id FROM customer_segment_members "
                    "WHERE tenant_id=%s AND segment_id=%s",
                    (identity.tenant_id, segment_id),
                )
                member_ids = [str(row["customer_id"]) for row in cur.fetchall()]
                customer_rows = self._active_customer_rows(
                    cur,
                    identity,
                    str(campaign_data["store_id"]),
                    profile_ids=member_ids,
                )
                eligible = build_customer_segment(
                    identity.tenant_id,
                    tuple(
                        self._customer_from_row(identity.tenant_id, row) for row in customer_rows
                    ),
                    min_visits=min_visits,
                    frequency_cap=frequency_cap,
                )
                Campaign(
                    identity.tenant_id,
                    str(campaign_data["id"]),
                    str(campaign_data["template_id"]),
                    str(campaign_data["message"]),
                    frequency_cap,
                    bool(campaign_data["template_approved"]),
                )
                return {
                    "campaign_id": str(campaign_data["id"]),
                    "candidate_count": len(eligible.customer_ids),
                    "template_approved": bool(campaign_data["template_approved"]),
                    "dispatch_available": False,
                    "dispatch_performed": False,
                    "external_effect": False,
                    "detail": "동의·철회·빈도 cap을 반영한 미발송 미리보기입니다.",
                }

    def campaign_opportunity(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        business_date: date,
    ) -> CampaignOpportunityFeatureEnvelopeDTO:
        """Compose and persist one deterministic, non-dispatching F10 projection."""

        self._require_role(identity, _READ_ROLES)
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise InvalidValue("campaign projection clock must be timezone-aware")

        finance = PostgresFinanceService(
            self._connect,
            clock=self._clock,
            stale_after=self._stale_after,
        ).margins(identity, store_id=store_id, business_date=business_date)
        # Propagate this service's authoritative clock: freshness for the same
        # request must be judged against one now(), not a mix of injected and
        # wall-clock time.
        operations = PostgresInternalOperationsService(self._connect, clock=self._clock)
        forecasts = operations.list_demand_forecasts(identity, store_id=store_id)
        inventory = operations.inventory_status(identity, store_id=store_id)

        evidence: list[SourceEvidenceDTO] = list(finance.source_evidence)
        forecast = forecasts[0] if forecasts else None
        forecast_payload = dict(forecast.get("payload") or {}) if forecast is not None else {}
        forecast_active = bool(forecast_payload.get("active")) if forecast else False
        forecast_quality = None
        if forecast is not None and forecast_active and forecast.get("quality_score") is not None:
            forecast_quality = float(forecast["quality_score"])
        expected_demand_units = (
            int(forecast_payload["expected_units"])
            if forecast_active and forecast_payload.get("expected_units") is not None
            else None
        )
        capacity_units = (
            int(forecast_payload["peak_units"])
            if forecast_active and forecast_payload.get("peak_units") is not None
            else None
        )
        forecast_is_stale: bool | None = None
        if forecast is not None:
            forecast_evidence = _f10_evidence(
                source_ref=f"demand_forecast:{store_id}",
                source_mode=_f10_source_mode(forecast.get("data_source")),
                observed_at=forecast["created_at"],
                watermark=f"forecast:{forecast['id']}",
                now=now,
                stale_after=self._stale_after,
                missing_fields=("active_forecast",) if not forecast_active else (),
                completeness_ratio=1.0 if forecast_active else 0.0,
            )
            evidence.append(forecast_evidence)
            forecast_is_stale = forecast_evidence.freshness.is_stale

        snapshot = inventory.get("snapshot")
        inventory_available: bool | None = None
        inventory_total_units: int | None = None
        if isinstance(snapshot, dict):
            inventory_items = inventory.get("items")
            inventory_items = inventory_items if isinstance(inventory_items, list) else []
            inventory_total_units = sum(
                max(int(item.get("quantity") or 0), 0)
                for item in inventory_items
                if isinstance(item, dict)
            )
            inventory_available = bool(inventory_items) and all(
                isinstance(item, dict)
                and item.get("status") == "proposal_ready"
                and int(item.get("quantity") or 0) > 0
                for item in inventory_items
            )
            evidence.append(
                _f10_evidence(
                    source_ref=f"inventory_snapshot:{store_id}",
                    source_mode=_f10_source_mode(snapshot.get("source_mode")),
                    observed_at=snapshot["observed_at"],
                    watermark=f"inventory:{snapshot['source_watermark']}",
                    now=now,
                    stale_after=self._stale_after,
                    missing_fields=() if inventory_items else ("inventory_lines",),
                    completeness_ratio=1.0 if inventory_items else 0.0,
                )
            )

        margin_stale = any(item.freshness.is_stale for item in finance.source_evidence)
        direct_cost_margin_rate = finance.data.direct_cost_margin_rate
        direct_cost_margin_floor_met = (
            direct_cost_margin_rate >= _F10_MARGIN_FLOOR
            if finance.data.calculation_status == "complete"
            and direct_cost_margin_rate is not None
            and not margin_stale
            else None
        )

        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                customer_rows = self._active_customer_rows(cur, identity, store_id)
                cur.execute(
                    "SELECT count(*)::int AS case_count, max(updated_at) AS observed_at "
                    "FROM customer_cases "
                    "WHERE tenant_id=%s AND store_id=%s AND case_type='review_issue' "
                    "AND opened_at >= %s",
                    (identity.tenant_id, store_id, now - timedelta(days=30)),
                )
                complaint_row = dict(cur.fetchone() or {})

        excluded_counts = dict.fromkeys(CAMPAIGN_AUDIENCE_EXCLUSIONS, 0)
        eligible_profile_refs: list[str] = []
        for row in customer_rows:
            if not str(row.get("consent_ref") or ""):
                excluded_counts["consent_missing_or_revoked"] += 1
            elif bool(row["opted_out"]):
                excluded_counts["opted_out"] += 1
            elif int(row["sends_in_period"]) >= _F10_FREQUENCY_CAP:
                excluded_counts["frequency_cap_reached"] += 1
            else:
                eligible_profile_refs.append(str(row["profile_id"]))
        total_profiles = len(customer_rows)
        recent_opt_out_rate = round(
            sum(bool(row["opted_out"]) for row in customer_rows) / max(total_profiles, 1),
            6,
        )
        complaint_count = int(complaint_row.get("case_count") or 0)
        recent_complaint_rate = round(min(complaint_count / max(total_profiles, 1), 1.0), 6)

        if customer_rows:
            customer_watermark = "customer-audience:" + canonical_payload_hash(
                {
                    "profiles": [
                        {
                            "profile_id": str(row["profile_id"]),
                            "consent_ref": str(row.get("consent_ref") or ""),
                            "opted_out": bool(row["opted_out"]),
                            "sends_in_period": int(row["sends_in_period"]),
                            "updated_at": row["updated_at"].isoformat(),
                        }
                        for row in customer_rows
                    ]
                }
            )
            evidence.append(
                _f10_evidence(
                    source_ref=f"consent_audience:{store_id}",
                    source_mode=DataSourceMode.USER_INPUT,
                    observed_at=max(row["updated_at"] for row in customer_rows),
                    watermark=customer_watermark,
                    now=now,
                    stale_after=timedelta(days=30),
                )
            )
        if complaint_row.get("observed_at") is not None:
            evidence.append(
                _f10_evidence(
                    source_ref=f"customer_case_risk:{store_id}",
                    source_mode=DataSourceMode.USER_INPUT,
                    observed_at=complaint_row["observed_at"],
                    watermark=(
                        f"customer-case:{complaint_count}:"
                        f"{complaint_row['observed_at'].isoformat()}"
                    ),
                    now=now,
                    stale_after=timedelta(days=30),
                )
            )

        decision = compose_campaign_opportunity(
            CampaignOpportunityInputs(
                forecast_quality=forecast_quality,
                forecast_is_stale=forecast_is_stale,
                expected_demand_units=expected_demand_units,
                capacity_units=capacity_units,
                inventory_available=inventory_available,
                direct_cost_margin_floor_met=direct_cost_margin_floor_met,
                consented_audience_count=len(eligible_profile_refs),
                # 🔴 예전에는 **손으로 `False`** 였다. 도메인에 `quiet_hours_blocked`
                #    분기가 있는데 production 에서는 한 번도 발화할 수 없었다 —
                #    "미설정" 이 아니라 **관대한 동작**이 박혀 있었던 것이다.
                quiet_hours_blocked=window_is_quiet_hours_blocked(CAMPAIGN_CANDIDATE_WINDOW),
                # ⚠️ 예산에는 **공급자가 없다.** 이 조회는 발송안보다 앞서 돌아서
                #    상한(`CampaignOfferFactsDTO.budget_cap_krw`)이 아직 존재하지 않고,
                #    미리보기 자체는 외부로 나가지 않아 비용이 0이다. 그래서 값이
                #    아니라 **이유가 있는 상수**로 둔다 —
                #    `test/harness/test_campaign_inputs_have_suppliers.py` 가 이 공백을
                #    등재하고, 공급자가 생기면 그 단언이 먼저 빨개진다.
                budget_available=_F10_PREVIEW_BUDGET_AVAILABLE,
                recent_complaint_rate=recent_complaint_rate,
                recent_opt_out_rate=recent_opt_out_rate,
            )
        )
        source_watermarks = {
            item.source_ref: item.watermark for item in evidence if item.watermark is not None
        }
        source_watermarks["campaign_policy"] = _F10_POLICY_VERSION
        source_freshness = {
            item.source_ref: {
                "observed_at": item.observed_at.isoformat(),
                "stale_after": item.freshness.stale_after.isoformat(),
                "is_stale": item.freshness.is_stale,
                "missing_fields": list(item.freshness.missing_fields),
                "completeness_ratio": item.freshness.completeness_ratio,
            }
            for item in evidence
        }
        source_freshness["campaign_policy"] = {
            "watermark": _F10_POLICY_VERSION,
            "is_stale": False,
            "basis": "frozen_local_preview_rule",
        }
        facts = {
            "forecast_quality": forecast_quality,
            "forecast_is_stale": forecast_is_stale,
            "expected_demand_units": expected_demand_units,
            "capacity_units": capacity_units,
            "capacity_basis": "forecast_peak_units_proxy",
            "inventory_available": inventory_available,
            "inventory_total_units": inventory_total_units,
            "direct_cost_margin_rate": direct_cost_margin_rate,
            "direct_cost_margin_floor_rate": _F10_MARGIN_FLOOR,
            "direct_cost_margin_floor_met": direct_cost_margin_floor_met,
            "consented_audience_count": len(eligible_profile_refs),
            "audience_frequency_cap": _F10_FREQUENCY_CAP,
            # 🔒 판정과 **같은 함수**에서 나온 값이다. 예전에는 이 두 줄이 각각
            #    독립된 리터럴이라, 규칙이 바뀌어도 화면은 옛말을 계속 했다.
            "quiet_hours_blocked": window_is_quiet_hours_blocked(CAMPAIGN_CANDIDATE_WINDOW),
            "quiet_hours_basis": (
                f"local_send_hours_{CAMPAIGN_SEND_START_HOUR:02d}_to_{CAMPAIGN_SEND_END_HOUR:02d}"
            ),
            "candidate_window": CAMPAIGN_CANDIDATE_WINDOW,
            "budget_available": _F10_PREVIEW_BUDGET_AVAILABLE,
            "budget_basis": "preview_has_no_external_dispatch_cost",
            "recent_complaint_rate": recent_complaint_rate,
            "recent_opt_out_rate": recent_opt_out_rate,
            "policy_version": _F10_POLICY_VERSION,
        }
        projection_hash = canonical_payload_hash(
            {
                "store_id": store_id,
                "business_date": business_date.isoformat(),
                "outcome": decision.outcome,
                "reasons": list(decision.reasons),
                "demand_gap_units": decision.demand_gap_units,
                "confidence": decision.confidence,
                "facts": facts,
                "excluded_counts_by_reason": excluded_counts,
                "source_watermarks": source_watermarks,
                "source_freshness": source_freshness,
            }
        )
        opportunity_id = str(uuid4())
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "INSERT INTO campaign_opportunities("
                    "id,tenant_id,store_id,business_date,outcome,reasons,demand_gap_units,"
                    "confidence,facts,excluded_counts_by_reason,source_watermarks,"
                    "source_freshness,projection_hash,created_by) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id,store_id,business_date,projection_hash) "
                    "DO NOTHING RETURNING id::text",
                    (
                        opportunity_id,
                        identity.tenant_id,
                        store_id,
                        business_date,
                        decision.outcome,
                        list(decision.reasons),
                        decision.demand_gap_units,
                        decision.confidence,
                        Jsonb(facts),
                        Jsonb(excluded_counts),
                        Jsonb(source_watermarks),
                        Jsonb(source_freshness),
                        projection_hash,
                        identity.actor_id,
                    ),
                )
                inserted = cur.fetchone()
                if inserted is None:
                    cur.execute(
                        "SELECT id::text FROM campaign_opportunities "
                        "WHERE tenant_id=%s AND store_id=%s AND business_date=%s "
                        "AND projection_hash=%s",
                        (
                            identity.tenant_id,
                            store_id,
                            business_date,
                            projection_hash,
                        ),
                    )
                    inserted = cur.fetchone()
                assert inserted is not None
                opportunity_id = inserted["id"]

        data = CampaignOpportunityDTO(
            id=opportunity_id,
            store_id=store_id,
            business_date=business_date,
            outcome=decision.outcome,
            reasons=decision.reasons,
            demand_gap_units=decision.demand_gap_units,
            confidence=decision.confidence,
            facts=facts,
            excluded_counts_by_reason=excluded_counts,
            source_watermarks=source_watermarks,
            source_freshness=source_freshness,
            limitations=CAMPAIGN_LIMITATIONS,
        )
        if decision.outcome == "recommend_campaign":
            self._case_projector.project(
                FeatureCaseProjection(
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    feature_id="F10",
                    primary_capability_id="gro03",
                    contributing_capability_refs=(
                        f"int01:projection:{projection_hash}",
                        "int02:"
                        + source_watermarks.get(f"demand_forecast:{store_id}", "forecast-missing"),
                        f"mon02:margin:{business_date.isoformat()}:{finance.data.calculation_status}",
                        "exe02:"
                        + source_watermarks.get(
                            f"inventory_snapshot:{store_id}", "inventory-missing"
                        ),
                    ),
                    source_type="campaign_opportunity",
                    source_ref=f"campaign-opportunity:{opportunity_id}",
                    goal_ref="goal:bounded-campaign-opportunity",
                    title="캠페인 기회 검토 필요",
                    kind=ManagerCaseKind.DECISION,
                    severity=CaseSeverity.ATTENTION,
                    user_attention=UserAttention.DECISION,
                    owner_kind=_ownership(identity).kind,
                    owner_ref=_ownership(identity).ref,
                    observed_at=now,
                    stale_after=now + self._stale_after,
                    source_watermark=projection_hash,
                    confidence=decision.confidence,
                    confidence_basis="deterministic_campaign_opportunity_rules",
                    data_source_mode=_f10_combined_mode(tuple(evidence)),
                    effect_capability=EffectCapability.PROPOSAL_ONLY,
                    canonical_refs=(f"campaign-opportunity:{opportunity_id}",),
                    evidence_refs=tuple(item.source_ref for item in evidence),
                    next_check_at=now + self._stale_after,
                    next_action_kind=NextActionKind.REVIEW,
                    next_action_label="캠페인 계획 검토",
                ),
                scope,
                actor_type="product_user",
                actor_ref=identity.actor_id,
            )
        return CampaignOpportunityFeatureEnvelopeDTO(
            data=data,
            primary_capability_id="gro03",
            contributing_capability_refs=("int01", "int02", "mon02", "exe02"),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=_f10_combined_mode(tuple(evidence)),
            source_evidence=tuple(evidence),
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=("create_plan",) if decision.outcome == "recommend_campaign" else (),
            projection_as_of=now,
        )

    @classmethod
    def _campaign_audience_snapshot(
        cls,
        cur: Any,
        identity: ProductIdentity,
        campaign: dict[str, Any],
        *,
        now: datetime,
    ) -> AudienceSnapshotDTO:
        segment_id = campaign.get("segment_id")
        if segment_id is None:
            raise InvalidValue("campaign has no customer segment")
        cur.execute(
            "SELECT * FROM customer_segments WHERE tenant_id=%s AND id=%s AND store_id=%s",
            (identity.tenant_id, segment_id, campaign["store_id"]),
        )
        segment_row = cur.fetchone()
        if segment_row is None:
            raise GrowthNotFound("customer segment does not exist")
        segment = dict(segment_row)
        rule = dict(segment.get("rule") or {})
        try:
            min_visits = int(rule["min_visits"])
            frequency_cap = int(campaign["frequency_cap"])
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidValue("campaign or segment rule is invalid") from exc
        cur.execute(
            "SELECT customer_id::text AS customer_id FROM customer_segment_members "
            "WHERE tenant_id=%s AND segment_id=%s ORDER BY customer_id",
            (identity.tenant_id, segment_id),
        )
        member_ids = [str(row["customer_id"]) for row in cur.fetchall()]
        rows = cls._active_customer_rows(
            cur,
            identity,
            str(campaign["store_id"]),
            profile_ids=member_ids,
        )
        excluded = {
            "consent_missing_or_revoked": 0,
            "opted_out": 0,
            "minimum_visits_not_met": 0,
            "frequency_cap_reached": 0,
        }
        eligible: list[str] = []
        for row in rows:
            if not str(row.get("consent_ref") or ""):
                excluded["consent_missing_or_revoked"] += 1
            elif bool(row["opted_out"]):
                excluded["opted_out"] += 1
            elif int(row["visits"]) < min_visits:
                excluded["minimum_visits_not_met"] += 1
            elif int(row["sends_in_period"]) >= frequency_cap:
                excluded["frequency_cap_reached"] += 1
            else:
                eligible.append(str(row["profile_id"]))
        if not eligible:
            raise InvalidValue("campaign audience has no currently eligible subjects")

        segment_definition_version = canonical_payload_hash(
            {
                "segment_id": str(segment["id"]),
                "rule": rule,
                "created_at": segment["created_at"].isoformat(),
            }
        )
        consent_watermark = canonical_payload_hash(
            {
                "consents": [
                    {
                        "profile_id": str(row["profile_id"]),
                        "consent_ref": str(row.get("consent_ref") or ""),
                        "recorded_at": (
                            row["consent_recorded_at"].isoformat()
                            if row.get("consent_recorded_at") is not None
                            else None
                        ),
                    }
                    for row in rows
                ]
            }
        )
        opt_out_watermark = canonical_payload_hash(
            {
                "opt_outs": [
                    {
                        "profile_id": str(row["profile_id"]),
                        "opted_out": bool(row["opted_out"]),
                        "updated_at": row["updated_at"].isoformat(),
                    }
                    for row in rows
                ]
            }
        )
        frequency_watermark = canonical_payload_hash(
            {
                "frequency": [
                    {
                        "profile_id": str(row["profile_id"]),
                        "sends_in_period": int(row["sends_in_period"]),
                        "cap": frequency_cap,
                        "updated_at": row["updated_at"].isoformat(),
                    }
                    for row in rows
                ]
            }
        )
        snapshot_payload = {
            "segment_definition_version": segment_definition_version,
            "eligible_subject_refs": sorted(eligible),
            "excluded_counts_by_reason": excluded,
            "consent_watermark": consent_watermark,
            "opt_out_watermark": opt_out_watermark,
            "frequency_watermark": frequency_watermark,
            "generated_at": now.isoformat(),
        }
        return AudienceSnapshotDTO.model_validate(
            {
                **snapshot_payload,
                "immutable_hash": canonical_payload_hash(snapshot_payload),
            }
        )

    def create_campaign_plan(
        self,
        identity: ProductIdentity,
        *,
        opportunity_id: str,
        body: CampaignPlanBody,
    ) -> CampaignPlanDTO:
        self._require_role(identity, _WRITE_ROLES)
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise InvalidValue("campaign plan clock must be timezone-aware")
        request_payload = {
            "campaign_id": str(body.campaign_id),
            "expected_version": body.expected_version,
            "template_version": body.template_version,
            "message_body": body.message_body,
            "offer": body.offer.model_dump(mode="json"),
            "scheduled_at": body.scheduled_at.isoformat(),
            "expected_cost_krw": body.expected_cost_krw,
            "status": body.status,
        }
        request_hash = canonical_payload_hash(request_payload)
        scope = GucTenantScope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT * FROM campaign_plan_versions WHERE tenant_id=%s "
                        "AND idempotency_key=%s",
                        (identity.tenant_id, body.idempotency_key),
                    )
                    existing = cur.fetchone()
                    if existing is not None:
                        row = dict(existing)
                        self._store_access(cur, identity, str(row["store_id"]))
                        if row["request_hash"] != request_hash:
                            raise GrowthConflict("campaign plan idempotency key payload mismatch")
                        return _campaign_plan_item(row)

                    cur.execute(
                        "SELECT * FROM campaign_opportunities WHERE tenant_id=%s AND id=%s",
                        (identity.tenant_id, opportunity_id),
                    )
                    opportunity_row = cur.fetchone()
                    if opportunity_row is None:
                        raise GrowthNotFound("campaign opportunity does not exist")
                    opportunity = dict(opportunity_row)
                    store_id = str(opportunity["store_id"])
                    self._store_access(cur, identity, store_id)
                    if opportunity["outcome"] != "recommend_campaign":
                        raise InvalidValue(
                            "only a recommend_campaign opportunity can create a plan"
                        )

                    cur.execute(
                        "SELECT * FROM campaigns WHERE tenant_id=%s AND id=%s "
                        "AND store_id=%s FOR UPDATE",
                        (identity.tenant_id, str(body.campaign_id), store_id),
                    )
                    campaign_row = cur.fetchone()
                    if campaign_row is None:
                        raise GrowthNotFound("campaign does not exist")
                    campaign = dict(campaign_row)
                    if body.template_version != str(campaign.get("template_id") or ""):
                        raise InvalidValue(
                            "template_version must match the campaign draft template"
                        )
                    cur.execute(
                        "SELECT version FROM campaign_plan_versions WHERE tenant_id=%s "
                        "AND campaign_id=%s ORDER BY version DESC LIMIT 1",
                        (identity.tenant_id, str(body.campaign_id)),
                    )
                    latest = cur.fetchone()
                    current_version = int(latest["version"]) if latest is not None else 0
                    if body.expected_version != current_version:
                        raise GrowthConflict("campaign plan version conflict")

                    facts = dict(opportunity["facts"])
                    margin_rate = facts.get("direct_cost_margin_rate")
                    if (
                        margin_rate is None
                        or body.offer.margin_floor_rate < _F10_MARGIN_FLOOR
                        or float(margin_rate) < body.offer.margin_floor_rate
                    ):
                        raise InvalidValue("offer violates the frozen direct-cost margin floor")
                    inventory_total = facts.get("inventory_total_units")
                    if inventory_total is None or body.offer.inventory_cap > int(inventory_total):
                        raise InvalidValue("offer inventory cap exceeds fresh inventory facts")

                    audience = self._campaign_audience_snapshot(cur, identity, campaign, now=now)
                    preview_payload = {
                        "opportunity_id": opportunity_id,
                        "campaign_id": str(body.campaign_id),
                        "version": current_version + 1,
                        "audience_snapshot": audience.model_dump(mode="json"),
                        "template_version": body.template_version,
                        "template_approved": bool(campaign["template_approved"]),
                        "message_body": body.message_body,
                        "offer": body.offer.model_dump(mode="json"),
                        "scheduled_at": body.scheduled_at.isoformat(),
                        "expected_cost_krw": body.expected_cost_krw,
                        "status": body.status,
                    }
                    preview_hash = canonical_payload_hash(preview_payload)
                    cur.execute(
                        "INSERT INTO campaign_plan_versions("
                        "id,tenant_id,store_id,campaign_id,opportunity_id,version,"
                        "audience_snapshot,template_version,template_approved,message_body,"
                        "offer_facts,"
                        "scheduled_at,expected_cost_krw,preview_hash,request_hash,status,"
                        "idempotency_key,created_by) VALUES ("
                        "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                        "RETURNING *",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            store_id,
                            str(body.campaign_id),
                            opportunity_id,
                            current_version + 1,
                            Jsonb(audience.model_dump(mode="json")),
                            body.template_version,
                            bool(campaign["template_approved"]),
                            body.message_body,
                            Jsonb(body.offer.model_dump(mode="json")),
                            body.scheduled_at,
                            body.expected_cost_krw,
                            preview_hash,
                            request_hash,
                            body.status,
                            body.idempotency_key,
                            identity.actor_id,
                        ),
                    )
                    inserted_plan = cur.fetchone()
                    assert inserted_plan is not None
                    return _campaign_plan_item(dict(inserted_plan))
        except UniqueViolation as exc:
            raise GrowthConflict("campaign plan already exists") from exc

    def attest_manual_campaign_result(
        self,
        identity: ProductIdentity,
        *,
        campaign_id: str,
        body: ManualCampaignResultBody,
    ) -> ManualCampaignResultDTO:
        self._require_role(identity, _WRITE_ROLES)
        result_payload = {
            "campaign_id": campaign_id,
            "plan_version_id": str(body.plan_version_id),
            "performed_at": body.performed_at.isoformat(),
            "observation_start": body.observation_start.isoformat(),
            "observation_end": body.observation_end.isoformat(),
            "sends": body.sends,
            "deliveries": body.deliveries,
            "opt_outs": body.opt_outs,
            "complaints": body.complaints,
            "redemptions": body.redemptions,
            "observed_sales_krw": body.observed_sales_krw,
            "measurement_design": body.measurement_design,
            "evidence_refs": list(body.evidence_refs),
            "limitations": list(body.limitations),
        }
        result_hash = canonical_payload_hash(result_payload)
        scope = GucTenantScope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT * FROM manual_campaign_result_attestations "
                        "WHERE tenant_id=%s AND idempotency_key=%s",
                        (identity.tenant_id, body.idempotency_key),
                    )
                    existing = cur.fetchone()
                    if existing is not None:
                        row = dict(existing)
                        self._store_access(cur, identity, str(row["store_id"]))
                        if row["result_hash"] != result_hash:
                            raise GrowthConflict("manual result idempotency key payload mismatch")
                        return _manual_campaign_result_item(row)

                    cur.execute(
                        "SELECT * FROM campaigns WHERE tenant_id=%s AND id=%s",
                        (identity.tenant_id, campaign_id),
                    )
                    campaign_row = cur.fetchone()
                    if campaign_row is None:
                        raise GrowthNotFound("campaign does not exist")
                    campaign = dict(campaign_row)
                    store_id = str(campaign["store_id"])
                    self._store_access(cur, identity, store_id)
                    cur.execute(
                        "SELECT scheduled_at FROM campaign_plan_versions WHERE tenant_id=%s "
                        "AND id=%s AND store_id=%s AND campaign_id=%s",
                        (
                            identity.tenant_id,
                            str(body.plan_version_id),
                            store_id,
                            campaign_id,
                        ),
                    )
                    plan_row = cur.fetchone()
                    if plan_row is None:
                        raise GrowthNotFound("campaign plan version does not exist")
                    if body.performed_at < plan_row["scheduled_at"]:
                        raise InvalidValue("manual campaign result cannot precede the planned time")

                    attestation_id = str(uuid4())
                    cur.execute(
                        "INSERT INTO manual_campaign_result_attestations("
                        "id,tenant_id,store_id,campaign_id,plan_version_id,performed_at,"
                        "observation_start,observation_end,sends,deliveries,opt_outs,"
                        "complaints,redemptions,observed_sales_krw,measurement_design,"
                        "evidence_refs,limitations,result_hash,idempotency_key,created_by) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                        "%s,%s,%s) RETURNING *",
                        (
                            attestation_id,
                            identity.tenant_id,
                            store_id,
                            campaign_id,
                            str(body.plan_version_id),
                            body.performed_at,
                            body.observation_start,
                            body.observation_end,
                            body.sends,
                            body.deliveries,
                            body.opt_outs,
                            body.complaints,
                            body.redemptions,
                            body.observed_sales_krw,
                            body.measurement_design,
                            list(body.evidence_refs),
                            list(body.limitations),
                            result_hash,
                            body.idempotency_key,
                            identity.actor_id,
                        ),
                    )
                    inserted_attestation = cur.fetchone()
                    assert inserted_attestation is not None
                    cur.execute(
                        "INSERT INTO campaign_observations("
                        "id,tenant_id,store_id,campaign_id,attestation_id,plan_version_id,"
                        "observation_start,observation_end,sends,deliveries,opt_outs,"
                        "complaints,redemptions,observed_sales_krw,measurement_design,"
                        "evidence_refs,limitations) VALUES ("
                        "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            store_id,
                            campaign_id,
                            attestation_id,
                            str(body.plan_version_id),
                            body.observation_start,
                            body.observation_end,
                            body.sends,
                            body.deliveries,
                            body.opt_outs,
                            body.complaints,
                            body.redemptions,
                            body.observed_sales_krw,
                            body.measurement_design,
                            list(body.evidence_refs),
                            list(body.limitations),
                        ),
                    )
                    return _manual_campaign_result_item(dict(inserted_attestation))
        except UniqueViolation as exc:
            raise GrowthConflict("manual campaign result already exists") from exc

    def campaign_observations(
        self, identity: ProductIdentity, *, campaign_id: str
    ) -> CampaignObservationListDTO:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM campaigns WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, campaign_id),
                )
                campaign_row = cur.fetchone()
                if campaign_row is None:
                    raise GrowthNotFound("campaign does not exist")
                self._store_access(cur, identity, str(campaign_row["store_id"]))
                cur.execute(
                    "SELECT * FROM campaign_observations WHERE tenant_id=%s "
                    "AND campaign_id=%s ORDER BY observation_end,created_at,id",
                    (identity.tenant_id, campaign_id),
                )
                items = tuple(_campaign_observation_item(dict(row)) for row in cur.fetchall())
        return CampaignObservationListDTO(campaign_id=campaign_id, items=items)

    def create_location_brief(
        self, identity: ProductIdentity, *, store_id: str, facts: list[LocationFact]
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        brief = make_location_brief(identity.tenant_id, tuple(facts))
        payload = _location_brief_payload(brief, source_mode="supplied_facts")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "INSERT INTO locations("
                    "id, tenant_id, store_id, address, brief, source_ref, payload) "
                    "VALUES (%s,%s,%s,%s,%s,'supplied_facts',%s) RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        brief.address,
                        brief.limitation,
                        Jsonb(payload),
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _location_item(dict(row))

    def list_location_briefs(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM locations WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY created_at DESC, id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_location_item(dict(row)) for row in cur.fetchall()]

    def create_location_scenario(
        self,
        identity: ProductIdentity,
        *,
        location_id: str,
        conversion_rate: float,
        average_ticket_krw: int,
        open_days: int,
        variable_cost_rate: float,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM locations WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, location_id),
                )
                location_row = cur.fetchone()
                if location_row is None:
                    raise GrowthNotFound("location brief does not exist")
                location = dict(location_row)
                if location["store_id"] is None:
                    raise InvalidValue("location brief requires store scope")
                self._store_access(cur, identity, str(location["store_id"]))
                payload = location["payload"]
                payload = dict(payload) if isinstance(payload, dict) else {}
                try:
                    brief = LocationBrief(
                        identity.tenant_id,
                        str(location["address"]),
                        int(payload["competitor_count"]),
                        int(payload["footfall_per_day"]),
                        int(payload["households"]),
                        int(payload["avg_rent_krw"]),
                        int(payload["source_count"]),
                        str(payload["limitation"]),
                    )
                except (KeyError, TypeError, ValueError) as exc:
                    raise InvalidValue("location brief payload is invalid") from exc
                scenario = simulate_location_scenario(
                    identity.tenant_id,
                    brief,
                    conversion_rate=conversion_rate,
                    average_ticket_krw=average_ticket_krw,
                    open_days=open_days,
                    variable_cost_rate=variable_cost_rate,
                )
                cur.execute(
                    "INSERT INTO location_scenarios("
                    "id, tenant_id, store_id, location_id, payload) "
                    "VALUES (%s,%s,%s,%s,%s) RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        location["store_id"],
                        location_id,
                        Jsonb(_location_scenario_payload(scenario)),
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _location_scenario_item(dict(row))

    def list_location_scenarios(
        self, identity: ProductIdentity, *, store_id: str, location_id: str | None
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                if location_id is None:
                    cur.execute(
                        "SELECT * FROM location_scenarios WHERE tenant_id=%s AND store_id=%s "
                        "ORDER BY created_at DESC, id DESC LIMIT 100",
                        (identity.tenant_id, store_id),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM location_scenarios WHERE tenant_id=%s AND store_id=%s "
                        "AND location_id=%s ORDER BY created_at DESC, id DESC LIMIT 100",
                        (identity.tenant_id, store_id, location_id),
                    )
                return [_location_scenario_item(dict(row)) for row in cur.fetchall()]


def _review_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "source_review_id": row["source_row_id"],
        "platform": row["platform"],
        "rating": row["rating"],
        "text": row["body"],
        "metadata": row["metadata"],
        "captured_at": row["captured_at"],
        "external_effect": False,
    }


def _review_reply_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "review_id": str(row["review_id"]),
        "draft": row["draft"],
        "status": row["status"],
        "published_at": row["published_at"],
        "external_effect": False,
        "execution_performed": False,
    }


def _social_item(row: dict[str, Any]) -> dict[str, Any]:
    metadata = row["content_metadata"]
    metadata = dict(metadata) if isinstance(metadata, dict) else {}
    hashtags = metadata.get("hashtags", [])
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]) if row["store_id"] else None,
        "channel": row["channel"],
        "caption": row["body"],
        "hashtags": hashtags if isinstance(hashtags, list) else [],
        "suggested_hour": metadata.get("suggested_hour"),
        "status": row["status"],
        "scheduled_at": row["scheduled_at"],
        "published_at": row["published_at"],
        "external_effect": False,
        "execution_performed": False,
    }


def _customer_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "customer_ref": row["customer_ref"],
        "visits": row["visits"],
        "opted_out": row["opted_out"],
        "sends_in_period": row["sends_in_period"],
    }


def _segment_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "name": row["name"],
        "purpose": row["purpose"],
        "rule": row["rule"],
        "member_count": row["member_count"],
        "created_at": row["created_at"],
    }


def _campaign_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "segment_id": str(row["segment_id"]) if row["segment_id"] else None,
        "name": row["name"],
        "template_id": row["template_id"],
        "message": row["message"],
        "frequency_cap": row["frequency_cap"],
        "template_approved": row["template_approved"],
        "status": row["status"],
        "external_effect": False,
        "execution_performed": False,
    }


def _campaign_plan_item(row: dict[str, Any]) -> CampaignPlanDTO:
    return CampaignPlanDTO(
        id=str(row["id"]),
        campaign_id=str(row["campaign_id"]),
        opportunity_id=str(row["opportunity_id"]),
        store_id=str(row["store_id"]),
        version=int(row["version"]),
        audience_snapshot=AudienceSnapshotDTO.model_validate(row["audience_snapshot"]),
        template_version=str(row["template_version"]),
        template_approved=bool(row["template_approved"]),
        message_body=str(row["message_body"]),
        offer=CampaignOfferFactsDTO.model_validate(row["offer_facts"]),
        scheduled_at=row["scheduled_at"],
        expected_cost_krw=int(row["expected_cost_krw"]),
        preview_hash=str(row["preview_hash"]),
        status=row["status"],
        created_at=row["created_at"],
    )


def _manual_campaign_result_item(row: dict[str, Any]) -> ManualCampaignResultDTO:
    return ManualCampaignResultDTO(
        id=str(row["id"]),
        campaign_id=str(row["campaign_id"]),
        plan_version_id=str(row["plan_version_id"]),
        performed_at=row["performed_at"],
        observation_start=row["observation_start"],
        observation_end=row["observation_end"],
        sends=int(row["sends"]),
        deliveries=int(row["deliveries"]),
        opt_outs=int(row["opt_outs"]),
        complaints=int(row["complaints"]),
        redemptions=int(row["redemptions"]) if row["redemptions"] is not None else None,
        observed_sales_krw=int(row["observed_sales_krw"]),
        measurement_design=row["measurement_design"],
        evidence_refs=tuple(row["evidence_refs"]),
        limitations=tuple(row["limitations"]),
        created_by=str(row["created_by"]),
        created_at=row["created_at"],
    )


def _campaign_observation_item(row: dict[str, Any]) -> CampaignObservationDTO:
    return CampaignObservationDTO(
        id=str(row["id"]),
        campaign_id=str(row["campaign_id"]),
        plan_version_id=str(row["plan_version_id"]),
        attestation_id=str(row["attestation_id"]),
        observation_start=row["observation_start"],
        observation_end=row["observation_end"],
        sends=int(row["sends"]),
        deliveries=int(row["deliveries"]),
        opt_outs=int(row["opt_outs"]),
        complaints=int(row["complaints"]),
        redemptions=int(row["redemptions"]) if row["redemptions"] is not None else None,
        observed_sales_krw=int(row["observed_sales_krw"]),
        measurement_design=row["measurement_design"],
        evidence_refs=tuple(row["evidence_refs"]),
        limitations=tuple(row["limitations"]),
        created_at=row["created_at"],
    )


def _location_brief_payload(brief: LocationBrief, *, source_mode: str) -> dict[str, Any]:
    return {
        "competitor_count": brief.competitor_count,
        "footfall_per_day": brief.footfall_per_day,
        "households": brief.households,
        "avg_rent_krw": brief.avg_rent_krw,
        "source_count": brief.source_count,
        "limitation": brief.limitation,
        "source_mode": source_mode,
    }


def _location_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]) if row["store_id"] else None,
        "address": row["address"],
        "payload": row["payload"],
        "created_at": row["created_at"],
        "external_effect": False,
    }


def _location_scenario_payload(scenario: Any) -> dict[str, Any]:
    return {
        "address": scenario.address,
        "monthly_sales_krw": scenario.monthly_sales_krw,
        "monthly_rent_krw": scenario.monthly_rent_krw,
        "operating_margin_krw": scenario.operating_margin_krw,
        "assumptions": list(scenario.assumptions),
    }


def _location_scenario_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "location_id": str(row["location_id"]),
        "payload": row["payload"],
        "created_at": row["created_at"],
        "external_effect": False,
        "execution_performed": False,
    }


def create_growth_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresGrowthService | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/growth")

    def _identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "growth identity verification unavailable"
        )

    def _configured() -> PostgresGrowthService:
        if service is None:
            raise HTTPException(status_code=503, detail="growth_not_configured")
        return service

    def _translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied | CrossTenantAccess):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, GrowthNotFound):
            raise HTTPException(status_code=404, detail="growth_record_not_found") from exc
        if isinstance(exc, GrowthConflict):
            raise HTTPException(status_code=409, detail="record_conflict") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_growth_input") from exc
        raise exc

    @router.post("/reviews", status_code=201)
    def ingest_review(body: ReviewIngestBody, request: Request) -> dict[str, Any]:
        try:
            items = _configured().ingest_review_batch(_identity(request), reviews=body.reviews)
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "items": items}

    @router.get("/reviews")
    def list_reviews(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_reviews(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/reviews/{review_id}/draft-reply", status_code=201)
    def create_review_reply(
        review_id: UUID, body: BrandVoiceBody, request: Request
    ) -> dict[str, Any]:
        identity = _identity(request)
        try:
            item = _configured().create_review_reply(
                identity,
                review_id=str(review_id),
                voice=BrandVoice(identity.tenant_id, body.tone, body.signature),
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/review-replies")
    def list_review_replies(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_review_replies(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/social-posts/drafts", status_code=201)
    def create_social_draft(body: SocialDraftBody, request: Request) -> dict[str, Any]:
        identity = _identity(request)
        try:
            item = _configured().create_social_draft(
                identity,
                store_id=str(body.store_id),
                voice=BrandVoice(identity.tenant_id, body.tone, body.signature),
                subject=body.subject,
                hashtags=body.hashtags,
                suggested_hour=body.suggested_hour,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.post("/social-posts/{post_id}/schedule")
    def schedule_social_draft(
        post_id: UUID, body: SocialScheduleBody, request: Request
    ) -> dict[str, Any]:
        try:
            item = _configured().schedule_social_draft(
                _identity(request),
                post_id=str(post_id),
                account_id=body.account_id,
                consent_ref=body.consent_ref,
                scheduled_at=body.scheduled_at,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.get("/social-posts")
    def list_social_posts(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_social_posts(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.put("/customers")
    def save_customer(body: CustomerBody, request: Request) -> dict[str, Any]:
        try:
            item = _configured().save_customer(
                _identity(request),
                store_id=str(body.store_id),
                customer_ref=body.customer_ref,
                visits=body.visits,
                consent_id=str(body.consent_id) if body.consent_id else None,
                opted_out=body.opted_out,
                sends_in_period=body.sends_in_period,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/customer-segments", status_code=201)
    def create_customer_segment(body: CustomerSegmentBody, request: Request) -> dict[str, Any]:
        try:
            item = _configured().create_customer_segment(
                _identity(request),
                store_id=str(body.store_id),
                name=body.name,
                purpose=body.purpose,
                min_visits=body.min_visits,
                frequency_cap=body.frequency_cap,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/customer-segments")
    def list_customer_segments(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_customer_segments(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/campaigns", status_code=201)
    def create_campaign(body: CampaignBody, request: Request) -> dict[str, Any]:
        try:
            item = _configured().create_campaign(
                _identity(request),
                store_id=str(body.store_id),
                segment_id=str(body.segment_id),
                name=body.name,
                template_id=body.template_id,
                message=body.message,
                frequency_cap=body.frequency_cap,
                template_approved=body.template_approved,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/campaigns")
    def list_campaigns(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_campaigns(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/campaigns/{campaign_id}/dispatch-preview")
    def campaign_dispatch_preview(campaign_id: UUID, request: Request) -> dict[str, Any]:
        try:
            item = _configured().campaign_dispatch_preview(
                _identity(request), campaign_id=str(campaign_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", **item}

    @router.get(
        "/campaign-opportunities",
        response_model=CampaignOpportunityFeatureEnvelopeDTO,
    )
    def campaign_opportunity(
        request: Request,
        store_id: Annotated[UUID, Query()],
        business_date: Annotated[date, Query(alias="date")],
    ) -> CampaignOpportunityFeatureEnvelopeDTO:
        try:
            return _configured().campaign_opportunity(
                _identity(request),
                store_id=str(store_id),
                business_date=business_date,
            )
        except Exception as exc:
            _translate(exc)

    @router.post(
        "/campaign-opportunities/{opportunity_id}/plans",
        response_model=CampaignPlanDTO,
        status_code=201,
    )
    def create_campaign_plan(
        opportunity_id: UUID, body: CampaignPlanBody, request: Request
    ) -> CampaignPlanDTO:
        try:
            return _configured().create_campaign_plan(
                _identity(request),
                opportunity_id=str(opportunity_id),
                body=body,
            )
        except Exception as exc:
            _translate(exc)

    @router.post(
        "/campaigns/{campaign_id}/manual-result-attestations",
        response_model=ManualCampaignResultDTO,
        status_code=201,
    )
    def attest_manual_campaign_result(
        campaign_id: UUID, body: ManualCampaignResultBody, request: Request
    ) -> ManualCampaignResultDTO:
        try:
            return _configured().attest_manual_campaign_result(
                _identity(request),
                campaign_id=str(campaign_id),
                body=body,
            )
        except Exception as exc:
            _translate(exc)

    @router.get(
        "/campaigns/{campaign_id}/observations",
        response_model=CampaignObservationListDTO,
    )
    def campaign_observations(campaign_id: UUID, request: Request) -> CampaignObservationListDTO:
        try:
            return _configured().campaign_observations(
                _identity(request), campaign_id=str(campaign_id)
            )
        except Exception as exc:
            _translate(exc)

    @router.post("/location-briefs", status_code=201)
    def create_location_brief(body: LocationBriefBody, request: Request) -> dict[str, Any]:
        identity = _identity(request)
        try:
            item = _configured().create_location_brief(
                identity,
                store_id=str(body.store_id),
                facts=[
                    LocationFact(
                        identity.tenant_id,
                        fact.address,
                        fact.competitor_count,
                        fact.footfall_per_day,
                        fact.households,
                        fact.avg_rent_krw,
                        fact.source,
                    )
                    for fact in body.facts
                ],
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/location-briefs")
    def list_location_briefs(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_location_briefs(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/location-briefs/{location_id}/scenarios", status_code=201)
    def create_location_scenario(
        location_id: UUID, body: LocationScenarioBody, request: Request
    ) -> dict[str, Any]:
        try:
            item = _configured().create_location_scenario(
                _identity(request),
                location_id=str(location_id),
                conversion_rate=body.conversion_rate,
                average_ticket_krw=body.average_ticket_krw,
                open_days=body.open_days,
                variable_cost_rate=body.variable_cost_rate,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/location-scenarios")
    def list_location_scenarios(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        location_id: Annotated[UUID | None, Query(alias="locationId")] = None,
    ) -> dict[str, Any]:
        try:
            items = _configured().list_location_scenarios(
                _identity(request),
                store_id=str(store_id),
                location_id=str(location_id) if location_id else None,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    return router
