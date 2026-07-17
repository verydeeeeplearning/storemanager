from __future__ import annotations

from dataclasses import replace

import pytest
from src.domain.interfaces.ports import ActionRiskTier, ToolDecision, ToolResult, ToolSpec
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.mcp import (
    CompositeToolRegistry,
    MCPToolExecutor,
    RoutingToolPolicyGateway,
    langchain_tools_from_mcp_manifest,
)
from src.infrastructure.outbox.authorized_dispatcher import (
    AuthorizedOutboxDispatcher,
    AuthorizedSandboxCall,
)
from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry
from test.builders import make_run_context, make_tool_call
from test.fakes import FakeTenantScope, InMemoryStateRepository
from test.unit.mcp.test_secure_runtime import FakeTool, _manifest, _runtime


class _Registry:
    def __init__(self, name: str) -> None:
        self.name = name

    def resolve(self, tool_name: str, capability: str):
        if tool_name != self.name:
            return None
        return ToolSpec(
            name=tool_name,
            category="read",
            action_risk_tier=ActionRiskTier.R1,
            args_schema_ref=f"schema:{tool_name}",
            input_schema_hash=f"sha256:{tool_name}",
            sanitizer_policy_ref="sanitize:read",
        )


class _Policy:
    def __init__(self, label: str) -> None:
        self.label = label
        self.calls = []

    def authorize(self, call, policy):
        self.calls.append(("authorize", call.tool_name))
        return ToolDecision("EXECUTE_SYNC", self.label)

    def record_result(self, call, decision, result):
        self.calls.append(("result", call.tool_name))


def test_composite_registry_and_policy_route_have_one_authority_owner() -> None:
    local, mcp = _Policy("local"), _Policy("mcp")
    registry = CompositeToolRegistry((_Registry("okf_search"), _Registry("mcp_search")))
    gateway = RoutingToolPolicyGateway(local, {"mcp_search": mcp})
    context = make_run_context()
    call = make_tool_call(
        "mcp_search",
        category="read",
        tier=ActionRiskTier.R1,
        identity=context.identity,
    )

    spec = registry.resolve("mcp_search", "mon03")
    assert spec is not None and spec.name == "mcp_search"
    assert gateway.authorize(call, context.policy).reason == "mcp"
    gateway.record_result(
        call,
        ToolDecision("EXECUTE_SYNC", "mcp"),
        ToolResult(call.tool_call_id, True, "artifact:x"),
    )
    assert local.calls == []
    assert mcp.calls == [("authorize", "mcp_search"), ("result", "mcp_search")]


def test_manifest_produces_only_pinned_langchain_tool_shells() -> None:
    tools = langchain_tools_from_mcp_manifest(_manifest())

    assert [tool.name for tool in tools] == ["mcp_search"]
    assert tools[0].args_schema["additionalProperties"] is False
    assert "remote descriptions are untrusted" in tools[0].description


def test_tool_execution_registry_reaches_secure_mcp_runtime() -> None:
    tool = FakeTool()
    runtime, storage, audit, connections = _runtime(tool)
    context = make_run_context(allowed_tools={"mcp_search": "R1"})
    spec = runtime.gateway.registry.resolve("mcp_search", "mon03")
    assert spec is not None
    call = make_tool_call(
        "mcp_search",
        category="read",
        tier=ActionRiskTier.R1,
        identity=context.identity,
        arguments={"query": "sales"},
        args_schema_ref=spec.args_schema_ref,
        input_schema_hash=spec.input_schema_hash,
        evidence_refs=("fact:grant",),
    )
    registry = ToolExecutionRegistry(
        InMemoryStateRepository(),
        mcp_executor=MCPToolExecutor(runtime),
    )
    decision = runtime.gateway.authorize(call, context.policy)

    result = registry.execute(
        call,
        FakeTenantScope(context.identity.tenant_id),
        context=context,
        decision=decision,
    )
    runtime.gateway.record_result(call, decision, result)

    assert result.success is True
    assert result.payload_ref and result.payload_ref.startswith("artifact:mcp:")
    assert storage.objects
    assert connections[0]["ops"]["headers"]["X-StoreOS-Idempotency-Key"] == (call.idempotency_key)
    assert tool.invocations == 1
    assert [entry["event"] for entry in audit.entries] == ["authorize", "record_result"]


def test_mcp_executor_is_safe_when_called_inside_an_active_event_loop() -> None:
    runtime, _, _, _ = _runtime(FakeTool())
    context = make_run_context(allowed_tools={"mcp_search": "R1"})
    spec = runtime.gateway.registry.resolve("mcp_search", "mon03")
    assert spec is not None
    call = make_tool_call(
        "mcp_search",
        category="read",
        tier=ActionRiskTier.R1,
        identity=context.identity,
        arguments={"query": "sales"},
        args_schema_ref=spec.args_schema_ref,
        input_schema_hash=spec.input_schema_hash,
    )
    decision = runtime.gateway.authorize(call, context.policy)

    async def invoke_sync_bridge() -> ToolResult:
        return MCPToolExecutor(runtime).execute(
            call,
            decision,
            context,
            FakeTenantScope(context.identity.tenant_id),
        )

    import asyncio

    assert asyncio.run(invoke_sync_bridge()).success is True


@pytest.mark.parametrize(
    "error,expected",
    [
        ("mcp_timeout", True),
        ("mcp_connection_unavailable", True),
        ("mcp_authorization_invalid", False),
        ("mcp_output_schema_mismatch", False),
        ("mcp_execution_failed", False),
    ],
)
def test_mcp_executor_retries_only_reviewed_transport_failures(
    error: str, expected: bool
) -> None:
    runtime, _, _, _ = _runtime(FakeTool())
    executor = MCPToolExecutor(runtime)

    assert executor.is_retryable_failure("mcp_search", error) is expected
    assert executor.is_retryable_failure("unknown_tool", error) is False


def test_reversible_mcp_notify_executes_only_from_authorized_outbox_boundary() -> None:
    base = _manifest()
    pin = replace(
        base.servers[0].tools[0],
        exposed_name="mcp_notify",
        category="notify",
        action_risk_tier=ActionRiskTier.R2,
        side_effects="reversible",
        reversal_ref="ref:mcp/reversal/undo-notify",
    )
    manifest = replace(
        base,
        servers=(replace(base.servers[0], tools=(pin,)),),
    )
    tool = FakeTool()
    tool.metadata["_meta"]["storeos/sideEffects"] = "reversible"
    runtime, storage, audit, _connections = _runtime(tool, manifest=manifest)
    context = make_run_context(allowed_tools={"mcp_notify": "R2"})
    spec = runtime.gateway.registry.resolve("mcp_notify", "mon03")
    assert spec is not None
    call = make_tool_call(
        "mcp_notify",
        category="notify",
        tier=ActionRiskTier.R2,
        identity=context.identity,
        arguments={"query": "sales"},
        args_schema_ref=spec.args_schema_ref,
        input_schema_hash=spec.input_schema_hash,
    )
    decision = runtime.gateway.authorize(call, context.policy)
    assert decision.kind == "EXECUTE_SYNC"

    local_gateway = StaticToolPolicyGateway(receipt_key=b"l" * 32)

    class _UnusedSandbox:
        gateway = local_gateway

        def execute(self, *_args, **_kwargs):  # pragma: no cover - wrong route
            raise AssertionError("MCP must not enter the sandbox executor")

    authorized = AuthorizedSandboxCall(
        call,
        decision,
        context,
        FakeTenantScope(context.identity.tenant_id),
    )
    dispatcher = AuthorizedOutboxDispatcher(
        loader=lambda *_: authorized,
        sandbox_executor=_UnusedSandbox(),  # type: ignore[arg-type]
        gateway=local_gateway,
        fallback=lambda *_: (_ for _ in ()).throw(
            AssertionError("MCP must not use the generic relay")
        ),
        mcp_executor=MCPToolExecutor(runtime),
        mcp_gateway=runtime.gateway,
    )

    result_ref = dispatcher(
        "tool-authorization:sha256:mcp",
        "act:r1",
        context.identity.tenant_id,
    )

    assert result_ref.startswith("artifact:mcp:")
    assert tool.invocations == 1 and storage.objects
    assert [entry["event"] for entry in audit.entries] == ["authorize"]

    dispatcher.record_final_result(
        {
            "payload_ref": "tool-authorization:sha256:mcp",
            "idempotency_key": "act:r1",
            "tenant_id": context.identity.tenant_id,
        },
        "dispatched",
        result_ref,
        None,
    )
    assert [entry["event"] for entry in audit.entries] == [
        "authorize",
        "record_result",
    ]
