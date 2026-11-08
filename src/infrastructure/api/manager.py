"""PLAN_40 manager briefing, case projection, and bounded human controls."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import TYPE_CHECKING, Annotated, Any, Literal, NoReturn, cast
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, HTTPException, Query, Request, Response
from psycopg import Connection
from psycopg.errors import SerializationFailure
from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import (
    CompletionContract,
    ManagerCase,
    acknowledge_manager_case,
    assign_manager_case,
    kst_day_bounds,
    record_manual_case_result,
    resume_manager_case_monitoring,
    revise_manager_case_plan,
    transition_manager_case,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.provider_connection import next_action as connection_next_action
from src.domain.entities.wakeup_commitment import (
    CASE_AGENT_FOLLOWUP,
    CASE_REASSESSMENT,
    NextCheckState,
    WakeupCommitment,
    next_check_state,
)
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.interfaces.ports.runtime_control import HITL_APPROVAL_TIMEOUT_KEY
from src.domain.services.approval_action_policy import (
    approval_expires_at,
    mint_approval_action,
)
from src.domain.services.attention_policy import (
    AttentionCandidate,
    AttentionDecision,
    ImpactScope,
    evaluate_attention,
    rank_attention,
)
from src.domain.services.capability_catalog import require_capability
from src.domain.services.delegation_policy import (
    CompiledDelegationPolicy,
    DelegationPolicyVersion,
    DelegationScope,
    create_delegation_policy_version,
    delegation_policy_stream_id,
)
from src.domain.services.execution_projection import (
    ApprovalProjectionState,
    ExecutionEvidence,
    ExecutionProjection,
    OutboxProjectionState,
    ProviderReceiptState,
    project_execution,
)
from src.domain.services.korea_time import kst_date
from src.domain.services.manager_case_decisions import (
    available_case_actions,
    project_case_execution,
)
from src.domain.services.manager_next_check_display import (
    NextCheckConsumerState,
    next_check_display,
)
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseOwnerKind,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    NextActionKind,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import active_membership_store_ids, require_store_exists
from src.infrastructure.api.dashboard import PostgresDashboardService
from src.infrastructure.api.manager_contracts import (
    BriefingDTO,
    BriefingItemDTO,
    CaseAssignMutationDTO,
    CaseConversationContextDTO,
    CaseDetailDTO,
    CaseManualResultMutationDTO,
    CaseMutationDTO,
    CaseNotificationDTO,
    CasePlanRevisionMutationDTO,
    CaseReopenMutationDTO,
    CaseResumeMonitoringMutationDTO,
    CaseStopProgressDTO,
    CaseWaitingForDTO,
    DeadlineNoticeItemDTO,
    DelegationPolicyActivateDTO,
    DelegationPolicyEffectiveDTO,
    DelegationPolicyListDTO,
    DelegationPolicyMutationResultDTO,
    DelegationPolicyVersionDTO,
    DelegationPolicyVersionRequestDTO,
    FreshnessDTO,
    ManagerCaseEventDTO,
    ManagerCaseEventsDTO,
    ManagerCaseListDTO,
    ManagerCaseSummaryDTO,
    ManagerConnectionDTO,
    ManagerConnectionListDTO,
    NextUserActionDTO,
    NormalStoreMetricsDTO,
    NormalSummaryDTO,
    OperationalResultDTO,
    StoreRefDTO,
)
from src.infrastructure.api.manager_deadline_briefing import deadline_briefing_item
from src.infrastructure.api.store_metric_period import read_period_metrics
from src.infrastructure.persistence.delegation_policy_repository import (
    DelegationPolicyConflict,
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.manager_accepted_goal_projection import (
    PostgresManagerAcceptedGoals,
)
from src.infrastructure.persistence.manager_case_repository import (
    ManagerCaseConflict,
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.manager_case_stop_projection import read_case_stop_progress
from src.infrastructure.persistence.notification_delivery_stage import delivery_stage_from_row
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.grant_deadline_sweep import TEMPLATE_ID as DEADLINE_TEMPLATE_ID
from src.infrastructure.runtime.manager_case_control import (
    PostgresManagerCaseControlCoordinator,
)

_log = logging.getLogger("storeos.api.manager")

if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerOperationalResultReadPort

ConnFactory = Callable[[], Connection]
FeatureId = Literal["F01", "F02", "F03", "F04", "F05", "F06", "F07", "F08", "F09", "F10"]


SourceFreshness = Literal["fresh", "stale", "updating", "unavailable"]
_MANAGER_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_POLICY_ROLES = frozenset({"owner", "hq_admin"})
_FEATURE_IDS: tuple[FeatureId, ...] = (
    "F01",
    "F02",
    "F03",
    "F04",
    "F05",
    "F06",
    "F07",
    "F08",
    "F09",
    "F10",
)
_ACTIVE_RUN_STATES = ("created", "claimed", "running", "waiting_approval")
_OUTBOX_STATE = {
    "pending": OutboxProjectionState.CREATED,
    "leased": OutboxProjectionState.IN_FLIGHT,
    "failed": OutboxProjectionState.RETRY_SCHEDULED,
    "dead_letter": OutboxProjectionState.FAILED_TERMINAL,
    "dispatched": OutboxProjectionState.IN_FLIGHT,
}
_SURFACE_CAPABILITY = {
    "owner": ("int01", "F01"),
    "hq": ("int01", "F01"),
    "approvals": ("int01", "F01"),
    "onboarding": ("peo01", "F03"),
    "schedule": ("peo01", "F03"),
    "labor": ("lab01", "F04"),
    "margin": ("mon02", "F05"),
    "grants": ("mon03", "F06"),
    "orders": ("exe02", "F07"),
    "reviews": ("gro01", "F08"),
    "social": ("gro03", "F10"),
    "campaigns": ("gro03", "F10"),
    "monitoring": ("int01", "F10"),
    "forecast": ("int02", "F10"),
    "ops": ("int01", "F01"),
}
_FEATURE_IMPACT_SCOPES: dict[str, tuple[ImpactScope, ...]] = {
    "F01": (ImpactScope.OPERATION,),
    "F02": (ImpactScope.OPERATION,),
    "F03": (ImpactScope.PEOPLE, ImpactScope.OPERATION),
    "F04": (ImpactScope.PEOPLE, ImpactScope.MONEY, ImpactScope.PRIVACY),
    "F05": (ImpactScope.MONEY, ImpactScope.OPERATION),
    "F06": (ImpactScope.MONEY, ImpactScope.OPERATION),
    "F07": (ImpactScope.MONEY, ImpactScope.OPERATION),
    "F08": (ImpactScope.PRIVACY, ImpactScope.OPERATION),
    "F09": (
        ImpactScope.SAFETY,
        ImpactScope.PRIVACY,
        ImpactScope.PEOPLE,
        ImpactScope.OPERATION,
    ),
    "F10": (ImpactScope.PRIVACY, ImpactScope.MONEY, ImpactScope.OPERATION),
}


def _canonical_capability(value: str | None) -> str | None:
    if not value:
        return None
    candidate = value.strip().lower().replace("-", "")
    try:
        require_capability(candidate)
    except InvalidValue:
        return None
    return candidate


def _feature(capability: str, preferred: str | None = None) -> FeatureId:
    definition = require_capability(capability)
    value = preferred if preferred in definition.feature_ids else definition.feature_ids[0]
    return cast(FeatureId, value)


def _freshness(observed_at: datetime, now: datetime) -> FreshnessDTO:
    stale_after = observed_at + timedelta(minutes=15)
    return FreshnessDTO(
        source_mode=DataSourceMode.LIVE,
        observed_at=observed_at,
        stale_after=stale_after,
        is_stale=now > stale_after,
        completeness_ratio=1,
    )


def _case_freshness(case: ManagerCase, now: datetime) -> FreshnessDTO:
    freshness = case.freshness
    return FreshnessDTO(
        source_mode=case.data_source_mode,
        observed_at=freshness.observed_at,
        watermark=freshness.source_watermark,
        stale_after=freshness.stale_after,
        is_stale=freshness.stale_reason is not None or now > freshness.stale_after,
        completeness_ratio=1,
    )


def _case_execution(
    case: ManagerCase, *, internal_effect_recorded: bool = False
) -> ExecutionProjection:
    # 증거 위계 판정은 도메인 정본이 소유한다(진단 #21).
    return project_case_execution(case, internal_effect_recorded=internal_effect_recorded)


def _case_actions(case: ManagerCase) -> tuple[str, ...]:
    # 제시 액션 판정은 상태머신 옆(도메인)이 소유한다(진단 #21).
    return available_case_actions(case)


def _attention_candidate(case: ManagerCase, now: datetime) -> AttentionCandidate:
    action = case.next_user_action
    blocked_downstream_count = 0
    if case.lifecycle is CaseLifecycle.AWAITING_APPROVAL:
        blocked_downstream_count = max(1, len(case.run_refs) + len(case.outbox_refs))
    elif case.lifecycle in {CaseLifecycle.FAILED, CaseLifecycle.NEEDS_TAKEOVER}:
        blocked_downstream_count = max(1, len(case.run_refs) + len(case.outbox_refs))
    return AttentionCandidate(
        case_id=case.case_id,
        user_attention=case.user_attention,
        severity=case.severity,
        impact_scopes=_FEATURE_IMPACT_SCOPES[case.feature_id],
        blocked_downstream_count=blocked_downstream_count,
        due_at=case.due_at,
        next_check_at=case.next_check_at,
        source_stale=(case.freshness.stale_reason is not None or now > case.freshness.stale_after),
        root_cause_ref=case.source_ref,
        required_action_ref=(action.kind.value if action is not None else case.lifecycle.value),
        approval_contract=(action.approval_contract if action is not None else None),
        action_risk_tier=(action.risk_tier if action is not None else None),
        action_expires_at=(action.expires_at if action is not None else None),
    )


def _case_attention(case: ManagerCase, now: datetime) -> AttentionDecision:
    return evaluate_attention(_attention_candidate(case, now), now=now)


def _public_case_title(case: ManagerCase) -> str:
    # Older native rows may contain a private reviewed summary. Only the
    # acceptor-bound reviewed-goal reader may expose that original text.
    return "맡긴 업무" if case.source_type == "manager_intent" else case.title


def _case_summary(
    case: ManagerCase,
    now: datetime,
    *,
    attention: AttentionDecision | None = None,
    internal_effect_recorded: bool = False,
) -> ManagerCaseSummaryDTO:
    projection = _case_execution(case, internal_effect_recorded=internal_effect_recorded)
    attention = attention or _case_attention(case, now)
    return ManagerCaseSummaryDTO(
        case_id=case.case_id,
        store_id=case.store_id,
        feature_id=cast(FeatureId, case.feature_id),
        primary_capability_id=case.primary_capability_id,
        kind=case.kind.value,
        title=_public_case_title(case),
        lifecycle=case.lifecycle,
        severity=case.severity,
        user_attention=attention.effective_attention,
        confidence=case.confidence,
        freshness=_case_freshness(case, now),
        delivery_evidence_level=case.delivery_evidence_level,
        data_source_mode=case.data_source_mode,
        effect_capability=(
            EffectCapability.BLOCKED if attention.data_refresh_required else case.effect_capability
        ),
        execution_status=projection.status,
        status_basis=projection.status_basis,
        retry_state=projection.retry_state,
        cancel_outcome=projection.cancel_outcome,
        available_actions=_case_actions(case),
        evidence_count=len(case.evidence_refs),
        version=case.version,
        updated_at=case.updated_at,
    )


def _case_briefing_item(
    case: ManagerCase,
    now: datetime,
    *,
    store_names: dict[str, str],
    attention: AttentionDecision | None = None,
    active_wakeup: WakeupCommitment | None = None,
    followup_conflict: bool = False,
    internal_effect_recorded: bool = False,
) -> BriefingItemDTO:
    """Render one durable case without inferring work or external delivery."""

    projection = _case_execution(case, internal_effect_recorded=internal_effect_recorded)
    attention = attention or _case_attention(case, now)
    action = case.next_user_action
    next_action = (
        NextUserActionDTO(
            kind=action.kind,
            label=action.label,
            choices=action.choices,
            required_role=action.required_role,
            risk_tier=action.risk_tier.value,
            approval_contract=action.approval_contract,
            preview_hash=action.preview_hash,
            expires_at=action.expires_at,
            inaction_behavior=action.inaction_behavior,
        )
        if action is not None and attention.executable_action_allowed
        else None
    )
    store = (
        StoreRefDTO(id=case.store_id, name=store_names.get(case.store_id, "매장"))
        if case.store_id is not None
        else None
    )
    all_evidence = tuple(
        dict.fromkeys(
            (
                *case.canonical_refs,
                *case.run_refs,
                *case.approval_refs,
                *case.outbox_refs,
                *case.receipt_refs,
                *case.evidence_refs,
            )
        )
    )
    return BriefingItemDTO(
        id=f"case:{case.case_id}",
        case_id=case.case_id,
        feature_id=cast(FeatureId, case.feature_id),
        primary_capability_id=case.primary_capability_id,
        contributing_capability_refs=case.contributing_capability_refs,
        store=store,
        severity=case.severity.value,
        user_attention=attention.effective_attention.value,
        state=case.lifecycle.value,
        title=_public_case_title(case),
        # 🔴 종전 else 절은 `f"{lifecycle.value} · 근거에 따라 상태를 표시합니다."` 였다.
        #    ① 앞 토큰이 **영문 enum** 이라 화면에 `executing · ...` 로 떴고
        #    ② 뒤 문장은 무슨 일이 있었는지가 아니라 *우리가 상태를 표시하는 방식*을
        #       설명한다 - 점주가 읽을 문장이 아니다.
        # 🔒 대체 문구를 지어내지 않는다. 요약할 내용이 없으면 **빈 문자열**을 주고
        #    화면이 그 줄을 그리지 않게 한다(`case-labels.dropInternalText` 와 같은 원칙).
        one_line_impact=(
            "자료가 오래됐거나 미리보기가 만료돼 다시 확인해야 합니다."
            if attention.data_refresh_required
            else ""
        ),
        # 🔒 개발자용 문자열(`durable ManagerCase v4; ...`)을 사용자 표면으로 올리지 않는다.
        agent_work_summary="",
        next_user_action=next_action,
        due_at=case.due_at,
        next_check_at=case.next_check_at,
        next_check_state=(
            NextCheckState.MISMATCH
            if followup_conflict
            else next_check_state(next_check_at=case.next_check_at, active=active_wakeup, now=now)
        ),
        confidence=case.confidence,
        confidence_basis=case.confidence_basis,
        freshness=_case_freshness(case, now),
        delivery_evidence_level=case.delivery_evidence_level,
        data_source_mode=case.data_source_mode,
        effect_capability=(
            EffectCapability.BLOCKED if attention.data_refresh_required else case.effect_capability
        ),
        execution_status=projection.status,
        status_basis=projection.status_basis,
        last_receipt_at=None,
        retry_state=projection.retry_state,
        execution_next_check_at=case.next_check_at,
        cancel_outcome=projection.cancel_outcome,
        evidence_count=len(all_evidence),
        approval_id=case.approval_refs[-1] if case.approval_refs else None,
        case_version=case.version,
        updated_at=case.updated_at,
    )


def _opaque_ref_ids(values: tuple[str, ...]) -> frozenset[str]:
    return frozenset(value.rsplit(":", 1)[-1] for value in values)


def _briefing_order(item: BriefingItemDTO) -> tuple[int, int, datetime, str]:
    attention = {"immediate": 0, "decision": 1, "digest": 2, "none": 3}
    severity = {"critical": 0, "urgent": 1, "attention": 2, "info": 3, "normal": 4}
    due = item.due_at or item.next_check_at or datetime.max.replace(tzinfo=UTC)
    return attention[item.user_attention], severity[item.severity], due, item.id


def _cap_nonurgent(
    items: list[BriefingItemDTO], *, limit: int = 3
) -> tuple[list[BriefingItemDTO], int]:
    selected: list[BriefingItemDTO] = []
    nonurgent_count = 0
    suppressed = 0
    for item in items:
        if item.severity in {"urgent", "critical"}:
            selected.append(item)
        elif nonurgent_count < limit:
            selected.append(item)
            nonurgent_count += 1
        else:
            suppressed += 1
    return selected, suppressed


def _event_dto(event: Any) -> ManagerCaseEventDTO:
    return ManagerCaseEventDTO(
        event_id=event.event_id,
        event_type=event.event_type,
        actor_type=event.actor_type,
        actor_ref=event.actor_ref,
        source_type=event.source_type,
        source_ref=event.source_ref,
        occurred_at=event.occurred_at,
        ingested_at=event.ingested_at,
        payload_ref=event.payload_ref,
        payload_hash=event.payload_hash,
        evidence_refs=event.evidence_refs,
        runtime_identity_ref=event.runtime_identity_ref,
        policy_snapshot_ref=event.policy_snapshot_ref,
        redaction_profile=event.redaction_profile,
    )


def _policy_version_dto(policy: DelegationPolicyVersion) -> DelegationPolicyVersionDTO:
    return DelegationPolicyVersionDTO(
        policy_id=policy.policy_id,
        scope_kind=policy.scope_kind,
        store_id=policy.store_id,
        feature_id=cast(FeatureId | None, policy.feature_id),
        version=policy.version,
        goal=policy.goal,
        thresholds=dict(policy.thresholds),
        digest_schedule=policy.digest_schedule,
        escalation_chain=policy.escalation_chain,
        allowed_a0_actions=policy.allowed_a0_actions,
        a1_bundle_limits=dict(policy.a1_bundle_limits),
        forbidden_actions=policy.forbidden_actions,
        retention_days=policy.retention_days,
        effective_from=policy.effective_from,
        expires_at=policy.expires_at,
        created_by=policy.created_by,
        approved_by=policy.approved_by or policy.created_by,
        supersedes_version=policy.supersedes_version,
        canonical_hash=policy.canonical_hash,
    )


def _effective_policy_dto(
    policy: CompiledDelegationPolicy,
) -> DelegationPolicyEffectiveDTO:
    return DelegationPolicyEffectiveDTO(
        store_id=policy.store_id,
        feature_id=cast(FeatureId, policy.feature_id),
        goal=policy.goal,
        thresholds=dict(policy.thresholds),
        digest_schedule=policy.digest_schedule,
        escalation_chain=policy.escalation_chain,
        allowed_a0_actions=policy.allowed_a0_actions,
        a1_bundle_limits=dict(policy.a1_bundle_limits),
        forbidden_actions=policy.forbidden_actions,
        retention_days=policy.retention_days,
        policy_refs=policy.policy_refs,
        delegation_policy_ref=policy.delegation_policy_ref,
        delegation_policy_version=policy.delegation_policy_version,
        delegation_policy_hash=policy.delegation_policy_hash,
        compiled_authorization_digest=policy.compiled_authorization_digest,
        revocation_epoch=policy.revocation_epoch,
        compiled_diff=dict(policy.compiled_diff),
    )


def _mutation_request_ref(command: str, body: CaseMutationDTO) -> str:
    payload = json.dumps(
        {"command": command, "body": body.model_dump(mode="json")},
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    return "request-sha256:" + sha256(payload).hexdigest()


def _case_command_event_id(
    identity: ProductIdentity,
    case_id: str,
    command: str,
    idempotency_key: str,
) -> str:
    return str(
        uuid5(
            NAMESPACE_URL,
            ":".join(
                (
                    identity.tenant_id,
                    case_id,
                    identity.actor_id,
                    command,
                    idempotency_key,
                )
            ),
        )
    )


def _store(row: dict[str, Any]) -> StoreRefDTO | None:
    if row.get("store_id") is None:
        return None
    return StoreRefDTO(id=str(row["store_id"]), name=str(row.get("store_name") or "매장"))


def _frozen_timeout_raw(row: dict[str, Any]) -> object:
    """행에서 frozen timeout 문자열만 꺼낸다(판독·검증은 도메인이 한다)."""
    policy = row.get("policy_snapshot")
    thresholds = policy.get("approval_thresholds") if isinstance(policy, dict) else None
    return thresholds.get(HITL_APPROVAL_TIMEOUT_KEY) if isinstance(thresholds, dict) else None


def _approval_expiry(row: dict[str, Any]) -> datetime | None:
    # 만료 판정은 도메인 정본이 소유한다(진단 #21) — 강제 측(쓰기 게이트·런타임 knob·
    # 만료 청소기)과 같은 엄격도를 써야 노출과 강제가 갈라지지 않는다.
    return approval_expires_at(
        snapshot_schema_version=row.get("snapshot_schema_version"),
        timeout_raw=_frozen_timeout_raw(row),
        approval_created_at=row["approval_created_at"],
    )


def _next_approval_action(
    row: dict[str, Any], *, now: datetime | None = None
) -> NextUserActionDTO | None:
    mint = mint_approval_action(
        snapshot_schema_version=row.get("snapshot_schema_version"),
        timeout_raw=_frozen_timeout_raw(row),
        approval_created_at=row["approval_created_at"],
        preview_hash=row.get("preview_hash"),
        feature_id=row.get("feature_id"),
        now=now,
    )
    if mint is None:
        return None
    return NextUserActionDTO(
        kind=NextActionKind.APPROVE,
        label="승인 요청 검토",
        required_role=str(row["required_role"]),
        risk_tier=row["risk_tier"],
        approval_contract=mint.contract,
        preview_hash=mint.preview_hash,
        expires_at=mint.expires_at,
        inaction_behavior="만료되면 실행하지 않습니다.",
    )


def _runtime_projection(row: dict[str, Any]):
    approval = str(row.get("approval_status") or "")
    approval_state = {
        "pending": ApprovalProjectionState.AWAITING_APPROVAL,
        "approved": ApprovalProjectionState.APPROVED,
        "rejected": ApprovalProjectionState.REJECTED,
        "expired": ApprovalProjectionState.EXPIRED,
    }.get(approval, ApprovalProjectionState.NONE)
    outbox_status = str(row.get("outbox_status") or "")
    provider = (
        ProviderReceiptState.ACCEPTED
        if outbox_status == "dispatched"
        and row.get("driver_status") == "ok"
        and row.get("has_normalized_receipt") is True
        else ProviderReceiptState.NONE
    )
    outbox = _OUTBOX_STATE.get(outbox_status, OutboxProjectionState.NONE)
    nonce_consumed = row.get("consumed_at") is not None
    return project_execution(
        ExecutionEvidence(
            approval_state=approval_state,
            outbox_state=outbox,
            provider_receipt=provider,
            nonce_consumed=nonce_consumed,
            resume_completed=nonce_consumed and row.get("run_status") == "completed",
        )
    )


# 브리핑 카드 한 칸에 들어갈 길이. 승인 본문 상한(4,500)은 카드가 아니라 검토함용이다.
_APPROVAL_SUMMARY_DISPLAY_LEN = 120
_APPROVAL_SUMMARY_TRUNCATED_SUFFIX = "… (전문은 검토함에서)"


def _approval_work_summary(action_preview: object) -> str:
    """승인 카드가 **무엇이 나가는지** 말한다 (PLAN_54 C3 Phase 6).

    🔴 예전 문구는 *"Agent가 실행 범위와 미리보기를 준비했습니다."* 였다. 미리보기가
       없는데 **준비했다고 주장**하는 문장이라, 점주는 어딘가에 있을 그것을 찾게 된다.
       실제로는 `approval_requests` 에 본문을 담을 칸조차 없었다.

    🔒 **자름은 명시한다.** 조용히 자르면 잘린 문장이 짧은 정답처럼 보인다 — 이 레포가
       한 번 겪은 실패 형태다(`[[whose-limit-is-this]]`).
    """

    if not isinstance(action_preview, str) or not action_preview.strip():
        # ⚠️ 이 마이그레이션 이전 행이거나, 문장을 싣지 않는 stager 경로다. 지어내지 않는다.
        return "실행 내용이 기록되지 않은 승인입니다. 검토함에서 대상과 등급을 확인하세요."
    text = action_preview.strip()
    if len(text) <= _APPROVAL_SUMMARY_DISPLAY_LEN:
        return text
    keep = _APPROVAL_SUMMARY_DISPLAY_LEN - len(_APPROVAL_SUMMARY_TRUNCATED_SUFFIX)
    return text[:keep].rstrip() + _APPROVAL_SUMMARY_TRUNCATED_SUFFIX


def _approval_item(row: dict[str, Any], now: datetime) -> BriefingItemDTO:
    row = {**row, "feature_id": _feature(row["capability_id"])}
    projection = project_execution(
        ExecutionEvidence(approval_state=ApprovalProjectionState.AWAITING_APPROVAL)
    )
    return BriefingItemDTO(
        id=f"approval:{row['approval_id']}",
        case_id=str(row["run_id"]),
        feature_id=row["feature_id"],
        primary_capability_id=row["capability_id"],
        store=_store(row),
        severity="attention",
        user_attention="decision",
        state="awaiting_approval",
        title="승인할 작업이 있습니다",
        one_line_impact="승인 전에는 실행되지 않습니다.",
        agent_work_summary=_approval_work_summary(row.get("action_preview")),
        next_user_action=_next_approval_action(row, now=now),
        due_at=_approval_expiry(row),
        confidence=1,
        confidence_basis="durable approval request",
        freshness=_freshness(row["approval_created_at"], now),
        delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        data_source_mode=DataSourceMode.LIVE,
        effect_capability=EffectCapability.BLOCKED,
        execution_status=projection.status,
        status_basis=projection.status_basis,
        retry_state=projection.retry_state,
        cancel_outcome=projection.cancel_outcome,
        evidence_count=1,
        approval_id=str(row["approval_id"]),
        case_version=int(row["run_version"]) + 1,
        updated_at=row["approval_created_at"],
    )


def _proposal_item(row: dict[str, Any], now: datetime) -> BriefingItemDTO:
    capability, feature_id = _SURFACE_CAPABILITY.get(str(row["surface"]), ("int01", "F01"))
    projection = project_execution(
        ExecutionEvidence(approval_state=ApprovalProjectionState.AWAITING_APPROVAL)
    )
    return BriefingItemDTO(
        id=f"proposal:{row['proposal_id']}",
        case_id=str(row["proposal_id"]),
        feature_id=_feature(capability, feature_id),
        primary_capability_id=capability,
        store=_store(row),
        severity="attention",
        user_attention="decision",
        state="awaiting_approval",
        title="검토할 제품 제안이 있습니다",
        one_line_impact="검토 전에는 외부 효과가 없습니다.",
        agent_work_summary="제품 화면에서 제안한 변경을 검토함에 모았습니다.",
        confidence=1,
        confidence_basis="durable product proposal",
        freshness=_freshness(row["proposal_created_at"], now),
        delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        data_source_mode=DataSourceMode.LIVE,
        effect_capability=EffectCapability.PROPOSAL_ONLY,
        execution_status=projection.status,
        status_basis=projection.status_basis,
        retry_state=projection.retry_state,
        cancel_outcome=projection.cancel_outcome,
        evidence_count=1,
        approval_id=f"proposal:{row['proposal_id']}",
        case_version=1,
        updated_at=row["proposal_created_at"],
    )


def _progress_item(row: dict[str, Any], now: datetime) -> BriefingItemDTO:
    projection = _runtime_projection(row)
    observed_at = max(
        value
        for value in (
            row["run_updated_at"],
            row.get("approval_created_at"),
            row.get("outbox_created_at"),
            row.get("driver_created_at"),
        )
        if value is not None
    )
    takeover = projection.retry_state.value in {"EXHAUSTED", "MANUAL_REQUIRED"}
    # PLAN_60 P4 (진단 A9) — 에이전트가 한 말을 여기서 카드에 얹는다.
    #
    # 🔴 여태 이 함수는 제목과 한 줄을 **하드코딩**했다. 그래서 에이전트가
    #    `notify_in_app` 으로 무슨 말을 하든 점주가 보는 것은 늘 *"자동으로 처리하고
    #    있습니다"* 였다 — 알림은 저장까지 되고 **문구만 버려졌다**
    #    ([[parser-discards-what-backend-sends]] 의 거울상: 이번엔 소비 지점이 버렸다).
    note_title = str(row.get("agent_note_title") or "").strip()
    note_body = str(row.get("agent_note_body") or "").strip()
    # 🔒 **takeover 문구는 에이전트가 덮지 못한다.** 그것은 진행 보고가 아니라
    #    안전 신호이고, 에이전트의 낙관적인 한 줄이 그 자리를 대신하면 점주는 멈춰야 할
    #    때 멈추지 않는다. 대신 아래 `agent_work_summary` 로 말 자체는 남긴다.
    speak = bool(note_title and note_body) and not takeover
    return BriefingItemDTO(
        id=f"run:{row['run_id']}",
        case_id=str(row["run_id"]),
        feature_id=_feature(row["capability_id"]),
        primary_capability_id=row["capability_id"],
        store=_store(row),
        severity="urgent" if takeover else "info",
        user_attention="immediate" if takeover else "digest",
        state=projection.status.value,
        # 🔴 **이 카드는 점주가 읽는다** (실측 2026-08-25). 종전 문구는
        #    *"Agent가 진행 중입니다 / 다음 권위 증거를 기다리고 있습니다 /
        #    run·승인·outbox·provider 증거를 하나의 상태로 묶었습니다"* 였다 —
        #    한 카드에 영문 넷과 내부 개념 셋. `run`·`outbox`·`provider` 는 우리 층의
        #    이름이지 가게의 말이 아니다.
        # 🔒 **빈 상태가 이것을 가리고 있었다.** 진행 중인 run 이 0이면 카드가 아예
        #    안 그려져 `e2e/demo/tests/05-no-jargon.spec.ts` 가 조용히 초록이었다.
        title=(
            "직접 확인이 필요합니다"
            if takeover
            else (note_title if speak else "자동으로 처리하고 있습니다")
        ),
        one_line_impact=(
            "자동 재시도를 멈추고 확인을 기다립니다."
            if takeover
            else (
                note_body
                if speak
                else "아직 밖으로 나간 것은 없습니다. 다음 단계를 기다리는 중입니다."
            )
        ),
        # takeover 여도 에이전트의 말은 **버리지 않는다** — 제목 자리를 내주지 않을 뿐이다.
        agent_work_summary=(
            note_body if note_body else "실행·승인·발송·판단 기록을 하나로 묶어 확인했습니다."
        ),
        agent_note_delivery_stage=(
            delivery_stage_from_row(row, prefix="agent_note_") if note_title and note_body else None
        ),
        next_check_at=None,
        confidence=1,
        confidence_basis="durable correlated runtime evidence",
        freshness=_freshness(observed_at, now),
        delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        data_source_mode=DataSourceMode.LIVE,
        effect_capability=(
            EffectCapability.EXTERNAL_EFFECT
            if row.get("outbox_id") is not None
            else EffectCapability.INTERNAL_WRITE
        ),
        execution_status=projection.status,
        status_basis=projection.status_basis,
        last_receipt_at=(
            row.get("driver_created_at") if row.get("has_normalized_receipt") is True else None
        ),
        retry_state=projection.retry_state,
        execution_next_check_at=None,
        cancel_outcome=projection.cancel_outcome,
        evidence_count=sum(
            value is not None
            for value in (
                row.get("approval_id"),
                row.get("outbox_id"),
                row.get("driver_status"),
                row.get("consumed_at"),
            )
        )
        + 1,
        approval_id=(str(row["approval_id"]) if row.get("approval_id") else None),
        case_version=int(row["run_version"]) + 1,
        updated_at=observed_at,
    )


_CLOSED_LIFECYCLES = frozenset(
    {CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED, CaseLifecycle.FAILED}
)


class PostgresManagerService:
    """Project tenant/store manager views and bounded manual-case controls."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        now: Callable[[], datetime] | None = None,
        next_check_consumer: Callable[[], NextCheckConsumerState] | None = None,
        operational_results: ManagerOperationalResultReadPort | None = None,
    ) -> None:
        self._connect = conn_factory
        self._cases = PostgresManagerCaseRepository(conn_factory)
        self._accepted_goals = PostgresManagerAcceptedGoals(conn_factory)
        self._wakeups = PostgresWakeupLedger(conn_factory)
        self._case_controls = PostgresManagerCaseControlCoordinator(
            conn_factory,
            cases=self._cases,
        )
        self._policies = PostgresDelegationPolicyRepository(conn_factory)
        self._now = now or (lambda: datetime.now(UTC))
        self._next_check_consumer = next_check_consumer or (
            lambda: NextCheckConsumerState.DISCONNECTED
        )
        self._operational_results = operational_results
        from src.infrastructure.persistence.manager_case_notifications import (
            PostgresManagerCaseNotifications,
        )

        self._notifications = PostgresManagerCaseNotifications(conn_factory)
        from src.infrastructure.persistence.manager_internal_effects import (
            PostgresManagerInternalEffects,
        )

        self._internal_effects = PostgresManagerInternalEffects(conn_factory)

    def _case_scope(
        self,
        identity: ProductIdentity,
        *,
        store_id: str | None = None,
    ) -> tuple[GucTenantScope, tuple[str, ...], bool]:
        if identity.role not in _MANAGER_ROLES:
            raise PermissionDenied("manager cases require an operations decision role")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                access = PostgresDashboardService._access(cur, identity, store_id)
        return scope, access.selected_store_ids, access.include_tenant_wide

    def _policy_scope(
        self,
        identity: ProductIdentity,
        *,
        store_id: str | None,
    ) -> GucTenantScope:
        if identity.role not in _POLICY_ROLES:
            raise PermissionDenied("delegation policy requires owner or hq_admin")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                active_membership_store_ids(cur, identity)
                if store_id is not None:
                    require_store_exists(cur, identity, store_id)
        return scope

    def policies(
        self,
        identity: ProductIdentity,
        *,
        store_id: str | None,
        feature_id: FeatureId | None,
    ) -> DelegationPolicyListDTO:
        scope = self._policy_scope(identity, store_id=store_id)
        now = self._now()
        feature_ids = (feature_id,) if feature_id is not None else _FEATURE_IDS
        versions = self._policies.list_versions(
            tenant_id=identity.tenant_id,
            store_id=store_id,
            feature_id=feature_id,
            scope=scope,
        )
        effective = tuple(
            _effective_policy_dto(
                self._policies.compile(
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    feature_id=current_feature,
                    now=now,
                    scope=scope,
                )
            )
            for current_feature in feature_ids
        )
        return DelegationPolicyListDTO(
            as_of=now,
            store_id=store_id,
            feature_ids=feature_ids,
            versions=tuple(_policy_version_dto(policy) for policy in versions),
            effective=effective,
        )

    def create_policy_version(
        self,
        identity: ProductIdentity,
        body: DelegationPolicyVersionRequestDTO,
    ) -> DelegationPolicyMutationResultDTO:
        store_id = str(body.store_id) if body.store_id is not None else None
        scope = self._policy_scope(identity, store_id=store_id)
        now = self._now()
        effective_from = body.effective_from or now
        policy_id = delegation_policy_stream_id(
            identity.tenant_id, body.scope_kind, store_id, body.feature_id
        )
        request_source = {
            "actor_id": identity.actor_id,
            "role": identity.role,
            "body": body.model_dump(mode="json"),
        }
        request_hash = sha256(
            json.dumps(
                request_source,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode()
        ).hexdigest()
        policy = create_delegation_policy_version(
            policy_id=policy_id,
            tenant_id=identity.tenant_id,
            scope_kind=body.scope_kind,
            store_id=store_id,
            feature_id=body.feature_id,
            version=body.expected_version + 1,
            goal=body.goal,
            thresholds=body.thresholds,
            digest_schedule=body.digest_schedule,
            escalation_chain=body.escalation_chain,
            allowed_a0_actions=body.allowed_a0_actions,
            a1_bundle_limits=body.a1_bundle_limits,
            forbidden_actions=body.forbidden_actions,
            retention_days=body.retention_days,
            effective_from=effective_from,
            expires_at=body.expires_at,
            created_by=identity.actor_id,
            approved_by=identity.actor_id,
            supersedes_version=body.expected_version or None,
        )
        stored, replayed = self._policies.create_version(
            policy,
            expected_version=body.expected_version,
            idempotency_key=body.idempotency_key,
            request_hash=request_hash,
            scope=scope,
        )
        feature_ids = (body.feature_id,) if body.feature_id is not None else _FEATURE_IDS
        effective = tuple(
            _effective_policy_dto(
                self._policies.compile(
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    feature_id=current_feature,
                    now=now,
                    scope=scope,
                )
            )
            for current_feature in feature_ids
        )
        return DelegationPolicyMutationResultDTO(
            version=_policy_version_dto(stored),
            effective=effective,
            replayed=replayed,
        )

    def activate_policy_version(
        self,
        identity: ProductIdentity,
        *,
        feature_id: FeatureId,
        body: DelegationPolicyActivateDTO,
    ) -> DelegationPolicyMutationResultDTO:
        store_id = str(body.store_id) if body.store_id is not None else None
        scope = self._policy_scope(identity, store_id=store_id)
        now = self._now()
        versions = self._policies.list_versions(
            tenant_id=identity.tenant_id,
            store_id=store_id,
            feature_id=feature_id,
            scope=scope,
        )
        scope_kind = (
            DelegationScope.STORE_FEATURE if store_id is not None else DelegationScope.FEATURE
        )
        exact = tuple(
            item
            for item in versions
            if item.scope_kind is scope_kind
            and item.store_id == store_id
            and item.feature_id == feature_id
        )
        candidate = next(
            (item for item in exact if item.version == body.target_version),
            None,
        )
        if candidate is None:
            raise KeyError(f"delegation-policy:{feature_id}:v{body.target_version}")
        if candidate.expires_at is not None and candidate.expires_at <= now:
            raise InvalidValue("expired delegation policy version cannot be activated")
        if identity.role == "hq_admin":
            effective_now = self._policies.compile(
                tenant_id=identity.tenant_id,
                store_id=store_id,
                feature_id=feature_id,
                now=now,
                scope=scope,
            )
            action = "activate_delegation_policy"
            if (
                action not in effective_now.allowed_a0_actions
                or action in effective_now.forbidden_actions
            ):
                raise PermissionDenied("hq_admin policy activation was not explicitly delegated")

        activated = create_delegation_policy_version(
            policy_id=candidate.policy_id,
            tenant_id=candidate.tenant_id,
            scope_kind=candidate.scope_kind,
            store_id=candidate.store_id,
            feature_id=candidate.feature_id,
            version=body.expected_version + 1,
            goal=candidate.goal,
            thresholds=candidate.thresholds,
            digest_schedule=candidate.digest_schedule,
            escalation_chain=candidate.escalation_chain,
            allowed_a0_actions=candidate.allowed_a0_actions,
            a1_bundle_limits=candidate.a1_bundle_limits,
            forbidden_actions=candidate.forbidden_actions,
            retention_days=candidate.retention_days,
            effective_from=now,
            expires_at=candidate.expires_at,
            created_by=identity.actor_id,
            approved_by=identity.actor_id,
            supersedes_version=body.expected_version,
        )
        request_source = {
            "actor_id": identity.actor_id,
            "feature_id": feature_id,
            "role": identity.role,
            "body": body.model_dump(mode="json"),
        }
        request_hash = sha256(
            json.dumps(
                request_source,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode()
        ).hexdigest()
        stored, replayed = self._policies.create_version(
            activated,
            expected_version=body.expected_version,
            idempotency_key=body.idempotency_key,
            request_hash=request_hash,
            scope=scope,
        )
        effective = self._policies.compile(
            tenant_id=identity.tenant_id,
            store_id=store_id,
            feature_id=feature_id,
            now=now,
            scope=scope,
        )
        return DelegationPolicyMutationResultDTO(
            version=_policy_version_dto(stored),
            effective=(_effective_policy_dto(effective),),
            replayed=replayed,
        )

    def list_cases(
        self,
        identity: ProductIdentity,
        *,
        store_id: str | None,
        feature_id: str | None,
        lifecycle: CaseLifecycle | None,
        limit: int,
    ) -> ManagerCaseListDTO:
        scope, stores, include_tenant = self._case_scope(identity, store_id=store_id)
        cases = self._cases.list_accessible(
            scope,
            store_ids=stores,
            include_tenant_wide=include_tenant,
            feature_id=feature_id,
            lifecycle=lifecycle,
            limit=limit,
        )
        now = self._now()
        internal_effects = self._internal_effects.read_many(identity, cases)
        open_cases = [
            (case, _case_attention(case, now))
            for case in cases
            if case.lifecycle not in {CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED}
        ]
        open_cases.sort(key=lambda value: value[1].rank_key)
        closed_cases = [
            case
            for case in cases
            if case.lifecycle in {CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED}
        ]
        return ManagerCaseListDTO(
            items=tuple(
                [
                    *(
                        _case_summary(
                            case,
                            now,
                            attention=attention,
                            internal_effect_recorded=case.case_id in internal_effects,
                        )
                        for case, attention in open_cases
                    ),
                    *(
                        _case_summary(
                            case, now, internal_effect_recorded=case.case_id in internal_effects
                        )
                        for case in closed_cases
                    ),
                ]
            )
        )

    def _load_case(
        self, identity: ProductIdentity, case_id: str
    ) -> tuple[GucTenantScope, ManagerCase]:
        scope, stores, include_tenant = self._case_scope(identity)
        case = self._cases.load_accessible(
            case_id,
            scope,
            store_ids=stores,
            include_tenant_wide=include_tenant,
        )
        return scope, case

    def _active_case_followups(
        self, scope: GucTenantScope, case_ids: Iterable[str]
    ) -> tuple[dict[str, WakeupCommitment], frozenset[str]]:
        ids = tuple(case_ids)
        legacy = self._wakeups.active_for_cases(scope, ids)
        native = self._wakeups.active_for_cases(scope, ids, purpose=CASE_AGENT_FOLLOWUP)
        conflicts = frozenset(
            case_id
            for case_id in legacy.keys() & native.keys()
            if legacy[case_id].commitment_id != native[case_id].commitment_id
        )
        return {
            key: value for key, value in {**legacy, **native}.items() if key not in conflicts
        }, conflicts

    def case_detail(self, identity: ProductIdentity, case_id: str) -> CaseDetailDTO:
        scope, case = self._load_case(identity, case_id)
        events = self._cases.list_events(case_id, scope, store_id=case.store_id)
        now = self._now()
        active_wakeups, conflicts = self._active_case_followups(scope, (case.case_id,))
        active_wakeup = active_wakeups.get(case.case_id)
        ledger_state = next_check_state(
            next_check_at=None if case.lifecycle in _CLOSED_LIFECYCLES else case.next_check_at,
            active=active_wakeup,
            now=now,
        )
        if case.case_id in conflicts:
            ledger_state = (
                NextCheckState.ORPHANED
                if case.lifecycle in _CLOSED_LIFECYCLES
                else NextCheckState.MISMATCH
            )
        try:
            consumer = self._next_check_consumer()
        except Exception:
            consumer = NextCheckConsumerState.DELAYED
        stop = read_case_stop_progress(
            self._connect,
            case,
            scope,
            events=events,
        )
        action = case.next_user_action
        internal_effect = case.case_id in self._internal_effects.read_many(identity, (case,))
        projection = _case_execution(case, internal_effect_recorded=internal_effect)
        policy_refs = tuple(
            dict.fromkeys(
                event.policy_snapshot_ref
                for event in events
                if event.policy_snapshot_ref is not None
            )
        )
        limitations: list[str] = []
        if case.effect_capability is EffectCapability.EXTERNAL_EFFECT and not case.receipt_refs:
            limitations.append("No normalized external outcome receipt is linked.")
        reviewed_goal = self._accepted_goals.read(identity, case)
        conversation_context = self._accepted_goals.conversation_context(identity, case)
        reassessment_pending = bool(
            self._wakeups.active_for_cases(scope, (case.case_id,), purpose=CASE_REASSESSMENT)
        )
        # Read retained private output after all other blocking product queries.
        recorded_result = (
            self._operational_results.read(identity, case) if self._operational_results else None
        )
        notification = self._notifications.read_many(identity, (case,)).get(case.case_id)
        return CaseDetailDTO(
            notification=CaseNotificationDTO(**asdict(notification)) if notification else None,
            case=_case_summary(case, now, internal_effect_recorded=internal_effect),
            summary=_public_case_title(case),
            goal=case.goal_ref,
            reviewed_goal=reviewed_goal,
            task_interaction_available=(
                reviewed_goal is not None
                or conversation_context is not None
                or self._accepted_goals.interaction_available(identity, case)
            ),
            conversation_context=(
                CaseConversationContextDTO.model_validate(conversation_context)
                if conversation_context is not None
                else None
            ),
            operational_result=(
                OperationalResultDTO(
                    result_ref=recorded_result.result_ref,
                    body=recorded_result.body,
                    created_at=recorded_result.created_at,
                )
                if recorded_result is not None
                else None
            ),
            state=case.lifecycle.value,
            state_reason="",  # 🔒 내부 스냅샷 표현을 사용자에게 보이지 않는다.
            plan_steps=tuple(
                {"run_ref": ref, "status": "linked_not_inferred"} for ref in case.run_refs
            ),
            canonical_facts=tuple({"ref": ref} for ref in case.canonical_refs),
            evidence=tuple({"ref": ref} for ref in case.evidence_refs),
            policy_snapshot_summary={"refs": policy_refs},
            approvals=tuple(
                {"ref": ref, "status": "linked_not_inferred"} for ref in case.approval_refs
            ),
            execution_receipts=tuple(
                {"ref": ref, "status": "normalized_linked"} for ref in case.receipt_refs
            ),
            execution_status=projection.status,
            retry_state=projection.retry_state,
            execution_next_check_at=case.next_check_at,
            # 닫힌 업무는 다시 확인할 일이 없으므로 남은 표시 시각을 '미등록' 으로 보이지 않는다.
            # 반면 닫힌 업무에 active 약속이 남아 있으면 ORPHANED 로 드러난다.
            next_check_state=ledger_state,
            next_check_display=next_check_display(ledger_state, consumer),
            stop_progress=CaseStopProgressDTO(state=stop.state, delivery=stop.delivery),
            due_at=case.due_at,
            waiting_for=(
                CaseWaitingForDTO(
                    kind=action.kind,
                    label=action.label,
                    required_role=action.required_role,
                    expires_at=action.expires_at,
                    is_expired=action.expires_at is not None and action.expires_at <= now,
                )
                if action is not None and action.kind is not NextActionKind.NONE
                else None
            ),
            reassessment_pending=reassessment_pending,
            next_check_commitment_id=(
                active_wakeup.commitment_id if active_wakeup is not None else None
            ),
            cancel_outcome=projection.cancel_outcome,
            status_basis=projection.status_basis,
            last_receipt_at=None,
            timeline_cursor=events[-1].event_id if events else None,
            available_actions=_case_actions(case),
            privacy_notice=None,
            completion_status=(
                "satisfied" if case.lifecycle is CaseLifecycle.RESOLVED else "not_satisfied"
            ),
            forbidden_claims=(
                "provider_delivery_without_normalized_receipt",
                "business_completion_without_completion_predicate",
            ),
            limitations=tuple(limitations),
        )

    def case_events(
        self,
        identity: ProductIdentity,
        case_id: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> ManagerCaseEventsDTO:
        scope, case = self._load_case(identity, case_id)
        events, next_cursor = self._cases.page_events(
            case_id,
            scope,
            store_id=case.store_id,
            after_event_id=cursor,
            limit=limit,
        )
        return ManagerCaseEventsDTO(
            items=tuple(_event_dto(event) for event in events),
            next_cursor=next_cursor,
        )

    def _case_command(
        self,
        identity: ProductIdentity,
        case_id: str,
        *,
        command: str,
        mutation: CaseMutationDTO,
        build: Callable[[ManagerCase, str, datetime, str], Any],
        then: Callable[[Any, ManagerCase, str, datetime], object] | None = None,
    ) -> ManagerCaseSummaryDTO:
        scope, case = self._load_case(identity, case_id)
        wall_now = self._now()
        if mutation.client_observed_at > wall_now + timedelta(minutes=5):
            raise InvalidValue("client_observed_at is too far in the future")
        # Several commands can legitimately share one coarse application clock
        # value.  Preserve their causal/version order in the append-only timeline
        # instead of falling back to unrelated UUID ordering on timestamp ties.
        occurred_at = max(wall_now, case.updated_at + timedelta(microseconds=1))
        event_id = _case_command_event_id(identity, case_id, command, mutation.idempotency_key)
        request_ref = _mutation_request_ref(command, mutation)
        if case.version != mutation.expected_case_version:
            replay = next(
                (
                    event
                    for event in self._cases.list_events(case_id, scope, store_id=case.store_id)
                    if event.event_id == event_id
                ),
                None,
            )
            if replay is not None and request_ref in replay.evidence_refs:
                return _case_summary(case, occurred_at)
            raise ManagerCaseConflict("manager case version or idempotency binding conflict")
        change = build(case, event_id, occurred_at, request_ref)
        change = replace(
            change,
            event=replace(
                change.event,
                evidence_refs=(
                    *change.event.evidence_refs,
                    f"manager-case-version:{change.case.version}",
                ),
            ),
        )
        updated = self._cases.compare_and_set(
            change,
            mutation.expected_case_version,
            scope,
            store_id=case.store_id,
            then=(
                None
                if then is None
                else lambda cur, updated_case: then(cur, updated_case, event_id, occurred_at)
            ),
        )
        return _case_summary(updated, occurred_at)

    def acknowledge_case(
        self,
        identity: ProductIdentity,
        case_id: str,
        mutation: CaseMutationDTO,
    ) -> ManagerCaseSummaryDTO:
        return self._case_command(
            identity,
            case_id,
            command="acknowledge",
            mutation=mutation,
            build=lambda case, event_id, now, request_ref: acknowledge_manager_case(
                case=case,
                expected_tenant_id=identity.tenant_id,
                expected_store_id=case.store_id,
                event_id=event_id,
                idempotency_key=mutation.idempotency_key,
                actor_ref=identity.actor_id,
                occurred_at=now,
                evidence_refs=(request_ref,),
            ),
        )

    def assign_case(
        self,
        identity: ProductIdentity,
        case_id: str,
        mutation: CaseAssignMutationDTO,
    ) -> ManagerCaseSummaryDTO:
        def build(case: ManagerCase, event_id: str, now: datetime, request_ref: str):
            scope = GucTenantScope(identity.tenant_id)
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT role FROM tenant_memberships WHERE tenant_id=%s "
                        "AND user_id=%s AND status='active' "
                        "AND role=ANY(%s::text[]) "
                        "AND (role IN ('owner','hq_admin') OR store_id IS NOT DISTINCT FROM %s) "
                        "ORDER BY CASE role WHEN 'owner' THEN 1 WHEN 'hq_admin' THEN 2 ELSE 3 END "
                        "LIMIT 1 FOR SHARE",
                        (
                            identity.tenant_id,
                            mutation.assignee_ref,
                            list(_MANAGER_ROLES),
                            case.store_id,
                        ),
                    )
                    assignee = cur.fetchone()
            if assignee is None:
                raise PermissionDenied("assignee lacks active manager membership in case scope")
            change = assign_manager_case(
                case=case,
                expected_tenant_id=identity.tenant_id,
                expected_store_id=case.store_id,
                owner_kind=CaseOwnerKind(str(assignee["role"])),
                owner_ref=mutation.assignee_ref,
                event_id=event_id,
                idempotency_key=mutation.idempotency_key,
                actor_ref=identity.actor_id,
                occurred_at=now,
                evidence_refs=(request_ref,),
            )
            return change

        return self._case_command(
            identity,
            case_id,
            command="assign",
            mutation=mutation,
            build=build,
        )

    def reopen_case(
        self,
        identity: ProductIdentity,
        case_id: str,
        mutation: CaseReopenMutationDTO,
    ) -> ManagerCaseSummaryDTO:
        contract = CompletionContract(
            reopen_signals=frozenset({"new_evidence", "human_dispute", "provider_follow_up"})
        )
        return self._case_command(
            identity,
            case_id,
            command="reopen",
            mutation=mutation,
            build=lambda case, event_id, now, request_ref: transition_manager_case(
                case=case,
                expected_tenant_id=identity.tenant_id,
                expected_store_id=case.store_id,
                target=CaseLifecycle.ASSESSING,
                event_id=event_id,
                idempotency_key=mutation.idempotency_key,
                actor_type="product_user",
                actor_ref=identity.actor_id,
                occurred_at=now,
                evidence_refs=(request_ref, mutation.evidence_ref),
                completion_contract=contract,
                reopen_signal=mutation.reopen_signal,
            ),
        )

    def record_manual_result(
        self,
        identity: ProductIdentity,
        case_id: str,
        mutation: CaseManualResultMutationDTO,
    ) -> ManagerCaseSummaryDTO:
        return self._case_command(
            identity,
            case_id,
            command="manual-result",
            mutation=mutation,
            build=lambda case, event_id, now, request_ref: record_manual_case_result(
                case=case,
                expected_tenant_id=identity.tenant_id,
                expected_store_id=case.store_id,
                result=mutation.result,
                human_attestation_ref=mutation.human_attestation_ref,
                event_id=event_id,
                idempotency_key=mutation.idempotency_key,
                actor_ref=identity.actor_id,
                occurred_at=now,
                evidence_refs=(request_ref, *mutation.evidence_refs),
            ),
        )

    def revise_case_plan(
        self,
        identity: ProductIdentity,
        case_id: str,
        mutation: CasePlanRevisionMutationDTO,
    ) -> ManagerCaseSummaryDTO:
        return self._case_command(
            identity,
            case_id,
            command="revise-plan",
            mutation=mutation,
            build=lambda case, event_id, now, request_ref: revise_manager_case_plan(
                case=case,
                expected_tenant_id=identity.tenant_id,
                expected_store_id=case.store_id,
                superseded_plan_ref=mutation.superseded_plan_ref,
                replacement_plan_ref=mutation.replacement_plan_ref,
                event_id=event_id,
                idempotency_key=mutation.idempotency_key,
                actor_ref=identity.actor_id,
                occurred_at=now,
                evidence_refs=(request_ref, *mutation.evidence_refs),
            ),
        )

    def resume_case_monitoring(
        self,
        identity: ProductIdentity,
        case_id: str,
        mutation: CaseResumeMonitoringMutationDTO,
    ) -> ManagerCaseSummaryDTO:
        return self._case_command(
            identity,
            case_id,
            command="resume-monitoring",
            mutation=mutation,
            build=lambda case, event_id, now, request_ref: resume_manager_case_monitoring(
                case=case,
                expected_tenant_id=identity.tenant_id,
                expected_store_id=case.store_id,
                monitoring_ref=mutation.monitoring_ref,
                next_check_at=mutation.next_check_at,
                event_id=event_id,
                idempotency_key=mutation.idempotency_key,
                actor_ref=identity.actor_id,
                occurred_at=now,
                evidence_refs=(request_ref, *mutation.evidence_refs),
            ),
            # PLAN68 K05: 다음 확인은 원장의 약속으로 등록해야 실제 due 가 된다.
            # 따라서 업무 변경과 같은 트랜잭션에서 원장에 등록한다.
            then=lambda cur, updated, event_id, now: (
                self._wakeups.schedule_case_monitoring_in_transaction(
                    cur,
                    updated,
                    source_ref=f"case-event:{event_id}",
                    created_by=identity.actor_id,
                    now=now,
                )
            ),
        )

    def control_case(
        self,
        identity: ProductIdentity,
        case_id: str,
        *,
        command: Literal["stop", "takeover"],
        mutation: CaseMutationDTO,
    ) -> ManagerCaseSummaryDTO:
        scope, case = self._load_case(identity, case_id)
        wall_now = self._now()
        if mutation.client_observed_at > wall_now + timedelta(minutes=5):
            raise InvalidValue("client_observed_at is too far in the future")
        occurred_at = max(wall_now, case.updated_at + timedelta(microseconds=1))
        event_id = str(
            uuid5(
                NAMESPACE_URL,
                ":".join(
                    (
                        identity.tenant_id,
                        case_id,
                        identity.actor_id,
                        command,
                        mutation.idempotency_key,
                    )
                ),
            )
        )
        if case.version != mutation.expected_case_version:
            replayed = any(
                event.event_id == event_id
                for event in self._cases.list_events(case_id, scope, store_id=case.store_id)
            )
            if replayed:
                return _case_summary(case, occurred_at)
            raise ManagerCaseConflict("manager case version conflict")
        updated = self._case_controls.control(
            case_id=case.case_id,
            store_id=case.store_id,
            scope=scope,
            command=command,
            expected_version=mutation.expected_case_version,
            event_id=event_id,
            idempotency_key=mutation.idempotency_key,
            actor_ref=identity.actor_id,
            occurred_at=occurred_at,
            evidence_refs=(
                "actor-intent-sha256:" + sha256(mutation.actor_intent.encode("utf-8")).hexdigest(),
                f"manager-control:{command}",
                f"manager-case-version:{mutation.expected_case_version + 1}",
            ),
        )
        return _case_summary(updated, occurred_at)

    def connections(
        self,
        identity: ProductIdentity,
        *,
        store_id: str | None,
    ) -> ManagerConnectionListDTO:
        scope, stores, _ = self._case_scope(identity, store_id=store_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # P71-F049: 수신 사실은 `pos_webhook_events` 원장에서 연결마다 모은다.
                # 🔒 서명 검증을 통과했고(`signature_verified`) 같은 연결·같은 매장에 귀속된
                #    행만 센다. 연결을 알 수 없는 행은 어느 연결의 사실도 아니다.
                cur.execute(
                    "SELECT 'pos' AS connector,c.id::text,c.store_id::text,c.provider,c.status,"
                    "c.connected_at,COALESCE(c.status_changed_at,c.connected_at) "
                    "AS status_changed_at,c.revoked_at,c.status_reason,"
                    "(c.merchant_ref IS NOT NULL) AS external_ref_set,"
                    "ledger.last_received_at,"
                    "COALESCE(ledger.received_event_count,0) AS received_event_count,"
                    "COALESCE(ledger.quarantined_event_count,0) AS quarantined_event_count "
                    "FROM pos_connections c LEFT JOIN LATERAL ("
                    "SELECT max(e.received_at) AS last_received_at,"
                    "count(*)::int AS received_event_count,"
                    "(count(*) FILTER (WHERE e.downstream_status='user_input_required'))::int "
                    "AS quarantined_event_count "
                    "FROM pos_webhook_events e WHERE e.tenant_id=c.tenant_id "
                    "AND e.store_id=c.store_id AND e.connection_id=c.id "
                    "AND e.signature_verified) ledger ON true "
                    "WHERE c.tenant_id=%s AND c.store_id=ANY(%s::uuid[]) "
                    "ORDER BY c.store_id,c.provider,c.id",
                    (identity.tenant_id, list(stores)),
                )
                rows = [dict(row) for row in cur.fetchall()]
                # 리뷰 연결의 수신 이벤트는 서명 검증을 통과한 뒤에만 기록되므로 모두 센다.
                # 품질 기준으로 집계에서 빼는 개념이 없어 격리 건수는 0이다.
                cur.execute(
                    "SELECT 'review' AS connector,r.id::text,r.store_id::text,"
                    "r.platform AS provider,r.status,r.connected_at,"
                    "COALESCE(r.status_changed_at,r.connected_at) AS status_changed_at,"
                    "r.revoked_at,r.status_reason,(r.account_ref IS NOT NULL) AS external_ref_set,"
                    "ledger.last_received_at,"
                    "COALESCE(ledger.received_event_count,0) AS received_event_count,"
                    "0 AS quarantined_event_count "
                    "FROM review_connections r LEFT JOIN LATERAL ("
                    "SELECT max(e.received_at) AS last_received_at,"
                    "count(*)::int AS received_event_count "
                    "FROM review_webhook_events e WHERE e.tenant_id=r.tenant_id "
                    "AND e.store_id=r.store_id AND e.connection_id=r.id) ledger ON true "
                    "WHERE r.tenant_id=%s AND r.store_id=ANY(%s::uuid[]) "
                    "ORDER BY r.store_id,r.platform,r.id",
                    (identity.tenant_id, list(stores)),
                )
                rows += [dict(row) for row in cur.fetchall()]
        rows.sort(key=lambda row: (row["store_id"], row["connector"], row["provider"], row["id"]))
        return ManagerConnectionListDTO(
            as_of=self._now(),
            items=tuple(
                ManagerConnectionDTO(
                    connection_id=str(row["id"]),
                    connector=row["connector"],
                    store_id=str(row["store_id"]),
                    provider=str(row["provider"]),
                    status=str(row["status"]),
                    configured_at=row["connected_at"],
                    # A cred:// handle proves reference shape, not that a secret currently
                    # resolves. No durable resolution receipt is linked to this connection.
                    credential_configured=None,
                    data_evidence=(
                        "webhook_event_ledger"
                        if row["received_event_count"] > 0
                        else "connection_record_only"
                    ),
                    delivery_evidence="none",
                    effect_evidence="none",
                    last_received_at=row["last_received_at"],
                    received_event_count=int(row["received_event_count"]),
                    quarantined_event_count=int(row["quarantined_event_count"]),
                    # P71-F049 L2: 외부 번호 원문은 내보내지 않고 설정 여부만 알린다.
                    external_ref_set=bool(row["external_ref_set"]),
                    status_changed_at=row["status_changed_at"],
                    revoked_at=row["revoked_at"],
                    status_reason=row["status_reason"],
                    next_action=connection_next_action(row["status"]),
                )
                for row in rows
            ),
        )

    def today(self, identity: ProductIdentity, *, store_id: str | None) -> BriefingDTO:
        if identity.role not in _MANAGER_ROLES:
            raise PermissionDenied("manager briefing requires an operations decision role")
        now = self._now()
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                access = PostgresDashboardService._access(cur, identity, store_id)
                stores = list(access.selected_store_ids)
                include_tenant = access.include_tenant_wide
                runtime_roles = (
                    ["tenant", "store_mgr"]
                    if identity.role in {"owner", "hq_admin"}
                    else ["store_mgr"]
                )
                cur.execute(
                    "SELECT approval.id::text AS approval_id,approval.run_id::text AS run_id,"
                    "approval.required_role,approval.action_risk_tier AS risk_tier,"
                    "approval.preview_hash,approval.action_preview,"
                    "approval.created_at AS approval_created_at,"
                    "run.capability,run.run_version,run.policy_snapshot,"
                    "run.snapshot_schema_version,approval.store_id::text AS store_id,"
                    "store.name AS store_name FROM approval_requests approval "
                    "JOIN graph_runs run ON run.tenant_id=approval.tenant_id "
                    "AND run.run_id=approval.run_id LEFT JOIN stores store "
                    "ON store.tenant_id=approval.tenant_id AND store.id=approval.store_id "
                    "WHERE approval.tenant_id=%s AND approval.status='pending' "
                    "AND run.status='waiting_approval' "
                    "AND approval.requester_actor_id::text<>%s "
                    "AND approval.required_role=ANY(%s::text[]) "
                    "AND (approval.store_id=ANY(%s::uuid[]) OR (%s AND approval.store_id IS NULL)) "
                    "ORDER BY approval.created_at,approval.id",
                    (
                        identity.tenant_id,
                        identity.actor_id,
                        runtime_roles,
                        stores,
                        include_tenant,
                    ),
                )
                approval_rows = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    "SELECT pending.id::text AS proposal_id,pending.target AS surface,"
                    "pending.store_id::text AS store_id,store.name AS store_name,"
                    "pending.created_at AS proposal_created_at FROM pending_writes pending "
                    "LEFT JOIN stores store ON store.tenant_id=pending.tenant_id "
                    "AND store.id=pending.store_id WHERE pending.tenant_id=%s "
                    "AND pending.kind='product_proposal' AND pending.status='pending' "
                    "AND (pending.store_id=ANY(%s::uuid[]) OR (%s AND pending.store_id IS NULL)) "
                    "ORDER BY pending.created_at,pending.id",
                    (identity.tenant_id, stores, include_tenant),
                )
                proposal_rows = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    "SELECT run.run_id::text AS run_id,run.store_id::text AS store_id,"
                    "store.name AS store_name,run.capability,run.status AS run_status,"
                    "run.run_version,run.updated_at AS run_updated_at,"
                    "approval.id::text AS approval_id,approval.status AS approval_status,"
                    "approval.created_at AS approval_created_at,resume.consumed_at,"
                    "outbox.id::text AS outbox_id,outbox.status AS outbox_status,"
                    "outbox.created_at AS outbox_created_at,driver.status AS driver_status,"
                    "driver.created_at AS driver_created_at,"
                    # PLAN_60 P4 (진단 A9) — 에이전트가 한 말. 없으면 NULL 이고 카드는
                    # 종전 일반 문구로 돌아간다(빈 카드가 되지 않는다).
                    "note.title AS agent_note_title,note.body AS agent_note_body,"
                    # P71-F014 — 알림 전달 단계(게시, 도달, 열람, 결과 불명)의 증거 시각.
                    "note.published_at AS agent_note_published_at,"
                    "note.accepted_at AS agent_note_accepted_at,"
                    "note.reached_at AS agent_note_reached_at,"
                    "note.read_at AS agent_note_read_at,"
                    "note.unknown_since AS agent_note_unknown_since,"
                    "driver.has_normalized_receipt FROM graph_runs run "
                    "LEFT JOIN stores store ON store.tenant_id=run.tenant_id "
                    "AND store.id=run.store_id "
                    "LEFT JOIN LATERAL (SELECT item.id,item.status,item.created_at "
                    "FROM approval_requests item WHERE item.tenant_id=run.tenant_id "
                    "AND item.run_id=run.run_id ORDER BY item.created_at DESC,item.id DESC "
                    "LIMIT 1) "
                    "approval ON true LEFT JOIN graph_resumes resume "
                    "ON resume.tenant_id=run.tenant_id AND resume.approval_request_id=approval.id "
                    "LEFT JOIN outbox ON outbox.tenant_id=run.tenant_id "
                    "AND outbox.approval_request_id=approval.id LEFT JOIN LATERAL "
                    "(SELECT call.status,call.created_at,"
                    "call.normalized_ref IS NOT NULL AS has_normalized_receipt "
                    "FROM driver_calls call "
                    "WHERE call.tenant_id=run.tenant_id AND call.outbox_id=outbox.id "
                    "ORDER BY call.created_at DESC,call.id DESC LIMIT 1) driver ON true "
                    # PLAN_60 P4 — ⓑ. 알림은 **원천이 아니라 부속**이다: 카드의 주인은
                    # 여전히 `graph_runs` 이고 여기서는 문구만 얹는다. 그래서 중복이
                    # 원리적으로 불가능하다 — 새 카드를 만들지 않기 때문이다.
                    #
                    # 🔒 `target_ref` 로 **보는 사람 앞으로 온 것**만 고른다. 이 질의는
                    #    role `app` 으로 돌아 `tenant_isolation`(테넌트만) 정책을 타므로,
                    #    행위자 격리는 RLS 가 아니라 **이 절**이 한다. 빼면 같은 테넌트의
                    #    다른 점주 알림이 새고, 그것은 조용하다.
                    "LEFT JOIN LATERAL (SELECT note.title,note.body,note.published_at,"
                    "note.accepted_at,note.reached_at,note.read_at,note.unknown_since FROM "
                    "notification_deliveries note WHERE note.tenant_id=run.tenant_id "
                    "AND note.run_id=run.run_id AND note.target_ref=%s "
                    "AND note.status='delivered' AND note.title IS NOT NULL "
                    "ORDER BY note.created_at DESC,note.id DESC LIMIT 1) note ON true "
                    "WHERE run.tenant_id=%s "
                    "AND (run.store_id=ANY(%s::uuid[]) OR (%s AND run.store_id IS NULL)) "
                    "AND NOT EXISTS (SELECT 1 FROM approval_requests pending "
                    "WHERE pending.tenant_id=run.tenant_id AND pending.run_id=run.run_id "
                    "AND pending.status='pending') AND (run.status=ANY(%s::text[]) "
                    "OR outbox.status IN ('pending','leased','failed','dead_letter','dispatched')) "
                    "ORDER BY run.updated_at DESC,run.run_id DESC LIMIT 100",
                    (
                        # ⚠️ LATERAL 이 WHERE 앞이라 이 인자가 **첫 번째**다. 순서를
                        #    틀리면 tenant_id 로 target_ref 를 비교해 조용히 0행이 된다.
                        identity.actor_id,
                        identity.tenant_id,
                        stores,
                        include_tenant,
                        list(_ACTIVE_RUN_STATES),
                    ),
                )
                run_rows = [dict(row) for row in cur.fetchall()]
                # P71 fixops: 지표는 F044 지점 비교와 같은 기간 하나에서만 읽는다. 매장·지표별
                # 최신 행을 따로 고르면 기간이 다른 값이 한 매장에 섞인다.
                _, metric_rows = read_period_metrics(
                    cur, tenant_id=identity.tenant_id, store_ids=stores
                )
                cur.execute(
                    "SELECT id::text AS store_id,name FROM stores WHERE tenant_id=%s "
                    "AND id=ANY(%s::uuid[]) ORDER BY id",
                    (identity.tenant_id, stores),
                )
                store_names = {str(row["store_id"]): str(row["name"]) for row in cur.fetchall()}
                # PLAN_70 6.9 — 매니저 없이 보낸 마감 알림. run 이 없어 위 run 카드에 붙지
                # 못한다. 🔒 `target_ref` 로 보는 사람 앞으로 온 행만 고른다(위 LATERAL 과
                # 같은 이유: 이 질의의 RLS 는 테넌트만 가른다). 알림 행과 마감 기록은
                # 발송기가 만든 멱등 키로 정확히 잇는다.
                cur.execute(
                    "SELECT note.id::text AS notification_id,alert.store_id::text AS store_id,"
                    "store.name AS store_name,store.onboarding_state,"
                    "billing.state AS billing_state,alert.grant_id::text AS grant_id,"
                    "alert.alert_date,alert.deadline,note.created_at,note.published_at,"
                    "note.accepted_at,note.reached_at,note.read_at,note.unknown_since,"
                    "catalog.extracted_at,"
                    "catalog.ttl_days,catalog.source,catalog.apply_end,"
                    "source.expires_at AS source_expires_at,"
                    "'grant-deadline:'||source.source_id::text AS native_source_ref "
                    "FROM notification_deliveries note JOIN grant_deadline_alerts alert "
                    "ON alert.tenant_id=note.tenant_id AND note.idempotency_key="
                    "'grant-deadline:'||alert.store_id::text||':'||alert.grant_id::text||':'"
                    "||alert.alert_date::text||':'||note.target_ref "
                    "JOIN stores store ON store.tenant_id=alert.tenant_id "
                    "AND store.id=alert.store_id "
                    "JOIN grants_catalog catalog ON catalog.id=alert.grant_id "
                    "AND (catalog.tenant_id IS NULL OR catalog.tenant_id=alert.tenant_id) "
                    "LEFT JOIN billing_subscriptions billing "
                    "ON billing.tenant_id=alert.tenant_id "
                    "LEFT JOIN agent_manager_deadline_sources source "
                    "ON source.tenant_id=alert.tenant_id AND source.store_id=alert.store_id "
                    "AND source.grant_id=alert.grant_id AND source.alert_date=alert.alert_date "
                    "WHERE note.tenant_id=%s AND note.target_ref=%s AND note.channel='app' "
                    "AND note.template_id=%s AND note.run_id IS NULL "
                    "AND note.status='delivered' AND alert.store_id=ANY(%s::uuid[]) "
                    "AND alert.deadline>=%s "
                    "ORDER BY alert.deadline,note.created_at DESC,note.id LIMIT 50",
                    (
                        identity.tenant_id,
                        identity.actor_id,
                        DEADLINE_TEMPLATE_ID,
                        stores,
                        kst_date(now),
                    ),
                )
                deadline_rows = [dict(row) for row in cur.fetchall()]

        manager_cases = self._cases.list_accessible(
            scope,
            store_ids=tuple(stores),
            include_tenant_wide=include_tenant,
            limit=200,
        )
        linked_approval_ids = frozenset(
            identifier
            for case in manager_cases
            for identifier in _opaque_ref_ids(case.approval_refs)
        )
        linked_run_ids = frozenset(
            identifier for case in manager_cases for identifier in _opaque_ref_ids(case.run_refs)
        )

        warnings: list[str] = []
        decision_items: list[BriefingItemDTO] = []
        for row in approval_rows:
            if str(row["approval_id"]) in linked_approval_ids:
                continue
            capability = _canonical_capability(row.pop("capability", None))
            if capability is None:
                warnings.append("unknown_capability_approval_hidden")
                continue
            row["capability_id"] = capability
            item = _approval_item(row, now)
            if item.next_user_action is None:
                warnings.append("approval_missing_frozen_expiry_or_preview")
            decision_items.append(item)
        decision_items.extend(_proposal_item(row, now) for row in proposal_rows)

        in_progress: list[BriefingItemDTO] = []
        for row in run_rows:
            if str(row["run_id"]) in linked_run_ids:
                continue
            capability = _canonical_capability(row.pop("capability", None))
            if capability is None:
                warnings.append("unknown_capability_run_hidden")
                continue
            row["capability_id"] = capability
            in_progress.append(_progress_item(row, now))

        normal_case_counts: dict[str, int] = {}
        case_freshness: list[FreshnessDTO] = []
        attention_cases: list[ManagerCase] = []
        for case in manager_cases:
            if case.lifecycle in {CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED}:
                normal_case_counts[case.feature_id] = normal_case_counts.get(case.feature_id, 0) + 1
                continue
            case_freshness.append(_case_freshness(case, now))
            if case.user_attention.value == "none" and case.next_user_action is None:
                normal_case_counts[case.feature_id] = normal_case_counts.get(case.feature_id, 0) + 1
                continue
            attention_cases.append(case)

        cases_by_id = {case.case_id: case for case in attention_cases}
        notifications = self._notifications.read_many(identity, attention_cases)
        internal_effects = self._internal_effects.read_many(identity, attention_cases)
        active_wakeups, conflicts = self._active_case_followups(scope, cases_by_id)
        ranked_case_attention = rank_attention(
            tuple(_attention_candidate(case, now) for case in attention_cases),
            now=now,
        )
        case_rank = {
            decision.candidate.case_id: index
            for index, decision in enumerate(ranked_case_attention)
        }
        for attention in ranked_case_attention:
            case = cases_by_id[attention.candidate.case_id]
            item = _case_briefing_item(
                case,
                now,
                store_names=store_names,
                attention=attention,
                active_wakeup=active_wakeups.get(case.case_id),
                followup_conflict=case.case_id in conflicts,
                internal_effect_recorded=case.case_id in internal_effects,
            )
            notification = notifications.get(case.case_id)
            if notification is not None:
                item = item.model_copy(
                    update={"notification": CaseNotificationDTO(**asdict(notification))}
                )
            if item.next_user_action is not None or attention.effective_attention.value in {
                "decision",
                "immediate",
            }:
                decision_items.append(item)
            else:
                in_progress.append(item)

        def briefing_order(item: BriefingItemDTO) -> tuple[object, ...]:
            base = _briefing_order(item)
            rank = case_rank.get(item.case_id) if item.id.startswith("case:") else None
            return (*base[:2], 0 if rank is not None else 1, rank or 0, *base[2:])

        decision_items.sort(key=briefing_order)
        in_progress.sort(key=briefing_order)
        decision_items, suppressed_nonurgent = _cap_nonurgent(decision_items)
        suppressed_reminders = len(attention_cases) - len(ranked_case_attention)
        # 🔒 같은 마감 사건의 native Case 카드가 **실제로 화면에 있을 때만** 접는다.
        #    Case 가 있다는 것만으로 접으면 attention 이 없는 Case 때문에 알림이 사라진다.
        case_by_source_ref = {case.source_ref: case.case_id for case in manager_cases}
        displayed_case_ids = frozenset(
            item.case_id for item in (*decision_items, *in_progress) if item.id.startswith("case:")
        )
        deadline_notices: list[DeadlineNoticeItemDTO] = []
        for row in deadline_rows:
            row["native_case_id"] = case_by_source_ref.get(row.pop("native_source_ref") or "")
            notice = deadline_briefing_item(row, now=now, displayed_case_ids=displayed_case_ids)
            if notice is not None:
                deadline_notices.append(notice)

        # 🔒 전용 COUNT 다 — 위 `manager_cases` 리스트는 `LIMIT 200` 이라 그 위에서
        #    세면 사건이 200건을 넘는 순간 조용히 잘린다(PLAN_53 §2.2.1).
        day_start, day_end = kst_day_bounds(now)
        auto_closed_count = self._cases.count_auto_closed(
            scope,
            store_ids=tuple(stores),
            include_tenant_wide=include_tenant,
            resolved_from=day_start,
            resolved_until=day_end,
        )

        metrics: dict[str, dict[str, Any]] = {}
        metric_times: list[datetime] = []
        for row in metric_rows:
            store_summary = metrics.setdefault(
                row["store_id"],
                {"store_id": row["store_id"], "store_name": row["store_name"], "metrics": {}},
            )
            store_summary["metrics"][row["metric"]] = float(row["value"])
            metric_times.append(row["measured_at"])
        all_freshness = [
            *(item.freshness for item in (*decision_items, *in_progress)),
            *case_freshness,
        ]
        if metric_times:
            all_freshness.extend(_freshness(value, now) for value in metric_times)
        source_freshness: SourceFreshness = (
            "unavailable"
            if not all_freshness
            else "stale"
            if any(item.is_stale for item in all_freshness)
            else "fresh"
        )
        return BriefingDTO(
            as_of=now,
            tenant_id=identity.tenant_id,
            store_scope=access.selected_store_ids,
            source_freshness=source_freshness,
            decision_items=tuple(decision_items),
            in_progress_items=tuple(in_progress),
            deadline_notices=tuple(deadline_notices),
            normal_summary=NormalSummaryDTO(
                store_count=len(access.selected_store_ids),
                metric_count=len(metric_rows),
                stores=tuple(
                    NormalStoreMetricsDTO(
                        store_id=str(metrics[key]["store_id"]),
                        store_name=str(metrics[key]["store_name"]),
                        metrics=dict(metrics[key]["metrics"]),
                    )
                    for key in sorted(metrics)
                ),
                normal_manager_cases_by_feature={
                    key: normal_case_counts[key] for key in sorted(normal_case_counts)
                },
                suppressed_nonurgent_decision_count=suppressed_nonurgent,
                suppressed_redundant_reminder_count=suppressed_reminders,
                auto_closed_count=auto_closed_count,
            ),
            connection_warnings=tuple(dict.fromkeys(warnings)),
            next_refresh_at=now + timedelta(minutes=5),
        )


def create_manager_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresManagerService | None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "manager identity verification unavailable"
        )

    def configured() -> PostgresManagerService:
        if service is None:
            raise HTTPException(status_code=503, detail="manager_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, KeyError):
            raise HTTPException(status_code=404, detail="manager_case_not_found") from exc
        if isinstance(exc, ManagerCaseConflict | ManagerContractConflict | SerializationFailure):
            raise HTTPException(status_code=409, detail="manager_case_conflict") from exc
        if isinstance(exc, DelegationPolicyConflict):
            raise HTTPException(status_code=409, detail="delegation_policy_conflict") from exc
        if isinstance(exc, IllegalTransition | InvalidValue | ValueError):
            raise HTTPException(status_code=422, detail="invalid_manager_case_command") from exc
        raise exc

    @router.get("/v1/manager/briefings/today", response_model=BriefingDTO)
    def today(
        request: Request,
        store_id: Annotated[UUID | None, Query(alias="storeId")] = None,
    ) -> BriefingDTO:
        try:
            return configured().today(
                identity(request), store_id=str(store_id) if store_id else None
            )
        except Exception as exc:
            translate(exc)

    @router.get("/v1/manager/cases", response_model=ManagerCaseListDTO)
    def list_cases(
        request: Request,
        store_id: Annotated[UUID | None, Query(alias="storeId")] = None,
        feature_id: Annotated[FeatureId | None, Query(alias="featureId")] = None,
        state: CaseLifecycle | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 100,
    ) -> ManagerCaseListDTO:
        try:
            return configured().list_cases(
                identity(request),
                store_id=str(store_id) if store_id else None,
                feature_id=feature_id,
                lifecycle=state,
                limit=limit,
            )
        except Exception as exc:
            translate(exc)

    @router.get("/v1/manager/policies", response_model=DelegationPolicyListDTO)
    def policies(
        request: Request,
        store_id: Annotated[UUID | None, Query(alias="storeId")] = None,
        feature_id: Annotated[FeatureId | None, Query(alias="featureId")] = None,
    ) -> DelegationPolicyListDTO:
        try:
            return configured().policies(
                identity(request),
                store_id=str(store_id) if store_id else None,
                feature_id=feature_id,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/manager/policies",
        response_model=DelegationPolicyMutationResultDTO,
        status_code=201,
    )
    def create_policy_version(
        body: DelegationPolicyVersionRequestDTO,
        request: Request,
    ) -> DelegationPolicyMutationResultDTO:
        try:
            return configured().create_policy_version(identity(request), body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/manager/policies/{feature_id}/activate",
        response_model=DelegationPolicyMutationResultDTO,
    )
    def activate_policy_version(
        feature_id: FeatureId,
        body: DelegationPolicyActivateDTO,
        request: Request,
    ) -> DelegationPolicyMutationResultDTO:
        try:
            return configured().activate_policy_version(
                identity(request), feature_id=feature_id, body=body
            )
        except KeyError as exc:
            raise HTTPException(
                status_code=404, detail="delegation_policy_version_not_found"
            ) from exc
        except Exception as exc:
            translate(exc)

    @router.get("/v1/manager/connections", response_model=ManagerConnectionListDTO)
    def connections(
        request: Request,
        store_id: Annotated[UUID | None, Query(alias="storeId")] = None,
    ) -> ManagerConnectionListDTO:
        try:
            return configured().connections(
                identity(request), store_id=str(store_id) if store_id else None
            )
        except Exception as exc:
            translate(exc)

    @router.get("/v1/manager/cases/{case_id}", response_model=CaseDetailDTO)
    def case_detail(case_id: UUID, request: Request, response: Response) -> CaseDetailDTO:
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Vary"] = "Authorization"
        try:
            return configured().case_detail(identity(request), str(case_id))
        except Exception as exc:
            translate(exc)

    @router.get("/v1/manager/cases/{case_id}/events", response_model=ManagerCaseEventsDTO)
    def case_events(
        case_id: UUID,
        request: Request,
        cursor: UUID | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ManagerCaseEventsDTO:
        try:
            return configured().case_events(
                identity(request),
                str(case_id),
                cursor=str(cursor) if cursor else None,
                limit=limit,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/manager/cases/{case_id}/acknowledge",
        response_model=ManagerCaseSummaryDTO,
    )
    def acknowledge_case(
        case_id: UUID, body: CaseMutationDTO, request: Request
    ) -> ManagerCaseSummaryDTO:
        try:
            return configured().acknowledge_case(identity(request), str(case_id), body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/manager/cases/{case_id}/assign",
        response_model=ManagerCaseSummaryDTO,
    )
    def assign_case(
        case_id: UUID, body: CaseAssignMutationDTO, request: Request
    ) -> ManagerCaseSummaryDTO:
        try:
            return configured().assign_case(identity(request), str(case_id), body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/manager/cases/{case_id}/reopen",
        response_model=ManagerCaseSummaryDTO,
    )
    def reopen_case(
        case_id: UUID, body: CaseReopenMutationDTO, request: Request
    ) -> ManagerCaseSummaryDTO:
        try:
            return configured().reopen_case(identity(request), str(case_id), body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/manager/cases/{case_id}/manual-result",
        response_model=ManagerCaseSummaryDTO,
    )
    def manual_result(
        case_id: UUID, body: CaseManualResultMutationDTO, request: Request
    ) -> ManagerCaseSummaryDTO:
        try:
            return configured().record_manual_result(identity(request), str(case_id), body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/manager/cases/{case_id}/revise-plan",
        response_model=ManagerCaseSummaryDTO,
    )
    def revise_plan(
        case_id: UUID, body: CasePlanRevisionMutationDTO, request: Request
    ) -> ManagerCaseSummaryDTO:
        try:
            return configured().revise_case_plan(identity(request), str(case_id), body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/manager/cases/{case_id}/resume-monitoring",
        response_model=ManagerCaseSummaryDTO,
    )
    def resume_monitoring(
        case_id: UUID, body: CaseResumeMonitoringMutationDTO, request: Request
    ) -> ManagerCaseSummaryDTO:
        try:
            return configured().resume_case_monitoring(identity(request), str(case_id), body)
        except Exception as exc:
            translate(exc)

    @router.post("/v1/manager/cases/{case_id}/stop", response_model=ManagerCaseSummaryDTO)
    def stop_case(case_id: UUID, body: CaseMutationDTO, request: Request) -> ManagerCaseSummaryDTO:
        try:
            return configured().control_case(
                identity(request), str(case_id), command="stop", mutation=body
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/manager/cases/{case_id}/takeover", response_model=ManagerCaseSummaryDTO)
    def takeover_case(
        case_id: UUID, body: CaseMutationDTO, request: Request
    ) -> ManagerCaseSummaryDTO:
        try:
            return configured().control_case(
                identity(request), str(case_id), command="takeover", mutation=body
            )
        except Exception as exc:
            translate(exc)

    return router
