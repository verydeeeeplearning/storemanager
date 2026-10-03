"""Decision bindings come from the deployed run and executable tool registry."""

from dataclasses import replace

import pytest
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.capability_catalog import require_agent_run_capability
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolRegistry
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)
from src.infrastructure.runtime.manager_decision_runtime import ManagerDecisionRuntimeResolver
from test.builders import make_identity, make_policy


@pytest.fixture
def runtime_env():
    identity = make_identity(model_name="deepseek-v4-flash")
    artifact = dict(
        artifact_ref="mon03-local-planner",
        capability="mon03",
        model_name=identity.model_name,
        graph_version=identity.graph_version,
        executable_digest=identity.executable_digest,
        prompt_version=identity.prompt_version,
        agent_version=identity.agent_version,
        tool_registry_version=identity.tool_registry_version,
        model_policy_version=identity.model_policy_version,
        policy_version=identity.policy_version,
        okf_commit_sha=identity.okf_commit_sha,
        ruleset_version=identity.ruleset_version,
    )
    manifest = parse_runtime_artifact_manifest(
        dict(schema_version=2, deployment_id="synthetic-local", artifacts=[artifact]),
        expected_deployment_id="synthetic-local",
        expected_executable_digest=identity.executable_digest,
    )
    policy = make_policy(
        allowed_models=(identity.model_name,),
        allowed_tools={
            name: TOOL_SPECS[name].action_risk_tier.value
            for name in (
                "state_query",
                "draft_grant_match",
                "mcp_notify",
                "sandbox_execute",
            )
        },
    )
    registry = StaticToolRegistry().bind_executables(tuple(policy.allowed_tools))
    return identity, policy, RuntimeArtifactResolver(manifest), registry


def test_complete_deployed_bundle_and_read_only_registry_define_the_binding(runtime_env):
    identity, policy, artifacts, registry = runtime_env
    resolver = ManagerDecisionRuntimeResolver(artifacts, registry)
    binding = resolver.resolve(identity, policy, capability="mon03")
    assert binding.runtime_artifact_ref == "mon03-local-planner"
    assert binding.executable_digest == identity.executable_digest
    assert binding.model_ref == "model:deepseek-v4-flash"
    assert binding.prompt_ref == "prompt:p1"
    assert binding.allowed_tool_names == frozenset({"state_query"})
    assert len(binding.toolset_digest) == 64
    assert not hasattr(binding, "approved")


@pytest.mark.parametrize(
    "changes",
    [
        {"graph_version": "unavailable-graph"},
        {"prompt_version": "unavailable-prompt"},
        {"model_name": "unavailable-model"},
        {"executable_digest": "sha256:" + "2" * 64},
        {"tool_registry_version": "unavailable-tools"},
    ],
)
def test_unavailable_frozen_run_cannot_supply_decision_bindings(runtime_env, changes):
    identity, policy, artifacts, registry = runtime_env
    with pytest.raises(VersionUnavailable):
        ManagerDecisionRuntimeResolver(artifacts, registry).resolve(
            replace(identity, **changes),
            policy,
            capability="mon03",
        )


def test_policy_tenant_and_frozen_pins_must_match_the_actual_run(runtime_env):
    identity, policy, artifacts, registry = runtime_env
    resolver = ManagerDecisionRuntimeResolver(artifacts, registry)
    with pytest.raises(CrossTenantAccess):
        resolver.resolve(identity, replace(policy, tenant_id="2" * 32), capability="mon03")
    for field in ("policy_version", "tool_registry_version", "model_policy_version"):
        with pytest.raises(ManagerContractConflict):
            resolver.resolve(identity, replace(policy, **{field: "changed"}), capability="mon03")
    with pytest.raises(PermissionDenied):
        resolver.resolve(identity, replace(policy, allowed_models=()), capability="mon03")


def test_runtime_tool_schema_and_authority_changes_change_the_digest(runtime_env):
    identity, policy, artifacts, registry = runtime_env
    original = ManagerDecisionRuntimeResolver(artifacts, registry).resolve(
        identity, policy, capability="mon03"
    )
    spec = registry.resolve("state_query", "mon03")
    changed = StaticToolRegistry(
        {**registry.specs, "state_query": replace(spec, input_schema_hash="f" * 64)}
    )
    current = ManagerDecisionRuntimeResolver(artifacts, changed).resolve(
        identity, policy, capability="mon03"
    )
    assert original.toolset_digest != current.toolset_digest
    denied = ManagerDecisionRuntimeResolver(artifacts, registry).resolve(
        identity,
        replace(policy, forbidden_actions=("state_query",)),
        capability="mon03",
    )
    assert denied.allowed_tool_names == frozenset()
    assert original.toolset_digest != denied.toolset_digest


def test_unknown_or_rebound_allowed_tool_contract_is_not_silently_accepted(runtime_env):
    identity, policy, artifacts, registry = runtime_env
    resolver = ManagerDecisionRuntimeResolver(artifacts, registry)
    for tools in ({"invented_tool": "R0"}, {"state_query": "R3"}):
        with pytest.raises(ManagerContractConflict):
            resolver.resolve(identity, replace(policy, allowed_tools=tools), capability="mon03")


def test_toolset_binding_is_immutable_after_source_maps_change(runtime_env):
    identity, policy, artifacts, registry = runtime_env
    binding = ManagerDecisionRuntimeResolver(artifacts, registry).resolve(
        identity, policy, capability="mon03"
    )
    before = binding.toolset_digest
    policy.allowed_tools.clear()
    assert binding.allowed_tool_names == frozenset({"state_query"})
    assert binding.toolset_digest == before


def test_manager_artifact_binds_private_decision_without_opening_run_admission(runtime_env):
    identity, policy, artifacts, _ = runtime_env
    policy = replace(
        policy,
        allowed_tools={"manager_margin_evidence": "R0", "manager_margin_compute": "R2"},
        data_classification_policy_ref="manager-dc-v1",
        trace_policy_ref="metrics-only-v1",
    )
    authority = dict(
        manager_stage="plan",
        manager_feature_id="F05",
        manager_instruction_ref="manager.margin.v1",
        manager_subject_kind="intent_draft",
        manager_draft_policy_ref=policy.delegation_policy_ref,
        manager_draft_policy_version=policy.delegation_policy_version,
        manager_draft_policy_hash=policy.delegation_policy_hash,
        manager_draft_authorization_digest=policy.compiled_authorization_digest,
    )
    identity = replace(identity, authority_context=authority)
    artifact = {
        **artifacts.manifest.artifacts[0].__dict__,
        "capability": "mgr01",
        "artifact_ref": "mgr01-private-v1",
    }
    manifest = parse_runtime_artifact_manifest(
        dict(schema_version=2, deployment_id="synthetic-local", artifacts=[artifact]),
        expected_executable_digest=identity.executable_digest,
    )
    resolver = RuntimeArtifactResolver(manifest)
    registry = StaticToolRegistry().bind_executables(tuple(policy.allowed_tools))
    bound = ManagerDecisionRuntimeResolver(resolver, registry).resolve(
        identity, policy, capability="mgr01"
    )
    assert bound.runtime_artifact_ref == "mgr01-private-v1"
    assert bound.allowed_tool_names == frozenset(policy.allowed_tools)
    with pytest.raises(InvalidValue, match="not enabled"):
        require_agent_run_capability("mgr01")
    with pytest.raises(InvalidValue):
        resolver.validate_readiness(
            expected_deployment_id="synthetic-local", required_capabilities=["mgr01"]
        )
    with pytest.raises(InvalidValue, match="private planning"):
        ManagerDecisionRuntimeResolver(resolver, registry).resolve(
            identity, replace(policy, trace_policy_ref="trace-redacted-v1"), capability="mgr01"
        )
