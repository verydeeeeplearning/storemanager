"""Composition-safe adapters that make pinned MCP tools reachable by agents.

2026-10-07 PLAN_70 B6e: `RoutingToolPolicyGateway` and `langchain_tools_from_mcp_manifest` were
only built by their own test and were removed. Production authorizes MCP tools through
`StaticToolPolicyGateway` (`kernel/policy_hook.py`) and exposes them through
`agents/tools/kernel.py::build_kernel_tools`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from src.domain.interfaces.ports import (
    RunContext,
    TenantScope,
    ToolCallEnvelope,
    ToolDecision,
    ToolRegistryPort,
    ToolResult,
    ToolSpec,
)
from src.infrastructure.mcp.secure_runtime import (
    MCPExecutionError,
    SecureMCPRuntime,
)


@dataclass(frozen=True)
class CompositeToolRegistry:
    """Resolve from reviewed registries and reject ambiguous authority."""

    registries: Sequence[ToolRegistryPort]

    def __post_init__(self) -> None:
        if not self.registries:
            raise ValueError("composite tool registry requires at least one registry")

    def resolve(self, tool_name: str, capability: str) -> ToolSpec | None:
        matches = [
            spec
            for registry in self.registries
            if (spec := registry.resolve(tool_name, capability)) is not None
        ]
        if not matches:
            return None
        if len(matches) != 1:
            raise RuntimeError(f"tool {tool_name} has ambiguous registry authority")
        return matches[0]


@dataclass(frozen=True)
class MCPToolExecutor:
    """Execute a canonical MCP envelope through its manifest-owned runtime."""

    runtime: SecureMCPRuntime

    @property
    def tool_names(self) -> tuple[str, ...]:
        return tuple(
            tool.exposed_name for server in self.runtime.manifest.servers for tool in server.tools
        )

    def is_retryable_failure(self, tool_name: str, error: str | None) -> bool:
        """Classify only reviewed idempotent transport failures as retryable."""

        pin = next(
            (
                tool
                for server in self.runtime.manifest.servers
                for tool in server.tools
                if tool.exposed_name == tool_name
            ),
            None,
        )
        return bool(
            pin is not None
            and pin.idempotent
            and error in {"mcp_timeout", "mcp_connection_unavailable"}
        )

    def execute(
        self,
        call: ToolCallEnvelope,
        decision: ToolDecision | None,
        context: RunContext | None,
        scope: TenantScope,
    ) -> ToolResult:
        """Sync bridge for graph/tool middleware; async callers should use ``aexecute``."""

        def run() -> ToolResult:
            return asyncio.run(self.aexecute(call, decision, context, scope))

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return run()
        # A synchronous LangChain middleware may be entered from an async host.  Run
        # the transport on its own event loop instead of nesting asyncio.run().
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="storeos-mcp") as pool:
            return pool.submit(run).result()

    async def aexecute(
        self,
        call: ToolCallEnvelope,
        decision: ToolDecision | None,
        context: RunContext | None,
        scope: TenantScope,
    ) -> ToolResult:
        if context is None or call.identity != context.identity:
            return ToolResult(call.tool_call_id, False, error="mcp_context_required")
        if decision is None:
            return ToolResult(call.tool_call_id, False, error="mcp_authorization_required")
        if call.identity.tenant_id != scope.tenant_id:
            return ToolResult(call.tool_call_id, False, error="mcp_tenant_mismatch")
        budget = context.control.token_budget
        if budget is None:
            return ToolResult(call.tool_call_id, False, error="mcp_budget_required")
        server_name = next(
            (
                server.name
                for server in self.runtime.manifest.servers
                if any(tool.exposed_name == call.tool_name for tool in server.tools)
            ),
            None,
        )
        if server_name is None:
            return ToolResult(call.tool_call_id, False, error="mcp_tool_not_allowlisted")
        try:
            return await self.runtime.ainvoke(
                server_name=server_name,
                call=call,
                decision=decision,
                policy=context.policy,
                budget=budget,
                capability=context.capability,
            )
        except MCPExecutionError as exc:
            return ToolResult(call.tool_call_id, False, error=str(exc)[:120])
