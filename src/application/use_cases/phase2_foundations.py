"""Pure Phase 2 use cases; persistence and external effects are injected callbacks."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any, Literal

from src.domain.entities.phase2_foundations import (
    AutomationInboxItem,
    AutomationRouteResult,
    AutomationRunRequest,
    AutonomyChange,
    BreakGlassGrant,
    CanaryDecision,
    CanaryDeployment,
    CanaryMetrics,
    CanaryPolicy,
    EvalCandidate,
    EvalDataset,
    KakaoConsent,
    KakaoDispatchResult,
    KakaoMessage,
    KakaoTemplate,
    Membership,
    NormalizedSale,
    Phase2Actor,
    PosConnection,
    PosWebhookEvent,
    PromotionApprovalResult,
    PromotionDecision,
    PromotionMetrics,
    PromotionProposal,
    QuotaDecision,
    QuotaResource,
    SaleBatch,
    StorePlacement,
    TenantOnboarding,
    TenantPolicy,
    TenantUsage,
    VersionBundle,
    WebhookIngestResult,
    assert_no_raw_secrets,
    assert_tenant,
    score_sales,
    wilson_lower_bound,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    InvalidValue,
    PermissionDenied,
)
from src.domain.interfaces.ports import Automation, PolicySnapshotRef, RuntimeIdentity, TriggerKind
from src.domain.services.automation import decide_triage_route, validate_automation
from src.domain.value_objects.enums import AutonomyLevel, MutabilityTier, Role


def _tenant_admin(actor: Phase2Actor, tenant_id: str) -> None:
    if actor.role is Role.PLATFORM:
        return
    assert_tenant(tenant_id, actor.tenant_id or "")
    if actor.role is not Role.TENANT:
        raise PermissionDenied("tenant admin or platform role required")


def onboard_tenant(
    *,
    onboarding: TenantOnboarding,
    actor: Phase2Actor,
    persist: Callable[[TenantOnboarding, Membership], None],
) -> tuple[TenantOnboarding, Membership]:
    if actor.role is not Role.PLATFORM:
        raise PermissionDenied("only platform may create a tenant")
    membership = Membership(
        tenant_id=onboarding.tenant_id,
        actor_id=onboarding.admin_actor_id,
        role=Role.TENANT,
    )
    persist(onboarding, membership)
    return onboarding, membership


def set_tenant_policy(
    *,
    tenant_id: str,
    actor: Phase2Actor,
    tenant_policy: TenantPolicy,
    persist: Callable[[TenantPolicy], None],
) -> TenantPolicy:
    assert_tenant(tenant_id, tenant_policy.tenant_id)
    _tenant_admin(actor, tenant_id)
    persist(tenant_policy)
    return tenant_policy


def move_store(
    *,
    tenant_id: str,
    actor: Phase2Actor,
    store: StorePlacement,
    target_tenant_id: str,
    target_brand_id: str,
    persist: Callable[[StorePlacement], None],
) -> StorePlacement:
    assert_tenant(tenant_id, store.tenant_id)
    _tenant_admin(actor, tenant_id)
    if target_tenant_id != tenant_id and actor.role is not Role.PLATFORM:
        raise PermissionDenied("cross-tenant store move requires platform role")
    moved = StorePlacement(target_tenant_id, store.store_id, target_brand_id)
    persist(moved)
    return moved


def merge_brand(
    *,
    tenant_id: str,
    actor: Phase2Actor,
    stores: Sequence[StorePlacement],
    brand_id: str,
    persist: Callable[[tuple[StorePlacement, ...]], None],
) -> tuple[StorePlacement, ...]:
    _tenant_admin(actor, tenant_id)
    if not stores:
        raise InvalidValue("brand merge requires at least one store")
    assert_tenant(tenant_id, *(store.tenant_id for store in stores))
    if len({store.store_id for store in stores}) != len(stores):
        raise InvalidValue("brand merge stores must be unique")
    merged = tuple(StorePlacement(tenant_id, store.store_id, brand_id) for store in stores)
    persist(merged)
    return merged


def issue_break_glass(
    *,
    tenant_id: str,
    actor: Phase2Actor,
    subject_actor_id: str,
    allowed_actions: tuple[str, ...],
    reason: str,
    expires_at: datetime,
    now: datetime,
    audit: Callable[[dict[str, str]], str],
) -> BreakGlassGrant:
    if actor.role is not Role.PLATFORM:
        raise PermissionDenied("break-glass grant requires platform role")
    if expires_at <= now:
        raise InvalidValue("break-glass expiry must be in the future")
    digest = hashlib.sha256(
        f"{tenant_id}:{subject_actor_id}:{reason}:{expires_at.isoformat()}".encode()
    ).hexdigest()[:20]
    grant_id = f"break-glass:{digest}"
    audit_ref = audit(
        {
            "event": "break_glass.granted",
            "tenant_id": tenant_id,
            "grant_id": grant_id,
            "subject_actor_id": subject_actor_id,
            "approved_by": actor.actor_id,
            "reason": reason,
        }
    )
    return BreakGlassGrant(
        grant_id,
        tenant_id,
        subject_actor_id,
        actor.actor_id,
        allowed_actions,
        reason,
        expires_at,
        audit_ref,
    )


def use_break_glass(
    *,
    tenant_id: str,
    grant: BreakGlassGrant,
    action: str,
    now: datetime,
    audit: Callable[[dict[str, str]], str],
) -> bool:
    assert_tenant(tenant_id, grant.tenant_id)
    if now >= grant.expires_at:
        raise PermissionDenied("break-glass grant expired")
    if action not in grant.allowed_actions:
        raise PermissionDenied("action is outside break-glass grant")
    audit_ref = audit(
        {
            "event": "break_glass.used",
            "tenant_id": tenant_id,
            "grant_id": grant.grant_id,
            "subject_actor_id": grant.subject_actor_id,
            "action": action,
        }
    )
    if not audit_ref:
        raise InvalidValue("break-glass use requires durable audit ref")
    return True


_DEGRADABLE_QUOTAS = frozenset({"driver_calls", "trace_retention_days"})


def enforce_quota(
    *,
    tenant_id: str,
    tenant_policy: TenantPolicy,
    usage: TenantUsage,
    resource: QuotaResource,
    requested: int,
    record: Callable[[str, int], None],
) -> QuotaDecision:
    assert_tenant(tenant_id, tenant_policy.tenant_id, usage.tenant_id)
    if requested < 0:
        raise InvalidValue("quota request must be non-negative")
    try:
        cap = tenant_policy.quota.cap_for(resource)
        projected = usage.value_for(resource) + requested
    except KeyError as exc:
        raise InvalidValue(f"unknown quota resource: {resource}") from exc
    if projected > cap:
        if resource in _DEGRADABLE_QUOTAS:
            return QuotaDecision(resource, "degrade", projected, cap)
        return QuotaDecision(resource, "deny", projected, cap)
    record(resource, requested)
    return QuotaDecision(resource, "allow", projected, cap)


def dispatch_kakao(
    *,
    tenant_id: str,
    consent: KakaoConsent,
    template: KakaoTemplate,
    message: KakaoMessage,
    claim: Callable[[str], bool],
    record: Callable[[str, str], None],
    send: Callable[[KakaoMessage], str],
    fallback: Callable[[KakaoMessage], str],
) -> KakaoDispatchResult:
    assert_tenant(tenant_id, consent.tenant_id, template.tenant_id, message.tenant_id)
    if consent.recipient_id != message.recipient_id:
        raise CrossTenantAccess("Kakao consent belongs to a different recipient")
    if template.template_id != message.template_id or template.kind != message.kind:
        raise InvalidValue("Kakao message does not match approved template")
    if not template.approved:
        raise PermissionDenied("Kakao template is not approved")
    if set(template.parameter_names) != {key for key, _ in message.parameters}:
        raise InvalidValue("Kakao template parameter set mismatch")
    if not consent.allows(message.kind):
        raise ConsentRequired("Kakao recipient consent/opt-out blocks this message")
    # ``claim`` is the injected atomic INSERT/ON CONFLICT boundary.
    if not claim(message.idempotency_key):
        return KakaoDispatchResult("duplicate", message.idempotency_key)

    status: Literal["delivered", "fallback"]
    try:
        provider_ref = send(message)
        status = "delivered"
    except Exception:  # provider details stay behind the injected adapter
        provider_ref = fallback(message)
        status = "fallback"
    if not provider_ref:
        raise InvalidValue("notification callback must return a provider/fallback reference")
    record(message.idempotency_key, status)
    return KakaoDispatchResult(status, message.idempotency_key, provider_ref)


def ingest_pos_webhook(
    *,
    tenant_id: str,
    connection: PosConnection,
    event: PosWebhookEvent,
    received_at: datetime,
    raw_body: bytes,
    payload: Mapping[str, Any],
    verify_signature: Callable[[str, bytes, str], bool],
    normalize: Callable[[PosWebhookEvent, Mapping[str, Any]], Sequence[NormalizedSale]],
    persist_if_absent: Callable[[SaleBatch], bool],
    emit_downstream: Callable[[SaleBatch], None],
    request_user_input: Callable[[SaleBatch], None],
    quality_threshold: float = 0.8,
    max_age_seconds: int = 300,
) -> WebhookIngestResult:
    assert_tenant(tenant_id, connection.tenant_id, event.tenant_id)
    if connection.store_id != event.store_id or connection.provider != event.provider:
        raise CrossTenantAccess("POS connection does not own webhook store/provider")
    if not connection.consent_granted:
        raise ConsentRequired("POS merchant consent is required")
    if not raw_body or max_age_seconds <= 0:
        raise InvalidValue("POS webhook body and positive replay window are required")
    assert_no_raw_secrets(payload)
    age_seconds = (received_at - event.occurred_at).total_seconds()
    if age_seconds < -30 or age_seconds > max_age_seconds:
        raise InvalidValue("stale or future POS webhook rejected")
    if not verify_signature(connection.webhook_secret_ref, raw_body, event.signature):
        raise PermissionDenied("POS webhook signature verification failed")

    sales = tuple(normalize(event, payload))
    seen: set[str] = set()
    for item in sales:
        assert_tenant(tenant_id, item.tenant_id)
        if item.store_id != event.store_id or item.provider != event.provider:
            raise CrossTenantAccess("normalized POS row escaped store/provider scope")
        if item.raw_payload_ref != event.raw_payload_ref:
            raise InvalidValue("normalized POS row must retain webhook raw_payload_ref")
        if item.idempotency_key in seen:
            raise InvalidValue("duplicate POS idempotency key inside webhook batch")
        seen.add(item.idempotency_key)
    quality = score_sales(sales, threshold=quality_threshold)
    batch = SaleBatch(
        tenant_id,
        event.store_id,
        event.provider,
        event.event_id,
        event.raw_payload_ref,
        sales,
        quality,
    )
    if not persist_if_absent(batch):
        return WebhookIngestResult("duplicate", None)
    if quality.downstream_enabled:
        emit_downstream(batch)
    else:
        request_user_input(batch)
    return WebhookIngestResult("accepted", batch)


def build_eval_dataset(
    *,
    tenant_id: str,
    capability: str,
    tag: str,
    as_of: datetime,
    candidates: Sequence[EvalCandidate],
    snapshot_bytes: bytes,
    persist: Callable[[EvalDataset], None],
) -> EvalDataset:
    if not tenant_id or not capability or not tag:
        raise InvalidValue("tenant_id, capability, and dataset tag are required")
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise InvalidValue("dataset as_of must be timezone-aware")
    if not candidates:
        raise InvalidValue("eval dataset requires candidates")
    if not snapshot_bytes:
        raise InvalidValue("redacted eval snapshot bytes are required for external SHA")
    for candidate in candidates:
        assert_tenant(tenant_id, candidate.tenant_id)
        if candidate.capability != capability:
            raise InvalidValue("eval candidate capability mismatch")
        if not candidate.promotable:
            raise InvalidValue("eval candidate must pass all three gates")
    ordered = tuple(sorted(candidates, key=lambda item: item.trace_id))
    # Stable ordering guards the object; SHA stamps the actual curated/redacted snapshot bytes.
    dataset = EvalDataset(
        tenant_id,
        capability,
        tag,
        as_of,
        hashlib.sha256(snapshot_bytes).hexdigest(),
        ordered,
    )
    persist(dataset)
    return dataset


_LEVEL_ORDER = {
    AutonomyLevel.L0: 0,
    AutonomyLevel.L1: 1,
    AutonomyLevel.L2: 2,
    AutonomyLevel.L3: 3,
    AutonomyLevel.L4: 4,
}


def _quality_reason(metrics: PromotionMetrics) -> str | None:
    if metrics.silent_wrong_count:
        return "silent_wrong_answer"
    if metrics.citation_failure_rate > 0.05:
        return "citation_failure"
    correction_limit = min(0.20, metrics.baseline_user_correction_rate * 2)
    if metrics.user_correction_rate > correction_limit:
        return "user_correction_regression"
    return None


def propose_promotion(
    *,
    tenant_id: str,
    capability: str,
    from_level: AutonomyLevel,
    to_level: AutonomyLevel,
    mutability_tier: MutabilityTier,
    metrics: PromotionMetrics,
    dataset_ref: str,
    evaluator_version: str,
    candidate_versions: VersionBundle,
    known_good_versions: VersionBundle,
    identity: RuntimeIdentity,
    policy_snapshot_ref: PolicySnapshotRef,
) -> PromotionDecision:
    if not tenant_id or not capability or not dataset_ref or not evaluator_version:
        raise InvalidValue("promotion requires tenant, capability, dataset, and evaluator refs")
    assert_tenant(tenant_id, identity.tenant_id, policy_snapshot_ref.tenant_id)
    if _LEVEL_ORDER[to_level] != _LEVEL_ORDER[from_level] + 1:
        return PromotionDecision(False, "non_sequential_transition", 0.0)
    if mutability_tier is MutabilityTier.T0 and to_level is AutonomyLevel.L4:
        return PromotionDecision(False, "t0_l4_forbidden", 0.0)
    quality_reason = _quality_reason(metrics)
    if quality_reason:
        return PromotionDecision(False, quality_reason, 0.0)

    lower = wilson_lower_bound(metrics.adoption_successes, metrics.adoption_total)
    eligible = False
    reason = "threshold_not_met"
    if from_level is AutonomyLevel.L1:
        eligible = metrics.adoption_total >= 50 and lower >= 0.90
        reason = "eligible" if eligible else "adoption_wilson_threshold"
    elif from_level is AutonomyLevel.L2:
        eligible = (
            metrics.approval_total >= 100
            and metrics.approval_rate >= 0.95
            and metrics.rollback_count == 0
        )
        reason = "eligible" if eligible else "approval_or_rollback_threshold"
    elif from_level is AutonomyLevel.L3:
        eligible = (
            metrics.unchanged_total >= 100
            and metrics.unchanged_rate >= 0.99
            and metrics.rollback_count == 0
        )
        reason = "eligible" if eligible else "unchanged_or_rollback_threshold"
    else:
        reason = "unsupported_transition"
    if not eligible:
        return PromotionDecision(False, reason, lower)

    proposal_digest = hashlib.sha256(
        f"{tenant_id}:{capability}:{from_level}:{to_level}:{dataset_ref}".encode()
    ).hexdigest()[:20]
    proposal = PromotionProposal(
        proposal_id=f"promotion:{proposal_digest}",
        tenant_id=tenant_id,
        capability=capability,
        from_level=from_level,
        to_level=to_level,
        mutability_tier=mutability_tier,
        dataset_ref=dataset_ref,
        evaluator_version=evaluator_version,
        candidate_versions=candidate_versions,
        known_good_versions=known_good_versions,
        identity=identity,
        policy_snapshot_ref=policy_snapshot_ref,
    )
    return PromotionDecision(True, "eligible", lower, proposal)


def approve_promotion(
    *,
    tenant_id: str,
    actor: Phase2Actor,
    proposal: PromotionProposal,
    versions_available: Callable[[VersionBundle], bool],
    commit: Callable[[AutonomyChange], str],
) -> PromotionApprovalResult:
    assert_tenant(tenant_id, proposal.tenant_id)
    _tenant_admin(actor, tenant_id)
    if proposal.status != "pending":
        raise InvalidValue("only pending promotion may be approved")
    if not versions_available(proposal.candidate_versions) or not versions_available(
        proposal.known_good_versions
    ):
        return PromotionApprovalResult(False, proposal, "version_unavailable")
    change = AutonomyChange(
        proposal.tenant_id,
        proposal.capability,
        proposal.from_level,
        proposal.to_level,
        proposal.candidate_versions,
        proposal.dataset_ref,
        proposal.evaluator_version,
        proposal.identity,
        proposal.policy_snapshot_ref,
    )
    audit_ref = commit(change)
    if not audit_ref:
        raise InvalidValue("promotion commit must atomically return an audit ref")
    approved = replace(proposal, status="approved", audit_ref=audit_ref)
    return PromotionApprovalResult(True, approved)


def evaluate_canary(
    *,
    tenant_id: str,
    deployment: CanaryDeployment,
    metrics: CanaryMetrics,
    policy: CanaryPolicy,
    versions_available: Callable[[VersionBundle], bool],
    apply_versions: Callable[[VersionBundle, str], str],
) -> CanaryDecision:
    assert_tenant(tenant_id, deployment.tenant_id)
    if metrics.samples < policy.min_samples:
        return CanaryDecision("hold", deployment.rollout_percent, deployment.candidate_versions)
    success_rate = metrics.successes / metrics.samples
    error_rate = metrics.errors / metrics.samples
    failed = (
        success_rate < policy.min_success_rate
        or error_rate > policy.max_error_rate
        or metrics.average_cost_krw > policy.max_average_cost_krw
    )
    if failed:
        target = deployment.known_good_versions
        if not versions_available(target):
            return CanaryDecision("version_unavailable", 0, target)
        audit_ref = apply_versions(target, "rollback")
        if not audit_ref:
            raise InvalidValue("rollback must return an audit ref")
        return CanaryDecision("rollback", 0, target, audit_ref)
    if deployment.rollout_percent == 100:
        return CanaryDecision("hold", 100, deployment.candidate_versions)
    target = deployment.candidate_versions
    if not versions_available(target):
        return CanaryDecision("version_unavailable", deployment.rollout_percent, target)
    audit_ref = apply_versions(target, "promote")
    if not audit_ref:
        raise InvalidValue("canary promotion must return an audit ref")
    rollout = min(100, deployment.rollout_percent + policy.rollout_step_percent)
    return CanaryDecision("promote", rollout, target, audit_ref)


def fire_automation(
    *,
    tenant_id: str,
    automation: Automation,
    trigger_kind: TriggerKind,
    trigger_event_id: str,
    event_name: str | None,
    create_run: Callable[[Automation, str], str],
) -> AutomationRunRequest:
    assert_tenant(tenant_id, automation.identity.tenant_id)
    validate_automation(automation)
    if not automation.enabled:
        raise PermissionDenied("disabled automation cannot fire")
    if automation.trigger.kind is not trigger_kind:
        raise InvalidValue("automation trigger kind mismatch")
    if trigger_kind is TriggerKind.GOAL:
        raise InvalidValue("goal automation remains fail-closed")
    if trigger_kind is TriggerKind.SCHEDULE:
        if automation.identity.auth_type != "platform_service_account":
            raise PermissionDenied("schedule automation requires platform_service_account")
    elif event_name != automation.trigger.event_name:
        raise InvalidValue("automation event_name mismatch")
    if not trigger_event_id:
        raise InvalidValue("trigger_event_id is required for idempotency")
    idempotency_key = f"automation:{tenant_id}:{automation.automation_id}:{trigger_event_id}"
    run_id = create_run(automation, idempotency_key)
    if not run_id:
        raise InvalidValue("automation create_run callback returned no run_id")
    return AutomationRunRequest(tenant_id, automation.automation_id, run_id, idempotency_key)


def route_automation_result(
    *,
    tenant_id: str,
    automation: Automation,
    run_id: str,
    summary_ref: str,
    judge_passed: bool,
    persist_if_absent: Callable[[AutomationInboxItem], bool],
) -> AutomationRouteResult:
    assert_tenant(tenant_id, automation.identity.tenant_id)
    route = decide_triage_route(
        risk_tier=automation.max_action_risk_tier,
        judge_passed=judge_passed,
    )
    if route == "auto_execute":
        return AutomationRouteResult(route, None)
    item = AutomationInboxItem(tenant_id, automation.automation_id, run_id, route, summary_ref)
    created = persist_if_absent(item)
    return AutomationRouteResult(route, item if created else None, duplicate=not created)


def list_inbox(
    *,
    tenant_id: str,
    load: Callable[[str], Sequence[AutomationInboxItem]],
) -> tuple[AutomationInboxItem, ...]:
    rows = tuple(load(tenant_id))
    assert_tenant(tenant_id, *(row.tenant_id for row in rows))
    return rows
