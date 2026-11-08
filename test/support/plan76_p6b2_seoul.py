"""Real PG global assembly, synthetic model provider, local append-only Storage."""

import json
import os
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import jwt
import psycopg
from langchain.agents.structured_output import OutputToolBinding
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph_sdk import get_sync_client
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.agent_execution.ports import RuntimePorts
from src.infrastructure.agent_execution.service_scope import ServiceIdentity
from src.infrastructure.agents.dossier_graph_seam import _response_format
from src.infrastructure.agents.dossier_model_authority import (
    DossierAuthorityModelGateway,
    PostgresDossierModelAuthority,
)
from src.infrastructure.agents.model_seam import build_agent_model_request
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.api.main import create_app
from src.infrastructure.composition.agent_dispatch import build_agent_dispatch_worker
from src.infrastructure.composition.remote_execution_runtime import (
    RemoteExecutionDependencies,
    build_remote_execution_runtime,
)
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.storage.local_file_storage import LocalFileStorage

from test.builders import make_model_usage
from test.support.plan76_graphs import bindings
from test.support.plan76_p4_bindings import Capture

if os.environ.get("STOREOS_P6B2_EVAL") != "1":
    raise RuntimeError("isolated P6-B2 evaluation only")
ROOT = Path(os.environ["STOREOS_P6B2_SCRATCH"])
KEY = b"p6b2-synthetic-execution-signing-key"
SERVICE = "p6b2-synthetic-service-token-at-least-32-bytes"
JWT_KEY = "p6b2-synthetic-jwt-signing-key-at-least-32-bytes"
BUSINESS_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
flags = Plan40FeatureFlags.from_env(
    {
        "AGENT_REMOTE_EXECUTION": "1",
        "AGENT_REMOTE_PORTS": "1",
        "AGENT_REMOTE_DISPATCH": "1",
        "AGENT_REMOTE_STORE": "1",
        "F06_DOSSIER_ROOM": "1",
    }
)


def connect():
    return psycopg.connect("postgresql://app@127.0.0.1:20489/storeos_plan76_manager_eval")


def tenants():
    with psycopg.connect(
        "postgresql://postgres@127.0.0.1:20489/storeos_plan76_manager_eval"
    ) as conn:
        return tuple(
            str(row[0]) for row in conn.execute("SELECT * FROM app.list_tick_tenants()").fetchall()
        )


def client_for(record, ticket, bearer):
    headers = {"x-storeos-storage-ref": record.run_id}
    headers.update(
        {"x-storeos-execution-grant": ticket}
        if ticket
        else {"authorization": "Bearer " + (bearer or "")}
    )
    return get_sync_client(url="http://127.0.0.1:20290", api_key=None, headers=headers)


def identity(token):
    value = jwt.decode(token, JWT_KEY, algorithms=["HS256"])
    return ProductIdentity(value["tenant_id"], value["sub"], value["role"])


def mode(run_id):
    file = ROOT / "modes.json"
    return json.loads(file.read_text("utf-8")).get(run_id, "normal") if file.exists() else "normal"


gateways = {}
patrol_schemas = None


def compile_patrol():
    import asyncio

    global patrol_schemas
    if patrol_schemas is None:
        from langchain_core.messages import AIMessage

        model = Capture(responses=[AIMessage(content="synthetic schema compilation only")])
        binding = replace(bindings("patrol"), model=model)
        graph = asyncio.run(binding.build({}, SimpleNamespace()))
        graph.invoke(
            {"messages": [{"role": "user", "content": "compile schema only"}]},
            context={"store_id": binding.scope.store_id},
        )
        patrol_schemas = model.schemas
    return patrol_schemas


def ports(record, owner):
    ctx = owner.context(record, require_lease=False)
    schemas = (
        [
            convert_to_openai_tool(OutputToolBinding.from_schema_spec(spec).tool)
            for spec in _response_format(owner.job(record)).schema_specs
        ]
        if record.graph == "dossier"
        else compile_patrol()
    )
    if record.run_id not in gateways:

        def provider(payload):
            with (ROOT / "provider.jsonl").open("a", encoding="utf-8") as file:
                file.write(
                    json.dumps({"run_id": record.run_id, "payload": payload}, ensure_ascii=False)
                    + "\n"
                )
            if mode(record.run_id) == "stop_after_model":
                scope = owner.scope
                who = (
                    ServiceIdentity(scope.tenant_id, scope.actor_id)
                    if scope.actor_role == "platform_service_account"
                    else ProductIdentity(scope.tenant_id, scope.actor_id, scope.actor_role)
                )
                runtime.service_for(record.tenant_id, record.actor_id, record.run_id).stop(
                    who, record.run_id, ""
                )
            usage = make_model_usage(
                input_tokens=20,
                output_tokens=12,
                model_name=ctx.identity.model_name,
                estimated_cost_krw=1,
            )
            if record.graph == "dossier":
                return (
                    "",
                    usage,
                    (
                        ModelToolCall(
                            "MON03DossierDraft",
                            {
                                "field_evidence_map": [
                                    {"field": "revenue", "evidence_ref": "safe-fact:a"}
                                ],
                                "citations": ["https://x/1"],
                                "unresolved_conflicts": [],
                            },
                            "structured-1",
                        ),
                    ),
                )
            if not any(message["role"] == "tool" for message in payload["messages"]):
                name = next(
                    schema["function"]["name"]
                    for schema in payload["tools"]
                    if schema["function"]["name"].startswith("retrieve_")
                )
                return (
                    "",
                    usage,
                    (
                        ModelToolCall(
                            name, {"store_id": "ffffffff-ffff-ffff-ffff-ffffffffffff"}, "retrieve-1"
                        ),
                    ),
                )
            return "synthetic scheduled observation finished", usage

        gateways[record.run_id] = StaticModelGateway(
            provider,
            provider_name=ctx.policy.provider_allowlist[0],
            model_name=ctx.identity.model_name,
            budget_ledger=PostgresModelBudgetLedger(connect),
        )
    gateway = gateways[record.run_id]
    if record.graph == "dossier":
        gateway = DossierAuthorityModelGateway(
            gateway,
            lambda request: PostgresDossierModelAuthority(connect, clock=lambda: BUSINESS_NOW)(
                owner.job(record), owner.scope, request
            ),
        )
    return RuntimePorts(
        ctx,
        gateway,
        {
            "identity": build_agent_model_request(
                ctx,
                purpose="store_monitor",
                data_class="internal",
                prompt_ref="agent-prompt:" + str(ctx.identity.model_name),
            )
        },
        tuple(schemas),
        {},
        lambda *_: None,
    )


runtime = build_remote_execution_runtime(
    flags=flags,
    dependencies=RemoteExecutionDependencies(
        connect=connect,
        tenant_ids=tenants,
        client_for=client_for,
        signing_key=KEY,
        service_secret=SERVICE,
        identity=identity,
        storage=LocalFileStorage(ROOT / "objects"),
        ports_for=ports,
        business_clock=lambda: BUSINESS_NOW,
    ),
)
registry = runtime.registry()
port_service = runtime.port_service(registry)


def observe(**data):
    with (ROOT / "rpc-trace.jsonl").open("a", encoding="utf-8") as file:
        file.write(
            json.dumps(
                {"at": datetime.now(UTC).isoformat(), **data}, default=str, ensure_ascii=False
            )
            + "\n"
        )


port_service.observe = observe
app = create_app(
    product_identity_resolver=identity,
    agent_execution_registry=registry,
    agent_runtime_service=port_service,
    grant_service=PostgresGrantService(connect, clock=lambda: BUSINESS_NOW),
    readiness_probe=lambda: [],
    tick_runner=lambda: {},
    plan40_feature_flags=flags,
)


def worker():
    return build_agent_dispatch_worker(bindings=runtime.dispatch(), flags=flags)
