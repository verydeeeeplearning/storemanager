"""F06 official grant matching read model with explicit preparation boundaries."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any, Literal, NoReturn, cast
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.grant import Grant
from src.domain.entities.grant_dossier import (
    DossierArtifact,
    DossierCase,
    DossierDocumentCandidate,
    DossierQuestion,
    DossierState,
    SubmissionAttestation,
)
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.services.case_ownership import resolve_case_ownership
from src.domain.services.grant_match import (
    EligibilityRuleStatus,
    GrantEligibilityAssessment,
    GrantProfileFacts,
    days_to_deadline,
    explain_eligibility,
    parse_apply_end,
)
from src.domain.services.korea_time import KST
from src.domain.services.manager_case_decisions import manual_attestation_ref
from src.domain.services.manager_case_projection import FeatureCaseProjection
from src.domain.value_objects.grant_source import DRAFT_CONFIDENCE_THRESHOLD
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
from src.infrastructure.api.authz import active_membership_store_ids, is_tenant_wide
from src.infrastructure.api.feature_entitlements import (
    require_store_feature,
    store_feature_decision,
)
from src.infrastructure.api.manager_contracts import (
    FeatureEnvelopeDTO,
    FreshnessDTO,
    SourceEvidenceDTO,
)
from src.infrastructure.governance.consent import lock_consent_reference, lock_consent_subject
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.grants")
_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})

ConnFactory = Callable[[], Connection]
Clock = Callable[[], datetime]
MatchStatus = Literal["pass", "fail", "unknown"]


class GrantOpportunityNotFound(LookupError):
    pass


class GrantDossierNotFound(LookupError):
    pass


class GrantDossierConflict(RuntimeError):
    pass


class _GrantModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _aware(value: datetime | None, field: str) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise ValueError(f"{field} must include a timezone")
    return value


class GrantRuleDTO(_GrantModel):
    field: Literal["biz_type", "region", "annual_revenue_krw", "employee_count"]
    status: MatchStatus
    profile_fact_present: bool


class GrantMatchDTO(_GrantModel):
    opportunity_id: str
    external_id: str
    title: str
    eligibility_status: MatchStatus
    matched_rules: tuple[str, ...]
    failed_rules: tuple[str, ...]
    unknown_rules: tuple[str, ...]
    rules: tuple[GrantRuleDTO, ...]
    likelihood_label: Literal["candidate", "uncertain", "not_matched"]
    confidence: float = Field(ge=0, le=1)
    deadline: date | None
    days_to_deadline: int | None
    urgent: bool
    source: str
    source_url: str
    source_version: str = Field(pattern=r"^[0-9a-f]{64}$")
    observed_at: datetime | None
    stale_after: datetime | None
    is_stale: bool
    draft_allowed: bool
    draft_block_reasons: tuple[str, ...]
    source_refs: tuple[str, ...]

    @field_validator("observed_at", "stale_after")
    @classmethod
    def timestamps_are_aware(cls, value: datetime | None, info: Any) -> datetime | None:
        return _aware(value, info.field_name)


class GrantMatchReadModelDTO(_GrantModel):
    store_id: str
    status_filter: MatchStatus | None
    profile_watermark: str = Field(pattern=r"^[0-9a-f]{64}$")
    missing_profile_facts: tuple[str, ...]
    items: tuple[GrantMatchDTO, ...]
    excluded_expired_count: int = Field(ge=0)
    preparation_boundary: Literal["draft_only_no_external_submission"] = (
        "draft_only_no_external_submission"
    )
    forbidden_claims: tuple[str, ...]
    external_effect_count: Literal[0] = 0


class GrantMatchFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: GrantMatchReadModelDTO  # type: ignore[assignment]


class GrantOpportunityDTO(_GrantModel):
    opportunity_id: str
    external_id: str
    title: str
    source: str
    source_type: str | None
    trust_level: str | None
    source_url: str
    source_version: str = Field(pattern=r"^[0-9a-f]{64}$")
    apply_start: str | None
    apply_end: str | None
    deadline: date | None
    eligibility_facts: dict[str, str | None]
    confidence: float = Field(ge=0, le=1)
    observed_at: datetime | None
    stale_after: datetime | None
    is_stale: bool
    citations: tuple[str, ...]
    preparation_allowed: bool
    preparation_block_reasons: tuple[str, ...]
    submission_capability: Literal["USER_MANUAL_ONLY"] = "USER_MANUAL_ONLY"
    external_effect_count: Literal[0] = 0

    @field_validator("observed_at", "stale_after")
    @classmethod
    def opportunity_timestamps_are_aware(cls, value: datetime | None, info: Any) -> datetime | None:
        return _aware(value, info.field_name)


class GrantOpportunityFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: GrantOpportunityDTO  # type: ignore[assignment]


DossierFactField = Literal["biz_type", "region", "annual_revenue_krw", "employee_count"]


class ApprovedDocumentCandidateBody(_GrantModel):
    document_ref: str = Field(pattern=r"^document:approved:[A-Za-z0-9._:/-]+$", max_length=500)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class GrantDossierCreateBody(_GrantModel):
    store_id: UUID
    expected_source_version: str = Field(pattern=r"^[0-9a-f]{64}$")
    goal_ref: str = Field(pattern=r"^goal:[A-Za-z0-9._:/-]+$", max_length=300)
    consent_ref: str = Field(pattern=r"^consent:[0-9a-f-]+$", max_length=300)
    retention_until: datetime
    missing_fact_fields: tuple[DossierFactField, ...] = Field(default=(), max_length=4)
    document_candidates: tuple[ApprovedDocumentCandidateBody, ...] = Field(
        default=(), max_length=50
    )
    idempotency_key: str = Field(min_length=1, max_length=200)

    @field_validator("retention_until")
    @classmethod
    def retention_is_aware(cls, value: datetime) -> datetime:
        checked = _aware(value, "retention_until")
        assert checked is not None
        return checked


class SafeFactAnswerBody(_GrantModel):
    field: DossierFactField
    safe_fact_ref: str = Field(pattern=r"^safe-fact:[A-Za-z0-9._:/-]+$", max_length=500)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class GrantDossierAnswersBody(_GrantModel):
    expected_version: int = Field(ge=1)
    answers: tuple[SafeFactAnswerBody, ...] = Field(min_length=1, max_length=4)


class GrantDossierVersionBody(_GrantModel):
    expected_version: int = Field(ge=1)


class GrantDossierReviewBody(GrantDossierVersionBody):
    review_ref: str = Field(pattern=r"^review:[A-Za-z0-9._:/-]+$", max_length=500)
    reviewed_at: datetime

    @field_validator("reviewed_at")
    @classmethod
    def review_time_is_aware(cls, value: datetime) -> datetime:
        checked = _aware(value, "reviewed_at")
        assert checked is not None
        return checked


class GrantDossierManualSubmissionBody(GrantDossierVersionBody):
    submitted_at: datetime
    portal: str = Field(min_length=1, max_length=200)
    receipt_or_reference: str = Field(min_length=1, max_length=500)
    attachment_refs: tuple[str, ...] = Field(default=(), max_length=50)

    @field_validator("submitted_at")
    @classmethod
    def submission_time_is_aware(cls, value: datetime) -> datetime:
        checked = _aware(value, "submitted_at")
        assert checked is not None
        return checked

    @field_validator("attachment_refs")
    @classmethod
    def attachments_are_approved_refs(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(value)) != len(value) or any(
            not item.startswith("document:approved:") or len(item) > 500 for item in value
        ):
            raise ValueError("attachment_refs must be unique approved document refs")
        return value


class GrantDossierSupplementBody(GrantDossierVersionBody):
    request_ref: str = Field(pattern=r"^manual-supplement:[A-Za-z0-9._:/-]+$", max_length=500)
    missing_fact_fields: tuple[DossierFactField, ...] = Field(default=(), max_length=4)
    recorded_at: datetime

    @field_validator("recorded_at")
    @classmethod
    def supplement_time_is_aware(cls, value: datetime) -> datetime:
        checked = _aware(value, "recorded_at")
        assert checked is not None
        return checked


class DossierQuestionDTO(_GrantModel):
    field: DossierFactField
    reason_ref: str
    expected_schema_ref: str
    answer_ref: str | None
    answered: bool


class DossierDocumentDTO(_GrantModel):
    document_ref: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    purpose: Literal["grant_application_preparation"]
    consent_ref: str
    retention_until: datetime
    observed_at: datetime
    selected_at: datetime | None
    selected_by: str | None

    @field_validator("retention_until", "observed_at", "selected_at")
    @classmethod
    def document_times_are_aware(cls, value: datetime | None, info: Any) -> datetime | None:
        return _aware(value, info.field_name)


class DossierArtifactDTO(_GrantModel):
    version: int = Field(ge=1)
    content_ref: str
    schema_version: str
    field_evidence_map: dict[str, str]
    citations: tuple[str, ...]
    conflict_refs: tuple[str, ...]
    policy_snapshot_ref: str
    deep_agent_job_ref: str
    deep_agent_result_ref: str
    generated_at: datetime

    @field_validator("generated_at")
    @classmethod
    def artifact_time_is_aware(cls, value: datetime) -> datetime:
        checked = _aware(value, "generated_at")
        assert checked is not None
        return checked


class DossierManualAttestationDTO(_GrantModel):
    submitted_by: str
    submitted_at: datetime
    portal: str
    receipt_or_reference: str
    attachment_refs: tuple[str, ...]
    manual: Literal[True]
    provider_receipt_confirmed: Literal[False] = False

    @field_validator("submitted_at")
    @classmethod
    def attestation_time_is_aware(cls, value: datetime) -> datetime:
        checked = _aware(value, "submitted_at")
        assert checked is not None
        return checked


class DossierSupplementDTO(_GrantModel):
    request_ref: str
    requested_fields: tuple[DossierFactField, ...]
    recorded_by: str
    recorded_at: datetime

    @field_validator("recorded_at")
    @classmethod
    def supplement_record_time_is_aware(cls, value: datetime) -> datetime:
        checked = _aware(value, "recorded_at")
        assert checked is not None
        return checked


class DossierResultDTO(_GrantModel):
    result_ref: str
    outcome: Literal["awarded", "rejected", "withdrawn", "unknown"]
    source_basis: Literal["manual_attestation", "provider_receipt"]
    provider_receipt_ref: str | None
    recorded_by: str
    recorded_at: datetime

    @field_validator("recorded_at")
    @classmethod
    def result_time_is_aware(cls, value: datetime) -> datetime:
        checked = _aware(value, "recorded_at")
        assert checked is not None
        return checked


class GrantDossierDTO(_GrantModel):
    case_id: str
    store_id: str
    opportunity_id: str
    source_ref: str
    source_version: str = Field(pattern=r"^[0-9a-f]{64}$")
    current_source_version: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    source_changed: bool
    goal_ref: str
    purpose: Literal["grant_application_preparation"]
    consent_ref: str
    retention_until: datetime
    retention_expired: bool
    deadline: datetime
    deadline_passed: bool
    state: DossierState
    questions: tuple[DossierQuestionDTO, ...]
    document_candidates: tuple[DossierDocumentDTO, ...]
    deep_agent_job_ref: str | None
    deep_agent_job_status: str | None
    artifacts: tuple[DossierArtifactDTO, ...]
    manual_submission: DossierManualAttestationDTO | None
    supplements: tuple[DossierSupplementDTO, ...]
    result: DossierResultDTO | None
    version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime
    submission_capability: Literal["USER_MANUAL_ONLY"] = "USER_MANUAL_ONLY"
    external_effect_count: Literal[0] = 0

    @field_validator("retention_until", "deadline", "created_at", "updated_at")
    @classmethod
    def dossier_times_are_aware(cls, value: datetime, info: Any) -> datetime:
        checked = _aware(value, info.field_name)
        assert checked is not None
        return checked


class GrantDossierFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: GrantDossierDTO  # type: ignore[assignment]


def _grant_dossier_case_projection(
    identity: ProductIdentity,
    dossier: GrantDossierDTO,
) -> FeatureCaseProjection:
    ownership = resolve_case_ownership(identity.role, actor_id=identity.actor_id)
    unanswered = any(not question.answered for question in dossier.questions)
    return FeatureCaseProjection(
        tenant_id=identity.tenant_id,
        store_id=dossier.store_id,
        feature_id="F06",
        primary_capability_id="mon03",
        source_type="grant_dossier",
        source_ref=f"grant-dossier:{dossier.case_id}",
        goal_ref=dossier.goal_ref,
        title="지원사업 신청 자료 준비",
        kind=ManagerCaseKind.TASK,
        severity=CaseSeverity.ATTENTION,
        user_attention=UserAttention.DECISION,
        owner_kind=ownership.kind,
        owner_ref=ownership.ref,
        observed_at=dossier.created_at,
        stale_after=max(dossier.deadline, dossier.created_at + timedelta(hours=1)),
        source_watermark=f"grant-dossier-v{dossier.version}:{dossier.source_version}",
        confidence=1.0,
        confidence_basis="version_frozen_official_source_and_ref_only_dossier",
        data_source_mode=DataSourceMode.LIVE,
        effect_capability=EffectCapability.PROPOSAL_ONLY,
        canonical_refs=(
            f"grant-dossier:{dossier.case_id}",
            f"grant-opportunity:{dossier.opportunity_id}:{dossier.source_version}",
        ),
        evidence_refs=tuple(
            dict.fromkeys(
                (dossier.source_ref,)
                + tuple(
                    document.document_ref
                    for document in dossier.document_candidates
                    if document.selected_at is not None
                )
            )
        ),
        due_at=dossier.deadline,
        next_check_at=dossier.deadline,
        next_action_kind=(NextActionKind.PROVIDE_FACTS if unanswered else NextActionKind.REVIEW),
        next_action_label=("필요 사실 제공" if unanswered else "신청 자료 검토"),
    )


def _hash(payload: object) -> str:
    raw = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _text(value: object, field: str, *, limit: int = 2_000) -> str:
    text = str(value or "").strip()
    if not text or len(text) > limit:
        raise InvalidValue(f"{field} is invalid")
    return text


#: 신청 기간 문자열의 길이 상한.
#:
#: 🔴 이 값이 **8** 이었다. 실 공고의 `2026-08-28`(10글자)은 `InvalidValue` 가 되고,
#:    그것은 422 다 — **공고 하나가 목록 전체를 죽인다.** 같은 파일의 다른 경로는
#:    이미 `limit=50` 으로 읽고 있었다(같은 값을 두 곳이 다르게 재는 상태였다).
_APPLY_DATE_LIMIT = 50


def _optional_text(value: object, *, limit: int = 500) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) > limit:
        raise InvalidValue("grant source field exceeds the allowed length")
    return text


def _source_url(value: object) -> str:
    url = _text(value, "source_url")
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise InvalidValue("source_url must be an absolute HTTP(S) URL")
    if parsed.username or parsed.password:
        raise InvalidValue("source_url credentials are prohibited")
    return url


def _confidence(value: object) -> float:
    try:
        result = float(str(value))
    except (TypeError, ValueError):
        return 0.0
    return result if 0 <= result <= 1 else 0.0


def _deadline(value: object) -> date | None:
    """공고 마감일. **모르는 형식이면 `None`** — 공고 하나가 목록을 죽이지 않는다.

    🔴 예전에는 `len(text) != 8 or not text.isdigit()` 로 `YYYYMMDD` 만 받았다. 실
       공고는 `2026-08-28` 처럼 하이픈을 쓰므로(수집 쪽이 2026-08-16 에 실측) 그 공고는
       **조용히 마감일 없는 공고**가 됐다 — 마감 임박 알림에서 빠지고, 아무도 모른다.
       정본은 도메인의 `parse_apply_end` 하나다(PLAN_54 C9 Phase 1).
    """
    return parse_apply_end(_optional_text(value, limit=_APPLY_DATE_LIMIT))


def _source_mode(row: dict[str, Any]) -> DataSourceMode:
    source = str(row.get("source") or "").strip().lower()
    if source in {"fixture", "mock", "sample"}:
        raise InvalidValue("fixture grant sources are prohibited")
    return DataSourceMode.LIVE


def _freshness(
    row: dict[str, Any], *, now: datetime
) -> tuple[datetime | None, datetime | None, bool, tuple[str, ...]]:
    missing: list[str] = []
    observed = row.get("extracted_at")
    ttl = row.get("ttl_days")
    if not isinstance(observed, datetime) or observed.tzinfo is None:
        observed = None
        missing.append("extracted_at")
    if not isinstance(ttl, int) or isinstance(ttl, bool) or ttl < 0:
        ttl = None
        missing.append("ttl_days")
    stale_after = (
        observed + timedelta(days=ttl) if observed is not None and ttl is not None else None
    )
    return observed, stale_after, stale_after is None or now > stale_after, tuple(missing)


def _version(row: dict[str, Any]) -> str:
    return _hash(
        {
            key: row.get(key)
            for key in (
                "external_id",
                "title",
                "source",
                "source_url",
                "source_type",
                "trust_level",
                "biz_type",
                "region",
                "apply_start",
                "apply_end",
                "confidence",
                "ttl_days",
                "extracted_at",
            )
        }
    )


def _consent_id(consent_ref: str) -> str:
    prefix = "consent:"
    if not consent_ref.startswith(prefix):
        raise InvalidValue("consent_ref must identify a consent record")
    try:
        value = str(UUID(consent_ref.removeprefix(prefix)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise InvalidValue("consent_ref must identify a consent record") from exc
    if f"{prefix}{value}" != consent_ref:
        raise InvalidValue("consent_ref must be canonical")
    return value


def _deadline_at(value: date) -> datetime:
    """마감일의 **마지막 순간**. 한국의 하루는 KST 자정에 끝난다.

    🔴 여기가 `tzinfo=UTC` 였다. 그러면 한국 8/22 의 마감이 `8/22 23:59:59Z`
       (= **KST 8/23 08:59:59**)가 되어 실제보다 **9시간 늦다**.
       `DossierCase.create` 가 `deadline <= now` 를 거부하므로, 그 9시간이
       이미 닫힌 공고의 준비실을 열어 주는 창이 됐다.
    """

    return datetime.combine(value, time.max, tzinfo=KST)


def _question(field: DossierFactField) -> DossierQuestion:
    return DossierQuestion(
        field=field,
        reason=f"reason:grant-eligibility:{field}",
        expected_schema_ref=f"safe-fact-schema:{field}.v1",
    )


def _grant(row: dict[str, Any]) -> Grant:
    biz_type = _optional_text(row.get("biz_type"))
    region = _optional_text(row.get("region"))
    return Grant(
        external_id=_text(row.get("external_id"), "external_id", limit=500),
        title=_text(row.get("title"), "title", limit=1_000),
        eligible_biz_types=(biz_type,) if biz_type else (),
        eligible_regions=(region,) if region else (),
        max_revenue_krw=None,
        apply_end=_optional_text(row.get("apply_end"), limit=_APPLY_DATE_LIMIT),
        source_url=_source_url(row.get("source_url")),
        confidence=_confidence(row.get("confidence")),
    )


def _preparation_block_reasons(
    grant: Grant,
    *,
    assessment: GrantEligibilityAssessment,
    deadline: date | None,
    stale: bool,
    freshness_missing: tuple[str, ...],
    expired: bool,
) -> tuple[str, ...]:
    """서류 준비를 막는 사유 — **목록과 상세가 같은 함수로** 센다.

    🔴 **한쪽이 자격을 세지 않고 있었다** (라이브 실측 2026-08-27). 목록(`matches`)은
       `explain_eligibility` 를 돌려 *"조건에 맞지 않음"* 을 냈는데, 상세(`opportunity`)는
       매장을 받지 않아 신선도·마감·신뢰도만 보고 `preparation_allowed=True` 를 냈다.
       그래서 대구 매장으로 부산 공고를 열면 목록은 *"아직 만들 수 없습니다"*, 상세는
       *"만들 수 있습니다"* + 활성화된 준비 시작 버튼이었다.

    ⚠️ 그 버튼은 눌러도 100% 실패한다 — 실제 생성 경로(`create_dossier`)는 자격을 보고
       `InvalidValue` 를 던진다. 즉 없던 것은 권한이 아니라 **일관성**이었고, 점주에게는
       "되는 줄 알았는데 안 되는" 형태로만 보였다([[ui-capability-vs-backend-authority]]).

    🔒 그래서 사유 목록을 두 벌로 들지 않는다. 두 표면이 같은 답을 하는지는
       `test_grant_opportunity_detail_agrees_with_the_match_list` 가 **맞대어** 확인한다 —
       사유 이름을 테스트에 다시 적으면 그것은 검사가 아니라 정의가 된다.
    """
    reasons: list[str] = []
    if assessment.status != "pass":
        reasons.append(f"eligibility_{assessment.status}")
    if deadline is None:
        reasons.append("deadline_missing_or_invalid")
    if stale:
        reasons.append("source_stale_or_unversioned")
    if grant.confidence < DRAFT_CONFIDENCE_THRESHOLD:
        reasons.append("confidence_below_draft_threshold")
    if expired:
        reasons.append("deadline_passed")
    reasons.extend(f"missing_{field}" for field in freshness_missing)
    # 🔒 중복 제거는 하되 **순서는 유지**한다 — 화면이 첫 사유를 대표로 쓸 수 있다.
    return tuple(dict.fromkeys(reasons))


class PostgresGrantService:
    """F06 admission requires current paid access after membership authorization.

    Matching and new preparation (create, answers, document selection, supplements,
    product-identity job linking) are paid work. Existing dossier/artifact reads,
    cancellation, user review and manual submission/result records remain available
    under their original authority and retention rules. Worker completion is separate
    from this product admission policy; it must not discard an already produced result.
    """

    def __init__(self, conn_factory: ConnFactory, *, clock: Clock | None = None) -> None:
        self._connect = conn_factory
        self._clock = clock or (lambda: datetime.now(KST))
        self._case_projector = PostgresFeatureCaseProjector(conn_factory)

    def _clock_now(self) -> datetime:
        """지금 — **한국 시간대로 정규화해서**.

        🔒 이 서비스의 `now.date()` 는 공고 마감일과 직접 비교된다. 정규화를
           여기 한 곳에서 하지 않으면 호출자마다 기억해야 하는 규약이 되고,
           그런 규약은 지켜지지 않는다(`operations.py` 가 같은 방어를 한다).
        """

        current = self._clock()
        if current.tzinfo is None or current.utcoffset() is None:
            raise InvalidValue("grant clock must be timezone-aware")
        return current.astimezone(KST)

    @staticmethod
    def _require_membership(
        cur: Any, identity: ProductIdentity, *, store_id: str | None = None
    ) -> None:
        if identity.role not in _READ_ROLES:
            raise PermissionDenied("grant reads are restricted to operations roles")
        if store_id is not None and identity.store_id is not None and identity.store_id != store_id:
            raise PermissionDenied("store is outside the verified identity scope")
        # 기존 의미 보존: grants 표면은 stores 실재 확인 없이 멤버십 스코프만 판정한다.
        member_store_ids = active_membership_store_ids(cur, identity)
        if (
            store_id is not None
            and not is_tenant_wide(identity)
            and store_id not in member_store_ids
        ):
            raise PermissionDenied("store is outside the active membership scope")

    @staticmethod
    def _source_evidence(
        rows: list[dict[str, Any]], *, now: datetime
    ) -> tuple[SourceEvidenceDTO, ...]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            _source_mode(row)
            groups.setdefault(str(row.get("source") or "official"), []).append(row)
        evidence: list[SourceEvidenceDTO] = []
        for source in sorted(groups):
            valid: list[tuple[dict[str, Any], datetime, datetime]] = []
            for row in groups[source]:
                observed, stale_after, _, _ = _freshness(row, now=now)
                if observed is not None and stale_after is not None:
                    valid.append((row, observed, stale_after))
            if not valid:
                continue
            row, observed, stale_after = max(valid, key=lambda item: item[1])
            watermark = f"grants_catalog:{row['id']}:{_version(row)}"
            evidence.append(
                SourceEvidenceDTO(
                    source_ref=f"grants_catalog:{source}",
                    source_mode=DataSourceMode.LIVE,
                    observed_at=observed,
                    watermark=watermark,
                    freshness=FreshnessDTO(
                        source_mode=DataSourceMode.LIVE,
                        observed_at=observed,
                        watermark=watermark,
                        stale_after=stale_after,
                        is_stale=now > stale_after,
                        completeness_ratio=len(valid) / len(groups[source]),
                        missing_fields=(
                            () if len(valid) == len(groups[source]) else ("catalog_freshness",)
                        ),
                    ),
                )
            )
        return tuple(evidence)

    @staticmethod
    def _profile(row: dict[str, Any]) -> GrantProfileFacts:
        revenue = row.get("annual_revenue_krw")
        employees = row.get("employee_count")
        return GrantProfileFacts(
            biz_type=_optional_text(row.get("biz_type")),
            region=_optional_text(row.get("region")),
            annual_revenue_krw=(
                revenue if isinstance(revenue, int) and not isinstance(revenue, bool) else None
            ),
            employee_count=(
                employees
                if isinstance(employees, int) and not isinstance(employees, bool)
                else None
            ),
        )

    @staticmethod
    def _catalog_rows(cur: Any, tenant_id: str) -> list[dict[str, Any]]:
        cur.execute(
            "SELECT id::text, tenant_id::text, external_id, title, source, source_url, "
            "source_type, trust_level, injection_policy, confidence, ttl_days, "
            "extracted_at, biz_type, region, apply_start, apply_end, deadline "
            "FROM grants_catalog WHERE tenant_id IS NULL OR tenant_id=%s "
            "ORDER BY apply_end NULLS LAST, external_id, id",
            (tenant_id,),
        )
        return [dict(row) for row in cur.fetchall()]

    @staticmethod
    def _catalog_row(cur: Any, tenant_id: str, opportunity_id: str) -> dict[str, Any] | None:
        cur.execute(
            "SELECT id::text, tenant_id::text, external_id, title, source, "
            "source_url, source_type, trust_level, injection_policy, confidence, "
            "ttl_days, extracted_at, biz_type, region, apply_start, apply_end, deadline "
            "FROM grants_catalog WHERE (tenant_id IS NULL OR tenant_id=%s) "
            "AND (id::text=%s OR external_id=%s) ORDER BY tenant_id NULLS LAST LIMIT 1",
            (tenant_id, opportunity_id, opportunity_id),
        )
        row = cur.fetchone()
        return None if row is None else dict(row)

    @staticmethod
    def _require_write(identity: ProductIdentity) -> None:
        if identity.role not in _WRITE_ROLES:
            raise PermissionDenied("grant dossier changes require an operations manager")

    @staticmethod
    def _scope(identity: ProductIdentity) -> GucTenantScope:
        return GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)

    def _case_row(
        self,
        cur: Any,
        identity: ProductIdentity,
        case_id: str,
        *,
        for_update: bool = False,
    ) -> dict[str, Any]:
        cur.execute(
            "SELECT *,case_id::text,tenant_id::text,store_id::text,"
            "opportunity_id::text,consent_record_id::text,deep_agent_job_id::text "
            "FROM grant_dossier_cases WHERE tenant_id=%s AND case_id=%s"
            + (" FOR UPDATE" if for_update else ""),
            (identity.tenant_id, case_id),
        )
        row = cur.fetchone()
        if row is None:
            raise GrantDossierNotFound(case_id)
        result = dict(row)
        self._require_membership(cur, identity, store_id=str(result["store_id"]))
        return result

    @staticmethod
    def _entity(cur: Any, row: dict[str, Any]) -> DossierCase:
        tenant_id = str(row["tenant_id"])
        case_id = str(row["case_id"])
        cur.execute(
            "SELECT q.field_name,q.reason_ref,q.expected_schema_ref,a.safe_fact_ref "
            "FROM grant_dossier_questions q LEFT JOIN grant_dossier_answers a "
            "ON a.tenant_id=q.tenant_id AND a.case_id=q.case_id "
            "AND a.field_name=q.field_name WHERE q.tenant_id=%s AND q.case_id=%s "
            "ORDER BY q.created_at,q.field_name",
            (tenant_id, case_id),
        )
        question_rows = [dict(item) for item in cur.fetchall()]
        questions = tuple(
            DossierQuestion(
                field=str(item["field_name"]),
                reason=str(item["reason_ref"]),
                expected_schema_ref=str(item["expected_schema_ref"]),
                answer_ref=(None if item["safe_fact_ref"] is None else str(item["safe_fact_ref"])),
            )
            for item in question_rows
        )
        safe_fact_refs = tuple(
            (str(item["field_name"]), str(item["safe_fact_ref"]))
            for item in question_rows
            if item["safe_fact_ref"] is not None
        )
        missing = tuple(
            str(item["field_name"]) for item in question_rows if item["safe_fact_ref"] is None
        )
        cur.execute(
            "SELECT d.document_ref,d.purpose,d.observed_at,s.selected_at,s.selected_by "
            "FROM grant_dossier_document_candidates d "
            "LEFT JOIN grant_dossier_document_selections s "
            "ON s.tenant_id=d.tenant_id AND s.case_id=d.case_id "
            "AND s.document_ref=d.document_ref "
            "WHERE d.tenant_id=%s AND d.case_id=%s ORDER BY d.document_ref",
            (tenant_id, case_id),
        )
        documents = tuple(
            DossierDocumentCandidate(
                document_ref=str(item["document_ref"]),
                purpose=str(item["purpose"]),
                observed_at=item["observed_at"],
                selected_at=item["selected_at"],
                selected_by=(None if item["selected_by"] is None else str(item["selected_by"])),
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT artifact_version,content_ref,schema_version,field_evidence_map,"
            "citations,conflict_refs,policy_snapshot_ref FROM grant_dossier_artifacts "
            "WHERE tenant_id=%s AND case_id=%s ORDER BY artifact_version",
            (tenant_id, case_id),
        )
        artifacts = tuple(
            DossierArtifact(
                version=int(item["artifact_version"]),
                content_ref=str(item["content_ref"]),
                schema_version=str(item["schema_version"]),
                field_evidence_map=tuple(
                    sorted(
                        (str(key), str(value))
                        for key, value in dict(item["field_evidence_map"]).items()
                    )
                ),
                citations=tuple(str(value) for value in item["citations"]),
                unresolved_conflicts=tuple(str(value) for value in item["conflict_refs"]),
                policy_snapshot_ref=str(item["policy_snapshot_ref"]),
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT submitted_by,submitted_at,portal,receipt_or_reference,attachment_refs "
            "FROM grant_dossier_manual_attestations WHERE tenant_id=%s AND case_id=%s",
            (tenant_id, case_id),
        )
        attestation_row = cur.fetchone()
        attestation = (
            None
            if attestation_row is None
            else SubmissionAttestation(
                submitted_by=str(attestation_row["submitted_by"]),
                submitted_at=attestation_row["submitted_at"],
                portal=str(attestation_row["portal"]),
                receipt_or_reference=str(attestation_row["receipt_or_reference"]),
                attachment_refs=tuple(str(value) for value in attestation_row["attachment_refs"]),
                manual=True,
            )
        )
        cur.execute(
            "SELECT request_ref FROM grant_dossier_supplements "
            "WHERE tenant_id=%s AND case_id=%s ORDER BY recorded_at,request_ref",
            (tenant_id, case_id),
        )
        supplements = tuple(str(item["request_ref"]) for item in cur.fetchall())
        job_id = row.get("deep_agent_job_id")
        return DossierCase(
            case_id=case_id,
            tenant_id=tenant_id,
            store_id=str(row["store_id"]),
            opportunity_id=str(row["opportunity_id"]),
            opportunity_version=str(row["opportunity_version"]),
            deadline=row["deadline"],
            state=DossierState(str(row["state"])),
            missing_facts=missing,
            questions=questions,
            document_candidates=documents,
            safe_fact_refs=safe_fact_refs,
            deep_agent_job_ref=(None if job_id is None else f"deep-agent-job:{job_id}"),
            artifacts=artifacts,
            submission_attestation=attestation,
            supplement_refs=supplements,
            version=int(row["version"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _save_case(
        cur: Any,
        row: dict[str, Any],
        case: DossierCase,
        *,
        expected_version: int,
    ) -> None:
        if int(row["version"]) != expected_version or case.version != expected_version + 1:
            raise GrantDossierConflict("dossier version changed")
        job_id = (
            None
            if case.deep_agent_job_ref is None
            else case.deep_agent_job_ref.removeprefix("deep-agent-job:")
        )
        cur.execute(
            "UPDATE grant_dossier_cases SET state=%s,deep_agent_job_id=%s,"
            "version=version+1,updated_at=%s WHERE tenant_id=%s AND case_id=%s "
            "AND version=%s RETURNING version",
            (
                case.state.value,
                job_id,
                case.updated_at,
                row["tenant_id"],
                row["case_id"],
                expected_version,
            ),
        )
        if cur.fetchone() is None:
            raise GrantDossierConflict("dossier version changed")

    def _require_current_source(
        self, cur: Any, row: dict[str, Any], *, now: datetime
    ) -> dict[str, Any]:
        self._require_active_consent(cur, row)
        source = self._catalog_row(cur, str(row["tenant_id"]), str(row["opportunity_id"]))
        if source is None or _version(source) != str(row["opportunity_version"]):
            raise GrantDossierConflict("grant source version changed")
        if row["retention_until"] <= now:
            raise GrantDossierConflict("dossier retention expired")
        if row["deadline"] < now:
            raise GrantDossierConflict("grant deadline passed")
        return source

    @staticmethod
    def _require_active_consent(cur: Any, row: dict[str, Any]) -> None:
        lock_consent_reference(cur, str(row["tenant_id"]), str(row["consent_record_id"]))
        cur.execute(
            "SELECT 1 FROM current_consent_records WHERE tenant_id=%s AND id=%s "
            "AND purpose=%s AND channel='product' AND status='granted' FOR SHARE",
            (
                row["tenant_id"],
                row["consent_record_id"],
                row["purpose"],
            ),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("dossier purpose consent is no longer active")

    def matches(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        status: MatchStatus | None,
    ) -> GrantMatchFeatureEnvelopeDTO:
        now = self._clock_now()
        if now.tzinfo is None or now.utcoffset() is None:
            raise InvalidValue("grant projection clock must be timezone-aware")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_membership(cur, identity, store_id=store_id)
                require_store_feature(cur, identity, store_id, feature="F06")
                cur.execute(
                    "SELECT id::text, biz_type, region, annual_revenue_krw, employee_count "
                    "FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, store_id),
                )
                store = cur.fetchone()
                if store is None:
                    raise PermissionDenied("store is outside the tenant scope")
                rows = self._catalog_rows(cur, identity.tenant_id)

        profile = self._profile(dict(store))
        profile_watermark = _hash(
            {
                "store_id": store_id,
                "biz_type": profile.biz_type,
                "region": profile.region,
                "annual_revenue_krw": profile.annual_revenue_krw,
                "employee_count": profile.employee_count,
            }
        )
        missing_profile = tuple(
            field
            for field in (
                "biz_type",
                "region",
                "annual_revenue_krw",
                "employee_count",
            )
            if getattr(profile, field) is None
        )
        items: list[GrantMatchDTO] = []
        expired = 0
        today = now.date()
        for row in rows:
            # 반환값은 항상 LIVE라 쓰지 않는다 — 이 호출의 의미는 fixture/mock/sample
            # 소스를 거부하는 가드다(진단 #21: 뒤따르던 LIVE 재검사 분기는 도달 불가라
            # 삭제했으나, 가드인 이 호출은 남긴다). 다른 호출부 627·1083과 같은 형태다.
            _source_mode(row)
            grant = _grant(row)
            deadline = _deadline(grant.apply_end)
            remaining = days_to_deadline(grant.apply_end, today=today) if deadline else None
            if remaining is not None and remaining < 0:
                expired += 1
                continue
            assessment = explain_eligibility(profile, grant)
            if status is not None and assessment.status != status:
                continue
            observed, stale_after, stale, freshness_missing = _freshness(row, now=now)
            # 🔒 상세와 **같은 함수**다. 사유 목록이 두 벌이면 한쪽만 고쳐지는 날이 오고,
            #    그때 점주는 목록과 상세에서 반대 안내를 받는다(실제로 그랬다).
            # ⚠️ `expired=False` — 마감이 지난 공고는 위에서 이미 `continue` 로 빠졌다.
            #    여기서 다시 세면 목록에 절대 오지 않는 사유가 계약에 실린다.
            draft_reasons = _preparation_block_reasons(
                grant,
                assessment=assessment,
                deadline=deadline,
                stale=stale,
                freshness_missing=freshness_missing,
                expired=False,
            )
            by_status: dict[EligibilityRuleStatus, tuple[str, ...]] = {
                "pass": tuple(rule.field for rule in assessment.rules if rule.status == "pass"),
                "fail": tuple(rule.field for rule in assessment.rules if rule.status == "fail"),
                "unknown": tuple(
                    rule.field for rule in assessment.rules if rule.status == "unknown"
                ),
            }
            items.append(
                GrantMatchDTO(
                    opportunity_id=str(row["id"]),
                    external_id=grant.external_id,
                    title=grant.title,
                    eligibility_status=assessment.status,
                    matched_rules=by_status["pass"],
                    failed_rules=by_status["fail"],
                    unknown_rules=by_status["unknown"],
                    rules=tuple(
                        GrantRuleDTO(
                            field=rule.field,  # type: ignore[arg-type]
                            status=rule.status,
                            profile_fact_present=rule.source_value != "missing",
                        )
                        for rule in assessment.rules
                    ),
                    likelihood_label=(
                        "candidate"
                        if assessment.status == "pass"
                        else "uncertain"
                        if assessment.status == "unknown"
                        else "not_matched"
                    ),
                    confidence=grant.confidence,
                    deadline=deadline,
                    days_to_deadline=remaining,
                    urgent=remaining is not None and 0 <= remaining <= 7,
                    source=_text(row.get("source"), "source", limit=200),
                    source_url=grant.source_url,
                    source_version=_version(row),
                    observed_at=observed,
                    stale_after=stale_after,
                    is_stale=stale,
                    draft_allowed=not draft_reasons,
                    draft_block_reasons=draft_reasons,
                    source_refs=(grant.source_url,),
                )
            )
        items.sort(
            key=lambda item: (
                item.days_to_deadline is None,
                item.days_to_deadline if item.days_to_deadline is not None else 10**9,
                item.external_id,
            )
        )
        return GrantMatchFeatureEnvelopeDTO(
            data=GrantMatchReadModelDTO(
                store_id=store_id,
                status_filter=status,
                profile_watermark=profile_watermark,
                missing_profile_facts=missing_profile,
                items=tuple(items),
                excluded_expired_count=expired,
                forbidden_claims=(
                    "eligibility_confirmed",
                    "application_submitted",
                    "grant_awarded",
                ),
            ),
            primary_capability_id="mon03",
            contributing_capability_refs=(),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.LIVE,
            source_evidence=self._source_evidence(rows, now=now),
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=(),
            projection_as_of=now,
        )

    def opportunity(
        self, identity: ProductIdentity, *, opportunity_id: str, store_id: str
    ) -> GrantOpportunityFeatureEnvelopeDTO:
        """공고 상세 — **매장 자격까지 판정한다.**

        🔴 `store_id` 가 없던 것이 이 표면의 결함이었다(2026-08-27). 매장을 모르면
           자격을 볼 수 없고, 그래서 조치 버튼이 붙어 있는 화면이 *"만들 수 있습니다"* 만
           말했다. 인자를 **선택으로 두지 않는다** — 안 넘기면 그 순간 옛 동작(자격 무시)이
           기본값으로 되살아난다([[hard-fail-default-needs-a-supplier]]).
        """
        now = self._clock_now()
        if now.tzinfo is None or now.utcoffset() is None:
            raise InvalidValue("grant projection clock must be timezone-aware")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # 🔒 매장을 **받기만 하고 검사하지 않으면** 요청이 곧 조회 범위가 된다.
                self._require_membership(cur, identity, store_id=store_id)
                require_store_feature(cur, identity, store_id, feature="F06")
                cur.execute(
                    "SELECT id::text, biz_type, region, annual_revenue_krw, employee_count "
                    "FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, store_id),
                )
                store = cur.fetchone()
                if store is None:
                    raise PermissionDenied("store is outside the tenant scope")
                cur.execute(
                    "SELECT id::text, tenant_id::text, external_id, title, source, "
                    "source_url, source_type, trust_level, injection_policy, confidence, "
                    "ttl_days, extracted_at, biz_type, region, apply_start, apply_end, deadline "
                    "FROM grants_catalog WHERE (tenant_id IS NULL OR tenant_id=%s) "
                    "AND (id::text=%s OR external_id=%s) ORDER BY tenant_id NULLS LAST LIMIT 1",
                    (identity.tenant_id, opportunity_id, opportunity_id),
                )
                found = cur.fetchone()
        if found is None:
            raise GrantOpportunityNotFound(opportunity_id)
        row = dict(found)
        _source_mode(row)
        grant = _grant(row)
        observed, stale_after, stale, freshness_missing = _freshness(row, now=now)
        deadline = _deadline(grant.apply_end)
        expired = deadline is not None and deadline < now.date()
        # 🔴 여기서 자격을 보지 않아 목록과 반대로 말했다 — 이제 목록과 **같은 함수**다.
        reasons = _preparation_block_reasons(
            grant,
            assessment=explain_eligibility(self._profile(dict(store)), grant),
            deadline=deadline,
            stale=stale,
            freshness_missing=freshness_missing,
            expired=expired,
        )
        return GrantOpportunityFeatureEnvelopeDTO(
            data=GrantOpportunityDTO(
                opportunity_id=str(row["id"]),
                external_id=grant.external_id,
                title=grant.title,
                source=_text(row.get("source"), "source", limit=200),
                source_type=_optional_text(row.get("source_type")),
                trust_level=_optional_text(row.get("trust_level")),
                source_url=grant.source_url,
                source_version=_version(row),
                apply_start=_optional_text(row.get("apply_start"), limit=_APPLY_DATE_LIMIT),
                apply_end=_optional_text(row.get("apply_end"), limit=_APPLY_DATE_LIMIT),
                deadline=deadline,
                eligibility_facts={
                    "biz_type": _optional_text(row.get("biz_type")),
                    "region": _optional_text(row.get("region")),
                },
                confidence=grant.confidence,
                observed_at=observed,
                stale_after=stale_after,
                is_stale=stale,
                citations=(grant.source_url,),
                preparation_allowed=not reasons,
                preparation_block_reasons=reasons,
            ),
            primary_capability_id="mon03",
            contributing_capability_refs=(),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.LIVE,
            source_evidence=self._source_evidence([row], now=now),
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=(),
            projection_as_of=now,
        )

    def _dossier_envelope(
        self,
        cur: Any,
        identity: ProductIdentity,
        case_id: str,
        *,
        now: datetime,
    ) -> GrantDossierFeatureEnvelopeDTO:
        row = self._case_row(cur, identity, case_id)
        entity = self._entity(cur, row)
        source = self._catalog_row(cur, identity.tenant_id, entity.opportunity_id)
        current_version = None if source is None else _version(source)
        source_changed = current_version != entity.opportunity_version
        tenant_id = identity.tenant_id

        cur.execute(
            "SELECT q.field_name,q.reason_ref,q.expected_schema_ref,a.safe_fact_ref "
            "FROM grant_dossier_questions q LEFT JOIN grant_dossier_answers a "
            "ON a.tenant_id=q.tenant_id AND a.case_id=q.case_id "
            "AND a.field_name=q.field_name WHERE q.tenant_id=%s AND q.case_id=%s "
            "ORDER BY q.created_at,q.field_name",
            (tenant_id, case_id),
        )
        questions = tuple(
            DossierQuestionDTO(
                field=cast(DossierFactField, item["field_name"]),
                reason_ref=str(item["reason_ref"]),
                expected_schema_ref=str(item["expected_schema_ref"]),
                answer_ref=(None if item["safe_fact_ref"] is None else str(item["safe_fact_ref"])),
                answered=item["safe_fact_ref"] is not None,
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT d.document_ref,d.source_sha256,d.purpose,d.consent_ref,"
            "d.retention_until,d.observed_at,s.selected_at,s.selected_by "
            "FROM grant_dossier_document_candidates d "
            "LEFT JOIN grant_dossier_document_selections s "
            "ON s.tenant_id=d.tenant_id AND s.case_id=d.case_id "
            "AND s.document_ref=d.document_ref "
            "WHERE d.tenant_id=%s AND d.case_id=%s ORDER BY d.document_ref",
            (tenant_id, case_id),
        )
        documents = tuple(
            DossierDocumentDTO(
                document_ref=str(item["document_ref"]),
                source_sha256=str(item["source_sha256"]),
                purpose="grant_application_preparation",
                consent_ref=str(item["consent_ref"]),
                retention_until=item["retention_until"],
                observed_at=item["observed_at"],
                selected_at=item["selected_at"],
                selected_by=(None if item["selected_by"] is None else str(item["selected_by"])),
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT artifact_version,content_ref,schema_version,field_evidence_map,"
            "citations,conflict_refs,policy_snapshot_ref,deep_agent_job_id::text,"
            "deep_agent_result_ref,generated_at FROM grant_dossier_artifacts "
            "WHERE tenant_id=%s AND case_id=%s ORDER BY artifact_version",
            (tenant_id, case_id),
        )
        artifacts = tuple(
            DossierArtifactDTO(
                version=int(item["artifact_version"]),
                content_ref=str(item["content_ref"]),
                schema_version=str(item["schema_version"]),
                field_evidence_map={
                    str(key): str(value) for key, value in dict(item["field_evidence_map"]).items()
                },
                citations=tuple(str(value) for value in item["citations"]),
                conflict_refs=tuple(str(value) for value in item["conflict_refs"]),
                policy_snapshot_ref=str(item["policy_snapshot_ref"]),
                deep_agent_job_ref=f"deep-agent-job:{item['deep_agent_job_id']}",
                deep_agent_result_ref=str(item["deep_agent_result_ref"]),
                generated_at=item["generated_at"],
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT submitted_by,submitted_at,portal,receipt_or_reference,attachment_refs "
            "FROM grant_dossier_manual_attestations WHERE tenant_id=%s AND case_id=%s",
            (tenant_id, case_id),
        )
        submitted = cur.fetchone()
        manual_submission = (
            None
            if submitted is None
            else DossierManualAttestationDTO(
                submitted_by=str(submitted["submitted_by"]),
                submitted_at=submitted["submitted_at"],
                portal=str(submitted["portal"]),
                receipt_or_reference=str(submitted["receipt_or_reference"]),
                attachment_refs=tuple(str(value) for value in submitted["attachment_refs"]),
                manual=True,
            )
        )
        cur.execute(
            "SELECT request_ref,requested_fields,recorded_by,recorded_at "
            "FROM grant_dossier_supplements WHERE tenant_id=%s AND case_id=%s "
            "ORDER BY recorded_at,request_ref",
            (tenant_id, case_id),
        )
        supplements = tuple(
            DossierSupplementDTO(
                request_ref=str(item["request_ref"]),
                requested_fields=tuple(
                    cast(DossierFactField, value) for value in item["requested_fields"]
                ),
                recorded_by=str(item["recorded_by"]),
                recorded_at=item["recorded_at"],
            )
            for item in cur.fetchall()
        )
        cur.execute(
            "SELECT result_ref,outcome,source_basis,provider_receipt_ref,recorded_by,"
            "recorded_at FROM grant_dossier_results WHERE tenant_id=%s AND case_id=%s",
            (tenant_id, case_id),
        )
        result_row = cur.fetchone()
        result = (
            None
            if result_row is None
            else DossierResultDTO(
                result_ref=str(result_row["result_ref"]),
                outcome=result_row["outcome"],
                source_basis=result_row["source_basis"],
                provider_receipt_ref=result_row["provider_receipt_ref"],
                recorded_by=str(result_row["recorded_by"]),
                recorded_at=result_row["recorded_at"],
            )
        )
        job_status: str | None = None
        if row["deep_agent_job_id"] is not None:
            cur.execute(
                "SELECT status FROM deep_agent_jobs WHERE tenant_id=%s AND job_id=%s",
                (tenant_id, row["deep_agent_job_id"]),
            )
            job = cur.fetchone()
            job_status = None if job is None else str(job["status"])

        actions: list[str] = []
        # Retained records remain readable after cancellation. Only new preparation
        # actions require paid access; review/manual records do not enqueue work.
        paid_preparation = store_feature_decision(
            cur, identity, entity.store_id, feature="F06"
        ).allowed
        usable = not source_changed and entity.deadline >= now and row["retention_until"] > now
        if paid_preparation and usable and entity.state is DossierState.FACTS_NEEDED:
            actions.append("answer_safe_facts")
        if (
            paid_preparation
            and usable
            and entity.state
            in {
                DossierState.FACTS_NEEDED,
                DossierState.MATCHED_CANDIDATE,
                DossierState.SUPPLEMENT_REQUESTED,
            }
            and any(item.selected_at is None for item in entity.document_candidates)
        ):
            actions.append("select_approved_document")
        if usable and entity.state is DossierState.DRAFT_READY:
            actions.append("review_for_manual_submission")
        if usable and entity.state is DossierState.READY_FOR_USER_SUBMISSION:
            actions.append("record_manual_submission")
        if paid_preparation and entity.state is DossierState.SUBMITTED_MANUALLY:
            actions.append("record_supplement_request")
        if entity.state not in {
            DossierState.SUBMITTED_MANUALLY,
            DossierState.RESULT_RECORDED,
            DossierState.CANCELLED,
        }:
            actions.append("cancel")

        return GrantDossierFeatureEnvelopeDTO(
            data=GrantDossierDTO(
                case_id=case_id,
                store_id=entity.store_id,
                opportunity_id=entity.opportunity_id,
                source_ref=str(row["source_ref"]),
                source_version=entity.opportunity_version,
                current_source_version=current_version,
                source_changed=source_changed,
                goal_ref=str(row["goal_ref"]),
                purpose="grant_application_preparation",
                consent_ref=str(row["consent_ref"]),
                retention_until=row["retention_until"],
                retention_expired=row["retention_until"] <= now,
                deadline=entity.deadline,
                deadline_passed=entity.deadline < now,
                state=entity.state,
                questions=questions,
                document_candidates=documents,
                deep_agent_job_ref=entity.deep_agent_job_ref,
                deep_agent_job_status=job_status,
                artifacts=artifacts,
                manual_submission=manual_submission,
                supplements=supplements,
                result=result,
                version=entity.version,
                created_at=entity.created_at,
                updated_at=entity.updated_at,
            ),
            primary_capability_id="mon03",
            contributing_capability_refs=(),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.LIVE,
            source_evidence=(() if source is None else self._source_evidence([source], now=now)),
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=tuple(actions),
            projection_as_of=now,
        )

    def create_dossier(
        self,
        identity: ProductIdentity,
        *,
        opportunity_id: str,
        body: GrantDossierCreateBody,
    ) -> GrantDossierFeatureEnvelopeDTO:
        self._require_write(identity)
        now = self._clock_now()
        if now.tzinfo is None or now.utcoffset() is None:
            raise InvalidValue("grant dossier clock must be timezone-aware")
        if not now < body.retention_until <= now + timedelta(days=365):
            raise InvalidValue("dossier retention must be within one year")
        if len(set(body.missing_fact_fields)) != len(body.missing_fact_fields):
            raise InvalidValue("missing fact fields must be unique")
        document_refs = tuple(item.document_ref for item in body.document_candidates)
        if len(set(document_refs)) != len(document_refs):
            raise InvalidValue("document candidates must be unique")
        consent_id = _consent_id(body.consent_ref)
        scope = self._scope(identity)
        request_hash = _hash(body.model_dump(mode="json"))
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                store_id = str(body.store_id)
                self._require_membership(cur, identity, store_id=store_id)
                require_store_feature(cur, identity, store_id, feature="F06")
                cur.execute(
                    "SELECT id::text,biz_type,region,annual_revenue_krw,employee_count "
                    "FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, store_id),
                )
                store = cur.fetchone()
                if store is None:
                    raise PermissionDenied("store is outside the tenant scope")
                source = self._catalog_row(cur, identity.tenant_id, opportunity_id)
                if source is None:
                    raise GrantOpportunityNotFound(opportunity_id)
                _source_mode(source)
                grant = _grant(source)
                source_version = _version(source)
                if source_version != body.expected_source_version:
                    raise GrantDossierConflict("grant source version changed")
                observed, stale_after, stale, _ = _freshness(source, now=now)
                deadline_date = _deadline(grant.apply_end)
                assessment = explain_eligibility(self._profile(dict(store)), grant)
                if (
                    assessment.status != "pass"
                    or stale
                    or observed is None
                    or stale_after is None
                    or grant.confidence < DRAFT_CONFIDENCE_THRESHOLD
                    or deadline_date is None
                    or deadline_date < now.date()
                ):
                    raise InvalidValue("grant is not eligible for dossier preparation")
                lock_consent_subject(
                    cur,
                    identity.tenant_id,
                    identity.actor_id,
                    "grant_application_preparation",
                    "product",
                )
                cur.execute(
                    "SELECT 1 FROM current_consent_records WHERE tenant_id=%s AND id=%s "
                    "AND subject_id=%s AND purpose='grant_application_preparation' "
                    "AND channel='product' AND status='granted' FOR SHARE",
                    (identity.tenant_id, consent_id, identity.actor_id),
                )
                if cur.fetchone() is None:
                    raise PermissionDenied("active dossier purpose consent is required")
                case_id = str(uuid4())
                questions = tuple(_question(field) for field in body.missing_fact_fields)
                documents = tuple(
                    DossierDocumentCandidate(
                        document_ref=item.document_ref,
                        purpose="grant_application_preparation",
                        observed_at=now,
                    )
                    for item in body.document_candidates
                )
                case = DossierCase.create(
                    case_id=case_id,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    opportunity_id=str(source["id"]),
                    opportunity_version=source_version,
                    deadline=_deadline_at(deadline_date),
                    missing_facts=tuple(body.missing_fact_fields),
                    questions=questions,
                    document_candidates=documents,
                    now=now,
                )
                cur.execute(
                    "INSERT INTO grant_dossier_cases("
                    "case_id,tenant_id,store_id,opportunity_id,opportunity_version,"
                    "source_ref,goal_ref,purpose,consent_ref,consent_record_id,"
                    "retention_until,deadline,state,created_by,idempotency_key,request_hash,"
                    "version,created_at,updated_at) VALUES ("
                    "%s,%s,%s,%s,%s,%s,%s,'grant_application_preparation',%s,%s,"
                    "%s,%s,%s,%s,%s,%s,1,%s,%s) "
                    "ON CONFLICT (tenant_id,idempotency_key) DO NOTHING RETURNING case_id::text",
                    (
                        case.case_id,
                        identity.tenant_id,
                        store_id,
                        case.opportunity_id,
                        source_version,
                        grant.source_url,
                        body.goal_ref,
                        body.consent_ref,
                        consent_id,
                        body.retention_until,
                        case.deadline,
                        case.state.value,
                        identity.actor_id,
                        body.idempotency_key,
                        request_hash,
                        now,
                        now,
                    ),
                )
                inserted = cur.fetchone()
                if inserted is None:
                    cur.execute(
                        "SELECT case_id::text,request_hash FROM grant_dossier_cases "
                        "WHERE tenant_id=%s AND idempotency_key=%s",
                        (identity.tenant_id, body.idempotency_key),
                    )
                    existing = cur.fetchone()
                    if existing is None or existing["request_hash"] != request_hash:
                        raise GrantDossierConflict("dossier idempotency key collision")
                    stored_case_id = str(existing["case_id"])
                else:
                    stored_case_id = case.case_id
                    for question in questions:
                        cur.execute(
                            "INSERT INTO grant_dossier_questions(tenant_id,store_id,case_id,"
                            "field_name,reason_ref,expected_schema_ref,created_at) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                            (
                                identity.tenant_id,
                                store_id,
                                case.case_id,
                                question.field,
                                question.reason,
                                question.expected_schema_ref,
                                now,
                            ),
                        )
                    for candidate, supplied in zip(
                        documents, body.document_candidates, strict=True
                    ):
                        cur.execute(
                            "INSERT INTO grant_dossier_document_candidates("
                            "tenant_id,store_id,case_id,document_ref,source_sha256,purpose,"
                            "consent_ref,retention_until,observed_at) VALUES ("
                            "%s,%s,%s,%s,%s,'grant_application_preparation',%s,%s,%s)",
                            (
                                identity.tenant_id,
                                store_id,
                                case.case_id,
                                candidate.document_ref,
                                supplied.source_sha256,
                                body.consent_ref,
                                body.retention_until,
                                candidate.observed_at,
                            ),
                        )
                result = self._dossier_envelope(cur, identity, stored_case_id, now=now)
        self._case_projector.project(
            _grant_dossier_case_projection(identity, result.data),
            scope,
            actor_type="product_user",
            actor_ref=identity.actor_id,
        )
        return result

    def dossier(self, identity: ProductIdentity, *, case_id: str) -> GrantDossierFeatureEnvelopeDTO:
        now = self._clock_now()
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self._dossier_envelope(cur, identity, case_id, now=now)

    def answer_dossier(
        self,
        identity: ProductIdentity,
        *,
        case_id: str,
        body: GrantDossierAnswersBody,
    ) -> GrantDossierFeatureEnvelopeDTO:
        self._require_write(identity)
        now = self._clock_now()
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._case_row(cur, identity, case_id, for_update=True)
                require_store_feature(cur, identity, str(row["store_id"]), feature="F06")
                if row["retention_until"] <= now:
                    raise GrantDossierConflict("dossier retention expired")
                self._require_active_consent(cur, row)
                case = self._entity(cur, row).answer_facts(
                    facts=tuple((item.field, item.safe_fact_ref) for item in body.answers),
                    actor_id=identity.actor_id,
                    now=now,
                )
                for item in body.answers:
                    cur.execute(
                        "INSERT INTO grant_dossier_answers(tenant_id,store_id,case_id,"
                        "field_name,safe_fact_ref,source_sha256,purpose,consent_ref,"
                        "retention_until,answered_by,answered_at) VALUES ("
                        "%s,%s,%s,%s,%s,%s,'grant_application_preparation',%s,%s,%s,%s)",
                        (
                            identity.tenant_id,
                            row["store_id"],
                            case_id,
                            item.field,
                            item.safe_fact_ref,
                            item.source_sha256,
                            row["consent_ref"],
                            row["retention_until"],
                            identity.actor_id,
                            now,
                        ),
                    )
                self._save_case(cur, row, case, expected_version=body.expected_version)
                return self._dossier_envelope(cur, identity, case_id, now=now)

    def select_dossier_document(
        self,
        identity: ProductIdentity,
        *,
        case_id: str,
        document_ref: str,
        expected_version: int,
    ) -> GrantDossierFeatureEnvelopeDTO:
        self._require_write(identity)
        now = self._clock_now()
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._case_row(cur, identity, case_id, for_update=True)
                require_store_feature(cur, identity, str(row["store_id"]), feature="F06")
                if row["retention_until"] <= now:
                    raise GrantDossierConflict("dossier retention expired")
                self._require_active_consent(cur, row)
                case = self._entity(cur, row).select_document(
                    document_ref=document_ref, actor_id=identity.actor_id, now=now
                )
                cur.execute(
                    "INSERT INTO grant_dossier_document_selections("
                    "tenant_id,store_id,case_id,document_ref,selected_by,selected_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s)",
                    (
                        identity.tenant_id,
                        row["store_id"],
                        case_id,
                        document_ref,
                        identity.actor_id,
                        now,
                    ),
                )
                self._save_case(cur, row, case, expected_version=expected_version)
                return self._dossier_envelope(cur, identity, case_id, now=now)

    def cancel_dossier(
        self,
        identity: ProductIdentity,
        *,
        case_id: str,
        expected_version: int,
    ) -> GrantDossierFeatureEnvelopeDTO:
        self._require_write(identity)
        now = self._clock_now()
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._case_row(cur, identity, case_id, for_update=True)
                case = self._entity(cur, row).cancel(now=now)
                if row["deep_agent_job_id"] is not None:
                    cur.execute(
                        "UPDATE deep_agent_jobs SET status='cancelled',lease_owner=NULL,"
                        "lease_expires_at=NULL,error_code='cancelled',finished_at=%s,"
                        "updated_at=%s WHERE tenant_id=%s AND job_id=%s "
                        "AND status IN ('queued','running') RETURNING job_id",
                        (
                            now,
                            now,
                            identity.tenant_id,
                            row["deep_agent_job_id"],
                        ),
                    )
                    if cur.fetchone() is not None:
                        cur.execute(
                            "SELECT COALESCE(max(event_seq),0)+1 AS seq "
                            "FROM deep_agent_job_events WHERE tenant_id=%s AND job_id=%s",
                            (identity.tenant_id, row["deep_agent_job_id"]),
                        )
                        sequence_row = cur.fetchone()
                        if sequence_row is None:
                            raise GrantDossierConflict("deep agent event sequence unavailable")
                        sequence = int(sequence_row["seq"])
                        cur.execute(
                            "INSERT INTO deep_agent_job_events(event_id,tenant_id,job_id,"
                            "event_seq,event_name,event_ref,details,created_at) VALUES ("
                            "%s,%s,%s,%s,'cancelled',%s,%s,%s)",
                            (
                                str(uuid4()),
                                identity.tenant_id,
                                row["deep_agent_job_id"],
                                sequence,
                                f"audit:deep-agent:{row['deep_agent_job_id']}:{sequence}:cancelled",
                                Jsonb({"source": "grant_dossier_case", "case_id": case_id}),
                                now,
                            ),
                        )
                self._save_case(cur, row, case, expected_version=expected_version)
                result = self._dossier_envelope(cur, identity, case_id, now=now)
        cancellation_ref = f"state:grant_dossier_cases:{case_id}:v{result.data.version}"
        self._case_projector.transition(
            _grant_dossier_case_projection(identity, result.data),
            scope,
            target=CaseLifecycle.CANCELLED,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=now,
            evidence_refs=(cancellation_ref,),
        )
        return result

    def review_dossier(
        self,
        identity: ProductIdentity,
        *,
        case_id: str,
        body: GrantDossierReviewBody,
    ) -> GrantDossierFeatureEnvelopeDTO:
        self._require_write(identity)
        now = self._clock_now()
        if body.reviewed_at > now:
            raise InvalidValue("dossier review cannot be in the future")
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._case_row(cur, identity, case_id, for_update=True)
                self._require_current_source(cur, row, now=body.reviewed_at)
                case = self._entity(cur, row).mark_ready_for_user_submission(
                    actor_id=identity.actor_id, now=body.reviewed_at
                )
                artifact_version = case.artifacts[-1].version
                cur.execute(
                    "INSERT INTO grant_dossier_reviews(tenant_id,store_id,case_id,"
                    "artifact_version,decision,review_ref,reviewed_by,reviewed_at) "
                    "VALUES (%s,%s,%s,%s,'approved_for_manual_submission',%s,%s,%s)",
                    (
                        identity.tenant_id,
                        row["store_id"],
                        case_id,
                        artifact_version,
                        body.review_ref,
                        identity.actor_id,
                        body.reviewed_at,
                    ),
                )
                self._save_case(cur, row, case, expected_version=body.expected_version)
                return self._dossier_envelope(cur, identity, case_id, now=now)

    def attest_manual_submission(
        self,
        identity: ProductIdentity,
        *,
        case_id: str,
        body: GrantDossierManualSubmissionBody,
    ) -> GrantDossierFeatureEnvelopeDTO:
        self._require_write(identity)
        now = self._clock_now()
        if body.submitted_at > now:
            raise InvalidValue("manual submission cannot be in the future")
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._case_row(cur, identity, case_id, for_update=True)
                self._require_current_source(cur, row, now=body.submitted_at)
                case_before = self._entity(cur, row)
                selected = {
                    item.document_ref
                    for item in case_before.document_candidates
                    if item.selected_at is not None
                }
                if not set(body.attachment_refs).issubset(selected):
                    raise InvalidValue("manual submission attachments must be selected")
                attestation = SubmissionAttestation(
                    submitted_by=identity.actor_id,
                    submitted_at=body.submitted_at,
                    portal=body.portal,
                    receipt_or_reference=body.receipt_or_reference,
                    attachment_refs=body.attachment_refs,
                    manual=True,
                )
                case = case_before.record_manual_submission(attestation, now=body.submitted_at)
                cur.execute(
                    "INSERT INTO grant_dossier_manual_attestations("
                    "tenant_id,store_id,case_id,submitted_by,submitted_at,portal,"
                    "receipt_or_reference,attachment_refs,manual) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,true)",
                    (
                        identity.tenant_id,
                        row["store_id"],
                        case_id,
                        identity.actor_id,
                        body.submitted_at,
                        body.portal,
                        body.receipt_or_reference,
                        list(body.attachment_refs),
                    ),
                )
                self._save_case(cur, row, case, expected_version=body.expected_version)
                result = self._dossier_envelope(cur, identity, case_id, now=now)
        attestation_ref = manual_attestation_ref(
            f"state:grant_dossier_manual_attestations:{case_id}"
        )
        self._case_projector.transition(
            _grant_dossier_case_projection(identity, result.data),
            scope,
            target=CaseLifecycle.RESOLVED,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=body.submitted_at,
            evidence_refs=(attestation_ref,),
            completion_attestation_ref=attestation_ref,
        )
        return result

    def record_supplement(
        self,
        identity: ProductIdentity,
        *,
        case_id: str,
        body: GrantDossierSupplementBody,
    ) -> GrantDossierFeatureEnvelopeDTO:
        self._require_write(identity)
        now = self._clock_now()
        if body.recorded_at > now:
            raise InvalidValue("supplement record cannot be in the future")
        if len(set(body.missing_fact_fields)) != len(body.missing_fact_fields):
            raise InvalidValue("supplement fact fields must be unique")
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._case_row(cur, identity, case_id, for_update=True)
                require_store_feature(cur, identity, str(row["store_id"]), feature="F06")
                if row["retention_until"] <= body.recorded_at:
                    raise GrantDossierConflict("dossier retention expired")
                self._require_active_consent(cur, row)
                questions = tuple(_question(field) for field in body.missing_fact_fields)
                case = self._entity(cur, row).record_supplement_request(
                    request_ref=body.request_ref,
                    questions=questions,
                    now=body.recorded_at,
                )
                cur.execute(
                    "INSERT INTO grant_dossier_supplements(tenant_id,store_id,case_id,"
                    "request_ref,requested_fields,recorded_by,recorded_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (
                        identity.tenant_id,
                        row["store_id"],
                        case_id,
                        body.request_ref,
                        list(body.missing_fact_fields),
                        identity.actor_id,
                        body.recorded_at,
                    ),
                )
                for question in questions:
                    cur.execute(
                        "INSERT INTO grant_dossier_questions(tenant_id,store_id,case_id,"
                        "field_name,reason_ref,expected_schema_ref,created_at) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                        (
                            identity.tenant_id,
                            row["store_id"],
                            case_id,
                            question.field,
                            question.reason,
                            question.expected_schema_ref,
                            body.recorded_at,
                        ),
                    )
                self._save_case(cur, row, case, expected_version=body.expected_version)
                result = self._dossier_envelope(cur, identity, case_id, now=now)
        self._case_projector.transition(
            _grant_dossier_case_projection(identity, result.data),
            scope,
            target=CaseLifecycle.ASSESSING,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=body.recorded_at,
            evidence_refs=(body.request_ref,),
            reopen_signal="grant_supplement_requested",
        )
        return result

    def link_dossier_job(
        self,
        identity: ProductIdentity,
        *,
        case_id: str,
        expected_version: int,
        job_id: str,
    ) -> GrantDossierFeatureEnvelopeDTO:
        """Product-identity hook; active tick uses its separate dossier link adapter."""

        self._require_write(identity)
        canonical_job_id = str(UUID(job_id))
        if canonical_job_id != job_id:
            raise InvalidValue("deep agent job id must be canonical")
        now = self._clock_now()
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._case_row(cur, identity, case_id, for_update=True)
                require_store_feature(cur, identity, str(row["store_id"]), feature="F06")
                self._require_current_source(cur, row, now=now)
                cur.execute(
                    "SELECT 1 FROM deep_agent_jobs WHERE tenant_id=%s AND job_id=%s "
                    "AND capability='mon03' AND job_kind='mon03_grant_dossier' "
                    "AND status IN ('queued','running') FOR SHARE",
                    (identity.tenant_id, job_id),
                )
                if cur.fetchone() is None:
                    raise InvalidValue("active MON-03 dossier job is required")
                case = self._entity(cur, row).start_research(
                    deep_agent_job_ref=f"deep-agent-job:{job_id}", now=now
                )
                self._save_case(cur, row, case, expected_version=expected_version)
                return self._dossier_envelope(cur, identity, case_id, now=now)

    def attach_dossier_artifact(
        self,
        identity: ProductIdentity,
        *,
        case_id: str,
        expected_version: int,
        artifact: DossierArtifact,
        deep_agent_result_ref: str,
    ) -> GrantDossierFeatureEnvelopeDTO:
        """Worker-result hook; persists only validated refs and citations."""

        self._require_write(identity)
        if any(not value.startswith("conflict:") for value in artifact.unresolved_conflicts):
            raise InvalidValue("artifact conflicts must be opaque refs")
        now = self._clock_now()
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._case_row(cur, identity, case_id, for_update=True)
                self._require_current_source(cur, row, now=now)
                case_before = self._entity(cur, row)
                if case_before.deep_agent_job_ref is None:
                    raise IllegalTransition("dossier has no linked Deep Agent job")
                job_id = case_before.deep_agent_job_ref.removeprefix("deep-agent-job:")
                cur.execute(
                    "SELECT 1 FROM deep_agent_results r JOIN deep_agent_jobs j "
                    "ON j.tenant_id=r.tenant_id AND j.job_id=r.job_id "
                    "WHERE r.tenant_id=%s AND r.job_id=%s AND r.result_ref=%s "
                    "AND j.status='completed' FOR SHARE",
                    (identity.tenant_id, job_id, deep_agent_result_ref),
                )
                if cur.fetchone() is None:
                    raise InvalidValue("completed Deep Agent result is required")
                case = case_before.attach_artifact(artifact, now=now)
                cur.execute(
                    "INSERT INTO grant_dossier_artifacts(tenant_id,store_id,case_id,"
                    "artifact_version,content_ref,schema_version,field_evidence_map,"
                    "citations,conflict_refs,policy_snapshot_ref,deep_agent_job_id,"
                    "deep_agent_result_ref,generated_at) VALUES ("
                    "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        identity.tenant_id,
                        row["store_id"],
                        case_id,
                        artifact.version,
                        artifact.content_ref,
                        artifact.schema_version,
                        Jsonb(dict(artifact.field_evidence_map)),
                        list(artifact.citations),
                        list(artifact.unresolved_conflicts),
                        artifact.policy_snapshot_ref,
                        job_id,
                        deep_agent_result_ref,
                        now,
                    ),
                )
                self._save_case(cur, row, case, expected_version=expected_version)
                return self._dossier_envelope(cur, identity, case_id, now=now)

    def record_dossier_result(
        self,
        identity: ProductIdentity,
        *,
        case_id: str,
        expected_version: int,
        result_ref: str,
        outcome: Literal["awarded", "rejected", "withdrawn", "unknown"],
        source_basis: Literal["manual_attestation", "provider_receipt"],
        provider_receipt_ref: str | None = None,
    ) -> GrantDossierFeatureEnvelopeDTO:
        """Follow-up hook; provider receipt remains distinct from user attestation."""

        self._require_write(identity)
        if (source_basis == "provider_receipt") != (provider_receipt_ref is not None):
            raise InvalidValue("provider results require exactly one provider receipt ref")
        now = self._clock_now()
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._case_row(cur, identity, case_id, for_update=True)
                case = self._entity(cur, row).record_result(result_ref=result_ref, now=now)
                cur.execute(
                    "INSERT INTO grant_dossier_results(tenant_id,store_id,case_id,"
                    "result_ref,outcome,source_basis,provider_receipt_ref,recorded_by,"
                    "recorded_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        identity.tenant_id,
                        row["store_id"],
                        case_id,
                        result_ref,
                        outcome,
                        source_basis,
                        provider_receipt_ref,
                        identity.actor_id,
                        now,
                    ),
                )
                self._save_case(cur, row, case, expected_version=expected_version)
                result = self._dossier_envelope(cur, identity, case_id, now=now)
        self._case_projector.transition(
            _grant_dossier_case_projection(identity, result.data),
            scope,
            target=CaseLifecycle.RESOLVED,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=now,
            evidence_refs=(result_ref,),
            completion_attestation_ref=result_ref,
        )
        return result


def create_grant_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresGrantService | None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "grant identity verification unavailable",
        )

    def configured() -> PostgresGrantService:
        if service is None:
            raise HTTPException(status_code=503, detail="grant_service_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, GrantOpportunityNotFound):
            raise HTTPException(status_code=404, detail="grant_opportunity_not_found") from exc
        if isinstance(exc, GrantDossierNotFound):
            raise HTTPException(status_code=404, detail="grant_dossier_not_found") from exc
        if isinstance(exc, (GrantDossierConflict, IllegalTransition)):
            raise HTTPException(status_code=409, detail="grant_dossier_conflict") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_grant_data") from exc
        raise exc

    @router.get("/v1/grants/matches", response_model=GrantMatchFeatureEnvelopeDTO)
    def matches(
        request: Request,
        store_id: Annotated[UUID, Query()],
        status: Annotated[MatchStatus | None, Query()] = None,
    ) -> GrantMatchFeatureEnvelopeDTO:
        try:
            actor = identity(request)
            return configured().matches(actor, store_id=str(store_id), status=status)
        except Exception as exc:
            translate(exc)

    @router.get(
        "/v1/grants/opportunities/{opportunity_id}",
        response_model=GrantOpportunityFeatureEnvelopeDTO,
    )
    def opportunity(
        request: Request,
        opportunity_id: Annotated[str, Field(min_length=1, max_length=500)],
        # 🔒 **필수다.** 자격 판정에 매장이 필요하고, 선택으로 두면 안 넘긴 호출자가
        #    조용히 옛 동작(자격 무시)으로 떨어진다 — 그것이 이 결함이었다.
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> GrantOpportunityFeatureEnvelopeDTO:
        try:
            actor = identity(request)
            return configured().opportunity(
                actor, opportunity_id=opportunity_id, store_id=str(store_id)
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/grants/{opportunity_id}/dossiers",
        response_model=GrantDossierFeatureEnvelopeDTO,
        status_code=201,
    )
    def create_dossier(
        request: Request,
        opportunity_id: Annotated[str, Field(min_length=1, max_length=500)],
        body: GrantDossierCreateBody,
    ) -> GrantDossierFeatureEnvelopeDTO:
        try:
            return configured().create_dossier(
                identity(request), opportunity_id=opportunity_id, body=body
            )
        except Exception as exc:
            translate(exc)

    @router.get(
        "/v1/grants/dossiers/{case_id}",
        response_model=GrantDossierFeatureEnvelopeDTO,
    )
    def dossier(request: Request, case_id: UUID) -> GrantDossierFeatureEnvelopeDTO:
        try:
            return configured().dossier(identity(request), case_id=str(case_id))
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/grants/dossiers/{case_id}/answers",
        response_model=GrantDossierFeatureEnvelopeDTO,
    )
    def answer_dossier(
        request: Request, case_id: UUID, body: GrantDossierAnswersBody
    ) -> GrantDossierFeatureEnvelopeDTO:
        try:
            return configured().answer_dossier(identity(request), case_id=str(case_id), body=body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/grants/dossiers/{case_id}/documents/{document_ref:path}/select",
        response_model=GrantDossierFeatureEnvelopeDTO,
    )
    def select_document(
        request: Request,
        case_id: UUID,
        document_ref: str,
        body: GrantDossierVersionBody,
    ) -> GrantDossierFeatureEnvelopeDTO:
        try:
            return configured().select_dossier_document(
                identity(request),
                case_id=str(case_id),
                document_ref=document_ref,
                expected_version=body.expected_version,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/grants/dossiers/{case_id}/cancel",
        response_model=GrantDossierFeatureEnvelopeDTO,
    )
    def cancel_dossier(
        request: Request, case_id: UUID, body: GrantDossierVersionBody
    ) -> GrantDossierFeatureEnvelopeDTO:
        try:
            return configured().cancel_dossier(
                identity(request),
                case_id=str(case_id),
                expected_version=body.expected_version,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/grants/dossiers/{case_id}/review",
        response_model=GrantDossierFeatureEnvelopeDTO,
    )
    def review_dossier(
        request: Request, case_id: UUID, body: GrantDossierReviewBody
    ) -> GrantDossierFeatureEnvelopeDTO:
        try:
            return configured().review_dossier(identity(request), case_id=str(case_id), body=body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/grants/dossiers/{case_id}/manual-submission",
        response_model=GrantDossierFeatureEnvelopeDTO,
    )
    def manual_submission(
        request: Request,
        case_id: UUID,
        body: GrantDossierManualSubmissionBody,
    ) -> GrantDossierFeatureEnvelopeDTO:
        try:
            return configured().attest_manual_submission(
                identity(request), case_id=str(case_id), body=body
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/grants/dossiers/{case_id}/supplements",
        response_model=GrantDossierFeatureEnvelopeDTO,
    )
    def supplement(
        request: Request, case_id: UUID, body: GrantDossierSupplementBody
    ) -> GrantDossierFeatureEnvelopeDTO:
        try:
            return configured().record_supplement(
                identity(request), case_id=str(case_id), body=body
            )
        except Exception as exc:
            translate(exc)

    return router
