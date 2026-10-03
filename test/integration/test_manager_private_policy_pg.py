"""Actual manager policy freeze: classification has no business delegation or tools."""

from dataclasses import replace

import pytest
from psycopg.types.json import Jsonb
from src.domain.errors import InvalidValue
from src.domain.services.delegation_policy import NO_DELEGATION_POLICY_REF
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider

from test.builders import make_identity

pytestmark = pytest.mark.integration


@pytest.fixture
def manager_policy(seed_tenants, pg_admin, app_conn_factory):
    tenant = seed_tenants["tenant_a"]
    tools = ["manager_margin_evidence", "manager_margin_compute", "manager_grant_context"]
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant, Jsonb(["deepseek-chat"]), Jsonb(tools)),
    )
    identity = make_identity(
        tenant_id=tenant,
        store_id=seed_tenants["store_a"],
        model_name="deepseek-chat",
        authority_context={
            "manager_stage": "interpret",
            "manager_instruction_ref": "manager.intake.v1",
        },
    )
    return PostgresPolicyProvider(app_conn_factory, registry=StaticToolRegistry()), identity


def test_interpretation_does_not_borrow_f03_delegation_and_freezes_private_policy(manager_policy):
    provider, identity = manager_policy
    value = provider.snapshot_for(identity, capability="mgr01")
    assert value.data_classification_policy_ref == "manager-dc-v1"
    assert value.trace_policy_ref == "metrics-only-v1"
    assert value.delegation_policy_ref == NO_DELEGATION_POLICY_REF
    assert value.allowed_tools == {} and value.allowed_a0_actions == ()


def test_plan_freezes_only_its_explicit_workload_tools(manager_policy):
    provider, identity = manager_policy
    identity = replace(
        identity,
        authority_context={
            "manager_stage": "plan",
            "manager_feature_id": "F05",
            "manager_instruction_ref": "manager.margin.v1",
        },
    )
    value = provider.snapshot_for(identity, capability="mgr01")
    assert set(value.allowed_tools) == {"manager_margin_evidence", "manager_margin_compute"}
    assert value.data_classification_policy_ref == "manager-dc-v1"


@pytest.mark.security
@pytest.mark.parametrize(
    "authority",
    [
        {},
        {
            "manager_stage": "interpret",
            "manager_instruction_ref": "manager.intake.v1",
            "manager_feature_id": "F03",
        },
        {"manager_stage": "plan"},
        {
            "manager_stage": "plan",
            "manager_feature_id": "F05",
            "manager_instruction_ref": "manager.grants.v1",
        },
    ],
)
def test_manager_policy_never_invents_missing_stage_workload_or_instruction(
    manager_policy, authority
):
    provider, identity = manager_policy
    with pytest.raises(InvalidValue):
        provider.snapshot_for(replace(identity, authority_context=authority), capability="mgr01")
