"""Native manager handlers share the canonical frozen policy/quota/audit executor."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ExternalEffect, RunContext, ToolCallEnvelope, ToolResult
from src.infrastructure.agents.context import resolve_store_id
from src.infrastructure.kernel.policy_hook import (
    PolicyBoundExecutor,
    StaticToolPolicyGateway,
    ToolPolicyViolation,
)
from src.infrastructure.runtime.tool_execution import _plain_json

MANAGER_SERVICE_TOOLS = frozenset(
    {
        "manager_answer",
        "manager_propose_intents",
        "memory_query",
        "memory_write",
        "memory_edit",
        "memory_forget",
    }
)

_Response = ToolMessage | Command[Any]


class ManagerServiceToolMiddleware(AgentMiddleware[Any, Any]):
    """Authorize service arguments, call their actual handler, audit opaque metadata."""

    parent_only = True

    def __init__(self, *, ctx: RunContext, gateway: StaticToolPolicyGateway) -> None:
        super().__init__()
        identity = ctx.identity
        authority = identity.authority_context
        if (
            ctx.capability != "mgr01"
            or identity.auth_type != "platform_service_account"
            or identity.actor_role != "platform_service_account"
            or identity.store_id is None
            or authority.get("manager_stage") != "agent"
            or authority.get("acting_for_actor_id") != identity.caller_actor_id
            or not identity.caller_actor_id
            or authority.get("acting_for_role") not in {"owner", "hq_admin", "store_manager"}
        ):
            raise PermissionDenied("manager service tools require a bound acting_for service run")
        self._ctx, self._gateway = ctx, gateway
        self._executor = PolicyBoundExecutor(gateway)

    @property
    def tool_names(self) -> frozenset[str]:
        return MANAGER_SERVICE_TOOLS

    def _envelope(self, request: ToolCallRequest) -> ToolCallEnvelope:
        name = request.tool_call["name"]
        if request.tool is None or request.tool.name != name:
            raise PermissionDenied("manager service tool is not installed in this agent")
        call_id = request.runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("manager service requires its injected runtime call identity")
        if request.tool_call.get("id") != call_id:
            raise PermissionDenied("manager service call differs from its runtime identity")
        if resolve_store_id(request.runtime).value != self._ctx.identity.store_id:
            raise PermissionDenied("manager service runtime differs from its bound store")
        spec = self._gateway.registry.resolve(name, self._ctx.capability)
        if spec is None or spec.external_effect is not ExternalEffect.NONE:
            raise PermissionDenied("manager service has no internal canonical tool spec")
        arguments = dict(request.tool_call.get("args") or {})
        if name == "manager_propose_intents" and arguments.get("goal_title", ...) is None:
            arguments.pop("goal_title")
        return ToolCallEnvelope(
            tool_call_id=call_id,
            identity=self._ctx.identity,
            tool_name=name,
            category=spec.category,
            action_risk_tier=spec.action_risk_tier,
            args_schema_ref=spec.args_schema_ref,
            input_schema_hash=spec.input_schema_hash,
            arguments=arguments,
            idempotency_key=f"manager-service:{self._ctx.identity.run_id}:{call_id}",
            policy_version=self._ctx.identity.policy_version,
        )

    @staticmethod
    def _audit_result(call: ToolCallEnvelope, response: _Response) -> ToolResult:
        payload = response.model_dump() if isinstance(response, ToolMessage) else response.update
        encoded = json.dumps(
            _plain_json(payload), sort_keys=True, ensure_ascii=False, default=str
        ).encode()
        digest = hashlib.sha256(encoded).hexdigest()
        success = not isinstance(response, ToolMessage) or response.status != "error"
        return ToolResult(
            tool_call_id=call.tool_call_id,
            success=success,
            payload_ref=f"ref:manager-service-tool-result:{digest}",
            error=None if success else "manager_service_tool_failed",
        )

    def _execute(
        self, request: ToolCallRequest, handler: Callable[[ToolCallRequest], _Response]
    ) -> _Response:
        call = self._envelope(request)
        output: list[_Response] = []

        def execute(arguments: Mapping[str, Any]) -> ToolResult:
            canonical = request.override(
                tool_call={
                    **request.tool_call,
                    "args": _plain_json(arguments),
                }
            )
            response = handler(canonical)
            output.append(response)
            return self._audit_result(call, response)

        try:
            self._executor.execute(call, self._ctx.policy, execute)
        except ToolPolicyViolation as exc:
            raise PermissionDenied("manager service tool was denied by its frozen policy") from exc
        return output[0]

    def wrap_tool_call(
        self, request: ToolCallRequest, handler: Callable[[ToolCallRequest], _Response]
    ) -> _Response:
        if request.tool_call.get("name") not in MANAGER_SERVICE_TOOLS:
            return handler(request)
        return self._execute(request, handler)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[_Response]],
    ) -> _Response:
        if request.tool_call.get("name") not in MANAGER_SERVICE_TOOLS:
            return await handler(request)
        loop = asyncio.get_running_loop()

        async def execute_async(canonical: ToolCallRequest) -> _Response:
            return await handler(canonical)

        def execute(canonical: ToolCallRequest) -> _Response:
            return asyncio.run_coroutine_threadsafe(execute_async(canonical), loop).result()

        # The sync executor owns admission and audit; actual async tool execution
        # stays on its original loop while the worker awaits its result.
        return await asyncio.to_thread(self._execute, request, execute)
