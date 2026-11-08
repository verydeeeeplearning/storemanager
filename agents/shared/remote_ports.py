"""실행 신원은 서버 조립에서 고정하고, 서울의 기존 포트만 호출합니다."""

from __future__ import annotations

from collections.abc import Mapping
from contextvars import ContextVar
from typing import Any
from uuid import UUID, uuid4

import httpx
from langchain_core.messages import ToolMessage, messages_from_dict
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from pydantic import ConfigDict, PrivateAttr, TypeAdapter
from src.domain.errors import DomainError, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import EmbeddingResult, ModelResult, RunContext

from agents.shared.seoul_memory import validate_seoul_client


class RemoteCallUnconfirmed(DomainError):
    """현재 호출의 영수증을 확인해야 하며 새 실행으로 바꾸지 않습니다."""


class RuntimeTransport:
    def __init__(
        self,
        client: httpx.Client,
        *,
        tenant_id: str,
        actor_id: str,
        run_id: str,
        operation_ref: str | None,
    ):
        validate_seoul_client(client)
        for value in (tenant_id, actor_id, run_id):
            UUID(value)
        if operation_ref is not None:
            UUID(operation_ref)
        self.client = client
        self.scope = {"tenant_id": tenant_id, "actor_id": actor_id, "run_id": run_id}
        self.operation_ref = operation_ref

    def catalog(self) -> dict[str, Any]:
        response = self.client.post(
            "/v1/agent-runtime/catalog", json=self.scope, follow_redirects=False
        )
        if response.status_code != 200:
            raise PermissionDenied("runtime catalog unavailable")
        return response.json()

    def context(self) -> RunContext:
        return TypeAdapter(RunContext).validate_python(self.catalog()["context"])

    def store_batch(self, operations: Any) -> Any:
        from src.infrastructure.agent_execution.authority import payload_digest

        call_id = (CURRENT_TOOL_CALL_ID.get() or str(uuid4())) + ":" + payload_digest(operations)
        return self.call(method="store.batch", call_id=call_id, payload={"operations": operations})[
            "results"
        ]

    def heartbeat(self) -> None:
        if self.operation_ref is None:
            raise PermissionDenied("read-only runtime cannot renew a lease")
        response = self.client.post(
            "/v1/agent-runtime/heartbeat",
            json={**self.scope, "operation_ref": self.operation_ref},
            follow_redirects=False,
        )
        if response.status_code != 200:
            raise PermissionDenied("execution heartbeat rejected")

    def call(
        self,
        *,
        method: str,
        call_id: str,
        payload: Mapping[str, Any],
        tool_name: str | None = None,
        tool_schemas: Any = (),
        model_route: str = "identity",
        purpose: str = "store_monitor",
    ) -> dict[str, Any]:
        if self.operation_ref is None:
            raise PermissionDenied("read-only runtime cannot invoke ports")
        identity = {
            **self.scope,
            "operation_ref": self.operation_ref,
            "method": method,
            "call_id": call_id,
        }
        body = {
            **identity,
            "payload": dict(payload),
            "tool_name": tool_name,
            "tool_schemas": list(tool_schemas),
            "model_route": model_route,
            "purpose": purpose,
        }
        try:
            response = self.client.post(
                "/v1/agent-runtime/calls", json=body, follow_redirects=False
            )
            if response.status_code == 200:
                return response.json()
            if response.status_code not in {409, 503}:
                raise PermissionDenied("runtime call rejected")
            if (
                response.status_code == 409
                and response.json().get("detail") != "runtime_call_unconfirmed"
            ):
                raise PermissionDenied("runtime call identity conflict")
        except httpx.HTTPError:
            pass
        # Reconcile by reading this receipt. Never repeat the POST/provider/tool.
        try:
            result = self.client.post(
                "/v1/agent-runtime/receipts", json=identity, follow_redirects=False
            )
            if result.status_code == 200:
                value = result.json()
                if value["state"] == "done" and value["reply"] is not None:
                    return value["reply"]
        except (httpx.HTTPError, ValueError, KeyError):
            pass
        raise RemoteCallUnconfirmed("runtime call outcome not confirmed")


class HttpModelGateway:
    def __init__(self, transport: RuntimeTransport):
        self.transport = transport

    def _call(self, method: str, request: Any) -> Any:
        value = self.transport.call(
            method="model." + method,
            call_id=request.request_id,
            payload=request.raw_payload,
            tool_schemas=request.tool_schemas,
            model_route=request.model_route,
            purpose=request.purpose,
        )
        if value.get("kind") != "model":
            raise InvalidValue("wrong model response kind")
        result: EmbeddingResult | ModelResult
        if method == "embed":
            result = TypeAdapter(EmbeddingResult).validate_python(value["result"])
        else:
            result = TypeAdapter(ModelResult).validate_python(value["result"])
        if result.request_id != request.request_id:
            raise InvalidValue("model response correlation changed")
        return result

    def complete(self, request: Any, policy: Any, budget: Any) -> ModelResult:
        return self._call("complete", request)

    def classify(self, request: Any, policy: Any, budget: Any) -> ModelResult:
        return self._call("classify", request)

    def embed(self, request: Any, policy: Any, budget: Any) -> EmbeddingResult:
        return self._call("embed", request)


_tool_call_id: ContextVar[str | None] = ContextVar("remote_tool_call_id", default=None)
CURRENT_TOOL_CALL_ID = _tool_call_id


class HttpBusinessTool(BaseTool):
    """BaseTool의 schema 검증과 callback을 유지하는 업무 도구 proxy입니다."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    _transport: RuntimeTransport = PrivateAttr()

    def __init__(self, *, transport: RuntimeTransport, schema: dict[str, Any]):
        function = schema["function"]
        super().__init__(
            name=function["name"],
            description=function.get("description", ""),
            args_schema=function["parameters"],
        )
        self._transport = transport

    @staticmethod
    def _id(value: Any) -> str:
        if not isinstance(value, dict) or value.get("type") != "tool_call" or not value.get("id"):
            raise InvalidValue("remote tool requires its framework tool call id")
        return str(value["id"])

    def invoke(self, input: Any, config: RunnableConfig | None = None, **kwargs: Any) -> Any:
        token = _tool_call_id.set(self._id(input))
        try:
            return super().invoke(input, config, **kwargs)
        finally:
            _tool_call_id.reset(token)

    async def ainvoke(self, input: Any, config: RunnableConfig | None = None, **kwargs: Any) -> Any:
        token = _tool_call_id.set(self._id(input))
        try:
            return await super().ainvoke(input, config, **kwargs)
        finally:
            _tool_call_id.reset(token)

    def _run(self, **kwargs: Any) -> ToolMessage:
        call_id = _tool_call_id.get()
        if not call_id:
            raise InvalidValue("tool call identity missing")
        value = self._transport.call(
            method="tool", call_id=call_id, tool_name=self.name, payload=kwargs
        )
        if value.get("kind") != "tool":
            raise InvalidValue("wrong tool response kind")
        message = messages_from_dict([value["message"]])[0]
        if (
            not isinstance(message, ToolMessage)
            or message.tool_call_id != call_id
            or message.name != self.name
        ):
            raise InvalidValue("tool response correlation changed")
        return message
