"""Typed F08 customer-case API; no publish, refund, or vendor execution routes."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal, NoReturn, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, status
from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.customer_cases import (
    attest_manual_case_response,
    await_customer_response,
    close_customer_case,
    customer_fact_response_ref,
    intake_manual_customer_case,
    record_customer_response,
    request_customer_case_facts,
    respond_to_customer_case_fact_request,
    triage_customer_case,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.customer_case import (
    CUSTOMER_REPLY_SIGNAL,
    FACT_REQUEST_CHANNEL_PREFIX,
    FACT_REQUEST_REF_PREFIX,
    FACT_RESPONSE_CHANNEL_PREFIX,
    FACT_RESPONSE_EVIDENCE_CHANNEL,
    FACT_RESPONSE_EVIDENCE_REF_PREFIX,
    FACT_RESPONSE_REF_PREFIX,
    CustomerCase,
    CustomerCaseSensitivity,
    CustomerCaseState,
    CustomerCaseType,
    CustomerResolutionCode,
    ManualResponseKind,
    ResponseDraftVersion,
    save_response_draft,
)
from src.domain.entities.manager_case import CompletionContract, ManagerCaseKind
from src.domain.errors import (
    CrossTenantAccess,
    IllegalTransition,
    InvalidValue,
    PermissionDenied,
)
from src.domain.services.case_ownership import CaseOwnership, resolve_case_ownership
from src.domain.services.manager_case_projection import FeatureCaseProjection
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseSeverity,
    DataSourceMode,
    EffectCapability,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.dashboard import PostgresDashboardService
from src.infrastructure.api.feature_entitlements import require_store_feature
from src.infrastructure.persistence.customer_case_repository import (
    CustomerCaseConflict,
    PostgresCustomerCaseRepository,
)
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.customer_cases")
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_REPLY_CLOCK_SKEW = timedelta(minutes=5)
"""고객 회신 시각이 서버 시계보다 이만큼 이상 앞서면 신호로 보지 않는다."""
_FACT_RESPONSE_ROLES = frozenset({"owner", "hq_admin", "store_manager", "staff"})


def _ownership(identity: ProductIdentity) -> CaseOwnership:
    """행위자 역할에서 케이스 소유(종류+참조)를 도메인 정본으로 정한다(진단 #21)."""
    return resolve_case_ownership(identity.role, actor_id=identity.actor_id)


_RESPONSE_CODES = frozenset(
    {
        CustomerResolutionCode.ANSWERED,
        CustomerResolutionCode.CORRECTED,
        CustomerResolutionCode.REPLACED_MANUALLY,
        CustomerResolutionCode.REFUNDED_MANUALLY,
    }
)
_REDACTED_REF = r"^redacted:[A-Za-z0-9._:/-]{1,480}$"
"""🔴 **F08 의 `redactedBodyRef` 에는 이 패턴이 없었다** (PLAN_50 Phase 4 · 2026-08-17).

같은 파일의 `rawQuarantineRef` 는 `^quarantine:...` 를 걸고, 같은 계통인 사고(F09)의
`redactedSummaryRef` 도 `incidents.py:99-101` 에서 같은 모양을 건다. **이 필드 하나만
`min_length`·`max_length` 뿐이었다.** 도메인(`_required()` = 비어있지 않음)도 DB
(`0055:58` `btrim(...) <> ''`)도 마찬가지라, **고객이 보낸 원문이 그대로 실려도 아무것도
막지 않았다** — PII 검사 자체가 이 경로에 걸리지 않는다.

`redacted:` 접두사는 *"텍스트를 쓰지 마라"* 가 아니라 **"정제한 요약을 어딘가 두고 그
주소를 달라"** 는 뜻이다. 그 저장소는 `PLAN_50` Phase 1 이 만들었다
(`POST /v1/redacted-summaries`).

🔒 **DB CHECK 는 걸지 않았다.** 기존 행이 패턴에 맞지 않으면 마이그레이션이 통째로
실패하고, 그때 잃는 것은 이 검증이 아니라 배포다. 인입에서 막는 것으로 충분하다 —
새로 들어오는 값이 전부 옳으면 저장소는 시간이 지나며 수렴한다.
"""

ConnFactory = Callable[[], Connection]


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class ManualIntakeBody(_Model):
    store_id: UUID = Field(alias="storeId")
    case_type: CustomerCaseType = Field(alias="caseType")
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=500)
    channel_ref: str = Field(alias="channelRef", min_length=1, max_length=200)
    redacted_body_ref: str = Field(alias="redactedBodyRef", pattern=_REDACTED_REF)
    raw_quarantine_ref: str | None = Field(
        default=None,
        alias="rawQuarantineRef",
        pattern=r"^quarantine:[A-Za-z0-9._:/-]{1,480}$",
    )
    occurred_at: datetime = Field(alias="occurredAt")
    sla_due_at: datetime = Field(alias="slaDueAt")
    severity: CaseSeverity = CaseSeverity.NORMAL
    sensitivity: CustomerCaseSensitivity = CustomerCaseSensitivity.NORMAL
    customer_subject_ref: str | None = Field(
        default=None, alias="customerSubjectRef", min_length=1, max_length=500
    )
    order_or_reservation_refs: tuple[str, ...] = Field(
        default=(), alias="orderOrReservationRefs", max_length=50
    )
    external_message_id: str | None = Field(
        default=None, alias="externalMessageId", min_length=1, max_length=500
    )


class DraftBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    channel: str = Field(min_length=1, max_length=200)
    brand_voice_version: str = Field(alias="brandVoiceVersion", min_length=1, max_length=200)
    body_ref: str = Field(alias="bodyRef", min_length=1, max_length=500)
    body_sha256: str = Field(alias="bodySha256", pattern="^[0-9a-f]{64}$")
    factual_claim_refs: tuple[str, ...] = Field(
        default=(), alias="factualClaimRefs", max_length=100
    )
    policy_warnings: tuple[str, ...] = Field(default=(), alias="policyWarnings", max_length=100)
    model_or_rule_version: str = Field(alias="modelOrRuleVersion", min_length=1, max_length=200)
    created_at: datetime = Field(alias="createdAt")


class FactRequestBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    requested_from: Literal["staff", "manager", "system"] = Field(alias="requestedFrom")
    question_bundle_ref: str = Field(
        alias="questionBundleRef", pattern=r"^redacted:[A-Za-z0-9._:/-]{1,480}$"
    )
    purpose_ref: str = Field(alias="purposeRef", pattern=r"^purpose:[A-Za-z0-9._:/-]{1,480}$")
    occurred_at: datetime = Field(alias="occurredAt")


class FactResponseBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    fact_request_ref: str = Field(
        alias="factRequestRef", pattern=r"^fact-request:[A-Za-z0-9._:/-]{1,480}$"
    )
    redacted_value_ref: str = Field(
        alias="redactedValueRef", pattern=r"^redacted:[A-Za-z0-9._:/-]{1,480}$"
    )
    redacted_evidence_refs: tuple[
        Annotated[str, Field(pattern=r"^redacted:[A-Za-z0-9._:/-]{1,480}$")], ...
    ] = Field(alias="redactedEvidenceRefs", min_length=1, max_length=50)
    idempotency_key: str = Field(alias="idempotencyKey", pattern=r"^[A-Za-z0-9._:-]{8,200}$")
    occurred_at: datetime = Field(alias="occurredAt")


class ManualAttestationBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    channel: str = Field(min_length=1, max_length=200)
    published_at: datetime = Field(alias="publishedAt")
    external_reference: str = Field(alias="externalReference", min_length=1, max_length=500)
    draft_version: int = Field(alias="draftVersion", ge=1)
    action: ManualResponseKind


class ReopenBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    channel: str = Field(min_length=1, max_length=200)
    # 🔒 재오픈도 **인입**이다 — 고객이 다시 보낸 문장이 여기로 들어온다. 최초 접수만 막고
    #    여기를 열어 두면 같은 구멍이 재오픈 경로로 남는다.
    redacted_body_ref: str = Field(alias="redactedBodyRef", pattern=_REDACTED_REF)
    raw_quarantine_ref: str | None = Field(
        default=None,
        alias="rawQuarantineRef",
        pattern=r"^quarantine:[A-Za-z0-9._:/-]{1,480}$",
    )
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=500)
    occurred_at: datetime = Field(alias="occurredAt")
    # 🔒 재오픈 신호는 본문에 없다. 서버가 이 상호작용을 사건 기록과 대조한 뒤 유도한다
    #    (`customer_reply_signal_ref`). 본문이 신호를 고를 수 있으면 완료 계약 검사가 항상 통과한다.
    external_message_id: str | None = Field(
        default=None, alias="externalMessageId", min_length=1, max_length=500
    )


class ResolveBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    code: CustomerResolutionCode
    human_attestation_ref: str = Field(alias="humanAttestationRef", min_length=1, max_length=500)
    occurred_at: datetime = Field(alias="occurredAt")
    fact_refs: tuple[str, ...] = Field(default=(), alias="factRefs", max_length=100)


class CustomerInteractionDTO(_Model):
    interaction_ref: str = Field(alias="interactionRef")
    direction: str
    channel: str
    occurred_at: datetime = Field(alias="occurredAt")
    redacted_body_ref: str = Field(alias="redactedBodyRef")
    source_ref: str = Field(alias="sourceRef")
    external_message_id: str | None = Field(alias="externalMessageId")


class ResponseDraftDTO(_Model):
    draft_ref: str = Field(alias="draftRef")
    version: int
    channel: str
    brand_voice_version: str = Field(alias="brandVoiceVersion")
    body_ref: str = Field(alias="bodyRef")
    factual_claim_refs: tuple[str, ...] = Field(alias="factualClaimRefs")
    policy_warnings: tuple[str, ...] = Field(alias="policyWarnings")
    model_or_rule_version: str = Field(alias="modelOrRuleVersion")
    created_by: str = Field(alias="createdBy")
    created_at: datetime = Field(alias="createdAt")
    preview_hash: str = Field(alias="previewHash")


class FactRequestDTO(_Model):
    request_ref: str = Field(alias="requestRef")
    requested_from: Literal["staff", "manager", "system"] = Field(alias="requestedFrom")
    question_bundle_ref: str = Field(alias="questionBundleRef")
    purpose_ref: str = Field(alias="purposeRef")
    requested_by: str = Field(alias="requestedBy")
    requested_at: datetime = Field(alias="requestedAt")
    due_at: datetime = Field(alias="dueAt")
    response_refs: tuple[str, ...] = Field(alias="responseRefs")
    status: Literal["requested", "responded"]
    external_effect_performed: Literal[False] = Field(
        default=False, alias="externalEffectPerformed"
    )


class FactResponseDTO(_Model):
    response_ref: str = Field(alias="responseRef")
    fact_request_ref: str = Field(alias="factRequestRef")
    responded_by: str = Field(alias="respondedBy")
    responded_as: Literal["staff", "manager", "system"] = Field(alias="respondedAs")
    responded_at: datetime = Field(alias="respondedAt")
    redacted_value_ref: str = Field(alias="redactedValueRef")
    redacted_evidence_refs: tuple[str, ...] = Field(alias="redactedEvidenceRefs")
    external_effect_performed: Literal[False] = Field(
        default=False, alias="externalEffectPerformed"
    )


class ManualAttestationDTO(_Model):
    channel: str
    published_by: str = Field(alias="publishedBy")
    published_at: datetime = Field(alias="publishedAt")
    external_reference: str = Field(alias="externalReference")
    draft_version: int = Field(alias="draftVersion")
    action: str
    evidence_basis: Literal["manual_attestation"] = Field(
        default="manual_attestation", alias="evidenceBasis"
    )


class ResolutionDTO(_Model):
    code: str
    human_attestation_ref: str = Field(alias="humanAttestationRef")
    resolved_by: str = Field(alias="resolvedBy")
    resolved_at: datetime = Field(alias="resolvedAt")
    follow_up_at: datetime | None = Field(alias="followUpAt")


class ProviderReceiptDTO(_Model):
    receipt_ref: str = Field(alias="receiptRef")
    provider: str
    state: str
    occurred_at: datetime = Field(alias="occurredAt")
    draft_version: int = Field(alias="draftVersion")


class CustomerCaseSummaryDTO(_Model):
    case_id: str = Field(alias="caseId")
    tenant_id: str = Field(alias="tenantId")
    store_id: str = Field(alias="storeId")
    case_type: str = Field(alias="caseType")
    severity: str
    sensitivity: str
    sla_due_at: datetime = Field(alias="slaDueAt")
    state: str
    owner_kind: str = Field(alias="ownerKind")
    owner_ref: str = Field(alias="ownerRef")
    version: int
    opened_at: datetime = Field(alias="openedAt")
    updated_at: datetime = Field(alias="updatedAt")
    interaction_count: int = Field(alias="interactionCount")
    draft_count: int = Field(alias="draftCount")
    connector_state: Literal["not_configured", "configured"] = Field(alias="connectorState")


class CustomerCaseDTO(CustomerCaseSummaryDTO):
    customer_subject_ref: str | None = Field(alias="customerSubjectRef")
    order_or_reservation_refs: tuple[str, ...] = Field(alias="orderOrReservationRefs")
    source_refs: tuple[str, ...] = Field(alias="sourceRefs")
    channel_refs: tuple[str, ...] = Field(alias="channelRefs")
    interactions: tuple[CustomerInteractionDTO, ...]
    drafts: tuple[ResponseDraftDTO, ...]
    fact_requests: tuple[FactRequestDTO, ...] = Field(alias="factRequests")
    fact_responses: tuple[FactResponseDTO, ...] = Field(alias="factResponses")
    manual_publish_attestations: tuple[ManualAttestationDTO, ...] = Field(
        alias="manualPublishAttestations"
    )
    resolutions: tuple[ResolutionDTO, ...]
    provider_receipts: tuple[ProviderReceiptDTO, ...] = Field(alias="providerReceipts")
    reopen_signal_refs: tuple[str, ...] = Field(alias="reopenSignalRefs")
    external_effect_performed: Literal[False] = Field(
        default=False, alias="externalEffectPerformed"
    )


class CustomerCaseListDTO(_Model):
    items: tuple[CustomerCaseSummaryDTO, ...]


class CustomerCaseMutationDTO(_Model):
    item: CustomerCaseDTO
    deduplicated: bool = False
    external_effect_performed: Literal[False] = Field(
        default=False, alias="externalEffectPerformed"
    )


class FactResponseMutationDTO(_Model):
    case_id: str = Field(alias="caseId")
    state: str
    version: int
    fact_request: FactRequestDTO = Field(alias="factRequest")
    fact_response: FactResponseDTO = Field(alias="factResponse")
    deduplicated: bool = False
    external_effect_performed: Literal[False] = Field(
        default=False, alias="externalEffectPerformed"
    )


def _summary(case: CustomerCase) -> CustomerCaseSummaryDTO:
    return CustomerCaseSummaryDTO(
        caseId=case.case_id,
        tenantId=case.tenant_id,
        storeId=case.store_id,
        caseType=case.case_type.value,
        severity=case.severity.value,
        sensitivity=case.sensitivity.value,
        slaDueAt=case.sla_due_at,
        state=case.state.value,
        ownerKind=case.owner_kind.value,
        ownerRef=case.owner_ref,
        version=case.version,
        openedAt=case.opened_at,
        updatedAt=case.updated_at,
        interactionCount=len(case.interactions),
        draftCount=len(case.drafts),
        connectorState="configured" if case.connector_ref else "not_configured",
    )


def _fact_responses(case: CustomerCase) -> tuple[FactResponseDTO, ...]:
    evidence_by_response: dict[str, list[str]] = {}
    for item in case.interactions:
        if (
            item.interaction_ref.startswith(FACT_RESPONSE_EVIDENCE_REF_PREFIX)
            and item.channel == FACT_RESPONSE_EVIDENCE_CHANNEL
        ):
            evidence_by_response.setdefault(item.source_ref, []).append(item.redacted_body_ref)
    return tuple(
        FactResponseDTO(
            responseRef=item.interaction_ref,
            factRequestRef=item.source_ref,
            respondedBy=item.manual_attestation_ref.removeprefix("actor:"),
            respondedAs=cast(
                Literal["staff", "manager", "system"],
                item.channel.removeprefix(FACT_RESPONSE_CHANNEL_PREFIX),
            ),
            respondedAt=item.occurred_at,
            redactedValueRef=item.redacted_body_ref,
            redactedEvidenceRefs=tuple(evidence_by_response.get(item.interaction_ref, ())),
        )
        for item in case.interactions
        if item.interaction_ref.startswith(FACT_RESPONSE_REF_PREFIX)
        and item.channel.startswith(FACT_RESPONSE_CHANNEL_PREFIX)
        and item.manual_attestation_ref is not None
    )


def _fact_requests(case: CustomerCase) -> tuple[FactRequestDTO, ...]:
    responses_by_request: dict[str, list[str]] = {}
    for response in _fact_responses(case):
        responses_by_request.setdefault(response.fact_request_ref, []).append(response.response_ref)
    return tuple(
        FactRequestDTO(
            requestRef=item.interaction_ref,
            requestedFrom=cast(
                Literal["staff", "manager", "system"],
                item.channel.removeprefix(FACT_REQUEST_CHANNEL_PREFIX),
            ),
            questionBundleRef=item.redacted_body_ref,
            purposeRef=item.source_ref,
            requestedBy=item.manual_attestation_ref.removeprefix("actor:"),
            requestedAt=item.occurred_at,
            dueAt=case.sla_due_at,
            responseRefs=tuple(responses_by_request.get(item.interaction_ref, ())),
            status=("responded" if responses_by_request.get(item.interaction_ref) else "requested"),
        )
        for item in case.interactions
        if item.interaction_ref.startswith(FACT_REQUEST_REF_PREFIX)
        and item.channel.startswith(FACT_REQUEST_CHANNEL_PREFIX)
        and item.manual_attestation_ref is not None
    )


def _detail(case: CustomerCase) -> CustomerCaseDTO:
    summary = _summary(case)
    return CustomerCaseDTO(
        **summary.model_dump(by_alias=True),
        customerSubjectRef=case.customer_subject_ref,
        orderOrReservationRefs=case.order_or_reservation_refs,
        sourceRefs=case.source_refs,
        channelRefs=case.channel_refs,
        interactions=tuple(
            CustomerInteractionDTO(
                interactionRef=item.interaction_ref,
                direction=item.direction.value,
                channel=item.channel,
                occurredAt=item.occurred_at,
                redactedBodyRef=item.redacted_body_ref,
                sourceRef=item.source_ref,
                externalMessageId=item.external_message_id,
            )
            for item in case.interactions
        ),
        drafts=tuple(
            ResponseDraftDTO(
                draftRef=item.draft_ref,
                version=item.version,
                channel=item.channel,
                brandVoiceVersion=item.brand_voice_version,
                bodyRef=item.body_ref,
                factualClaimRefs=item.factual_claim_refs,
                policyWarnings=item.policy_warnings,
                modelOrRuleVersion=item.model_or_rule_version,
                createdBy=item.created_by,
                createdAt=item.created_at,
                previewHash=item.preview_hash,
            )
            for item in case.drafts
        ),
        factRequests=_fact_requests(case),
        factResponses=_fact_responses(case),
        manualPublishAttestations=tuple(
            ManualAttestationDTO(
                channel=item.channel,
                publishedBy=item.published_by,
                publishedAt=item.published_at,
                externalReference=item.external_reference,
                draftVersion=item.draft_version,
                action=item.action.value,
            )
            for item in case.manual_publish_attestations
        ),
        resolutions=tuple(
            ResolutionDTO(
                code=item.code.value,
                humanAttestationRef=item.human_attestation_ref,
                resolvedBy=item.resolved_by,
                resolvedAt=item.resolved_at,
                followUpAt=item.follow_up_at,
            )
            for item in case.resolutions
        ),
        providerReceipts=tuple(
            ProviderReceiptDTO(
                receiptRef=item.receipt_ref,
                provider=item.provider,
                state=item.state.value,
                occurredAt=item.occurred_at,
                draftVersion=item.draft_version,
            )
            for item in case.provider_receipts
        ),
        reopenSignalRefs=case.reopen_signal_refs,
    )


def _manager_projection(case: CustomerCase) -> FeatureCaseProjection:
    attention = (
        UserAttention.IMMEDIATE
        if case.severity in {CaseSeverity.URGENT, CaseSeverity.CRITICAL}
        else UserAttention.DECISION
    )
    return FeatureCaseProjection(
        tenant_id=case.tenant_id,
        store_id=case.store_id,
        feature_id="F08",
        primary_capability_id="gro01",
        source_type="customer_case",
        source_ref=f"customer-case:{case.case_id}",
        goal_ref="goal:customer-recovery",
        title="고객 문의·불만 검토 필요",
        kind=ManagerCaseKind.EXCEPTION,
        severity=case.severity,
        user_attention=attention,
        owner_kind=case.owner_kind,
        owner_ref=case.owner_ref,
        observed_at=case.opened_at,
        stale_after=case.sla_due_at,
        source_watermark=f"customer-case-v{case.version}",
        confidence=1.0,
        confidence_basis="manual_or_exact_source_intake",
        data_source_mode=DataSourceMode.USER_INPUT,
        effect_capability=EffectCapability.PROPOSAL_ONLY,
        canonical_refs=(f"customer-case:{case.case_id}",),
        evidence_refs=case.source_refs,
        due_at=case.sla_due_at,
        next_action_kind=NextActionKind.REVIEW,
        next_action_label="고객 사건 검토",
    )


class PostgresCustomerCaseService:
    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._connect = conn_factory
        self._clock = clock or (lambda: datetime.now(UTC))
        self._repo = PostgresCustomerCaseRepository(conn_factory)
        self._case_projector = PostgresFeatureCaseProjector(conn_factory)

    def _scope(self, identity: ProductIdentity, store_id: str, *, write: bool) -> GucTenantScope:
        if write and identity.role not in _WRITE_ROLES:
            raise PermissionDenied("customer case mutation requires an operations manager role")
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                PostgresDashboardService._access(cur, identity, store_id)
                if write:
                    # 새 작업은 현재 유료 자격(F08)이 있어야 한다. 이미 저장된 사건의
                    # 목록·상세 조회는 해지 뒤에도 읽히게 둔다(`write=False`).
                    require_store_feature(cur, identity, store_id, feature="F08")
        return scope

    def _fact_response_scope(self, identity: ProductIdentity, store_id: str) -> GucTenantScope:
        if identity.role not in _FACT_RESPONSE_ROLES:
            raise PermissionDenied("fact response requires a scoped staff or manager role")
        if identity.role != "staff":
            return self._scope(identity, store_id, write=True)
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
                    "AND store_id=%s AND role='staff' AND status='active' FOR SHARE",
                    (identity.tenant_id, identity.actor_id, store_id),
                )
                if cur.fetchone() is None:
                    raise PermissionDenied("active staff membership is required")
                require_store_feature(cur, identity, store_id, feature="F08")
        return scope

    @staticmethod
    def _expected(case: CustomerCase, version: int) -> None:
        if case.version != version:
            raise CustomerCaseConflict("customer case version/store conflict")

    def _commit_with_case_transition(
        self,
        scope: GucTenantScope,
        *,
        store_id: str,
        desired: CustomerCase,
        expected_version: int,
        raw_quarantine_ref: str | None = None,
        target: CaseLifecycle,
        actor_ref: str,
        occurred_at: datetime,
        evidence_refs: tuple[str, ...],
        completion_attestation_ref: str | None = None,
        reopen_signal: str | None = None,
    ) -> CustomerCase:
        """사건 원장 저장과 매니저 Case 전이를 한 트랜잭션에서 확정한다(RM-06).

        둘을 따로 확정하면 그 사이에 worker가 죽거나 응답이 유실될 때 사건만 앞서간다.
        같은 요청을 다시 보내도 사건 버전 충돌이나 '이미 저장됨' 응답으로 끝나 전이를
        다시 만들지 못하므로 매니저 Case가 영구히 어긋난다.
        """

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                stored = self._repo.compare_and_set_in_transaction(
                    cur,
                    desired,
                    expected_version,
                    scope,
                    store_id=store_id,
                    raw_quarantine_ref=raw_quarantine_ref,
                )
                self._case_projector.transition_in_transaction(
                    cur,
                    _manager_projection(stored),
                    scope,
                    target=target,
                    actor_type="product_user",
                    actor_ref=actor_ref,
                    occurred_at=occurred_at,
                    evidence_refs=evidence_refs,
                    completion_attestation_ref=completion_attestation_ref,
                    reopen_signal=reopen_signal,
                )
                return stored

    def list(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        state_filter: CustomerCaseState | None,
    ) -> CustomerCaseListDTO:
        scope = self._scope(identity, store_id, write=False)
        return CustomerCaseListDTO(
            items=tuple(
                _summary(item)
                for item in self._repo.list(scope, store_id=store_id, state=state_filter, limit=100)
            )
        )

    def get(self, identity: ProductIdentity, *, store_id: str, case_id: str) -> CustomerCaseDTO:
        scope = self._scope(identity, store_id, write=False)
        return _detail(self._repo.load(case_id, scope, store_id=store_id))

    def intake(self, identity: ProductIdentity, body: ManualIntakeBody) -> CustomerCaseMutationDTO:
        store_id = str(body.store_id)
        scope = self._scope(identity, store_id, write=True)
        proposed = intake_manual_customer_case(
            case_id=str(uuid4()),
            tenant_id=identity.tenant_id,
            store_id=store_id,
            case_type=body.case_type,
            source_ref=body.source_ref,
            channel_ref=body.channel_ref,
            interaction_ref=str(uuid4()),
            redacted_body_ref=body.redacted_body_ref,
            occurred_at=body.occurred_at,
            sla_due_at=body.sla_due_at,
            owner_kind=_ownership(identity).kind,
            owner_ref=_ownership(identity).ref,
            severity=body.severity,
            sensitivity=body.sensitivity,
            customer_subject_ref=body.customer_subject_ref,
            order_or_reservation_refs=body.order_or_reservation_refs,
            external_message_id=body.external_message_id,
        )
        stored = self._repo.create(
            proposed,
            scope,
            store_id=store_id,
            raw_quarantine_ref=body.raw_quarantine_ref,
        )
        self._case_projector.project(
            _manager_projection(stored),
            scope,
            actor_type="product_user",
            actor_ref=identity.actor_id,
        )
        return CustomerCaseMutationDTO(
            item=_detail(stored), deduplicated=stored.case_id != proposed.case_id
        )

    def draft(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        body: DraftBody,
    ) -> CustomerCaseMutationDTO:
        scope = self._scope(identity, store_id, write=True)
        case = self._repo.load(case_id, scope, store_id=store_id)
        self._expected(case, body.expected_version)
        if body.channel not in case.channel_refs and body.channel not in {
            item.channel for item in case.interactions
        }:
            raise InvalidValue("draft channel is not linked to the customer case")
        if case.state is CustomerCaseState.RECEIVED:
            triaged = triage_customer_case(
                case,
                tenant_id=identity.tenant_id,
                store_id=store_id,
                occurred_at=body.created_at,
            )
            case = self._repo.compare_and_set(triaged, case.version, scope, store_id=store_id)
        draft_version = len(case.drafts) + 1
        preview_hash = canonical_payload_hash(
            {
                "body_sha256": body.body_sha256,
                "body_ref": body.body_ref,
                "case_id": case.case_id,
                "channel": body.channel,
                "draft_version": draft_version,
                "factual_claim_refs": list(body.factual_claim_refs),
                "policy_warnings": list(body.policy_warnings),
            }
        )
        desired = save_response_draft(
            case,
            expected_tenant_id=identity.tenant_id,
            expected_store_id=store_id,
            draft=ResponseDraftVersion(
                draft_ref=str(uuid4()),
                version=draft_version,
                channel=body.channel,
                brand_voice_version=body.brand_voice_version,
                body_ref=body.body_ref,
                factual_claim_refs=body.factual_claim_refs,
                policy_warnings=body.policy_warnings,
                model_or_rule_version=body.model_or_rule_version,
                created_by=identity.actor_id,
                created_at=body.created_at,
                preview_hash=preview_hash,
            ),
        )
        stored = self._repo.compare_and_set(desired, case.version, scope, store_id=store_id)
        return CustomerCaseMutationDTO(item=_detail(stored))

    def request_facts(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        body: FactRequestBody,
    ) -> CustomerCaseMutationDTO:
        scope = self._scope(identity, store_id, write=True)
        case = self._repo.load(case_id, scope, store_id=store_id)
        self._expected(case, body.expected_version)
        if case.state is CustomerCaseState.RECEIVED:
            triaged = triage_customer_case(
                case,
                tenant_id=identity.tenant_id,
                store_id=store_id,
                occurred_at=body.occurred_at,
            )
            case = self._repo.compare_and_set(triaged, case.version, scope, store_id=store_id)
        desired = request_customer_case_facts(
            case,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            request_id=str(uuid4()),
            requested_from=body.requested_from,
            question_bundle_ref=body.question_bundle_ref,
            purpose_ref=body.purpose_ref,
            requested_by=identity.actor_id,
            occurred_at=body.occurred_at,
        )
        return CustomerCaseMutationDTO(
            item=_detail(
                self._repo.compare_and_set(desired, case.version, scope, store_id=store_id)
            )
        )

    def respond_to_facts(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        body: FactResponseBody,
    ) -> FactResponseMutationDTO:
        scope = self._fact_response_scope(identity, store_id)
        case = self._repo.load(case_id, scope, store_id=store_id)
        response_ref = customer_fact_response_ref(
            case_id=case.case_id,
            fact_request_ref=body.fact_request_ref,
            idempotency_key=body.idempotency_key,
        )
        existing = next(
            (item for item in _fact_responses(case) if item.response_ref == response_ref),
            None,
        )
        if existing is not None:
            if (
                existing.fact_request_ref != body.fact_request_ref
                or existing.responded_by != identity.actor_id
                or existing.responded_at != body.occurred_at
                or existing.redacted_value_ref != body.redacted_value_ref
                or existing.redacted_evidence_refs != body.redacted_evidence_refs
            ):
                raise CustomerCaseConflict("fact response idempotency key was rebound")
            fact_request = next(
                item for item in _fact_requests(case) if item.request_ref == body.fact_request_ref
            )
            return FactResponseMutationDTO(
                caseId=case.case_id,
                state=case.state.value,
                version=case.version,
                factRequest=fact_request,
                factResponse=existing,
                deduplicated=True,
            )
        self._expected(case, body.expected_version)
        request_item = next(
            (
                item
                for item in case.interactions
                if item.interaction_ref == body.fact_request_ref
                and item.channel.startswith(FACT_REQUEST_CHANNEL_PREFIX)
            ),
            None,
        )
        if request_item is None:
            raise InvalidValue("fact response must link a fact request in this case")
        requested_from = request_item.channel.removeprefix(FACT_REQUEST_CHANNEL_PREFIX)
        is_manager = identity.role in _WRITE_ROLES
        if (requested_from == "staff" and identity.role != "staff") or (
            requested_from == "manager" and not is_manager
        ):
            raise PermissionDenied("fact response actor does not match the requested role")
        if requested_from == "system":
            raise PermissionDenied("system fact requests cannot use the product response API")
        desired = respond_to_customer_case_fact_request(
            case,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            fact_request_ref=body.fact_request_ref,
            redacted_value_ref=body.redacted_value_ref,
            redacted_evidence_refs=body.redacted_evidence_refs,
            responded_by=identity.actor_id,
            responded_as=requested_from,
            occurred_at=body.occurred_at,
            idempotency_key=body.idempotency_key,
        )
        stored = self._commit_with_case_transition(
            scope,
            store_id=store_id,
            desired=desired,
            expected_version=case.version,
            target=CaseLifecycle.ASSESSING,
            actor_ref=identity.actor_id,
            occurred_at=body.occurred_at,
            evidence_refs=(response_ref, *body.redacted_evidence_refs),
        )
        fact_response = next(
            item for item in _fact_responses(stored) if item.response_ref == response_ref
        )
        fact_request = next(
            item for item in _fact_requests(stored) if item.request_ref == body.fact_request_ref
        )
        return FactResponseMutationDTO(
            caseId=stored.case_id,
            state=stored.state.value,
            version=stored.version,
            factRequest=fact_request,
            factResponse=fact_response,
        )

    def attest(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        body: ManualAttestationBody,
    ) -> CustomerCaseMutationDTO:
        scope = self._scope(identity, store_id, write=True)
        case = self._repo.load(case_id, scope, store_id=store_id)
        self._expected(case, body.expected_version)
        attested = attest_manual_case_response(
            case,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            channel=body.channel,
            actor_ref=identity.actor_id,
            occurred_at=body.published_at,
            external_reference=body.external_reference,
            draft_version=body.draft_version,
            action=body.action,
        )
        # 응답을 기록한 사건은 고객 확인 대기로 간다. 고객 확인이나 회신 없음 사유 없이는
        # 답변류 사유로 종결할 수 없다(`resolve_customer_case`).
        waiting = await_customer_response(
            attested,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            occurred_at=body.published_at,
        )
        # 두 상태는 한 트랜잭션에서 적용한다. 중간 상태에서 멈추면 회신 없음 사유가 닿지 않는다.
        stored = self._repo.compare_and_set_steps(
            (attested, waiting), case.version, scope, store_id=store_id
        )
        return CustomerCaseMutationDTO(item=_detail(stored))

    def reopen(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        body: ReopenBody,
    ) -> CustomerCaseMutationDTO:
        scope = self._scope(identity, store_id, write=True)
        case = self._repo.load(case_id, scope, store_id=store_id)
        self._expected(case, body.expected_version)
        if body.occurred_at.utcoffset() is None:
            raise InvalidValue("customer reply time must be timezone-aware")
        if body.occurred_at > self._clock() + _REPLY_CLOCK_SKEW:
            raise InvalidValue("customer reply cannot be dated in the future")
        desired = record_customer_response(
            case,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            interaction_ref=str(uuid4()),
            channel=body.channel,
            redacted_body_ref=body.redacted_body_ref,
            source_ref=body.source_ref,
            occurred_at=body.occurred_at,
            completion_contract=CompletionContract(
                reopen_signals=frozenset({CUSTOMER_REPLY_SIGNAL})
            ),
            external_message_id=body.external_message_id,
        )
        stored = self._commit_with_case_transition(
            scope,
            store_id=store_id,
            desired=desired,
            expected_version=case.version,
            raw_quarantine_ref=body.raw_quarantine_ref,
            target=CaseLifecycle.ASSESSING,
            actor_ref=identity.actor_id,
            occurred_at=body.occurred_at,
            evidence_refs=(desired.reopen_signal_refs[-1],),
            reopen_signal=CUSTOMER_REPLY_SIGNAL,
        )
        return CustomerCaseMutationDTO(item=_detail(stored))

    def resolve(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        case_id: str,
        body: ResolveBody,
    ) -> CustomerCaseMutationDTO:
        scope = self._scope(identity, store_id, write=True)
        case = self._repo.load(case_id, scope, store_id=store_id)
        self._expected(case, body.expected_version)
        required_facts = (
            frozenset({"manual_response_attested"}) if body.code in _RESPONSE_CODES else frozenset()
        )
        desired = close_customer_case(
            case,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            code=body.code,
            actor_ref=identity.actor_id,
            human_attestation_ref=body.human_attestation_ref,
            occurred_at=body.occurred_at,
            completion_contract=CompletionContract(
                required_facts=required_facts,
                human_attestation_required=True,
            ),
            facts=frozenset(body.fact_refs),
        )
        stored = self._commit_with_case_transition(
            scope,
            store_id=store_id,
            desired=desired,
            expected_version=case.version,
            target=CaseLifecycle.RESOLVED,
            actor_ref=identity.actor_id,
            occurred_at=body.occurred_at,
            evidence_refs=body.fact_refs,
            completion_attestation_ref=body.human_attestation_ref,
        )
        return CustomerCaseMutationDTO(item=_detail(stored))


def create_customer_case_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresCustomerCaseService | None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "customer case identity verification unavailable",
        )

    def configured() -> PostgresCustomerCaseService:
        if service is None:
            raise HTTPException(status_code=503, detail="customer_cases_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, (PermissionDenied, CrossTenantAccess)):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, KeyError):
            raise HTTPException(status_code=404, detail="customer_case_not_found") from exc
        if isinstance(exc, CustomerCaseConflict):
            raise HTTPException(status_code=409, detail="customer_case_conflict") from exc
        if isinstance(exc, (InvalidValue, IllegalTransition)):
            raise HTTPException(status_code=422, detail="invalid_customer_case_state") from exc
        raise exc

    @router.post(
        "/v1/customer-cases",
        response_model=CustomerCaseMutationDTO,
        status_code=status.HTTP_201_CREATED,
    )
    def intake(request: Request, body: ManualIntakeBody) -> CustomerCaseMutationDTO:
        try:
            return configured().intake(identity(request), body)
        except Exception as exc:
            translate(exc)

    @router.get("/v1/customer-cases", response_model=CustomerCaseListDTO)
    def list_cases(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        state_filter: Annotated[CustomerCaseState | None, Query(alias="state")] = None,
    ) -> CustomerCaseListDTO:
        try:
            return configured().list(
                identity(request),
                store_id=str(store_id),
                state_filter=state_filter,
            )
        except Exception as exc:
            translate(exc)

    @router.get("/v1/customer-cases/{case_id}", response_model=CustomerCaseDTO)
    def detail(
        case_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> CustomerCaseDTO:
        try:
            return configured().get(identity(request), store_id=str(store_id), case_id=str(case_id))
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/customer-cases/{case_id}/fact-requests",
        response_model=CustomerCaseMutationDTO,
    )
    def request_facts(
        case_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: FactRequestBody,
    ) -> CustomerCaseMutationDTO:
        try:
            return configured().request_facts(
                identity(request),
                store_id=str(store_id),
                case_id=str(case_id),
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/customer-cases/{case_id}/fact-responses",
        response_model=FactResponseMutationDTO,
    )
    def respond_to_facts(
        case_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: FactResponseBody,
    ) -> FactResponseMutationDTO:
        try:
            return configured().respond_to_facts(
                identity(request),
                store_id=str(store_id),
                case_id=str(case_id),
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/customer-cases/{case_id}/drafts",
        response_model=CustomerCaseMutationDTO,
    )
    def draft(
        case_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: DraftBody,
    ) -> CustomerCaseMutationDTO:
        try:
            return configured().draft(
                identity(request),
                store_id=str(store_id),
                case_id=str(case_id),
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/customer-cases/{case_id}/manual-publish-attestations",
        response_model=CustomerCaseMutationDTO,
    )
    def attest(
        case_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: ManualAttestationBody,
    ) -> CustomerCaseMutationDTO:
        try:
            return configured().attest(
                identity(request),
                store_id=str(store_id),
                case_id=str(case_id),
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/customer-cases/{case_id}/customer-response",
        response_model=CustomerCaseMutationDTO,
    )
    def reopen(
        case_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: ReopenBody,
    ) -> CustomerCaseMutationDTO:
        try:
            return configured().reopen(
                identity(request),
                store_id=str(store_id),
                case_id=str(case_id),
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/customer-cases/{case_id}/resolve",
        response_model=CustomerCaseMutationDTO,
    )
    def resolve(
        case_id: UUID,
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        body: ResolveBody,
    ) -> CustomerCaseMutationDTO:
        try:
            return configured().resolve(
                identity(request),
                store_id=str(store_id),
                case_id=str(case_id),
                body=body,
            )
        except Exception as exc:
            translate(exc)

    return router


__all__ = [
    "CustomerCaseDTO",
    "FactResponseMutationDTO",
    "PostgresCustomerCaseService",
    "create_customer_case_router",
]
