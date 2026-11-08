"""Native manager handlers share the canonical frozen policy/quota/audit executor."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.types import Command

from src.domain.errors import InvalidValue, PermissionDenied, ToolPolicyDenied
from src.domain.interfaces.ports import ExternalEffect, RunContext, ToolCallEnvelope, ToolResult
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_CASE_TOOL_NAMES
from src.infrastructure.agents.context import resolve_store_id
from src.infrastructure.agents.manager_action_choice import (
    AuthorizedManagerChoice,
    manager_selection_id,
)
from src.infrastructure.agents.quota_wrap_up import QuotaWrapUp, quota_turn_key
from src.infrastructure.kernel.policy_hook import (
    PolicyBoundExecutor,
    StaticToolPolicyGateway,
    ToolPolicyViolation,
)
from src.infrastructure.observability.tracing_tools import TracingToolExecutor
from src.infrastructure.runtime.tool_execution import _plain_json

MANAGER_SERVICE_TOOLS = frozenset(MANAGER_AGENT_CASE_TOOL_NAMES) | frozenset(
    {
        "manager_answer",
        "manager_propose_intents",
        "manager_prepare_staff_contact",
        "manager_document_search",
        "manager_store_query",
        "manager_record_delegation",
        "manager_change_task_interaction",
        "manager_workflow",
        "manager_open_task",
        "manager_apportion_received_stock",
        "manager_reallocate_pending_stock",
        "manager_set_goal_outcome",
        "manager_refine_goal_outcome",
        "manager_read_plan",
        "manager_revise_plan",
        "manager_evaluate_decision",
        "memory_query",
        "memory_write",
        "memory_edit",
        "memory_forget",
    }
)

_Response = ToolMessage | Command[Any]

#: 모델이 null로 보내도 생략과 같은 뜻인 선택 인자. 정책 스키마는 값이 있을 때만 형식을 본다.
_OPTIONAL_NULLABLE_ARGUMENTS = {
    "manager_workflow": (
        "source_quote",
        "definition",
        "operations",
        "change_id",
        "control_action",
        "synthetic_inputs",
        "business_date",
    ),
    "manager_reallocate_pending_stock": ("transfer_quantity",),
    "manager_set_goal_outcome": ("goal_id", "expected_version"),
    "manager_refine_goal_outcome": ("definition_updates", "auxiliary_metrics"),
    "manager_revise_plan": ("add", "cancel"),
    "manager_evaluate_decision": ("assumptions",),
}


class ManagerServiceToolMiddleware(AgentMiddleware[Any, Any]):
    """Authorize service arguments, call their actual handler, audit opaque metadata."""

    parent_only = True

    def __init__(
        self,
        *,
        ctx: RunContext,
        gateway: StaticToolPolicyGateway,
        authorized_choice: AuthorizedManagerChoice | None = None,
        tracer: Any | None = None,
        quota_wrap_up: QuotaWrapUp | None = None,
    ) -> None:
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
        executor = PolicyBoundExecutor(gateway)
        self._executor = (
            TracingToolExecutor(executor, tracer, lambda _call: ctx)
            if tracer is not None
            else executor
        )
        self._authorized_choice = authorized_choice
        self._quota_wrap_up = quota_wrap_up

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
        if name == "manager_answer" and arguments.get("margin_claims", ...) is None:
            arguments.pop("margin_claims")
        if name == "manager_prepare_staff_contact" and arguments.get("starts_at", ...) is None:
            arguments.pop("starts_at")
        if name == "manager_open_task" and arguments.get("completion_conditions", ...) is None:
            arguments.pop("completion_conditions")
        if name in _OPTIONAL_NULLABLE_ARGUMENTS:
            for key in _OPTIONAL_NULLABLE_ARGUMENTS[name]:
                if arguments.get(key, ...) is None:
                    arguments.pop(key)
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
            deferred = self._deferred_answer_batch(request, call)
            choice = (
                self._authorized_choice(
                    call.tool_name,
                    arguments,
                    manager_selection_id(
                        request.state, tool_name=call.tool_name, tool_call_id=call.tool_call_id
                    ),
                    call.tool_call_id,
                )
                if self._authorized_choice is not None
                and deferred is None
                and call.tool_name in MANAGER_AGENT_CASE_TOOL_NAMES
                else None
            )
            response = deferred or (
                ToolMessage(
                    content=json.dumps(dict(choice), ensure_ascii=False, sort_keys=True),
                    tool_call_id=call.tool_call_id,
                    name=call.tool_name,
                )
                if choice is not None
                else handler(canonical)
            )
            output.append(response)
            return self._audit_result(call, response)

        try:
            self._executor.execute(call, self._ctx.policy, execute)
        except ToolPolicyViolation as exc:
            # 한도 거부만 모델에게 마무리 안내로 돌려준다. 거부 감사 기록과 trace는 이미 남았고
            # 도구는 실행되지 않았다. 그 밖의 거부와 안내를 다 쓴 뒤의 한도 거부는 run을 멈춘다.
            notice = (
                self._quota_wrap_up.notice(
                    exc.reason_code,
                    quota_turn_key(request.state, call.tool_call_id),
                    tool_name=call.tool_name,
                )
                if self._quota_wrap_up is not None
                else None
            )
            if notice is not None:
                # 이름을 달지 않는다. 답변 도구 이름을 달면 최종 답변 관문이 이 안내를 답변 도구의
                # 마지막 결과로 읽어, 앞선 보류 판정을 가리고 근거 없는 자유 문장을 통과시킨다.
                return ToolMessage(
                    content=notice,
                    tool_call_id=call.tool_call_id,
                    status="error",
                )
            raise ToolPolicyDenied(
                "manager service tool was denied by its frozen policy",
                reason_code=exc.reason_code,
            ) from exc
        return output[0]

    @staticmethod
    def _deferred_answer_batch(
        request: ToolCallRequest, call: ToolCallEnvelope
    ) -> ToolMessage | None:
        messages = request.state.get("messages", ()) if isinstance(request.state, Mapping) else ()
        if not messages or not isinstance(messages[-1], AIMessage):
            return None
        calls = messages[-1].tool_calls
        if len(calls) < 2 or not any(item["name"] == "manager_answer" for item in calls):
            return None
        if call.tool_name not in {"manager_answer", "complete_case"}:
            return None
        return ToolMessage(
            content=json.dumps(
                {
                    "status": "awaiting_tool_results"
                    if call.tool_name == "manager_answer"
                    else "awaiting_saved_answer",
                    "message": "답변과 완료 처리는 다른 도구 결과를 확인한 뒤 "
                    "각각 단독으로 호출합니다. "
                    "이 호출에서는 답변을 저장하거나 업무를 완료하지 않았습니다.",
                },
                ensure_ascii=False,
            ),
            tool_call_id=call.tool_call_id,
            name=call.tool_name,
        )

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
