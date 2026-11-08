"""Isolated real PG source/lease/publication; model and grant draft are synthetic."""

from __future__ import annotations

import hmac
import json
import os
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import jwt
import psycopg
from langgraph_sdk import get_sync_client
from psycopg.rows import dict_row
from src.application.use_cases.manager_conversations import ManagerConversations
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.domain.services.conversation_cursor import ConversationCursorCodec
from src.infrastructure.agent_execution.port_service import RuntimePortService
from src.infrastructure.agent_execution.postgres_calls import PostgresCallLedger
from src.infrastructure.agent_execution.registry import ExecutionRegistry
from src.infrastructure.agents.model_seam import build_agent_model_request
from src.infrastructure.agents.store_seam import PostgresTenantStore
from src.infrastructure.api.agent_store import AgentStoreService
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.api.main import create_app
from src.infrastructure.composition.agent_dispatch import build_agent_dispatch_worker
from src.infrastructure.composition.manager_execution import build_manager_execution
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.conversation_repository import (
    PostgresManagerConversationRepository,
)
from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource
from src.infrastructure.persistence.manager_message_processing import (
    PostgresManagerMessageProcessingRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

from test.support.plan76_p4_bindings import SyntheticState, code_manifest, owned_ports

if os.environ.get("STOREOS_P6B_MANAGER_EVAL") != "1":
    raise RuntimeError("requires explicit isolated P6-B evaluation")

APP_DSN = "postgresql://app@127.0.0.1:20489/storeos_plan76_manager_eval"
ADMIN_DSN = "postgresql://postgres@127.0.0.1:20489/storeos_plan76_manager_eval"
KEY = b"p6b-synthetic-execution-signing-key"
JWT_KEY = "p6b-synthetic-jwt-signing-key-32-bytes"
SERVICE = "p6b-synthetic-service-only"
root = Path(os.environ["STOREOS_P6B_SCRATCH"])
flags = Plan40FeatureFlags.from_env(
    {
        "AGENT_REMOTE_EXECUTION": "true",
        "AGENT_REMOTE_DISPATCH": "true",
        "AGENT_REMOTE_PORTS": "true",
    }
)


def connect():
    return psycopg.connect(APP_DSN)


def maintenance():
    conn = psycopg.connect(ADMIN_DSN)
    conn.execute("SET ROLE manager_message_maintenance")
    conn.commit()
    return conn


processing = PostgresManagerMessageProcessingRepository(
    connect, maintenance_conn_factory=maintenance
)
access = PostgresManagerConversationAccess(connect)
wakeups = PostgresManagerAgentWakeups(
    PostgresManagerMessageInputSource(processing, input_ttl_seconds=900),
    PostgresAgentRunFactory(
        connect, policy_provider=SimpleNamespace(), staged_admission=frozenset({"mgr01"})
    ),
    access_resolver=access,
)
bundles = {}


def client_for(record, ticket, bearer):
    headers = {"x-storeos-storage-ref": record.run_id}
    if ticket:
        headers["x-storeos-execution-grant"] = ticket
    else:
        headers["authorization"] = "Bearer " + (bearer or "")
    return get_sync_client(url="http://127.0.0.1:20288", headers=headers)


def bundle_for(tenant, actor):
    key = (tenant, actor)
    if key not in bundles:
        with connect() as conn, conn.transaction():
            GucTenantScope(tenant).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT role,store_id FROM tenant_memberships WHERE tenant_id=%s "
                    "AND user_id=%s AND status='active' ORDER BY role,store_id LIMIT 1",
                    (tenant, actor),
                )
                member = cur.fetchone()
                if member is None:
                    raise PermissionDenied("current member unavailable")
        bundles[key] = build_manager_execution(
            connect=connect,
            scope=GucTenantScope(tenant, actor, member["role"]),
            wakeups=wakeups,
            client_for=client_for,
            signing_key=KEY,
            clock=lambda: datetime.now(UTC),
            flags=flags,
            store_id=str(member["store_id"]) if member["role"] == "store_manager" else None,
        )
    return bundles[key]


def identity(token):
    value = jwt.decode(token, JWT_KEY, algorithms=["HS256"])
    return ProductIdentity(value["tenant_id"], value["sub"], value["role"])


registry = ExecutionRegistry(
    key=KEY,
    services=lambda tenant, actor: bundle_for(tenant, actor).service,
    identity=identity,
    service_token=lambda value: hmac.compare_digest(value, SERVICE),
    clock=lambda: datetime.now(UTC),
)
repo = SyntheticState(root / "grant-double.sqlite")
schemas = code_manifest()
ports = {}
provider_seen = []
mutated = set()


def mode(run_id):
    path = root / "modes.json"
    return json.loads(path.read_text("utf-8")).get(run_id, "normal") if path.exists() else "normal"


def after_provider(record):
    if mode(record.run_id) == "stop_after_model" and record.run_id not in mutated:
        mutated.add(record.run_id)
        bundle = bundle_for(record.tenant_id, record.actor_id)
        bundle.service.stop(bundle.owner.identity_for({"run_id": record.run_id}), record.run_id, "")


def bind(record):
    bundle = bundle_for(record.tenant_id, record.actor_id)
    ctx = bundle.owner.context(record, require_lease=False)
    if record.run_id not in ports:
        ports[record.run_id] = owned_ports(
            record,
            repo=repo,
            schemas=schemas,
            mode="normal",
            provider_seen=provider_seen,
            policy_seen=[],
            context=ctx,
            after_provider=after_provider,
        )
    return replace(
        ports[record.run_id],
        context=ctx,
        model_templates={
            "identity": build_agent_model_request(
                ctx,
                purpose="store_monitor",
                data_class="internal",
                prompt_ref="agent-prompt:claude",
            )
        },
    )


def observe(**data):
    with (root / "rpc-trace.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps({"at": datetime.now(UTC).isoformat(), **data}, default=str) + "\n")


runtime = RuntimePortService(
    executions=registry,
    bindings=bind,
    ledger_for=lambda record: PostgresCallLedger(
        connect, bundle_for(record.tenant_id, record.actor_id).owner.scope
    ),
    clock=lambda: datetime.now(UTC),
    observe=observe,
)
conversations = ManagerConversations(
    PostgresManagerConversationRepository(connect),
    access,
    cursor_codec=ConversationCursorCodec(b"p6b-synthetic-cursor-key-32-bytes"),
    retention_policy_ref="retention:synthetic-intake-test",
    retention_seconds=3600,
    processing_ready=lambda: True,
)
app = create_app(
    product_identity_resolver=identity,
    manager_conversations_service=conversations,
    manager_message_processing_ready=lambda: True,
    agent_execution_registry=registry,
    agent_runtime_service=runtime,
    agent_store_service=AgentStoreService(
        access,
        lambda who: PostgresTenantStore(
            connect, scope=GucTenantScope(who.tenant_id, who.actor_id, who.role)
        ),
    ),
)


def worker(tenant, actor):
    return build_agent_dispatch_worker(bindings=bundle_for(tenant, actor).dispatch(), flags=flags)
