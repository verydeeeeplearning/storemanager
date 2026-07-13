"""StaticPolicyProvider — PolicyProviderPort Phase 1 구현 (PLAN_38 F-D-2 US-17).

tenant별 PolicySnapshot(budget_caps·provider_allowlist 포함)을 정적으로 구성. DB 불요.
"""
from src.domain.interfaces import ports
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider
from test.builders import make_identity


def test_is_policy_provider_port():
    assert isinstance(StaticPolicyProvider(), ports.PolicyProviderPort)


def test_snapshot_for_carries_tenant_and_allowlist():
    snap = StaticPolicyProvider().snapshot_for(
        make_identity(tenant_id="tenant-x", model_name=None)
    )
    assert snap.tenant_id == "tenant-x"
    assert snap.provider_allowlist == ("nvidia",)
    assert snap.allowed_models == ("z-ai/glm-5.2",)


def test_budget_caps_have_token_and_turn_limits():
    snap = StaticPolicyProvider().snapshot_for(make_identity())
    assert snap.budget_caps["max_turns"] > 0
    assert snap.budget_caps["max_input_tokens"] > 0
    assert snap.budget_caps["max_cost_krw"] > 0
    assert snap.budget_caps["max_no_progress_turns"] > 0
    assert snap.budget_caps["max_repeated_tool_calls"] > 0


def test_embedding_route_is_frozen_separately_from_text_model():
    snap = StaticPolicyProvider(
        provider_allowlist=("nvidia", "openai"),
        embedding_provider="openai",
        embedding_model="text-embedding-3-small",
    ).snapshot_for(make_identity(model_name="z-ai/glm-5.2"))

    assert snap.allowed_models == ("z-ai/glm-5.2",)
    assert snap.embedding_provider == "openai"
    assert snap.embedding_model == "text-embedding-3-small"
