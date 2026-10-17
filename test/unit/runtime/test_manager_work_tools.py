"""Staged manager tool routes stay pure, scoped, closed-schema and explicitly bound."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier, ContextFact, Observation
from src.domain.services.capability_catalog import require_agent_run_capability, require_capability
from src.domain.services.manager_workload_catalog import MANAGER_TOOL_NAMES
from src.infrastructure.kernel.policy_hook import TOOL_SCHEMAS, StaticToolRegistry
from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry
from test.builders import make_run_context, make_sync_decision, make_tool_call
from test.fakes import FakeTenantScope, InMemoryStateRepository


class Sources:
    def __init__(self):
        self.calls = []

    def observe(self, identity, scope):
        self.calls.append(identity)
        return Observation(
            "mgr01",
            "state:manager-work-context:abc",
            {"coverage": "unknown"},
            (
                ContextFact(
                    "state:source:abc",
                    "확인할 자료가 부족합니다.",
                    "state:source:abc",
                    "internal",
                    "reviewed",
                ),
            ),
        )


def setup_tool():
    ctx = make_run_context(capability="mgr01", authority_context={"manager_feature_id": "F05"})
    call = make_tool_call("manager_margin_evidence", category="read", tier=ActionRiskTier.R0)
    call = replace(call, identity=ctx.identity, arguments={})
    source = Sources()
    registry = ToolExecutionRegistry(InMemoryStateRepository(), manager_sources=source)
    return ctx, call, source, registry, FakeTenantScope(ctx.identity.tenant_id)


def test_mgr_catalog_does_not_enable_outer_runs_before_real_producer_consumer():
    definition = require_capability("mgr01")
    assert definition.feature_ids == ("F03", "F05", "F06", "F07")
    assert not definition.agent_run_enabled
    with pytest.raises(InvalidValue):
        require_agent_run_capability("mgr01")
    tools = StaticToolRegistry()
    for name in MANAGER_TOOL_NAMES:
        spec = tools.resolve(name, "mgr01")
        assert spec is not None and spec.category in {"read", "domain"}
        schema = TOOL_SCHEMAS[spec.args_schema_ref]
        expected = (
            {}
            if name == "manager_grant_context"
            else {
                "sku": "string",
                "after_sku": "string",
                "expected_state_ref": "string",
                "view": "string",
                "demand_id": "string",
                "after_demand_id": "string",
                "after_allocation_id": "string",
            }
            if name == "manager_inventory_context"
            else {"business_date": "string"}
        )
        assert schema.properties == expected and not schema.required
        assert tools.resolve(name, "mon03") is None


def test_pure_read_returns_sanitized_projection_with_real_source_binding():
    ctx, call, source, registry, scope = setup_tool()
    result = registry.execute(call, scope, context=ctx, decision=make_sync_decision())
    assert result.success and len(source.calls) == 1
    assert result.trusted_projection["authority"] == "scoped_observation_only"
    assert result.trusted_projection["signals"]["coverage"] == "unknown"


@pytest.mark.security
@pytest.mark.parametrize("mismatch", ["context", "feature", "identity", "arguments", "decision"])
def test_unbound_or_retargeted_read_never_reaches_source(mismatch):
    ctx, call, source, registry, scope = setup_tool()
    decision = make_sync_decision()
    if mismatch == "context":
        ctx = None
    elif mismatch == "feature":
        ctx = replace(
            ctx, identity=replace(ctx.identity, authority_context={"manager_feature_id": "F03"})
        )
        call = replace(call, identity=ctx.identity)
    elif mismatch == "identity":
        call = replace(call, identity=replace(call.identity, actor_id="another-actor"))
    elif mismatch == "arguments":
        call = replace(call, arguments={"store_id": "injected"})
    else:
        decision = make_sync_decision(kind="DENY")
    result = registry.execute(call, scope, context=ctx, decision=decision)
    assert not result.success and source.calls == []


def test_unconfigured_sources_are_not_advertised_as_executable_tools():
    registry = ToolExecutionRegistry(InMemoryStateRepository())
    assert not set(MANAGER_TOOL_NAMES) & set(registry.supported_tools)


def test_kernel_supplier_binds_one_injected_source_to_registry_and_execution(monkeypatch):
    from src.infrastructure.composition import parts, runtime

    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    monkeypatch.setenv("TOOL_RECEIPT_KEY", "x" * 64)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: None)
    instances = []
    original = parts.build_manager_work_sources

    def build(**kwargs):
        source = original(**kwargs)
        instances.append(source)
        return source

    captured = []
    monkeypatch.setattr(parts, "build_manager_work_sources", build)
    monkeypatch.setattr(
        "src.infrastructure.agents.middleware.kernel_tools.build_kernel_tool_middleware",
        lambda **kwargs: captured.append(kwargs) or SimpleNamespace(),
    )

    def factory():
        return None

    supplier = runtime.build_agent_kernel_tools(factory)
    ctx = SimpleNamespace(
        capability="mgr01",
        identity=SimpleNamespace(authority_context={"manager_feature_id": "F05"}),
        policy=SimpleNamespace(allowed_tools=dict.fromkeys(MANAGER_TOOL_NAMES)),
    )
    tools, middleware = supplier(ctx, object())
    assert {tool.name for tool in tools} == {"manager_margin_evidence", "manager_margin_compute"}
    assert middleware is not None and len(instances) == 1
    assert captured[0]["registry"].manager_sources is instances[0]
    assert instances[0]._connect is factory
