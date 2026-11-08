"""P4 Native Server는 업무 DB·provider 키 없이 서울 포트만 사용합니다."""

from __future__ import annotations

from dataclasses import replace

from agents.shared.access import auth as auth
from agents.shared.factory import configure_graph_provider
from agents.shared.remote_ports import HttpBusinessTool, HttpModelGateway, RuntimeTransport
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory

from test.support import plan76_p3_server as p3


def provide(request):
    binding = p3.provide(request)
    if request.graph_kind != "manager":
        return binding
    transport = RuntimeTransport(
        p3.client,
        tenant_id=request.scope.tenant_id,
        actor_id=request.scope.actor_id,
        run_id=request.user.storage_ref,
        operation_ref=getattr(request.user, "execution_operation_ref", None),
    )
    catalog = transport.catalog()
    context = transport.context()
    model = GatewayBoundModelFactory(ctx=context, gateway=HttpModelGateway(transport))("claude")
    return replace(
        binding,
        model=model,
        tools=[HttpBusinessTool(transport=transport, schema=schema) for schema in catalog["tools"]],
    )


configure_graph_provider(provide)
