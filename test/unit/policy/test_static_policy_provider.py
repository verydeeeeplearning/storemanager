"""StaticPolicyProvider — PolicyProviderPort Phase 1 구현 (PLAN_38 F-D-2 US-17).

tenant별 PolicySnapshot(budget_caps·provider_allowlist 포함)을 정적으로 구성. DB 불요.
"""
from src.domain.interfaces import ports
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider
from test.builders import make_identity


def test_is_policy_provider_port():
    assert isinstance(StaticPolicyProvider(), ports.PolicyProviderPort)


def test_snapshot_for_carries_tenant_and_allowlist():
    snap = StaticPolicyProvider().snapshot_for(make_identity(tenant_id="tenant-x"))
    assert snap.tenant_id == "tenant-x"
    assert "openai" in snap.provider_allowlist


def test_budget_caps_have_token_and_turn_limits():
    snap = StaticPolicyProvider().snapshot_for(make_identity())
    assert snap.budget_caps["max_turns"] > 0
    assert snap.budget_caps["max_input_tokens"] > 0
    assert snap.budget_caps["max_cost_krw"] > 0
    assert snap.budget_caps["max_no_progress_turns"] > 0
    assert snap.budget_caps["max_repeated_tool_calls"] > 0
