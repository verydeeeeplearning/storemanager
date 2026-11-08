"""One current PostgreSQL directory for the API, Native authority and CLI dispatcher."""

from __future__ import annotations

import hmac
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast
from uuid import UUID

from langchain_core.messages import ToolMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph_sdk import get_sync_client
from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ModelGatewayPort
from src.infrastructure.agent_execution.authority import FrozenExecution
from src.infrastructure.agent_execution.dispatch import AgentWork
from src.infrastructure.agent_execution.manager_scope import ManagerExecutionScope
from src.infrastructure.agent_execution.port_service import RuntimePortService
from src.infrastructure.agent_execution.ports import RuntimePorts
from src.infrastructure.agent_execution.postgres_calls import PostgresCallLedger
from src.infrastructure.agent_execution.registry import ExecutionRegistry
from src.infrastructure.agent_execution.service_scope import ServiceExecutionScope, ServiceIdentity
from src.infrastructure.agents.dossier_model_authority import (
    DossierAuthorityModelGateway,
    PostgresDossierModelAuthority,
)
from src.infrastructure.agents.model_seam import build_agent_model_request
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.composition.agent_dispatch import DispatchBindings
from src.infrastructure.composition.automation_execution import build_automation_execution
from src.infrastructure.composition.dossier_execution import build_dossier_execution
from src.infrastructure.composition.manager_execution import build_manager_execution
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)


@dataclass(frozen=True)
class RemoteExecutionDependencies:
    connect: Any
    tenant_ids: Any
    client_for: Any
    signing_key: bytes
    service_secret: str
    identity: Any
    storage: Any
    manager_wakeups: Any = None
    ports_for: Any = None
    business_clock: Any = lambda: datetime.now(UTC)
    artifact_available: Any = None
    input_ttl_seconds: int = 3600


class TenantExecutionQueue:
    def __init__(self, runtime: RemoteExecutionRuntime, tenant_id: str):
        self.runtime, self.tenant_id = runtime, tenant_id

    def pending(self, limit: int) -> tuple[AgentWork, ...]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("invalid dispatch limit")
        with self.runtime.deps.connect() as conn, conn.transaction():
            GucTenantScope(self.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT EXISTS(SELECT 1 FROM graph_runs WHERE tenant_id=%s "
                    "AND status NOT IN "
                    "('completed','failed','timed_out','cancelled','budget_exhausted') "
                    "AND (capability='mgr01' OR runtime_identity->'authority_context'->>"
                    "'authority_kind'='automation')) OR EXISTS(SELECT 1 FROM deep_agent_jobs "
                    "WHERE tenant_id=%s AND (status='queued' OR execution_backend='langsmith')) "
                    "AS present",
                    (self.tenant_id, self.tenant_id),
                )
                if not cur.fetchone()["present"]:
                    return ()
                principal = resolve_platform_service_principal_from_cursor(cur, self.tenant_id)
                ServiceExecutionScope(
                    self.runtime.deps.connect, self.tenant_id, principal.principal_id
                ).apply(conn)
                cur.execute(
                    "SELECT * FROM (SELECT g.run_id,g.created_at,"
                    "COALESCE(g.runtime_identity->'authority_context'->>'acting_for_actor_id',"
                    "g.runtime_identity->>'actor_id') actor_id,"
                    "COALESCE(g.runtime_identity->'authority_context'->>'acting_for_role',"
                    "g.runtime_identity->>'actor_role') actor_role,e.last_polled_at "
                    "FROM graph_runs g LEFT JOIN agent_remote_executions e "
                    "ON e.tenant_id=g.tenant_id AND e.run_id=g.run_id "
                    "WHERE g.tenant_id=%s AND g.status NOT IN "
                    "('completed','failed','timed_out','cancelled','budget_exhausted') "
                    "AND ((g.capability='mgr01' AND g.runtime_identity->'authority_context'->>"
                    "'manager_stage'='agent') OR g.runtime_identity->'authority_context'->>"
                    "'authority_kind'='automation') AND (g.execution_backend='langsmith' "
                    "OR (g.status='created' AND g.lease_owner IS NULL AND NOT EXISTS "
                    "(SELECT 1 FROM deep_agent_jobs child WHERE child.tenant_id=g.tenant_id "
                    "AND child.parent_run_id=g.run_id))) "
                    "UNION ALL SELECT j.job_id,j.created_at,p.runtime_identity->>'actor_id',"
                    "p.runtime_identity->>'actor_role',e.last_polled_at FROM deep_agent_jobs j "
                    "JOIN graph_runs p ON p.tenant_id=j.tenant_id AND p.run_id=j.parent_run_id "
                    "LEFT JOIN agent_remote_executions e ON e.tenant_id=j.tenant_id "
                    "AND e.run_id=j.job_id LEFT JOIN grant_dossier_cases c "
                    "ON c.tenant_id=j.tenant_id AND c.deep_agent_job_id=j.job_id "
                    "WHERE j.tenant_id=%s AND ((j.execution_backend='local' AND j.status='queued') "
                    "OR (j.execution_backend='langsmith' AND (NOT "
                    "app.remote_execution_is_settled(j.tenant_id,j.job_id) "
                    "OR (j.status='completed' AND c.state='dossier_researching'))))) candidates "
                    "ORDER BY COALESCE(last_polled_at,created_at),run_id LIMIT %s",
                    (self.tenant_id, self.tenant_id, limit),
                )
                rows = cur.fetchall()
        return tuple(
            AgentWork(
                ServiceIdentity(self.tenant_id, row["actor_id"])
                if row["actor_role"] == "platform_service_account"
                else ProductIdentity(
                    self.tenant_id, row["actor_id"], cast(ProductRole, row["actor_role"])
                ),
                str(row["run_id"]),
            )
            for row in rows
        )

    def observed(self, item: AgentWork) -> None:
        try:
            bundle = self.runtime.binding(self.tenant_id, item.identity.actor_id, item.run_id)
        except PermissionDenied:
            return  # The work error was already counted; continue independent work.
        with self.runtime.deps.connect() as conn, conn.transaction():
            bundle.owner.scope.apply(conn)
            conn.execute(
                "UPDATE agent_remote_executions SET last_polled_at=clock_timestamp() "
                "WHERE tenant_id=%s AND run_id=%s",
                (self.tenant_id, item.run_id),
            )


@dataclass
class RemoteExecutionRuntime:
    deps: RemoteExecutionDependencies
    flags: Plan40FeatureFlags
    _bindings: dict[Any, Any] = field(default_factory=dict)

    def describe(self, tenant: str, actor: str, run_id: str) -> tuple[str, Any]:
        for value in (tenant, actor, run_id):
            UUID(value)
        with self.deps.connect() as conn, conn.transaction():
            GucTenantScope(tenant).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT g.* FROM graph_runs g JOIN deep_agent_jobs j ON "
                    "j.tenant_id=g.tenant_id AND j.parent_run_id=g.run_id WHERE "
                    "j.tenant_id=%s AND j.job_id=%s",
                    (tenant, run_id),
                )
                job_parent = cur.fetchone()
                cur.execute(
                    "SELECT * FROM graph_runs WHERE tenant_id=%s AND run_id=%s", (tenant, run_id)
                )
                graph = cur.fetchone()
                if job_parent is not None and graph is not None:
                    raise PermissionDenied("execution reference is ambiguous")
                row = job_parent if job_parent is not None else graph
                if row is None:
                    raise PermissionDenied("execution source unavailable")
                identity = row["runtime_identity"]
                authority = identity.get("authority_context", {})
                owner = (
                    authority.get("acting_for_actor_id")
                    if row["capability"] == "mgr01"
                    else identity["actor_id"]
                )
                if owner != actor:
                    raise PermissionDenied("execution belongs to another actor")
                store = str(row["store_id"]) if row["store_id"] else None
                scope: Any
                if (
                    identity["auth_type"] == "platform_service_account"
                    and row["capability"] != "mgr01"
                ):
                    scope = ServiceExecutionScope(self.deps.connect, tenant, actor)
                else:
                    cur.execute(
                        "SELECT role FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
                        "AND status='active' AND (store_id=%s OR store_id IS NULL) "
                        "AND role IN ('owner','hq_admin','store_manager') ORDER BY "
                        "CASE role WHEN 'owner' THEN 0 WHEN 'hq_admin' THEN 1 ELSE 2 END LIMIT 1",
                        (tenant, actor, store),
                    )
                    member = cur.fetchone()
                    if member is None:
                        raise PermissionDenied("current execution membership unavailable")
                    scope = ManagerExecutionScope(
                        self.deps.connect,
                        tenant,
                        actor,
                        member["role"],
                        store if member["role"] == "store_manager" else None,
                    )
                scope.apply(conn)
                if self.deps.artifact_available is not None:
                    from src.infrastructure.kernel.run_state_store import _to_state

                    state = _to_state(row)
                    if not self.deps.artifact_available(state.capability, state.identity):
                        raise PermissionDenied("frozen executable is absent from this deployment")
                kind = (
                    "dossier"
                    if job_parent is not None
                    else "manager"
                    if row["capability"] == "mgr01"
                    else "automation"
                )
                return kind, scope

    def binding(self, tenant: str, actor: str, run_id: str) -> Any:
        kind, scope = self.describe(tenant, actor, run_id)
        key = (tenant, actor, scope.actor_role, scope.store_id, kind)
        if key not in self._bindings:
            common = dict(
                connect=self.deps.connect,
                scope=scope,
                client_for=self.deps.client_for,
                signing_key=self.deps.signing_key,
                flags=self.flags,
            )
            bundle: Any
            if kind == "manager":
                if self.deps.manager_wakeups is None:
                    raise PermissionDenied("canonical manager input owner unavailable")
                bundle = build_manager_execution(**common, wakeups=self.deps.manager_wakeups)
            elif kind == "dossier":
                bundle = build_dossier_execution(
                    **common, storage=self.deps.storage, clock=self.deps.business_clock
                )
            else:
                if not isinstance(scope, ServiceExecutionScope):
                    raise PermissionDenied("scheduled source is not platform owned")
                bundle = build_automation_execution(
                    **common, input_ttl_seconds=self.deps.input_ttl_seconds
                )
            if bundle is None:
                raise PermissionDenied("remote execution is disabled")
            self._bindings[key] = bundle
        return self._bindings[key]

    def service_for(self, tenant: str, actor: str, run_id: str) -> Any:
        return self.binding(tenant, actor, run_id).service

    def for_work(self, item: AgentWork) -> Any:
        bundle = self.binding(item.identity.tenant_id, item.identity.actor_id, item.run_id)
        return bundle.service, bundle.owner

    def dispatch(self) -> DispatchBindings:
        return DispatchBindings(
            queues=lambda: tuple(
                TenantExecutionQueue(self, tenant) for tenant in self.deps.tenant_ids()
            ),
            for_work=self.for_work,
        )

    def registry(self) -> ExecutionRegistry:
        def require_reference(*_args: Any) -> Any:
            raise PermissionDenied("a canonical execution reference is required")

        return ExecutionRegistry(
            key=self.deps.signing_key,
            services=require_reference,
            resolve_service=self.service_for,
            identity=self.deps.identity,
            service_token=lambda value: hmac.compare_digest(value, self.deps.service_secret),
            clock=lambda: datetime.now(UTC),
        )

    def ports(self, record: FrozenExecution) -> RuntimePorts:
        if self.deps.ports_for is None:
            raise PermissionDenied("runtime model/tool ports are not configured")
        owner = self.binding(record.tenant_id, record.actor_id, record.run_id).owner
        return self.deps.ports_for(record, owner)

    def port_service(self, registry: ExecutionRegistry) -> RuntimePortService | None:
        if not self.flags.enabled("AGENT_REMOTE_PORTS"):
            return None
        return RuntimePortService(
            executions=registry,
            bindings=self.ports,
            ledger_for=lambda record: PostgresCallLedger(
                self.deps.connect,
                self.binding(record.tenant_id, record.actor_id, record.run_id).owner.scope,
            ),
            clock=lambda: datetime.now(UTC),
            store_for=self.store_for,
            metadata_for=self.metadata_for,
            heartbeat_for=self.heartbeat,
            notify_for=self.notify_signal,
        )

    def store_for(self, record: FrozenExecution) -> Any:
        if not self.flags.enabled("AGENT_REMOTE_STORE"):
            raise PermissionDenied("remote store is disabled")
        from src.infrastructure.agents.store_seam import PostgresTenantStore

        owner = self.binding(record.tenant_id, record.actor_id, record.run_id).owner
        owner.context(record)
        return PostgresTenantStore(self.deps.connect, scope=owner.scope)

    def metadata_for(self, record: FrozenExecution) -> dict[str, Any]:
        owner = self.binding(record.tenant_id, record.actor_id, record.run_id).owner
        if record.graph == "dossier":
            return {"dossier_job": owner.job(record)}
        from src.infrastructure.composition.parts import run_source_health_check

        freshness = {"stale_sources": list(run_source_health_check(conn_factory=self.deps.connect))}
        if record.graph == "manager":
            from src.domain.value_objects.identifiers import StoreId
            from src.infrastructure.persistence.manager_agent_profile import (
                PostgresManagerAgentProfile,
            )

            ctx = owner.context(record, require_lease=False)
            access = owner.wakeups.resolve_access(ctx)
            return {
                **freshness,
                "store_profile": PostgresManagerAgentProfile(self.deps.connect, access=access).load(
                    StoreId(record.store_id)
                ),
            }
        return freshness

    def heartbeat(self, record: FrozenExecution) -> None:
        owner = self.binding(record.tenant_id, record.actor_id, record.run_id).owner
        if record.graph == "manager":
            owner.prepare(owner.identity_for({"run_id": record.run_id}), record.run_id)
        else:
            owner.heartbeat(record)

    def notify_signal(self, record: FrozenExecution, payload: dict[str, Any]) -> Any:
        from pydantic import TypeAdapter

        from src.domain.agents.entities.disposition import Disposition
        from src.domain.agents.entities.judgment import JudgmentCandidate
        from src.domain.agents.entities.ledger import LedgerEntry
        from src.domain.agents.value_objects.enums import DispositionReason, Verdict
        from src.domain.agents.value_objects.ids import CaseId, StoreId
        from src.infrastructure.agents.persistence.ledger_repo import read_entries, serialize
        from src.infrastructure.composition.parts import build_agent_notifier

        owner = self.binding(record.tenant_id, record.actor_id, record.run_id).owner
        ctx = owner.context(record)
        candidate = TypeAdapter(JudgmentCandidate).validate_python(payload["candidate"])
        store_id, case_id = StoreId(record.store_id), CaseId(str(payload["case_id"]))
        expected = serialize(
            LedgerEntry(
                store_id,
                case_id,
                candidate,
                Disposition(Verdict.PASS, DispositionReason.PASSED),
                datetime.now(UTC),
            )
        )["candidate"]
        if not any(
            row.get("case_id") == case_id.value
            and row.get("candidate") == expected
            and row.get("disposition", {}).get("verdict") == Verdict.PASS.value
            for row in read_entries(self.store_for(record), store_id)
        ):
            raise PermissionDenied("signal delivery requires its actual passed ledger disposition")
        return build_agent_notifier(ctx=ctx, scope=owner.scope, app_factory=self.deps.connect).send(
            store_id, case_id, candidate
        )


def _environment_dependencies(
    env: Any, flags: Any, *, purpose: Literal["api", "dispatcher"]
) -> RemoteExecutionDependencies:
    # Reject misplaced privileges before constructing connection pools or ports.
    admin_dsn = env.get("STOREOS_SERVICE_DSN")
    if purpose == "api":
        if admin_dsn or flags.enabled("AGENT_REMOTE_DISPATCH"):
            raise RuntimeError(
                "public API must not receive the tenant enumeration service DSN or dispatch role"
            )
    elif not admin_dsn:
        raise RuntimeError("dispatcher requires its tenant enumeration service DSN")
    required = (
        "STOREOS_AGENT_EXECUTION_SIGNING_KEY",
        "STOREOS_AGENT_INTERNAL_TOKEN",
        "AGENT_SERVER_URL",
    )
    if not (env.get("DATABASE_URL") or env.get("STOREOS_APP_DSN")) or any(
        not env.get(name) for name in required
    ):
        raise RuntimeError(
            "remote execution requires app DSN, signing key, internal service token "
            "and Agent Server URL"
        )
    if len(env[required[0]].encode()) < 32 or len(env[required[1]]) < 32:
        raise RuntimeError("remote execution requires keys of at least 32 bytes")
    from src.infrastructure.composition import config, parts, runtime
    from src.infrastructure.composition.manager_agent import build_manager_agent_services

    connect = config._conn_factory(env.get("DATABASE_URL") or env["STOREOS_APP_DSN"])
    admin = config._conn_factory(admin_dsn) if purpose == "dispatcher" else None

    def tenant_ids() -> Sequence[str]:
        return () if admin is None else config._list_tenant_ids(admin)

    artifacts = parts.build_runtime_artifact_resolver()
    if artifacts is None:
        raise RuntimeError("remote execution requires its real runtime artifact manifest")
    storage = parts.build_storage_adapter() or parts.build_local_file_storage()
    if storage is None:
        raise RuntimeError("remote execution requires durable dossier Storage")
    identity = parts.build_product_identity_resolver()
    if identity is None:
        raise RuntimeError("remote execution requires its verified product identity resolver")
    services = build_manager_agent_services(connect, artifacts=artifacts)

    def client_for(record: FrozenExecution, ticket: Any, bearer: Any) -> Any:
        headers = {"x-storeos-storage-ref": record.run_id}
        headers.update(
            {"x-storeos-execution-grant": ticket}
            if ticket
            else {"authorization": "Bearer " + (bearer or "")}
        )
        return get_sync_client(url=env["AGENT_SERVER_URL"], api_key=None, headers=headers)

    ports_for = None
    if flags.enabled("AGENT_REMOTE_PORTS") and purpose == "api":
        gateway = runtime.build_runtime_model_gateway(connect)
        tools_for = runtime.build_agent_kernel_tools(connect)
        manifest_path = env.get("STOREOS_AGENT_MODEL_SCHEMAS_FILE", "")
        if not manifest_path:
            raise RuntimeError("remote execution requires its reviewed model tool-schema manifest")
        manifest = json.loads(Path(manifest_path).read_text("utf-8"))

        def ports_for(record: FrozenExecution, owner: Any) -> RuntimePorts:
            ctx = owner.context(record, require_lease=False)
            if (
                manifest.get("executable_digest") != ctx.identity.executable_digest
                or manifest.get("tool_registry_version") != ctx.identity.tool_registry_version
            ):
                raise PermissionDenied("model schema manifest differs from the frozen executable")
            tools, middleware = tools_for(ctx, owner.scope)
            schemas = {tool.name: convert_to_openai_tool(tool) for tool in tools}
            bound_gateway = gateway
            if record.graph == "dossier":
                job = owner.job(record)
                schemas = {}
                bound_gateway = DossierAuthorityModelGateway(
                    gateway,
                    lambda request: PostgresDossierModelAuthority(connect)(
                        job, owner.scope, request
                    ),
                )

            def invoke(name: str, args: Any, call_id: str) -> ToolMessage:
                if middleware is None:
                    raise PermissionDenied("no business tool is available")
                result = middleware.invoke_call(
                    {"name": name, "args": args, "id": call_id}, record_result=True
                )
                if result is None:
                    raise PermissionDenied("business tool is not registered")
                return result

            templates = {
                route: build_agent_model_request(
                    ctx,
                    purpose="store_monitor",
                    data_class="internal",
                    prompt_ref="agent-prompt:" + str(ctx.identity.model_name),
                    model_route=route,
                )
                for route in ("identity", "review")
            }
            return RuntimePorts(
                ctx,
                cast(ModelGatewayPort, bound_gateway),
                templates,
                tuple(manifest["schemas"]),
                schemas,
                invoke,
            )

    return RemoteExecutionDependencies(
        connect=connect,
        tenant_ids=tenant_ids,
        client_for=client_for,
        signing_key=env[required[0]].encode(),
        service_secret=env[required[1]],
        identity=identity,
        storage=storage,
        manager_wakeups=None if services is None else services.wakeups,
        ports_for=ports_for,
        artifact_available=artifacts.identity_available,
        input_ttl_seconds=int(env.get("AGENT_REMOTE_INPUT_TTL_SECONDS", "3600")),
    )


def build_remote_execution_runtime(
    *,
    flags: Plan40FeatureFlags | None = None,
    env: Any = None,
    dependencies: RemoteExecutionDependencies | None = None,
    purpose: Literal["api", "dispatcher"] = "api",
) -> RemoteExecutionRuntime | None:
    selected_env = os.environ if env is None else env
    selected = flags or Plan40FeatureFlags.from_env(selected_env)
    if not selected.enabled("AGENT_REMOTE_EXECUTION"):
        if selected.enabled("AGENT_REMOTE_DISPATCH") or selected.enabled("AGENT_REMOTE_PORTS"):
            raise RuntimeError(
                "remote execution requires its execution flag before ports or dispatch"
            )
        return None
    if selected.enabled("AGENT_REMOTE_DISPATCH") and not selected.enabled("AGENT_REMOTE_PORTS"):
        raise RuntimeError("remote execution requires its Seoul ports before dispatch")
    deps = dependencies or _environment_dependencies(selected_env, selected, purpose=purpose)
    return RemoteExecutionRuntime(deps, selected)
