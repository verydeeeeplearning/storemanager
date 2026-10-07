from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.phase2_foundations import (
    approve_promotion,
    build_eval_dataset,
    enforce_quota,
    evaluate_canary,
    fire_automation,
    ingest_pos_webhook,
    propose_promotion,
    route_automation_result,
)
from src.domain.entities.phase2_foundations import (
    AutomationInboxItem,
    CanaryDeployment,
    CanaryMetrics,
    CanaryPolicy,
    EvalCandidate,
    NormalizedSale,
    Phase2Actor,
    PosConnection,
    PosWebhookEvent,
    PromotionMetrics,
    SaleBatch,
    TenantPolicy,
    TenantQuota,
    TenantUsage,
    VersionBundle,
    assert_no_raw_secrets,
    score_sales,
    wilson_lower_bound,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    InvalidValue,
    PermissionDenied,
)
from src.domain.interfaces.ports import ActionRiskTier, TriggerKind
from src.domain.value_objects.enums import AutonomyLevel, MutabilityTier, Role
from test.builders import (
    make_automation,
    make_identity,
    make_policy_snapshot_ref,
    make_trigger_spec,
)

T1 = "tenant-1"
T2 = "tenant-2"
NOW = datetime(2026, 7, 13, 12, tzinfo=UTC)


def actor(role: Role = Role.TENANT, tenant_id: str | None = T1) -> Phase2Actor:
    return Phase2Actor(actor_id=f"{role.value}-1", role=role, tenant_id=tenant_id)


def quota() -> TenantQuota:
    return TenantQuota(
        max_llm_tokens=1_000,
        max_driver_calls=10,
        max_queue_depth=5,
        max_storage_bytes=10_000,
        max_trace_retention_days=30,
    )


def policy(tenant_id: str = T1) -> TenantPolicy:
    return TenantPolicy(
        tenant_id=tenant_id,
        allowed_tools=frozenset({"notify_send", "pos_fetch"}),
        allowed_models=frozenset({"gpt-4o-mini"}),
        connector_credential_refs=(("tossplace", "cred://tossplace/access"),),
        quota=quota(),
        audit_retention_days=90,
    )


def versions(suffix: str) -> VersionBundle:
    return VersionBundle(
        graph_version=f"g-{suffix}",
        executable_digest="sha256:" + ("1" * 64),
        prompt_version=f"p-{suffix}",
        agent_version=f"a-{suffix}",
        tool_registry_version=f"t-{suffix}",
        model_policy_version=f"m-{suffix}",
        policy_version=f"pol-{suffix}",
        okf_commit_sha=f"okf-{suffix}",
        ruleset_version=f"r-{suffix}",
    )


def sale(
    *,
    tenant_id: str = T1,
    complete: bool = True,
    raw_payload_ref: str = "payload://pos/event-1",
) -> NormalizedSale:
    return NormalizedSale(
        tenant_id=tenant_id,
        store_id="store-1",
        provider="tossplace",
        source_row_id="row-1" if complete else "",
        business_date="2026-07-13" if complete else "",
        menu_id="americano" if complete else None,
        quantity=2 if complete else None,
        amount_krw=9_000 if complete else None,
        raw_payload_ref=raw_payload_ref,
        idempotency_key="pos:store-1:row-1",
    )


def test_tenant_policy_credential_ref_and_raw_secret_boundary() -> None:
    tenant_policy = policy()
    assert tenant_policy.allows_tool("notify_send")
    assert tenant_policy.allows_model("gpt-4o-mini")
    assert tenant_policy.credential_for("tossplace") == "cred://tossplace/access"
    with pytest.raises(InvalidValue, match="credential_ref"):
        TenantPolicy(
            tenant_id=T1,
            allowed_tools=frozenset(),
            allowed_models=frozenset({"gpt-4o-mini"}),
            connector_credential_refs=(("pos", "raw-token"),),
            quota=quota(),
            audit_retention_days=30,
        )
    with pytest.raises(InvalidValue, match="raw secret"):
        assert_no_raw_secrets({"nested": {"access_token": "secret-value"}})


def test_quota_fail_closed_and_degraded_resources() -> None:
    usage = TenantUsage(T1, 900, 9, 4, 9_000, 20)
    recorded: list[tuple[str, int]] = []
    allowed = enforce_quota(
        tenant_id=T1,
        tenant_policy=policy(),
        usage=usage,
        resource="llm_tokens",
        requested=50,
        record=lambda resource, amount: recorded.append((resource, amount)),
    )
    assert allowed.decision == "allow" and recorded == [("llm_tokens", 50)]
    denied = enforce_quota(
        tenant_id=T1,
        tenant_policy=policy(),
        usage=usage,
        resource="llm_tokens",
        requested=200,
        record=lambda *_: pytest.fail("denied quota must not be consumed"),
    )
    degraded = enforce_quota(
        tenant_id=T1,
        tenant_policy=policy(),
        usage=usage,
        resource="driver_calls",
        requested=2,
        record=lambda *_: pytest.fail("degraded quota must not be consumed"),
    )
    assert denied.decision == "deny"
    assert degraded.decision == "degrade"
    with pytest.raises(CrossTenantAccess):
        enforce_quota(
            tenant_id=T2,
            tenant_policy=policy(),
            usage=usage,
            resource="queue_depth",
            requested=1,
            record=lambda *_: None,
        )


def test_pos_webhook_signed_idempotent_and_quality_gated() -> None:
    connection = PosConnection(
        T1,
        "store-1",
        "tossplace",
        "cred://tossplace/access",
        "cred://tossplace/webhook-secret",
        True,
    )
    event = PosWebhookEvent(
        T1,
        "store-1",
        "tossplace",
        "event-1",
        NOW,
        "sig-ok",
        "payload://pos/event-1",
    )
    persisted: set[str] = set()
    downstream: list[str] = []
    fallback: list[str] = []

    def persist(batch: SaleBatch) -> bool:
        event_id = batch.event_id
        if event_id in persisted:
            return False
        persisted.add(event_id)
        return True

    kwargs = dict(
        tenant_id=T1,
        connection=connection,
        event=event,
        received_at=NOW + timedelta(seconds=5),
        raw_body=b'{"sale": 1}',
        payload={"sale": 1},
        verify_signature=lambda secret_ref, _body, signature: (
            secret_ref == "cred://tossplace/webhook-secret" and signature == "sig-ok"
        ),
        normalize=lambda _event, _payload: (sale(),),
        persist_if_absent=persist,
        emit_downstream=lambda batch: downstream.append(batch.event_id),
        request_user_input=lambda batch: fallback.append(batch.event_id),
        quality_threshold=0.8,
    )
    first = ingest_pos_webhook(**kwargs)
    second = ingest_pos_webhook(**kwargs)
    assert first.status == "accepted" and first.batch is not None
    assert first.batch.quality.downstream_enabled is True
    assert second.status == "duplicate"
    assert downstream == ["event-1"] and fallback == []

    with pytest.raises(PermissionDenied, match="signature"):
        ingest_pos_webhook(
            **{
                **kwargs,
                "event": PosWebhookEvent(
                    T1, "store-1", "tossplace", "event-bad", NOW, "bad", "payload://pos/bad"
                ),
            }
        )


def test_pos_webhook_consent_replay_secret_and_low_quality_fallback() -> None:
    base = PosConnection(
        T1,
        "store-1",
        "tossplace",
        "cred://tossplace/access",
        "cred://tossplace/webhook",
        True,
    )
    event = PosWebhookEvent(
        T1, "store-1", "tossplace", "event-2", NOW, "ok", "payload://pos/event-2"
    )
    common = dict(
        tenant_id=T1,
        event=event,
        received_at=NOW,
        raw_body=b"{}",
        payload={},
        verify_signature=lambda *_: True,
        normalize=lambda _e, _p: (sale(complete=False, raw_payload_ref="payload://pos/event-2"),),
        persist_if_absent=lambda _: True,
        emit_downstream=lambda _: pytest.fail("low quality must not activate downstream"),
        request_user_input=lambda _: None,
    )
    low = ingest_pos_webhook(connection=base, **common)
    assert low.batch is not None and low.batch.quality.downstream_enabled is False
    assert score_sales((sale(),), threshold=0.8).score == 1.0

    with pytest.raises(ConsentRequired):
        ingest_pos_webhook(
            connection=PosConnection(
                T1,
                "store-1",
                "tossplace",
                "cred://tossplace/access",
                "cred://tossplace/webhook",
                False,
            ),
            **common,
        )
    with pytest.raises(InvalidValue, match="stale"):
        ingest_pos_webhook(
            connection=base,
            **{**common, "received_at": NOW + timedelta(minutes=10)},
        )
    with pytest.raises(InvalidValue, match="raw secret"):
        ingest_pos_webhook(
            connection=base,
            **{**common, "payload": {"access_token": "leak"}},
        )


def test_eval_dataset_requires_three_gates_and_tenant_partition() -> None:
    candidate = EvalCandidate(
        tenant_id=T1,
        capability="MON-03",
        trace_id="trace-1",
        inputs_ref="payload://eval/in-1",
        expected_ref="payload://eval/out-1",
        sme_approved=True,
        redaction_applied=True,
        assertion_eval_passed=True,
    )
    saved: list[object] = []
    dataset = build_eval_dataset(
        tenant_id=T1,
        capability="MON-03",
        tag="holdout-v1",
        as_of=NOW,
        candidates=(candidate,),
        snapshot_bytes=b'{"redacted":true}',
        persist=saved.append,
    )
    assert dataset.external_sha256 == hashlib.sha256(b'{"redacted":true}').hexdigest()
    assert saved == [dataset]
    with pytest.raises(InvalidValue, match="three gates"):
        build_eval_dataset(
            tenant_id=T1,
            capability="MON-03",
            tag="bad",
            as_of=NOW,
            candidates=(
                EvalCandidate(
                    T1,
                    "MON-03",
                    "trace-2",
                    "payload://eval/in-2",
                    "payload://eval/out-2",
                    True,
                    False,
                    True,
                ),
            ),
            snapshot_bytes=b"redacted",
            persist=lambda _: pytest.fail("invalid trace must not persist"),
        )
    with pytest.raises(CrossTenantAccess):
        build_eval_dataset(
            tenant_id=T2,
            capability="MON-03",
            tag="bad",
            as_of=NOW,
            candidates=(candidate,),
            snapshot_bytes=b"redacted",
            persist=lambda _: None,
        )


def good_metrics() -> PromotionMetrics:
    return PromotionMetrics(
        adoption_successes=50,
        adoption_total=50,
        approval_successes=95,
        approval_total=100,
        unchanged_successes=100,
        unchanged_total=100,
        rollback_count=0,
        silent_wrong_count=0,
        citation_failure_count=0,
        user_correction_count=2,
        baseline_user_correction_rate=0.05,
    )


def test_wilson_and_promotion_thresholds_are_tenant_scoped() -> None:
    assert wilson_lower_bound(50, 50) >= 0.9
    decision = propose_promotion(
        tenant_id=T1,
        capability="MON-03",
        from_level=AutonomyLevel.L1,
        to_level=AutonomyLevel.L2,
        mutability_tier=MutabilityTier.T2,
        metrics=good_metrics(),
        dataset_ref="holdout:MON-03:v1",
        evaluator_version="eval-v1",
        candidate_versions=versions("candidate"),
        known_good_versions=versions("good"),
        identity=make_identity(tenant_id=T1),
        policy_snapshot_ref=make_policy_snapshot_ref(tenant_id=T1),
    )
    assert decision.eligible and decision.proposal is not None
    blocked = propose_promotion(
        tenant_id=T1,
        capability="LAB-01",
        from_level=AutonomyLevel.L3,
        to_level=AutonomyLevel.L4,
        mutability_tier=MutabilityTier.T0,
        metrics=good_metrics(),
        dataset_ref="holdout:lab:v1",
        evaluator_version="eval-v1",
        candidate_versions=versions("candidate"),
        known_good_versions=versions("good"),
        identity=make_identity(tenant_id=T1),
        policy_snapshot_ref=make_policy_snapshot_ref(tenant_id=T1),
    )
    assert not blocked.eligible and blocked.reason == "t0_l4_forbidden"
    weak = good_metrics().__class__(**{**good_metrics().__dict__, "adoption_successes": 40})
    assert not propose_promotion(
        tenant_id=T1,
        capability="MON-03",
        from_level=AutonomyLevel.L1,
        to_level=AutonomyLevel.L2,
        mutability_tier=MutabilityTier.T2,
        metrics=weak,
        dataset_ref="holdout:weak",
        evaluator_version="eval-v1",
        candidate_versions=versions("candidate"),
        known_good_versions=versions("good"),
        identity=make_identity(tenant_id=T1),
        policy_snapshot_ref=make_policy_snapshot_ref(tenant_id=T1),
    ).eligible


def test_promotion_approval_pins_versions_and_is_atomic_callback() -> None:
    decision = propose_promotion(
        tenant_id=T1,
        capability="MON-03",
        from_level=AutonomyLevel.L2,
        to_level=AutonomyLevel.L3,
        mutability_tier=MutabilityTier.T2,
        metrics=good_metrics(),
        dataset_ref="holdout:v1",
        evaluator_version="eval-v1",
        candidate_versions=versions("candidate"),
        known_good_versions=versions("good"),
        identity=make_identity(tenant_id=T1),
        policy_snapshot_ref=make_policy_snapshot_ref(tenant_id=T1),
    )
    assert decision.proposal is not None
    committed: list[object] = []
    unavailable = approve_promotion(
        tenant_id=T1,
        actor=actor(),
        proposal=decision.proposal,
        versions_available=lambda _: False,
        commit=lambda change: committed.append(change) or "audit:bad",
    )
    assert unavailable.failure_class == "version_unavailable" and committed == []
    approved = approve_promotion(
        tenant_id=T1,
        actor=actor(),
        proposal=decision.proposal,
        versions_available=lambda _: True,
        commit=lambda change: committed.append(change) or "audit:promotion-1",
    )
    assert approved.applied and approved.proposal.audit_ref == "audit:promotion-1"
    assert committed[0].candidate_versions == versions("candidate")
    with pytest.raises(CrossTenantAccess):
        approve_promotion(
            tenant_id=T2,
            actor=actor(tenant_id=T2),
            proposal=decision.proposal,
            versions_available=lambda _: True,
            commit=lambda _: "audit:no",
        )


def test_canary_holds_promotes_or_rolls_back_known_good() -> None:
    deployment = CanaryDeployment(
        tenant_id=T1,
        capability="MON-03",
        candidate_versions=versions("candidate"),
        known_good_versions=versions("good"),
        rollout_percent=10,
    )
    canary_policy = CanaryPolicy(30, 0.9, 0.05, 5_000, 25)
    applied: list[VersionBundle] = []
    hold = evaluate_canary(
        tenant_id=T1,
        deployment=deployment,
        metrics=CanaryMetrics(10, 10, 0, 100),
        policy=canary_policy,
        versions_available=lambda _: True,
        apply_versions=lambda bundle, _action: applied.append(bundle) or "audit:1",
    )
    promote = evaluate_canary(
        tenant_id=T1,
        deployment=deployment,
        metrics=CanaryMetrics(100, 98, 1, 100),
        policy=canary_policy,
        versions_available=lambda _: True,
        apply_versions=lambda bundle, _action: applied.append(bundle) or "audit:2",
    )
    rollback = evaluate_canary(
        tenant_id=T1,
        deployment=deployment,
        metrics=CanaryMetrics(100, 70, 20, 100),
        policy=canary_policy,
        versions_available=lambda _: True,
        apply_versions=lambda bundle, _action: applied.append(bundle) or "audit:3",
    )
    assert hold.action == "hold" and hold.audit_ref is None
    assert promote.action == "promote" and promote.rollout_percent == 35
    assert rollback.action == "rollback" and rollback.rollout_percent == 0
    assert applied == [versions("candidate"), versions("good")]


def test_schedule_event_automation_and_inbox_fail_closed() -> None:
    schedule = make_automation(
        identity=make_identity(tenant_id=T1, auth_type="platform_service_account")
    )
    created: list[str] = []
    run = fire_automation(
        tenant_id=T1,
        automation=schedule,
        trigger_kind=TriggerKind.SCHEDULE,
        trigger_event_id="schedule:2026-07-13T12:00Z",
        event_name=None,
        create_run=lambda _automation, key: created.append(key) or "run-1",
    )
    assert run.run_id == "run-1" and run.idempotency_key in created
    with pytest.raises(PermissionDenied, match="platform_service_account"):
        fire_automation(
            tenant_id=T1,
            automation=make_automation(identity=make_identity(tenant_id=T1)),
            trigger_kind=TriggerKind.SCHEDULE,
            trigger_event_id="schedule:bad",
            event_name=None,
            create_run=lambda *_: "never",
        )

    event = make_automation(
        identity=make_identity(tenant_id=T1),
        trigger=make_trigger_spec(kind=TriggerKind.EVENT, capability="MON-03"),
        max_action_risk_tier=ActionRiskTier.R3,
    )
    fire_automation(
        tenant_id=T1,
        automation=event,
        trigger_kind=TriggerKind.EVENT,
        trigger_event_id="event-1",
        event_name="grant.deadline_near",
        create_run=lambda *_: "run-event",
    )
    inbox: list[AutomationInboxItem] = []
    routed = route_automation_result(
        tenant_id=T1,
        automation=event,
        run_id="run-event",
        summary_ref="payload://summary/run-event",
        judge_passed=True,
        persist_if_absent=lambda item: inbox.append(item) is None,
    )
    assert routed.route == "await_approval" and len(inbox) == 1


def test_goal_automation_remains_fail_closed() -> None:
    goal = make_automation(
        identity=make_identity(tenant_id=T1),
        trigger=make_trigger_spec(kind=TriggerKind.GOAL),
        enabled=True,
    )
    with pytest.raises(InvalidValue):
        fire_automation(
            tenant_id=T1,
            automation=goal,
            trigger_kind=TriggerKind.GOAL,
            trigger_event_id="goal-1",
            event_name=None,
            create_run=lambda *_: "never",
        )
