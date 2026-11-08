"""Configure Native graphs from the current Seoul authority; no local business fallback."""

from __future__ import annotations

import asyncio
import os
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import httpx
from langchain.agents.middleware import AgentMiddleware
from pydantic import TypeAdapter
from src.domain.interfaces.ports import RunContext
from src.domain.value_objects.driver_data import DeliveryResult
from src.infrastructure.agents.dossier_graph_seam import FrozenPinDossierGraphs
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.middleware.tenant_scope import TenantScopeMiddleware
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory
from src.infrastructure.composition.parts import build_agent_grounding

from agents.dossier.graph import DossierBindings
from agents.manager.graph import ManagerBindings
from agents.patrol.graph import PatrolBindings
from agents.shared.execution_access import HttpExecutionAuthority
from agents.shared.factory import GraphServerNotConfigured, configure_graph_provider
from agents.shared.remote_ports import (
    CURRENT_TOOL_CALL_ID,
    HttpBusinessTool,
    HttpModelGateway,
    RuntimeTransport,
)
from agents.shared.seoul_store import SeoulStore, build_seoul_container
from agents.shared.storage import configure_storage_services, storage_check_for_user


class _TransportTenantScope(TenantScopeMiddleware):
    def wrap_tool_call(self, request: Any, handler: Any) -> Any:
        token = CURRENT_TOOL_CALL_ID.set(str(request.tool_call["id"]))
        try:
            return super().wrap_tool_call(request, handler)
        finally:
            CURRENT_TOOL_CALL_ID.reset(token)

    async def awrap_tool_call(self, request: Any, handler: Any) -> Any:
        token = CURRENT_TOOL_CALL_ID.set(str(request.tool_call["id"]))
        try:
            return await super().awrap_tool_call(request, handler)
        finally:
            CURRENT_TOOL_CALL_ID.reset(token)


class _SeoulKernelBoundary(AgentMiddleware[Any, Any]):
    def __init__(self, check: Any):
        self.check = check

    def wrap_tool_call(self, request: Any, handler: Any) -> Any:
        self.check()
        return handler(request)

    async def awrap_tool_call(self, request: Any, handler: Any) -> Any:
        await asyncio.to_thread(self.check)
        return await handler(request)


class _SeoulNotifier:
    def __init__(self, transport: RuntimeTransport):
        self.transport = transport

    def send(self, store_id: Any, case_id: Any, candidate: Any) -> DeliveryResult:
        from src.domain.agents.entities.judgment import JudgmentCandidate
        from src.infrastructure.agent_execution.authority import payload_digest

        payload = {
            "case_id": case_id.value,
            "candidate": TypeAdapter(JudgmentCandidate).dump_python(candidate, mode="json"),
        }
        call_id = (CURRENT_TOOL_CALL_ID.get() or "signal") + ":" + payload_digest(payload)
        reply = self.transport.call(method="notify.signal", call_id=call_id, payload=payload)
        return TypeAdapter(DeliveryResult).validate_python(reply["result"])


class _SeoulDossierLease:
    def __init__(self, transport: RuntimeTransport, job: Any):
        self.transport, self.job = transport, job

    def assert_running(self, *, job_id: str, worker_id: str, scope: Any, **_kwargs: Any) -> None:
        if (
            job_id != str(self.job["job_id"])
            or worker_id != self.job["lease_owner"]
            or scope.tenant_id != str(self.job["tenant_id"])
        ):
            raise GraphServerNotConfigured("dossier heartbeat differs from its canonical job")
        self.transport.heartbeat()


def configure_remote_native(client: httpx.Client, *, trace_for: Any = None) -> None:
    remote = HttpExecutionAuthority(client)
    configure_storage_services(remote.services(clock=lambda: datetime.now(UTC)))

    def provider(request: Any) -> Any:
        from agents.shared.factory import _field

        source = _field(request.user, "storage_ref")
        transport = RuntimeTransport(
            client,
            tenant_id=request.scope.tenant_id,
            actor_id=request.scope.actor_id,
            run_id=source,
            operation_ref=_field(request.user, "execution_operation_ref"),
        )
        catalog = transport.catalog()
        ctx = TypeAdapter(RunContext).validate_python(catalog["context"])
        check = storage_check_for_user(request.user, thread_id=request.thread_id)
        if check is None:
            raise GraphServerNotConfigured("current execution storage authority required")
        gateway = HttpModelGateway(transport)
        binding: Any
        if request.graph_kind == "dossier":
            job = catalog.get("dossier_job")
            if not isinstance(job, dict):
                raise GraphServerNotConfigured("canonical dossier job unavailable")

            def resolve(run_id: str, _scope: Any) -> Any:
                if run_id != ctx.identity.run_id:
                    raise GraphServerNotConfigured("dossier parent changed")
                return ctx

            graphs = FrozenPinDossierGraphs(
                resolve_context=resolve,
                gateway=gateway,
                scope=request.scope,
                store=_SeoulDossierLease(transport, job),
                worker_id=job["lease_owner"],
                model_authority=lambda *_args: check(),
            )
            binding = DossierBindings(
                scope=request.scope, assert_current=check, graphs=graphs, job=job
            )
        elif request.graph_kind in {"manager", "patrol"}:
            store = SeoulStore(
                client,
                store_id=request.scope.store_id,
                assert_current=check,
                execution_transport=transport,
            )
            tools = [
                HttpBusinessTool(transport=transport, schema=schema) for schema in catalog["tools"]
            ]
            container = build_seoul_container(
                store=store,
                notifier=_SeoulNotifier(transport),
                grounding=build_agent_grounding(ctx=ctx, gateway=gateway),
                stale_sources=lambda: tuple(transport.catalog()["stale_sources"]),
                kernel_tools=tools,
                kernel_middleware=_SeoulKernelBoundary(check) if tools else None,
                run_guard=RunAuthorityMiddleware(assert_runnable=check),
            )
            container = replace(
                container,
                tenant_scope=_TransportTenantScope(tool_names=container.tenant_scope.tool_names),
            )
            model = GatewayBoundModelFactory(ctx=ctx, gateway=gateway)(str(ctx.identity.model_name))
            if request.graph_kind == "manager":
                if "store_profile" not in catalog:
                    raise GraphServerNotConfigured("current manager profile unavailable")
                binding = ManagerBindings(
                    scope=request.scope,
                    assert_current=check,
                    container=container,
                    model=model,
                    tools=tools,
                    profile_loader=lambda _store: transport.catalog()["store_profile"],
                    max_model_calls=ctx.control.max_turns,
                )
            else:
                binding = PatrolBindings(
                    scope=request.scope,
                    assert_current=check,
                    container=container,
                    model=model,
                    max_model_calls=ctx.control.max_turns,
                )
        else:
            raise GraphServerNotConfigured(
                "canonical approval/replay graph provider must be explicitly configured"
            )
        return binding if trace_for is None else replace(binding, callbacks=(trace_for(request),))

    configure_graph_provider(provider)


def configure_remote_native_from_env() -> None:
    url = os.environ.get("STOREOS_SEOUL_API_URL", "").strip()
    token = os.environ.get("STOREOS_AGENT_INTERNAL_TOKEN", "")
    if not url or len(token) < 32:
        raise GraphServerNotConfigured(
            "Native runtime requires its canonical Seoul API URL and internal service token"
        )
    client = httpx.Client(
        base_url=url,
        headers={"x-storeos-agent-service": token},
        timeout=60,
        follow_redirects=False,
        trust_env=False,
    )
    configure_remote_native(client)
