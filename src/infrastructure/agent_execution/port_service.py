"""현재 실행 권한→기존 포트→영수증. Agent 실행 루프는 Native Server가 소유합니다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, replace
from typing import Any
from uuid import UUID, uuid5

from langchain_core.messages import ToolMessage, message_to_dict
from pydantic import TypeAdapter, ValidationError

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import EmbeddingResult, ModelResult, RunContext
from src.infrastructure.agent_execution.authority import FrozenExecution, payload_digest
from src.infrastructure.agent_execution.ports import RuntimePorts
from src.infrastructure.agent_execution.registry import ExecutionRegistry


class CallUnconfirmed(InvalidValue):
    """응답 불명은 새 호출을 만들어 복구하지 않습니다."""


class CallPayloadGone(InvalidValue):
    """응답이 만료/파기되어도 소비 영수증은 유지됩니다."""


class RuntimePortService:
    def __init__(
        self,
        *,
        executions: ExecutionRegistry,
        bindings: Callable[[FrozenExecution], RuntimePorts],
        ledger: Any = None,
        ledger_for: Callable[[FrozenExecution], Any] | None = None,
        clock: Callable[[], Any],
        observe: Callable[..., None] | None = None,
        store_for: Callable[[FrozenExecution], Any] | None = None,
        metadata_for: Callable[[FrozenExecution], dict[str, Any]] | None = None,
        heartbeat_for: Callable[[FrozenExecution], None] | None = None,
        notify_for: Callable[[FrozenExecution, dict[str, Any]], Any] | None = None,
    ):
        if (ledger is None) == (ledger_for is None):
            raise InvalidValue("bind exactly one receipt ledger or scoped ledger factory")
        self._ledger_for = ledger_for
        self.executions, self.bindings, self.ledger, self.clock = (
            executions,
            bindings,
            ledger,
            clock,
        )
        self.observe = observe or (lambda **data: None)
        self.store_for, self.metadata_for, self.heartbeat_for = (
            store_for,
            metadata_for,
            heartbeat_for,
        )
        self.notify_for = notify_for

    def _ledger(self, record: FrozenExecution) -> Any:
        return self._ledger_for(record) if self._ledger_for is not None else self.ledger

    @staticmethod
    def key(body: Any) -> str:
        return str(uuid5(UUID(str(body.operation_ref)), body.method + ":" + body.call_id))

    def _record(self, body: Any, *, executing: bool) -> FrozenExecution:
        reg = self.executions
        value = reg.current(
            str(body.run_id),
            str(body.tenant_id),
            str(body.actor_id),
            str(body.operation_ref) if executing else None,
        )
        svc = reg.for_run(str(body.tenant_id), str(body.actor_id), str(body.run_id))
        op = svc.ledger.operation(str(body.operation_ref))
        if op.run_id != str(body.run_id) or not op.consumed or op.action not in {"start", "resume"}:
            raise PermissionDenied("a consumed execution operation is required")
        return FrozenExecution.parse(value)

    def _ports(self, record: FrozenExecution) -> RuntimePorts:
        ports = self.bindings(record)
        ctx = ports.context
        identity = ctx.identity
        acting = identity.authority_context.get("acting_for_actor_id") or identity.actor_id
        if (
            identity.tenant_id,
            identity.store_id,
            acting,
            identity.run_id,
            ctx.run_version,
            ctx.policy.tenant_id,
        ) != (
            record.tenant_id,
            record.store_id,
            record.actor_id,
            record.context_run_id or record.run_id,
            record.context_run_version
            if record.context_run_version is not None
            else record.run_version,
            record.tenant_id,
        ):
            raise PermissionDenied("port context differs from its frozen run")
        if record.authority_sha256 and record.authority_sha256 != payload_digest(
            {
                "identity": asdict(identity),
                "policy": asdict(ctx.policy),
            }
        ):
            raise PermissionDenied("port context pins changed")
        return ports

    @staticmethod
    def _scope(body: Any, record: FrozenExecution) -> dict[str, Any]:
        return {
            "tenant_id": record.tenant_id,
            "store_id": record.store_id,
            "run_id": record.run_id,
            "operation_ref": str(body.operation_ref),
            "method": body.method,
        }

    def read(self, body: Any) -> dict[str, Any]:
        record = self._record(body, executing=False)
        result = self._ledger(record).read(self.key(body), now=self.clock())
        if result["scope"] != self._scope(body, record):
            raise PermissionDenied("call receipt belongs to another scope")
        return {"call_ref": self.key(body), "state": result["state"], "reply": result["reply"]}

    def catalog(self, body: Any) -> dict[str, Any]:
        value = self.executions.current(str(body.run_id), str(body.tenant_id), str(body.actor_id))
        record = FrozenExecution.parse(value)
        ports = self._ports(record)
        return {
            "tools": list(ports.tool_schemas.values()),
            "context": TypeAdapter(RunContext).dump_python(ports.context, mode="json"),
            **({} if self.metadata_for is None else self.metadata_for(record)),
        }

    def heartbeat(self, body: Any) -> None:
        record = self._record(body, executing=True)
        if self.heartbeat_for is None:
            raise PermissionDenied("execution heartbeat is not configured")
        self.heartbeat_for(record)

    def invoke(self, body: Any) -> dict[str, Any]:
        record = self._record(body, executing=True)
        ports = self._ports(record)
        prepared = self._prepare(body, record, ports)
        ledger = self._ledger(record)
        ref = self.key(body)
        scope = self._scope(body, record)
        if not ledger.begin(
            ref, payload_digest(body.model_dump(mode="json")), record.input_expires_at, scope
        ):
            result = self.read(body)
            if result["state"] != "done":
                raise CallUnconfirmed("call outcome not confirmed")
            if result["reply"] is None:
                raise CallPayloadGone("call response expired or purged")
            self._record(body, executing=True)
            return result["reply"]
        self.observe(
            event="call_start",
            call_ref=ref,
            run_id=record.run_id,
            operation_ref=str(body.operation_ref),
            method=body.method,
            payload=body.payload,
            tool_schemas=body.tool_schemas,
        )
        try:
            self._record(body, executing=True)
            if body.method == "notify.signal":
                from src.domain.value_objects.driver_data import DeliveryResult

                if self.notify_for is None:
                    raise PermissionDenied("signal delivery is not configured")
                delivery = self.notify_for(record, body.payload)
                reply = {
                    "kind": "delivery",
                    "result": TypeAdapter(DeliveryResult).dump_python(delivery, mode="json"),
                }
            elif body.method == "store.batch":
                from src.infrastructure.api.agent_store import _wire

                if self.store_for is None:
                    raise PermissionDenied("execution store is not configured")
                reply = {"kind": "store", "results": _wire(self.store_for(record).batch(prepared))}
            elif body.method == "tool":
                try:
                    tool_result = ports.invoke_tool(body.tool_name, body.payload, body.call_id)
                except ValidationError:
                    tool_result = ToolMessage(
                        content="invalid_tool_arguments",
                        status="error",
                        name=body.tool_name,
                        tool_call_id=body.call_id,
                    )
                if tool_result.tool_call_id != body.call_id or tool_result.name != body.tool_name:
                    raise InvalidValue("tool response correlation changed")
                reply = {"kind": "tool", "message": message_to_dict(tool_result)}
            else:
                budget = ports.context.control.token_budget
                if budget is None:
                    raise PermissionDenied("model budget is not bound")
                method = body.method.removeprefix("model.")
                model_result = getattr(ports.model_gateway, method)(
                    prepared, ports.context.policy, budget
                )
                adapter = TypeAdapter(EmbeddingResult if method == "embed" else ModelResult)
                reply = {"kind": "model", "result": adapter.dump_python(model_result, mode="json")}
            ledger.finish(ref, reply)
            self.observe(
                event="call_end",
                call_ref=ref,
                run_id=record.run_id,
                operation_ref=str(body.operation_ref),
                reply=reply,
            )
            self._record(body, executing=True)
            return reply
        except Exception:
            ledger.uncertain(ref)
            self.observe(
                event="call_error",
                call_ref=ref,
                run_id=record.run_id,
                operation_ref=str(body.operation_ref),
            )
            raise

    @staticmethod
    def _prepare(body: Any, record: FrozenExecution, ports: RuntimePorts) -> Any:
        if body.method == "notify.signal":
            if (
                record.graph not in {"patrol", "concierge"}
                or set(body.payload) != {"case_id", "candidate"}
                or body.tool_name is not None
                or body.tool_schemas
            ):
                raise PermissionDenied("signal delivery is outside this execution contract")
            return None
        if body.method == "store.batch":
            from src.infrastructure.api.agent_store import StoreBatchDTO, decode_store_operations

            if (
                set(body.payload) != {"operations"}
                or body.tool_name is not None
                or body.tool_schemas
            ):
                raise PermissionDenied("invalid execution store operation")
            batch = StoreBatchDTO(
                store_id=UUID(record.store_id), operations=body.payload["operations"]
            )
            return decode_store_operations(record.store_id, batch.operations)
        if body.method == "tool":
            if body.tool_name not in ports.tool_schemas:
                raise PermissionDenied("tool is not available for this run")
            if "store_id" in body.payload and str(body.payload["store_id"]) != record.store_id:
                raise PermissionDenied("tool targets another store")
            return None
        template = ports.model_templates.get(body.model_route)
        if ports.context.control.token_budget is None:
            raise PermissionDenied("model budget is not bound")
        if template is None or template.purpose != body.purpose:
            raise PermissionDenied("model slot/purpose unavailable")
        allowed_keys = {"text"} if body.method == "model.embed" else {"messages"}
        if set(body.payload) - allowed_keys:
            raise PermissionDenied("model payload contains authority fields")
        approved = {payload_digest(dict(schema)) for schema in ports.model_schemas}
        if any(payload_digest(schema) not in approved for schema in body.tool_schemas):
            raise PermissionDenied("tool schema differs from the server code manifest")
        if len({payload_digest(schema) for schema in body.tool_schemas}) != len(body.tool_schemas):
            raise PermissionDenied("duplicate model tool schema")
        privacy = template.privacy_decision
        if privacy is None:
            raise PermissionDenied("privacy decision is not bound")
        return replace(
            template,
            request_id=body.call_id,
            raw_payload=body.payload,
            tool_schemas=tuple(body.tool_schemas),
            privacy_decision=replace(
                privacy, request_id=body.call_id, decision_id="pd:" + body.call_id
            ),
            identity=ports.context.identity,
            lease_owner=ports.context.lease_owner,
            run_version=ports.context.run_version,
        )
