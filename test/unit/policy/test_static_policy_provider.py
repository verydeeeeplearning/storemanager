"""StaticPolicyProvider — PolicyProviderPort Phase 1 구현 (PLAN_38 F-D-2 US-17).

tenant별 PolicySnapshot(budget_caps·provider_allowlist 포함)을 정적으로 구성. DB 불요.
"""
from src.domain.interfaces import ports
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider
from test.builders import make_identity


def test_is_policy_provider_port():
    assert isinstance(StaticPolicyProvider(), ports.PolicyProviderPort)


def test_snapshot_for_carries_tenant_and_allowlist():
    tenant_id = "22222222-2222-2222-2222-222222222222"
    snap = StaticPolicyProvider().snapshot_for(
        make_identity(tenant_id=tenant_id, model_name=None)
    )
    assert snap.tenant_id == tenant_id
    assert snap.provider_allowlist == ("nvidia",)
    assert snap.allowed_models == ("z-ai/glm-5.2",)


def test_budget_caps_have_token_and_turn_limits():
    snap = StaticPolicyProvider().snapshot_for(make_identity())
    assert snap.budget_caps["max_turns"] > 0
    assert snap.budget_caps["max_input_tokens"] > 0
    assert snap.budget_caps["max_cost_krw"] > 0
    assert snap.budget_caps["max_no_progress_turns"] > 0
    assert snap.budget_caps["max_repeated_tool_calls"] > 0
    assert snap.approval_thresholds["hitl_approval_timeout_ms"] == "259200000"


def test_hitl_timeout_override_is_frozen_in_snapshot_hash():
    identity = make_identity()
    default = StaticPolicyProvider().snapshot_for(identity)
    overridden = StaticPolicyProvider(hitl_approval_timeout_ms=86_400_000).snapshot_for(
        identity
    )

    assert overridden.approval_thresholds["hitl_approval_timeout_ms"] == "86400000"
    assert overridden.snapshot_hash != default.snapshot_hash


def test_embedding_route_is_frozen_separately_from_text_model():
    snap = StaticPolicyProvider(
        provider_allowlist=("nvidia", "openai"),
        embedding_provider="openai",
        embedding_model="text-embedding-3-small",
    ).snapshot_for(make_identity(model_name="z-ai/glm-5.2"))

    assert snap.allowed_models == ("z-ai/glm-5.2",)
    assert snap.embedding_provider == "openai"
    assert snap.embedding_model == "text-embedding-3-small"


def test_conservative_delegation_authority_is_frozen_and_epoch_changes_hash():
    identity = make_identity()
    initial = StaticPolicyProvider(revocation_epoch=4).snapshot_for(identity)
    revoked = StaticPolicyProvider(revocation_epoch=5).snapshot_for(identity)

    assert initial.delegation_policy_ref == "delegation-policy:server-conservative-default"
    assert initial.delegation_policy_version == 1
    assert len(initial.delegation_policy_hash) == 64
    assert initial.compiled_authorization_digest.startswith("sha256:")
    assert initial.revocation_epoch == 4
    assert revoked.snapshot_hash != initial.snapshot_hash
