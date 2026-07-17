from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.delegation_policy import (
    DelegationScope,
    SafetyDenyOverlay,
    compile_delegation_policy,
    create_delegation_policy_version,
)

TENANT_ID = "11111111-1111-1111-1111-111111111111"
STORE_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
NOW = datetime(2026, 7, 14, tzinfo=UTC)


def _policy(
    scope: DelegationScope,
    *,
    store_id: str | None = None,
    feature_id: str | None = None,
    allowed: tuple[str, ...] = (),
    denied: tuple[str, ...] = (),
    caps: dict[str, int] | None = None,
    retention_days: int | None = None,
    escalation: tuple[str, ...] = ("owner",),
):
    return create_delegation_policy_version(
        policy_id=str(uuid4()),
        tenant_id=TENANT_ID,
        scope_kind=scope,
        store_id=store_id,
        feature_id=feature_id,
        version=1,
        goal=f"goal-{scope.value}",
        thresholds={"alert_krw": 100_000},
        digest_schedule=("08:00+09:00",),
        escalation_chain=escalation,
        allowed_a0_actions=allowed,
        a1_bundle_limits=caps or {},
        forbidden_actions=denied,
        retention_days=retention_days,
        effective_from=NOW - timedelta(days=1),
        expires_at=None,
        created_by="owner-1",
        approved_by="owner-1",
        supersedes_version=None,
    )


def test_scope_precedence_is_deny_wins_and_caps_only_shrink():
    tenant = _policy(
        DelegationScope.TENANT,
        allowed=("draft_reply", "notify_owner"),
        caps={"recipients": 100, "cost_krw": 50_000},
        retention_days=90,
    )
    store = _policy(
        DelegationScope.STORE,
        store_id=STORE_ID,
        denied=("notify_owner",),
        caps={"recipients": 20},
        retention_days=30,
        escalation=("store_manager", "owner"),
    )
    feature = _policy(
        DelegationScope.FEATURE,
        feature_id="F10",
        allowed=("notify_owner", "summarize_campaign"),
        caps={"cost_krw": 10_000},
    )

    compiled = compile_delegation_policy(
        tenant_id=TENANT_ID,
        store_id=STORE_ID,
        feature_id="F10",
        policies=(tenant, store, feature),
        platform_hard_denies=frozenset({"auto_dispatch"}),
        safety_overlay=SafetyDenyOverlay(("summarize_campaign",), 7),
        now=NOW,
    )

    assert compiled.allowed_a0_actions == ("draft_reply",)
    assert compiled.forbidden_actions == (
        "auto_dispatch",
        "notify_owner",
        "summarize_campaign",
    )
    assert compiled.a1_bundle_limits == {"cost_krw": 10_000, "recipients": 20}
    assert compiled.retention_days == 30
    assert compiled.escalation_chain == ("store_manager", "owner")
    assert compiled.revocation_epoch == 7
    assert compiled.compiled_authorization_digest.startswith("sha256:")
    assert compiled.delegation_policy_ref == f"delegation-policy:{feature.policy_id}"
    assert compiled.delegation_policy_version == feature.version
    assert compiled.delegation_policy_hash == feature.canonical_hash
    assert compiled.compiled_diff["allowed_a0_actions"] == ["draft_reply"]
    assert compiled.compiled_diff["revocation_epoch"] == 7
    assert compiled.compiled_diff["policy_refs"][-1].endswith(":v1")


def test_missing_tenant_policy_uses_conservative_no_action_default():
    compiled = compile_delegation_policy(
        tenant_id=TENANT_ID,
        store_id=STORE_ID,
        feature_id="F02",
        policies=(),
        platform_hard_denies=frozenset({"external_notify"}),
        safety_overlay=SafetyDenyOverlay((), 0),
        now=NOW,
    )

    assert compiled.allowed_a0_actions == ()
    assert compiled.forbidden_actions == ("external_notify",)
    assert compiled.goal.startswith("Ask before acting")
    assert compiled.delegation_policy_ref == "delegation-policy:server-conservative-default"
    assert compiled.delegation_policy_version == 1
    assert len(compiled.delegation_policy_hash) == 64
    assert compiled.compiled_diff == {"forbidden_actions": ["external_notify"]}


def test_overlapping_same_precedence_and_cross_tenant_fail_closed():
    first = _policy(DelegationScope.TENANT)
    second = _policy(DelegationScope.TENANT)

    with pytest.raises(InvalidValue, match="conflicting active TENANT"):
        compile_delegation_policy(
            tenant_id=TENANT_ID,
            store_id=None,
            feature_id="F01",
            policies=(first, second),
            platform_hard_denies=frozenset(),
            safety_overlay=SafetyDenyOverlay((), 0),
            now=NOW,
        )

    other = create_delegation_policy_version(
        policy_id=str(uuid4()),
        tenant_id="22222222-2222-2222-2222-222222222222",
        scope_kind=DelegationScope.TENANT,
        store_id=None,
        feature_id=None,
        version=1,
        goal="other",
        thresholds={},
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=(),
        a1_bundle_limits={},
        forbidden_actions=(),
        retention_days=None,
        effective_from=NOW,
        expires_at=None,
        created_by="owner-2",
        approved_by=None,
        supersedes_version=None,
    )
    with pytest.raises(InvalidValue, match="cross tenant"):
        compile_delegation_policy(
            tenant_id=TENANT_ID,
            store_id=None,
            feature_id="F01",
            policies=(other,),
            platform_hard_denies=frozenset(),
            safety_overlay=SafetyDenyOverlay((), 0),
            now=NOW,
        )


def test_canonical_policy_hash_rejects_tampering():
    policy = _policy(DelegationScope.TENANT)

    with pytest.raises(InvalidValue, match="canonical_json"):
        type(policy)(
            **{
                **policy.__dict__,
                "canonical_json": {**policy.canonical_json, "goal": "tampered"},
            }
        )
