"""Bounded F08 customer inquiry/review lifecycle (PLAN_40E, PLAN_42)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from src.domain.entities.manager_case import CompletionContract, CompletionEvidence
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue
from src.domain.services.capability_catalog import require_capability
from src.domain.value_objects.identifiers import StoreId, TenantId
from src.domain.value_objects.manager import CaseOwnerKind, CaseSeverity


class CustomerCaseType(StrEnum):
    INQUIRY = "inquiry"
    REVIEW_ISSUE = "review_issue"


class CustomerCaseSensitivity(StrEnum):
    NORMAL = "normal"
    SENSITIVE = "sensitive"
    HIGH = "high"


class CustomerCaseState(StrEnum):
    RECEIVED = "received"
    TRIAGED = "triaged"
    FACTS_REQUESTED = "facts_requested"
    DRAFT_READY = "draft_ready"
    AWAITING_RESPONSE_APPROVAL = "awaiting_response_approval"
    PUBLISHED_MANUALLY_ATTESTED = "published_manually_attested"
    PUBLISH_PROVIDER_ACCEPTED = "publish_provider_accepted"
    PUBLISH_PROVIDER_DELIVERED = "publish_provider_delivered"
    WAITING_CUSTOMER = "waiting_customer"
    RESOLVED = "resolved"
    REOPENED = "reopened"
    NEEDS_SCOPED_SPECIALIST_OR_OWNER = "needs_scoped_specialist_or_owner"


class InteractionDirection(StrEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class ManualResponseKind(StrEnum):
    PUBLISH = "publish"
    RESPONSE = "response"


class ProviderReceiptState(StrEnum):
    ACCEPTED = "accepted"
    DELIVERED = "delivered"


class CustomerResolutionCode(StrEnum):
    ANSWERED = "answered"
    CORRECTED = "corrected"
    REPLACED_MANUALLY = "replaced_manually"
    REFUNDED_MANUALLY = "refunded_manually"
    NO_RESPONSE = "no_response"
    INVALID = "invalid"


FACT_REQUEST_REF_PREFIX = "fact-request:"
FACT_REQUEST_CHANNEL_PREFIX = "internal_fact_request:"
FACT_REQUEST_TARGETS = frozenset({"staff", "manager", "system"})
FACT_RESPONSE_REF_PREFIX = "fact-response:"
FACT_RESPONSE_CHANNEL_PREFIX = "internal_fact_response:"
FACT_RESPONSE_EVIDENCE_REF_PREFIX = "fact-response-evidence:"
FACT_RESPONSE_EVIDENCE_CHANNEL = "internal_fact_response_evidence"

CUSTOMER_REPLY_SIGNAL = "customer_reply"
"""재오픈 신호의 종류. 신호 인스턴스는 요청자가 고르지 않고 서버가 확인한 고객 상호작용에서
`customer_reply_signal_ref` 로 유도한다. 완료 계약은 이 종류만 등록한다."""


def _required(value: str, label: str) -> None:
    if not value or not value.strip():
        raise InvalidValue(f"{label} is required")


def _aware(value: datetime | None, label: str) -> None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise InvalidValue(f"{label} must be timezone-aware")


def _uuid(value: str, label: str) -> None:
    try:
        UUID(value)
    except (TypeError, ValueError, AttributeError) as exc:
        raise InvalidValue(f"{label} must be a UUID") from exc


def _refs(values: tuple[str, ...], label: str, *, required: bool = False) -> None:
    if required and not values:
        raise InvalidValue(f"{label} must not be empty")
    if any(not value or not value.strip() for value in values):
        raise InvalidValue(f"{label} must contain non-empty refs")
    if len(values) != len(set(values)):
        raise InvalidValue(f"{label} must be unique")


@dataclass(frozen=True)
class CustomerInteraction:
    interaction_ref: str
    direction: InteractionDirection
    channel: str
    occurred_at: datetime
    redacted_body_ref: str
    source_ref: str
    external_message_id: str | None = None
    manual_attestation_ref: str | None = None

    def __post_init__(self) -> None:
        for value, label in (
            (self.interaction_ref, "interaction_ref"),
            (self.channel, "channel"),
            (self.redacted_body_ref, "redacted_body_ref"),
            (self.source_ref, "source_ref"),
        ):
            _required(value, label)
        # 🔴 **접두사 검사가 없었다** (PLAN_50 Phase 4 · 2026-08-17). `_required` 는
        #    "비어있지 않음" 만 보므로 고객이 보낸 원문이 그대로 실려도 통과했다 —
        #    PII 검사가 이 경로에 아예 걸리지 않는다는 뜻이다.
        #    선례는 `incident.py:250-251` 이고 같은 문장을 쓴다.
        #    ⚠️ 이 클래스는 저장소 읽기(`customer_case_repository.py`)에서도 재구성되므로,
        #    이 검사는 **저장된 값도 이 모양이어야 한다**는 선언이다. 그래서 DB CHECK 는
        #    걸지 않았다(기존 행이 어긋나면 마이그레이션이 실패한다) — 인입에서 막는다.
        if not self.redacted_body_ref.startswith("redacted:"):
            raise InvalidValue("interaction body must be a redacted reference")
        if not isinstance(self.direction, InteractionDirection):
            raise InvalidValue("direction must use canonical vocabulary")
        _aware(self.occurred_at, "occurred_at")
        if self.external_message_id is not None:
            _required(self.external_message_id, "external_message_id")
        if self.manual_attestation_ref is not None:
            _required(self.manual_attestation_ref, "manual_attestation_ref")


@dataclass(frozen=True)
class ResponseDraftVersion:
    draft_ref: str
    version: int
    channel: str
    brand_voice_version: str
    body_ref: str
    factual_claim_refs: tuple[str, ...]
    policy_warnings: tuple[str, ...]
    model_or_rule_version: str
    created_by: str
    created_at: datetime
    preview_hash: str

    def __post_init__(self) -> None:
        for value, label in (
            (self.draft_ref, "draft_ref"),
            (self.channel, "channel"),
            (self.brand_voice_version, "brand_voice_version"),
            (self.body_ref, "body_ref"),
            (self.model_or_rule_version, "model_or_rule_version"),
            (self.created_by, "created_by"),
        ):
            _required(value, label)
        if self.version < 1:
            raise InvalidValue("draft version must be positive")
        _refs(self.factual_claim_refs, "factual_claim_refs")
        _refs(self.policy_warnings, "policy_warnings")
        _aware(self.created_at, "created_at")
        if len(self.preview_hash) != 64 or any(
            character not in "0123456789abcdef" for character in self.preview_hash
        ):
            raise InvalidValue("preview_hash must be a lowercase sha256")


@dataclass(frozen=True)
class ManualPublishAttestation:
    channel: str
    published_by: str
    published_at: datetime
    external_reference: str
    draft_version: int
    action: ManualResponseKind
    manual: Literal[True] = True

    def __post_init__(self) -> None:
        for value, label in (
            (self.channel, "channel"),
            (self.published_by, "published_by"),
            (self.external_reference, "external_reference"),
        ):
            _required(value, label)
        _aware(self.published_at, "published_at")
        if self.draft_version < 1:
            raise InvalidValue("draft_version must be positive")
        if not isinstance(self.action, ManualResponseKind):
            raise InvalidValue("action must use canonical vocabulary")
        if self.manual is not True:
            raise InvalidValue("manual publish attestation cannot claim provider evidence")


@dataclass(frozen=True)
class ProviderPublishReceipt:
    receipt_ref: str
    provider: str
    state: ProviderReceiptState
    occurred_at: datetime
    draft_version: int

    def __post_init__(self) -> None:
        _required(self.receipt_ref, "receipt_ref")
        _required(self.provider, "provider")
        if not isinstance(self.state, ProviderReceiptState):
            raise InvalidValue("provider receipt state must use canonical vocabulary")
        _aware(self.occurred_at, "occurred_at")
        if self.draft_version < 1:
            raise InvalidValue("draft_version must be positive")


@dataclass(frozen=True)
class CustomerResolution:
    code: CustomerResolutionCode
    human_attestation_ref: str
    resolved_by: str
    resolved_at: datetime
    follow_up_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.code, CustomerResolutionCode):
            raise InvalidValue("resolution code must use canonical vocabulary")
        _required(self.human_attestation_ref, "human_attestation_ref")
        _required(self.resolved_by, "resolved_by")
        _aware(self.resolved_at, "resolved_at")
        _aware(self.follow_up_at, "follow_up_at")
        if self.follow_up_at is not None and self.follow_up_at < self.resolved_at:
            raise InvalidValue("follow_up_at cannot precede resolved_at")


@dataclass(frozen=True)
class CustomerCase:
    case_id: str
    tenant_id: str
    store_id: str
    case_type: CustomerCaseType
    customer_subject_ref: str | None
    order_or_reservation_refs: tuple[str, ...]
    source_refs: tuple[str, ...]
    channel_refs: tuple[str, ...]
    severity: CaseSeverity
    sensitivity: CustomerCaseSensitivity
    sla_due_at: datetime
    state: CustomerCaseState
    owner_kind: CaseOwnerKind
    owner_ref: str
    interactions: tuple[CustomerInteraction, ...]
    drafts: tuple[ResponseDraftVersion, ...]
    manual_publish_attestations: tuple[ManualPublishAttestation, ...]
    provider_receipts: tuple[ProviderPublishReceipt, ...]
    resolutions: tuple[CustomerResolution, ...]
    reopen_signal_refs: tuple[str, ...]
    connector_ref: str | None
    feature_id: str
    capability_id: str
    version: int
    opened_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        _uuid(self.case_id, "case_id")
        TenantId(self.tenant_id)
        StoreId(self.store_id)
        for value, expected, label in (
            (self.case_type, CustomerCaseType, "case_type"),
            (self.severity, CaseSeverity, "severity"),
            (self.sensitivity, CustomerCaseSensitivity, "sensitivity"),
            (self.state, CustomerCaseState, "state"),
            (self.owner_kind, CaseOwnerKind, "owner_kind"),
        ):
            if not isinstance(value, expected):
                raise InvalidValue(f"{label} must use canonical vocabulary")
        _required(self.owner_ref, "owner_ref")
        if self.customer_subject_ref is not None:
            _required(self.customer_subject_ref, "customer_subject_ref")
        for values, label in (
            (self.order_or_reservation_refs, "order_or_reservation_refs"),
            (self.source_refs, "source_refs"),
            (self.channel_refs, "channel_refs"),
            (self.reopen_signal_refs, "reopen_signal_refs"),
        ):
            _refs(values, label, required=label in {"source_refs", "channel_refs"})
        if self.connector_ref is not None:
            _required(self.connector_ref, "connector_ref")
        definition = require_capability(self.capability_id)
        if self.feature_id != "F08" or self.capability_id != "gro01":
            raise InvalidValue("customer case authority must be gro01/F08")
        if self.feature_id not in definition.feature_ids:
            raise InvalidValue("capability does not own customer case feature")
        if self.version < 1:
            raise InvalidValue("case version must be positive")
        for timestamp, label in (
            (self.sla_due_at, "sla_due_at"),
            (self.opened_at, "opened_at"),
            (self.updated_at, "updated_at"),
        ):
            _aware(timestamp, label)
        if self.sla_due_at <= self.opened_at:
            raise InvalidValue("sla_due_at must follow opened_at")
        if self.updated_at < self.opened_at:
            raise InvalidValue("updated_at cannot precede opened_at")
        if not self.interactions:
            raise InvalidValue("customer case requires an intake interaction")
        if self.state is CustomerCaseState.RESOLVED and not self.resolutions:
            raise InvalidValue("resolved customer case requires closure evidence")
        if (
            self.state
            in {
                CustomerCaseState.DRAFT_READY,
                CustomerCaseState.AWAITING_RESPONSE_APPROVAL,
                CustomerCaseState.PUBLISHED_MANUALLY_ATTESTED,
                CustomerCaseState.PUBLISH_PROVIDER_ACCEPTED,
                CustomerCaseState.PUBLISH_PROVIDER_DELIVERED,
            }
            and not self.drafts
        ):
            raise InvalidValue("response state requires a stored draft")
        if (
            self.state is CustomerCaseState.PUBLISHED_MANUALLY_ATTESTED
            and not self.manual_publish_attestations
        ):
            raise InvalidValue("manual published state requires manual attestation")
        required_provider_state = {
            CustomerCaseState.PUBLISH_PROVIDER_ACCEPTED: ProviderReceiptState.ACCEPTED,
            CustomerCaseState.PUBLISH_PROVIDER_DELIVERED: ProviderReceiptState.DELIVERED,
        }.get(self.state)
        if required_provider_state is not None:
            if self.connector_ref is None or not any(
                receipt.state is required_provider_state for receipt in self.provider_receipts
            ):
                raise InvalidValue("provider state requires its typed provider receipt")
        if self.state is CustomerCaseState.WAITING_CUSTOMER and _last_response_at(self) is None:
            raise InvalidValue("waiting_customer requires recorded response evidence")


_ALLOWED: dict[CustomerCaseState, frozenset[CustomerCaseState]] = {
    CustomerCaseState.RECEIVED: frozenset(
        {
            CustomerCaseState.TRIAGED,
            CustomerCaseState.NEEDS_SCOPED_SPECIALIST_OR_OWNER,
        }
    ),
    CustomerCaseState.TRIAGED: frozenset(
        {
            CustomerCaseState.FACTS_REQUESTED,
            CustomerCaseState.DRAFT_READY,
            CustomerCaseState.RESOLVED,
            CustomerCaseState.NEEDS_SCOPED_SPECIALIST_OR_OWNER,
        }
    ),
    CustomerCaseState.FACTS_REQUESTED: frozenset(
        {
            CustomerCaseState.TRIAGED,
            CustomerCaseState.DRAFT_READY,
            CustomerCaseState.NEEDS_SCOPED_SPECIALIST_OR_OWNER,
        }
    ),
    CustomerCaseState.DRAFT_READY: frozenset(
        {
            CustomerCaseState.AWAITING_RESPONSE_APPROVAL,
            CustomerCaseState.PUBLISHED_MANUALLY_ATTESTED,
            CustomerCaseState.NEEDS_SCOPED_SPECIALIST_OR_OWNER,
        }
    ),
    CustomerCaseState.AWAITING_RESPONSE_APPROVAL: frozenset(
        {
            CustomerCaseState.PUBLISHED_MANUALLY_ATTESTED,
            CustomerCaseState.PUBLISH_PROVIDER_ACCEPTED,
            CustomerCaseState.NEEDS_SCOPED_SPECIALIST_OR_OWNER,
        }
    ),
    CustomerCaseState.PUBLISHED_MANUALLY_ATTESTED: frozenset(
        {
            CustomerCaseState.WAITING_CUSTOMER,
            CustomerCaseState.RESOLVED,
            CustomerCaseState.REOPENED,
        }
    ),
    CustomerCaseState.PUBLISH_PROVIDER_ACCEPTED: frozenset(
        {
            CustomerCaseState.PUBLISH_PROVIDER_DELIVERED,
            CustomerCaseState.NEEDS_SCOPED_SPECIALIST_OR_OWNER,
        }
    ),
    CustomerCaseState.PUBLISH_PROVIDER_DELIVERED: frozenset(
        {
            CustomerCaseState.WAITING_CUSTOMER,
            CustomerCaseState.RESOLVED,
            CustomerCaseState.REOPENED,
        }
    ),
    CustomerCaseState.WAITING_CUSTOMER: frozenset(
        {CustomerCaseState.RESOLVED, CustomerCaseState.REOPENED}
    ),
    CustomerCaseState.RESOLVED: frozenset({CustomerCaseState.REOPENED}),
    CustomerCaseState.REOPENED: frozenset(
        {
            CustomerCaseState.TRIAGED,
            CustomerCaseState.FACTS_REQUESTED,
            CustomerCaseState.DRAFT_READY,
            CustomerCaseState.NEEDS_SCOPED_SPECIALIST_OR_OWNER,
        }
    ),
    CustomerCaseState.NEEDS_SCOPED_SPECIALIST_OR_OWNER: frozenset({CustomerCaseState.TRIAGED}),
}


def _scope(case: CustomerCase, tenant_id: str, store_id: str) -> None:
    if case.tenant_id != tenant_id or case.store_id != store_id:
        raise CrossTenantAccess("customer case tenant/store scope mismatch")


def _is_customer_channel(channel: str) -> bool:
    """고객과 오가는 채널인가. 내부 사실 확인 채널은 고객 신호가 될 수 없다."""

    return not (
        channel.startswith(FACT_REQUEST_CHANNEL_PREFIX)
        or channel.startswith(FACT_RESPONSE_CHANNEL_PREFIX)
        or channel == FACT_RESPONSE_EVIDENCE_CHANNEL
    )


def _last_response_at(case: CustomerCase) -> datetime | None:
    """고객에게 나간 마지막 응답의 시각. 수기 게시 진술과 공급자 전달 영수증만 센다."""

    moments = [item.published_at for item in case.manual_publish_attestations]
    moments.extend(
        item.occurred_at
        for item in case.provider_receipts
        if item.state is ProviderReceiptState.DELIVERED
    )
    return max(moments, default=None)


def customer_reply_signal_ref(interaction: CustomerInteraction) -> str:
    """고객 회신 신호의 서버 유도 참조. 외부 메시지 id 가 없으면 서버가 만든 상호작용 id 를 쓴다."""

    identity = interaction.external_message_id or interaction.interaction_ref
    return f"{CUSTOMER_REPLY_SIGNAL}:{interaction.channel}:{identity}"


def has_customer_reply_since_last_response(case: CustomerCase) -> bool:
    """마지막 응답 뒤에 고객 채널로 들어온 상호작용이 기록되어 있는가.

    응답을 한 번도 기록하지 않았다면 거짓이다. 내부 사실 확인 답변은 고객 확인이 아니다.
    """

    last_response = _last_response_at(case)
    if last_response is None:
        return False
    return any(
        item.direction is InteractionDirection.INBOUND
        and _is_customer_channel(item.channel)
        and item.occurred_at > last_response
        for item in case.interactions
    )


def _assert_new_customer_reply(case: CustomerCase, interaction: CustomerInteraction) -> None:
    """고객 회신이 이 사건의 기록과 대조해 새 신호인지 확인한다."""

    known_channels = {
        *case.channel_refs,
        *(item.channel for item in case.interactions if _is_customer_channel(item.channel)),
    }
    if not _is_customer_channel(interaction.channel) or interaction.channel not in known_channels:
        raise IllegalTransition("customer reply channel is not linked to the case")
    anchors = [
        moment
        for moment in (
            _last_response_at(case),
            max((item.resolved_at for item in case.resolutions), default=None),
        )
        if moment is not None
    ]
    if anchors and interaction.occurred_at <= max(anchors):
        raise IllegalTransition("customer reply must be newer than the last response or closure")
    if any(
        item.redacted_body_ref == interaction.redacted_body_ref
        or item.source_ref == interaction.source_ref
        for item in case.interactions
    ):
        raise IllegalTransition("customer reply replays an earlier message")


def _advance(
    case: CustomerCase,
    target: CustomerCaseState,
    occurred_at: datetime,
    *,
    interactions: tuple[CustomerInteraction, ...] | None = None,
    drafts: tuple[ResponseDraftVersion, ...] | None = None,
    manual_publish_attestations: tuple[ManualPublishAttestation, ...] | None = None,
    provider_receipts: tuple[ProviderPublishReceipt, ...] | None = None,
    resolutions: tuple[CustomerResolution, ...] | None = None,
    reopen_signal_refs: tuple[str, ...] | None = None,
) -> CustomerCase:
    _aware(occurred_at, "occurred_at")
    if occurred_at < case.updated_at:
        raise IllegalTransition("customer case audit clock cannot move backwards")
    if target not in _ALLOWED[case.state]:
        raise IllegalTransition(f"{case.state.value} -> {target.value} is not allowed")
    return replace(
        case,
        state=target,
        interactions=case.interactions if interactions is None else interactions,
        drafts=case.drafts if drafts is None else drafts,
        manual_publish_attestations=(
            case.manual_publish_attestations
            if manual_publish_attestations is None
            else manual_publish_attestations
        ),
        provider_receipts=(
            case.provider_receipts if provider_receipts is None else provider_receipts
        ),
        resolutions=case.resolutions if resolutions is None else resolutions,
        reopen_signal_refs=(
            case.reopen_signal_refs if reopen_signal_refs is None else reopen_signal_refs
        ),
        version=case.version + 1,
        updated_at=occurred_at,
    )


def open_customer_case(
    *,
    case_id: str,
    tenant_id: str,
    store_id: str,
    case_type: CustomerCaseType,
    customer_subject_ref: str | None,
    order_or_reservation_refs: tuple[str, ...],
    source_refs: tuple[str, ...],
    channel_refs: tuple[str, ...],
    severity: CaseSeverity,
    sensitivity: CustomerCaseSensitivity,
    sla_due_at: datetime,
    owner_kind: CaseOwnerKind,
    owner_ref: str,
    intake_interaction: CustomerInteraction,
    opened_at: datetime,
    connector_ref: str | None = None,
    feature_id: str = "F08",
    capability_id: str = "gro01",
) -> CustomerCase:
    return CustomerCase(
        case_id=case_id,
        tenant_id=tenant_id,
        store_id=store_id,
        case_type=case_type,
        customer_subject_ref=customer_subject_ref,
        order_or_reservation_refs=order_or_reservation_refs,
        source_refs=source_refs,
        channel_refs=channel_refs,
        severity=severity,
        sensitivity=sensitivity,
        sla_due_at=sla_due_at,
        state=CustomerCaseState.RECEIVED,
        owner_kind=owner_kind,
        owner_ref=owner_ref,
        interactions=(intake_interaction,),
        drafts=(),
        manual_publish_attestations=(),
        provider_receipts=(),
        resolutions=(),
        reopen_signal_refs=(),
        connector_ref=connector_ref,
        feature_id=feature_id,
        capability_id=capability_id,
        version=1,
        opened_at=opened_at,
        updated_at=opened_at,
    )


def transition_customer_case(
    case: CustomerCase,
    *,
    expected_tenant_id: str,
    expected_store_id: str,
    target: CustomerCaseState,
    occurred_at: datetime,
) -> CustomerCase:
    """Advance states without side-effect evidence; evidence states use dedicated helpers."""

    _scope(case, expected_tenant_id, expected_store_id)
    if target in {
        CustomerCaseState.DRAFT_READY,
        CustomerCaseState.PUBLISHED_MANUALLY_ATTESTED,
        CustomerCaseState.PUBLISH_PROVIDER_ACCEPTED,
        CustomerCaseState.PUBLISH_PROVIDER_DELIVERED,
        CustomerCaseState.RESOLVED,
        CustomerCaseState.REOPENED,
    }:
        raise IllegalTransition("target requires its typed evidence helper")
    return _advance(case, target, occurred_at)


def record_customer_fact_request(
    case: CustomerCase,
    *,
    expected_tenant_id: str,
    expected_store_id: str,
    request: CustomerInteraction,
) -> CustomerCase:
    """Persist a scoped question bundle as an internal interaction, never as a send."""

    _scope(case, expected_tenant_id, expected_store_id)
    target = request.channel.removeprefix(FACT_REQUEST_CHANNEL_PREFIX)
    if (
        not request.interaction_ref.startswith(FACT_REQUEST_REF_PREFIX)
        or request.direction is not InteractionDirection.OUTBOUND
        or not request.channel.startswith(FACT_REQUEST_CHANNEL_PREFIX)
        or target not in FACT_REQUEST_TARGETS
        or request.external_message_id is not None
        or request.manual_attestation_ref is None
    ):
        raise InvalidValue("fact request must be a scoped internal interaction")
    if any(item.interaction_ref == request.interaction_ref for item in case.interactions):
        raise IllegalTransition("fact request ref must be unique")
    return _advance(
        case,
        CustomerCaseState.FACTS_REQUESTED,
        request.occurred_at,
        interactions=(*case.interactions, request),
    )


def record_customer_fact_response(
    case: CustomerCase,
    *,
    expected_tenant_id: str,
    expected_store_id: str,
    response: CustomerInteraction,
    evidence: tuple[CustomerInteraction, ...],
) -> CustomerCase:
    """Append one purpose-bound response and its redacted evidence refs."""

    _scope(case, expected_tenant_id, expected_store_id)
    if case.state is not CustomerCaseState.FACTS_REQUESTED:
        raise IllegalTransition("fact response requires facts_requested state")
    request = next(
        (
            item
            for item in case.interactions
            if item.interaction_ref == response.source_ref
            and item.interaction_ref.startswith(FACT_REQUEST_REF_PREFIX)
            and item.channel.startswith(FACT_REQUEST_CHANNEL_PREFIX)
        ),
        None,
    )
    if request is None:
        raise InvalidValue("fact response must link an exact case fact request")
    target = request.channel.removeprefix(FACT_REQUEST_CHANNEL_PREFIX)
    if (
        not response.interaction_ref.startswith(FACT_RESPONSE_REF_PREFIX)
        or response.direction is not InteractionDirection.INBOUND
        or response.channel != f"{FACT_RESPONSE_CHANNEL_PREFIX}{target}"
        or not response.redacted_body_ref.startswith("redacted:")
        or response.external_message_id is not None
        or response.manual_attestation_ref is None
        or not evidence
    ):
        raise InvalidValue("fact response must be scoped, redacted, and internally attested")
    if any(item.interaction_ref == response.interaction_ref for item in case.interactions):
        raise IllegalTransition("fact response ref must be unique")
    if response.occurred_at < case.updated_at:
        raise IllegalTransition("customer case audit clock cannot move backwards")
    if len({item.redacted_body_ref for item in evidence}) != len(evidence):
        raise InvalidValue("fact response evidence refs must be unique")
    for item in evidence:
        if (
            not item.interaction_ref.startswith(FACT_RESPONSE_EVIDENCE_REF_PREFIX)
            or item.direction is not InteractionDirection.INBOUND
            or item.channel != FACT_RESPONSE_EVIDENCE_CHANNEL
            or item.source_ref != response.interaction_ref
            or item.occurred_at != response.occurred_at
            or not item.redacted_body_ref.startswith("redacted:")
            or item.external_message_id is not None
            or item.manual_attestation_ref != response.manual_attestation_ref
        ):
            raise InvalidValue("fact response evidence must be a linked redacted ref")
    appended = (response, *evidence)
    refs = [item.interaction_ref for item in (*case.interactions, *appended)]
    if len(refs) != len(set(refs)):
        raise IllegalTransition("fact response evidence refs must be unique")
    request_refs = {
        item.interaction_ref
        for item in case.interactions
        if item.interaction_ref.startswith(FACT_REQUEST_REF_PREFIX)
        and item.channel.startswith(FACT_REQUEST_CHANNEL_PREFIX)
    }
    answered_refs = {
        item.source_ref
        for item in (*case.interactions, response)
        if item.interaction_ref.startswith(FACT_RESPONSE_REF_PREFIX)
        and item.channel.startswith(FACT_RESPONSE_CHANNEL_PREFIX)
    }
    interactions = (*case.interactions, *appended)
    if request_refs <= answered_refs:
        return _advance(
            case,
            CustomerCaseState.TRIAGED,
            response.occurred_at,
            interactions=interactions,
        )
    return replace(
        case,
        interactions=interactions,
        version=case.version + 1,
        updated_at=response.occurred_at,
    )


def save_response_draft(
    case: CustomerCase,
    *,
    expected_tenant_id: str,
    expected_store_id: str,
    draft: ResponseDraftVersion,
) -> CustomerCase:
    _scope(case, expected_tenant_id, expected_store_id)
    if not _is_customer_channel(draft.channel):
        raise InvalidValue("a response draft must be written for a customer channel")
    if draft.version != len(case.drafts) + 1:
        raise IllegalTransition("response draft version must be contiguous")
    if any(item.draft_ref == draft.draft_ref for item in case.drafts):
        raise IllegalTransition("response draft ref must be unique")
    return _advance(
        case,
        CustomerCaseState.DRAFT_READY,
        draft.created_at,
        drafts=(*case.drafts, draft),
    )


def record_manual_publish_attestation(
    case: CustomerCase,
    *,
    expected_tenant_id: str,
    expected_store_id: str,
    attestation: ManualPublishAttestation,
) -> CustomerCase:
    _scope(case, expected_tenant_id, expected_store_id)
    drafted = next((d for d in case.drafts if d.version == attestation.draft_version), None)
    if drafted is None:
        raise IllegalTransition("manual attestation must reference a stored draft version")
    if drafted.channel != attestation.channel:
        raise IllegalTransition(
            "manual attestation must name the channel its draft was written for"
        )
    if any(
        item.external_reference == attestation.external_reference
        for item in case.manual_publish_attestations
    ):
        raise IllegalTransition("manual attestation external reference must be unique")
    return _advance(
        case,
        CustomerCaseState.PUBLISHED_MANUALLY_ATTESTED,
        attestation.published_at,
        manual_publish_attestations=(*case.manual_publish_attestations, attestation),
    )


def record_provider_publish_receipt(
    case: CustomerCase,
    *,
    expected_tenant_id: str,
    expected_store_id: str,
    receipt: ProviderPublishReceipt,
) -> CustomerCase:
    _scope(case, expected_tenant_id, expected_store_id)
    if not isinstance(receipt, ProviderPublishReceipt):
        raise InvalidValue("manual attestation is not a provider receipt")
    if case.connector_ref is None:
        raise IllegalTransition("provider receipt requires a configured connector")
    if not any(draft.version == receipt.draft_version for draft in case.drafts):
        raise IllegalTransition("provider receipt must reference a stored draft version")
    if any(item.receipt_ref == receipt.receipt_ref for item in case.provider_receipts):
        raise IllegalTransition("provider receipt ref must be unique")
    target = (
        CustomerCaseState.PUBLISH_PROVIDER_ACCEPTED
        if receipt.state is ProviderReceiptState.ACCEPTED
        else CustomerCaseState.PUBLISH_PROVIDER_DELIVERED
    )
    if target is CustomerCaseState.PUBLISH_PROVIDER_DELIVERED and not any(
        item.state is ProviderReceiptState.ACCEPTED
        and item.provider == receipt.provider
        and item.draft_version == receipt.draft_version
        for item in case.provider_receipts
    ):
        raise IllegalTransition("provider delivered requires a prior accepted receipt")
    return _advance(
        case,
        target,
        receipt.occurred_at,
        provider_receipts=(*case.provider_receipts, receipt),
    )


def customer_case_completion_evidence(
    case: CustomerCase,
    resolution: CustomerResolution,
    *,
    facts: frozenset[str] = frozenset(),
    internal_writes: frozenset[str] = frozenset(),
    approvals: frozenset[str] = frozenset(),
) -> CompletionEvidence:
    derived_facts = set(facts)
    if case.drafts:
        derived_facts.add("response_draft_saved")
    if case.manual_publish_attestations:
        derived_facts.add("manual_response_attested")
    delivered = frozenset(
        item.receipt_ref
        for item in case.provider_receipts
        if item.state is ProviderReceiptState.DELIVERED
    )
    if delivered:
        derived_facts.add("provider_delivered")
    return CompletionEvidence(
        facts=frozenset(derived_facts),
        internal_writes=internal_writes,
        approvals=approvals,
        external_receipts=delivered,
        human_attestation_ref=resolution.human_attestation_ref,
    )


def resolve_customer_case(
    case: CustomerCase,
    *,
    expected_tenant_id: str,
    expected_store_id: str,
    resolution: CustomerResolution,
    completion_contract: CompletionContract,
    facts: frozenset[str] = frozenset(),
    internal_writes: frozenset[str] = frozenset(),
    approvals: frozenset[str] = frozenset(),
) -> CustomerCase:
    _scope(case, expected_tenant_id, expected_store_id)
    response_codes = {
        CustomerResolutionCode.ANSWERED,
        CustomerResolutionCode.CORRECTED,
        CustomerResolutionCode.REPLACED_MANUALLY,
        CustomerResolutionCode.REFUNDED_MANUALLY,
    }
    if resolution.code in response_codes and not (
        case.manual_publish_attestations
        or any(item.state is ProviderReceiptState.DELIVERED for item in case.provider_receipts)
    ):
        raise IllegalTransition("resolution requires manual response or provider delivery evidence")
    if (
        resolution.code is CustomerResolutionCode.NO_RESPONSE
        and case.state is not CustomerCaseState.WAITING_CUSTOMER
    ):
        raise IllegalTransition("no_response requires waiting_customer state")
    evidence = customer_case_completion_evidence(
        case,
        resolution,
        facts=facts,
        internal_writes=internal_writes,
        approvals=approvals,
    )
    missing = completion_contract.unmet(evidence)
    if missing:
        raise IllegalTransition(f"completion evidence missing: {', '.join(missing)}")
    if resolution.code in response_codes and not has_customer_reply_since_last_response(case):
        raise IllegalTransition(
            "customer confirmation required: no customer reply after the last response, "
            "close with no_response while waiting_customer"
        )
    return _advance(
        case,
        CustomerCaseState.RESOLVED,
        resolution.resolved_at,
        resolutions=(*case.resolutions, resolution),
    )


def reopen_customer_case(
    case: CustomerCase,
    *,
    expected_tenant_id: str,
    expected_store_id: str,
    interaction: CustomerInteraction,
    completion_contract: CompletionContract,
) -> CustomerCase:
    """고객 회신으로 사건을 다시 연다. 신호는 호출자가 고르지 않고 검증한 회신에서 유도한다."""

    _scope(case, expected_tenant_id, expected_store_id)
    if interaction.direction is not InteractionDirection.INBOUND:
        raise IllegalTransition("customer reopen requires an inbound interaction")
    if CUSTOMER_REPLY_SIGNAL not in completion_contract.reopen_signals:
        raise IllegalTransition("reopen signal is not registered by the completion contract")
    _assert_new_customer_reply(case, interaction)
    reopen_signal_ref = customer_reply_signal_ref(interaction)
    if reopen_signal_ref in case.reopen_signal_refs:
        raise IllegalTransition("reopen signal ref must be unique")
    if any(item.interaction_ref == interaction.interaction_ref for item in case.interactions):
        raise IllegalTransition("customer interaction ref must be unique")
    return _advance(
        case,
        CustomerCaseState.REOPENED,
        interaction.occurred_at,
        interactions=(*case.interactions, interaction),
        reopen_signal_refs=(*case.reopen_signal_refs, reopen_signal_ref),
    )


__all__ = [
    "CUSTOMER_REPLY_SIGNAL",
    "CustomerCase",
    "CustomerCaseSensitivity",
    "CustomerCaseState",
    "CustomerCaseType",
    "CustomerInteraction",
    "CustomerResolution",
    "CustomerResolutionCode",
    "FACT_REQUEST_CHANNEL_PREFIX",
    "FACT_REQUEST_REF_PREFIX",
    "FACT_REQUEST_TARGETS",
    "FACT_RESPONSE_CHANNEL_PREFIX",
    "FACT_RESPONSE_EVIDENCE_CHANNEL",
    "FACT_RESPONSE_EVIDENCE_REF_PREFIX",
    "FACT_RESPONSE_REF_PREFIX",
    "InteractionDirection",
    "ManualPublishAttestation",
    "ManualResponseKind",
    "ProviderPublishReceipt",
    "ProviderReceiptState",
    "ResponseDraftVersion",
    "customer_case_completion_evidence",
    "customer_reply_signal_ref",
    "has_customer_reply_since_last_response",
    "open_customer_case",
    "record_manual_publish_attestation",
    "record_customer_fact_request",
    "record_customer_fact_response",
    "record_provider_publish_receipt",
    "reopen_customer_case",
    "resolve_customer_case",
    "save_response_draft",
    "transition_customer_case",
]
