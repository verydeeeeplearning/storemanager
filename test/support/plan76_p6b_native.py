"""Real Native manager graph; Seoul owns canonical authority and execution ports."""

import os
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import httpx
import jwt
from agents.shared.access import auth as auth
from agents.shared.execution_access import HttpExecutionAuthority
from agents.shared.factory import configure_graph_provider
from agents.shared.remote_ports import HttpBusinessTool, HttpModelGateway, RuntimeTransport
from agents.shared.seoul_store import SeoulStore, build_seoul_container
from agents.shared.storage import configure_storage_services, storage_check_for_user
from pydantic import TypeAdapter
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory
from src.infrastructure.agents.readonly_replay import RefusingNotifier

from test.support.plan76_graphs import bindings
from test.support.plan76_p6b_trace import Trace

if os.environ.get("STOREOS_P6B_MANAGER_EVAL") != "1":
    raise RuntimeError("requires explicit isolated P6-B evaluation")

client = httpx.Client(
    base_url="http://127.0.0.1:20389",
    timeout=30,
    trust_env=False,
    headers={"x-storeos-agent-service": "p6b-synthetic-service-only"},
)
remote = HttpExecutionAuthority(client)
configure_storage_services(remote.services(clock=lambda: datetime.now(UTC)))


def provide(request):
    if request.graph_kind != "manager":
        raise RuntimeError("P6-B evaluation exposes only the manager graph")
    binding = bindings("manager", scope=request.scope)
    transport = RuntimeTransport(
        client,
        tenant_id=request.scope.tenant_id,
        actor_id=request.scope.actor_id,
        run_id=request.user.storage_ref,
        operation_ref=getattr(request.user, "execution_operation_ref", None),
    )
    catalog = transport.catalog()
    context = TypeAdapter(RunContext).validate_python(catalog["context"])
    # Local authentication double only. The actual HTTP access adapter rechecks PG membership.
    store_token = jwt.encode(
        {
            "sub": request.scope.actor_id,
            "tenant_id": request.scope.tenant_id,
            "role": context.identity.authority_context["acting_for_role"],
            "exp": int(datetime.now(UTC).timestamp()) + 900,
        },
        "p6b-synthetic-jwt-signing-key-32-bytes",
        algorithm="HS256",
    )
    store_client = httpx.Client(
        base_url="http://127.0.0.1:20389",
        timeout=30,
        trust_env=False,
        headers={"authorization": "Bearer " + store_token},
    )
    check = storage_check_for_user(request.user, thread_id=request.thread_id)
    store = SeoulStore(store_client, store_id=request.scope.store_id, assert_current=check)
    container = build_seoul_container(store=store, notifier=RefusingNotifier())
    binding = replace(
        binding,
        container=container,
        model=GatewayBoundModelFactory(ctx=context, gateway=HttpModelGateway(transport))("claude"),
        tools=[HttpBusinessTool(transport=transport, schema=schema) for schema in catalog["tools"]],
    )
    trace = Trace(
        Path(os.environ["STOREOS_P6B_SCRATCH"]) / "trace.jsonl",
        request.user.storage_ref,
        request.thread_id,
    )

    class Traced(type(binding)):
        async def build(self, config, req):
            return (await super().build(config, req)).with_config(callbacks=[trace])

    return Traced(
        **{
            name: getattr(binding, name)
            for name in binding.__dataclass_fields__
            if name != "graph_kind"
        }
    )


configure_graph_provider(provide)
