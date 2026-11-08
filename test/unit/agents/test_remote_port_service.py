from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from agents.shared.remote_ports import HttpBusinessTool, HttpModelGateway, RuntimeTransport
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.tools import tool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel, Field
from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.call_ledger import SqliteCallLedger
from src.infrastructure.agent_execution.port_service import RuntimePortService
from src.infrastructure.agent_execution.ports import RuntimePorts
from src.infrastructure.agent_execution.registry import ExecutionRegistry
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory, build_agent_model_request
from src.infrastructure.api.agent_runtime import create_agent_runtime_router
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_model_usage, make_run_context
from test.unit.agents.test_execution_authority import setup as setup


class IncrementInput(BaseModel):
    store_id: str
    amount: int = Field(ge=1, le=3, description="Synthetic increment")


@pytest.fixture
def ports(setup, tmp_path):
    authority, ledger, record, state = setup
    op = authority.issue(record, "start", {"input": {}})
    ledger.consume(op.operation_id, str(uuid4()))
    ctx = make_run_context(
        tenant_id=record.tenant_id,
        run_id=record.run_id,
        store_id=record.store_id,
        actor_id=record.actor_id,
        provider_allowlist=("deepseek",),
        run_version=record.run_version,
        lease_owner="synthetic-worker",
    )
    ctx = replace(ctx, policy=replace(ctx.policy, tenant_id=record.tenant_id))
    seen, effects = [], []

    def provider(payload):
        seen.append(payload)
        return "synthetic answer", make_model_usage(
            input_tokens=120, output_tokens=45, model_name="claude"
        )

    gateway = StaticModelGateway(provider, provider_name="deepseek", model_name="claude")

    @tool(args_schema=IncrementInput)
    def increment(store_id: str, amount: int) -> str:
        """Record a synthetic increment."""
        effects.append((store_id, amount))
        return "synthetic increment stored"

    schema = convert_to_openai_tool(increment)
    binding = RuntimePorts(
        ctx,
        gateway,
        {
            "identity": build_agent_model_request(
                ctx,
                purpose="store_monitor",
                data_class="internal",
                prompt_ref="agent-prompt:claude",
            )
        },
        (schema,),
        {"increment": schema},
        lambda name, args, call_id: increment.invoke(
            {"name": name, "args": dict(args), "id": call_id, "type": "tool_call"}
        ),
    )
    registry = ExecutionRegistry(
        key=b"synthetic-p3-key-32-bytes-only!!",
        services=lambda tenant, actor: SimpleNamespace(authority=authority, ledger=ledger),
        identity=lambda token: None,
        service_token=lambda token: token == "synthetic-service",
        clock=authority.clock,
    )
    calls = SqliteCallLedger(tmp_path / "calls.sqlite", evaluation_only=True)
    service = RuntimePortService(
        executions=registry, bindings=lambda rec: binding, ledger=calls, clock=authority.clock
    )
    app = FastAPI()
    app.include_router(create_agent_runtime_router(service=service))
    api = TestClient(app)
    requests = []

    def handler(request):
        requests.append(request)
        response = api.request(
            request.method, request.url.path, content=request.content, headers=dict(request.headers)
        )
        return httpx.Response(
            response.status_code, content=response.content, headers=response.headers
        )

    client = httpx.Client(
        base_url="https://seoul.test",
        transport=httpx.MockTransport(handler),
        headers={"x-storeos-agent-service": "synthetic-service"},
    )
    transport = RuntimeTransport(
        client,
        tenant_id=record.tenant_id,
        actor_id=record.actor_id,
        run_id=record.run_id,
        operation_ref=op.operation_id,
    )
    return SimpleNamespace(
        service=service,
        binding=binding,
        transport=transport,
        client=client,
        api=api,
        handler=handler,
        record=record,
        op=op,
        state=state,
        effects=effects,
        seen=seen,
        tool=increment,
        schema=schema,
        requests=requests,
        calls=calls,
    )


def test_existing_model_seam_sends_full_tool_schema_and_uses_server_budget(ports):
    model = GatewayBoundModelFactory(
        ctx=ports.binding.context, gateway=HttpModelGateway(ports.transport)
    )("claude")
    message = model.bind_tools([ports.tool]).invoke("synthetic request")
    assert message.content == "synthetic answer"
    assert len(ports.seen) == 1
    assert ports.seen[0]["tools"] == [ports.schema]
    assert ports.binding.model_gateway.audit


def test_tool_proxy_preserves_schema_id_and_callbacks(ports):
    proxy = HttpBusinessTool(transport=ports.transport, schema=ports.schema)
    assert convert_to_openai_tool(proxy) == ports.schema
    call = {
        "type": "tool_call",
        "name": "increment",
        "id": "call-1",
        "args": {"store_id": ports.record.store_id, "amount": 2},
    }
    result = proxy.invoke(call)
    assert result.tool_call_id == "call-1" and result.name == "increment"
    proxy.invoke(call)
    assert ports.effects == [(ports.record.store_id, 2)]


@pytest.mark.asyncio
async def test_async_tool_keeps_the_framework_call_identity(ports):
    proxy = HttpBusinessTool(transport=ports.transport, schema=ports.schema)
    result = await proxy.ainvoke(
        {
            "type": "tool_call",
            "name": "increment",
            "id": "async-1",
            "args": {"store_id": ports.record.store_id, "amount": 1},
        }
    )
    assert result.tool_call_id == "async-1"
    assert len(ports.effects) == 1


def test_lost_ack_reads_the_same_receipt_without_another_post(ports):
    def lose(request):
        response = ports.handler(request)
        if request.url.path.endswith("/calls"):
            raise httpx.ReadTimeout("synthetic lost acknowledgement", request=request)
        return response

    ports.client._transport = httpx.MockTransport(lose)
    model = GatewayBoundModelFactory(
        ctx=ports.binding.context, gateway=HttpModelGateway(ports.transport)
    )("claude")
    assert model.invoke("synthetic request").content == "synthetic answer"
    assert len(ports.seen) == 1
    assert sum(req.url.path.endswith("/calls") for req in ports.requests) == 1


def test_schema_tampering_is_rejected_before_provider(ports):
    model = GatewayBoundModelFactory(
        ctx=ports.binding.context, gateway=HttpModelGateway(ports.transport)
    )("claude")
    tampered = {
        "type": "function",
        "function": {**ports.schema["function"], "description": "changed"},
    }
    with pytest.raises(PermissionDenied):
        model.bind_tools([tampered]).invoke("synthetic request")
    assert not ports.seen


@pytest.mark.parametrize("change", ["stop", "revoke", "version", "expiry"])
def test_current_authority_prevents_new_calls(ports, change):
    if change == "stop":
        ports.state["source"] = replace(ports.record, stopped=True)
    elif change == "revoke":
        ports.state["revoked"] = True
    elif change == "version":
        ports.state["source"] = replace(ports.record, run_version=2)
    else:
        ports.state["now"] = ports.record.input_expires_at
    with pytest.raises(PermissionDenied):
        ports.transport.call(
            method="tool",
            call_id="blocked",
            tool_name="increment",
            payload={"store_id": ports.record.store_id, "amount": 1},
        )
    assert not ports.effects


def test_read_only_runtime_cannot_invoke_a_port(ports):
    from src.infrastructure.api.agent_runtime import RuntimeScopeBody

    assert ports.service.catalog(RuntimeScopeBody(**ports.transport.scope))["tools"]
    transport = RuntimeTransport(ports.client, **ports.transport.scope, operation_ref=None)
    assert transport.context().identity.run_id == ports.record.run_id
    with pytest.raises(PermissionDenied):
        transport.call(method="tool", call_id="read", tool_name="increment", payload={})


def test_public_jwt_is_not_an_agent_service_credential(ports):
    response = ports.api.post(
        "/v1/agent-runtime/catalog",
        json=ports.transport.scope,
        headers={"authorization": "Bearer synthetic-owner"},
    )
    assert response.status_code == 401


def test_rebound_call_is_rejected_without_returning_the_previous_result(ports):
    params = dict(method="tool", call_id="rebound", tool_name="increment")
    ports.transport.call(**params, payload={"store_id": ports.record.store_id, "amount": 1})
    with pytest.raises(PermissionDenied):
        ports.transport.call(**params, payload={"store_id": ports.record.store_id, "amount": 2})
    assert ports.effects == [(ports.record.store_id, 1)]


def test_invalid_arguments_return_correlated_error_without_effects(ports):
    result = ports.transport.call(
        method="tool",
        call_id="invalid",
        tool_name="increment",
        payload={"store_id": ports.record.store_id, "amount": 100},
    )
    assert result["message"]["data"]["status"] == "error"
    assert result["message"]["data"]["tool_call_id"] == "invalid"
    assert not ports.effects


def test_remote_model_retains_provider_usage_in_native_message(ports):
    model = GatewayBoundModelFactory(
        ctx=ports.binding.context, gateway=HttpModelGateway(ports.transport)
    )("claude")
    assert model.invoke("synthetic").usage_metadata == {
        "input_tokens": 120,
        "output_tokens": 45,
        "total_tokens": 165,
    }


def test_direct_and_http_paths_retain_the_same_model_policy_and_payload(ports):
    direct = GatewayBoundModelFactory(
        ctx=ports.binding.context, gateway=ports.binding.model_gateway
    )("claude").bind_tools([ports.tool])
    remote = GatewayBoundModelFactory(
        ctx=ports.binding.context, gateway=HttpModelGateway(ports.transport)
    )("claude").bind_tools([ports.tool])
    a, b = direct.invoke("synthetic parity"), remote.invoke("synthetic parity")
    assert (a.content, a.usage_metadata) == (b.content, b.usage_metadata)
    assert ports.seen[0] == ports.seen[1]
    audits = ports.binding.model_gateway.audit
    for key in ("event", "tenant_id", "data_class", "redaction_profile", "reserved_cost_krw"):
        assert audits[0][key] == audits[1][key]


def test_payload_deletion_cannot_reopen_a_consumed_call(ports):
    from contextlib import closing

    params = dict(
        method="tool",
        call_id="purged",
        tool_name="increment",
        payload={"store_id": ports.record.store_id, "amount": 1},
    )
    ports.transport.call(**params)
    with closing(ports.calls.connect()) as db, db:
        db.execute("DELETE FROM replies")
    with pytest.raises(PermissionDenied):
        ports.transport.call(**params)
    assert ports.effects == [(ports.record.store_id, 1)]


def test_missing_reply_does_not_retry_an_uncertain_provider(ports):
    from agents.shared.remote_ports import RemoteCallUnconfirmed

    def lose(request):
        if request.url.path.endswith("/calls"):
            ports.handler(request)
        raise httpx.ReadTimeout("synthetic unavailable receipt", request=request)

    ports.client._transport = httpx.MockTransport(lose)
    with pytest.raises(RemoteCallUnconfirmed):
        ports.transport.call(
            method="tool",
            call_id="uncertain",
            tool_name="increment",
            payload={"store_id": ports.record.store_id, "amount": 1},
        )
    assert ports.effects == [(ports.record.store_id, 1)]
    assert sum(req.url.path.endswith("/calls") for req in ports.requests) == 1


def test_main_app_keeps_remote_ports_closed_without_explicit_flag(ports):
    from src.infrastructure.api.feature_flags import Plan40FeatureFlags
    from src.infrastructure.api.main import create_app

    with TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            plan40_feature_flags=Plan40FeatureFlags({}),
            agent_runtime_service=ports.service,
        )
    ) as client:
        response = client.post("/v1/agent-runtime/calls", json={})
    assert response.status_code == 503
    assert response.json() == {"detail": "feature_disabled", "featureFlag": "AGENT_REMOTE_PORTS"}
    assert not ports.effects and not ports.seen


def test_enabling_flag_still_requires_a_trusted_runtime_assembly(ports):
    from src.infrastructure.api.feature_flags import Plan40FeatureFlags
    from src.infrastructure.api.main import create_app

    with TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            plan40_feature_flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_PORTS": "true"}),
        )
    ) as client:
        response = client.post("/v1/agent-runtime/catalog", json=ports.transport.scope)
    assert response.status_code == 503
    assert response.json() == {"detail": "agent_runtime_not_configured"}


def test_embedding_preserves_existing_text_payload_and_measured_vector_contract(ports):
    ctx = replace(
        ports.binding.context,
        policy=replace(
            ports.binding.context.policy,
            provider_allowlist=("deepseek", "openai"),
            allowed_models=("claude", "text-embedding-3-small"),
            embedding_provider="openai",
            embedding_model="text-embedding-3-small",
        ),
    )
    request = build_agent_model_request(
        ctx,
        purpose="okf_ingest",
        data_class="public",
        prompt_ref="okf:embedding:v1",
        model_route="embedding",
        raw_payload={"text": "synthetic"},
    )
    request = replace(
        request,
        provider_allowlist=("openai",),
        redaction_profile="okf_embedding",
        privacy_decision=replace(request.privacy_decision, redaction_profile="okf_embedding"),
    )
    gateway = ports.binding.model_gateway
    gateway.embedding_provider_name = "openai"
    gateway.embedding_model_name = "text-embedding-3-small"
    gateway.embedding_provider = lambda payload: (
        [0.1, 0.2],
        make_model_usage(input_tokens=9, output_tokens=0, model_name="text-embedding-3-small"),
    )
    ports.binding = replace(
        ports.binding,
        context=ctx,
        model_templates={**ports.binding.model_templates, "embedding": request},
    )
    ports.service.bindings = lambda record: ports.binding
    result = HttpModelGateway(ports.transport).embed(request, ctx.policy, ctx.control.token_budget)
    assert result.vector == (0.1, 0.2), result.reason
    assert result.usage["input_tokens"] == 9 and result.request_id == request.request_id


def test_classification_uses_the_existing_gateway_and_typed_result(ports):
    request = replace(
        ports.binding.model_templates["identity"],
        request_id="classify-1",
        raw_payload={"messages": [{"role": "user", "content": "synthetic"}]},
    )
    result = HttpModelGateway(ports.transport).classify(request, None, None)
    assert result.output_ref == "synthetic answer"
    assert result.usage["output_tokens"] == 45


def test_concurrent_tenants_use_their_own_ledger_without_mutating_global_scope(ports, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    first = ports.record
    second = replace(
        first,
        run_id=str(uuid4()),
        tenant_id=str(uuid4()),
        actor_id=str(uuid4()),
        store_id=str(uuid4()),
    )
    owner = ports.service.executions.services(first.tenant_id, first.actor_id)
    records = {r.run_id: r for r in (first, second)}
    from src.infrastructure.agent_execution.authority import ExecutionAuthority

    owner.authority = ExecutionAuthority(
        key=b"synthetic-p3-key-32-bytes-only!!",
        ledger=owner.ledger,
        current=lambda original: records[original.run_id],
        clock=ports.service.clock,
    )
    ports.service.executions.services = lambda tenant, actor: owner
    owner.ledger.admit(second, "second-tenant")
    op = owner.authority.issue(second, "start", {"input": {}})
    owner.ledger.consume(op.operation_id, str(uuid4()))
    second_ctx = make_run_context(
        tenant_id=second.tenant_id,
        actor_id=second.actor_id,
        store_id=second.store_id,
        run_id=second.run_id,
        run_version=1,
    )
    second_ctx = replace(second_ctx, policy=replace(second_ctx.policy, tenant_id=second.tenant_id))
    bindings = {
        first.run_id: ports.binding,
        second.run_id: replace(ports.binding, context=second_ctx),
    }
    ledgers = {
        (r.tenant_id, r.actor_id): SqliteCallLedger(
            tmp_path / (r.run_id + ".sqlite"), evaluation_only=True
        )
        for r in (first, second)
    }
    selected = []

    def select(record):
        selected.append((record.tenant_id, record.actor_id))
        return ledgers[(record.tenant_id, record.actor_id)]

    service = RuntimePortService(
        executions=ports.service.executions,
        bindings=lambda record: bindings[record.run_id],
        ledger_for=select,
        clock=ports.service.clock,
    )
    app = FastAPI()
    app.include_router(create_agent_runtime_router(service=service))
    client = TestClient(app)

    def execute(pair):
        record, operation = pair
        body = {
            "tenant_id": record.tenant_id,
            "actor_id": record.actor_id,
            "run_id": record.run_id,
            "operation_ref": operation,
            "method": "tool",
            "call_id": "same-local-call-id",
            "tool_name": "increment",
            "payload": {"store_id": record.store_id, "amount": 1},
        }
        response = client.post(
            "/v1/agent-runtime/calls",
            json=body,
            headers={"x-storeos-agent-service": "synthetic-service"},
        )
        assert response.status_code == 200, response.text
        return body

    with ThreadPoolExecutor(max_workers=2) as workers:
        bodies = list(
            workers.map(execute, [(first, ports.op.operation_id), (second, op.operation_id)])
        )
    from src.infrastructure.api.agent_runtime import RuntimeCallBody

    for record, body in zip((first, second), bodies, strict=True):
        key = service.key(RuntimeCallBody(**body))
        assert (
            ledgers[(record.tenant_id, record.actor_id)].read(key, now=service.clock())["state"]
            == "done"
        )
        other = second if record is first else first
        with pytest.raises(PermissionDenied):
            ledgers[(other.tenant_id, other.actor_id)].read(key, now=service.clock())
    assert set(selected) == {(r.tenant_id, r.actor_id) for r in (first, second)}
    assert sorted(ports.effects) == sorted([(first.store_id, 1), (second.store_id, 1)])


def test_scoped_ledger_factory_and_fixed_ledger_are_mutually_exclusive(ports):
    from src.domain.errors import InvalidValue

    with pytest.raises(InvalidValue):
        RuntimePortService(
            executions=ports.service.executions,
            bindings=lambda record: ports.binding,
            ledger=ports.calls,
            ledger_for=lambda record: ports.calls,
            clock=ports.service.clock,
        )
