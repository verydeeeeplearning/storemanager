"""PLAN_70의 메시지·초안·기억을 같은 실제 실행 권위에 결속합니다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, cast

from src.domain.errors import InvalidValue
from src.infrastructure.app_env import env_int, env_text
from src.infrastructure.composition import config, parts


@dataclass(frozen=True, slots=True)
class ManagerAgentServices:
    processing: Any
    sources: Any
    registry: Any
    policies: Any
    access: Any
    wakeups: Any
    messages: Any
    memory: Any
    intents: Any


def build_manager_agent_services(
    app_factory: Callable[[], Any], *, artifacts: Any, mcp_runtime: Any = None
) -> ManagerAgentServices | None:
    """API와 tick이 같은 저장 계약을 조립합니다. 모델이나 run을 실행하지 않습니다."""
    if not parts.manager_message_worker_configured() or artifacts is None:
        return None
    from src.application.use_cases.autonomous_manager_intents import AutonomousManagerIntents
    from src.infrastructure.composition.runtime import build_runtime_policy_provider
    from src.infrastructure.persistence.autonomous_manager_intents import (
        PostgresAutonomousManagerIntents,
    )
    from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
    from src.infrastructure.persistence.manager_agent_message_processing import (
        PostgresManagerAgentMessageProcessingRepository,
    )
    from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
    from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
    from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
    from src.infrastructure.persistence.manager_message_input import (
        PostgresManagerMessageInputSource,
    )
    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    processing = PostgresManagerAgentMessageProcessingRepository(
        app_factory, maintenance_conn_factory=parts.manager_maintenance_connector()
    )
    inputs = parts.build_manager_message_input_source(processing=processing)
    sources = parts.build_manager_work_sources(conn_factory=app_factory)
    memory = parts.build_manager_memory_service(app_factory)
    if inputs is None or sources is None or memory is None:
        raise InvalidValue("native manager requires its actual input, sources and memory storage")
    registry = parts.build_runtime_tool_registry(mcp_runtime, manager_sources=sources)
    policies = build_runtime_policy_provider(app_factory, registry=registry)
    runs = PostgresAgentRunFactory(
        app_factory,
        policy_provider=policies,
        artifact_resolver=artifacts,
        staged_admission=parts.manager_staged_admission(),
    )
    access = PostgresManagerConversationAccess(app_factory)
    wakeups = PostgresManagerAgentWakeups(
        cast(PostgresManagerMessageInputSource, inputs), runs, access_resolver=access
    )
    messages = PostgresManagerAgentMessages(wakeups)
    retention_ref = env_text("MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF", "")
    if not retention_ref or not env_text("MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", ""):
        raise InvalidValue("native manager acceptance requires its explicit operational retention")
    retention_seconds = env_int(
        "MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", 0, minimum=1, maximum=31_536_000
    )
    repository = PostgresAutonomousManagerIntents(
        wakeups,
        sources=sources,
        cases=PostgresManagerCaseRepository(app_factory),
        current_policy=lambda cursor, context: policies.snapshot_from_cursor(
            cursor, context.identity, capability="mgr01"
        ),
        retention_policy_ref=retention_ref,
        retention_seconds=retention_seconds,
    )
    intents = AutonomousManagerIntents(
        repository,
        access,
        run_access=wakeups.resolve_access,
        assert_current=wakeups.assert_current,
    )
    return ManagerAgentServices(
        processing, sources, registry, policies, access, wakeups, messages, memory, intents
    )


def build_manager_agent_message_runtime(  # noqa: PLR0913
    app_factory: Callable[[], Any],
    *,
    artifacts: Any,
    mcp_runtime: Any,
    gateway: Any,
    worker_id: str,
    tracer: Any,
) -> Any | None:
    services = build_manager_agent_services(
        app_factory, artifacts=artifacts, mcp_runtime=mcp_runtime
    )
    if services is None:
        return None
    if gateway is None or tracer is None:
        raise InvalidValue("native manager requires the tick's actual gateway and tracer")
    from src.application.run_context import RunContextResolver
    from src.application.use_cases.process_manager_agent_message import ProcessManagerAgentMessage
    from src.application.use_cases.run_manager_agent_messages import RunManagerAgentMessages
    from src.infrastructure.composition.runtime import ManagerMessageRuntime, _heartbeat_recorder
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore

    resolver = RunContextResolver(
        run_store=PostgresRunStateStore(app_factory),
        staged_admission=parts.manager_staged_admission(),
    )
    worker = ProcessManagerAgentMessage(
        services.processing,
        services.wakeups,
        services.messages,
        lease_seconds=config._bounded_int_env(
            "MANAGER_MESSAGE_LEASE_SECONDS", 120, minimum=1, maximum=300
        ),
        max_attempts=config._bounded_int_env(
            "MANAGER_MESSAGE_MAX_ATTEMPTS", 3, minimum=1, maximum=20
        ),
    )
    import uuid

    message_pass = RunManagerAgentMessages(
        services.processing,
        services.access,
        worker,
        owner=f"{worker_id}:{uuid.uuid4().hex[:12]}",
        salt_version=env_text("RUNTIME_CANARY_SALT_VERSION", ""),
        limit=config._bounded_int_env("MANAGER_MESSAGES_PER_TENANT", 5, minimum=1, maximum=100),
    )

    def agent_for(_context: Any, claimed: Any, scope: Any) -> Any:
        return _drive_manager_agent(
            services,
            app_factory,
            claimed=claimed,
            scope=scope,
            resolver=resolver,
            gateway=gateway,
            tracer=tracer,
        )

    return ManagerMessageRuntime(
        staged_admission=parts.manager_staged_admission(),
        intake_for=None,
        plan_for=None,
        run_pass=message_pass.run,
        record_heartbeat=_heartbeat_recorder(),
        agent_for=agent_for,
    )


def _drive_manager_agent(  # noqa: PLR0913
    services: ManagerAgentServices,
    app_factory: Callable[[], Any],
    *,
    claimed: Any,
    scope: Any,
    resolver: Any,
    gateway: Any,
    tracer: Any,
) -> Any:
    from src.domain.value_objects.identifiers import StoreId as DomainStoreId
    from src.infrastructure.agents.apps import DEFAULT_MAX_MODEL_CALLS
    from src.infrastructure.agents.manager_agent import build_manager_agent
    from src.infrastructure.agents.manager_memory_store import ProtectedManagerMemoryStore
    from src.infrastructure.agents.manager_runner import ManagerAgentGraphRunner
    from src.infrastructure.agents.middleware.manager_reference_context import (
        ManagerReferenceContextMiddleware,
    )
    from src.infrastructure.agents.middleware.manager_tool_policy import (
        ManagerServiceToolMiddleware,
    )
    from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
    from src.infrastructure.agents.middleware.runaway_brake import RunawayBrakeMiddleware
    from src.infrastructure.agents.model_seam import GatewayBoundModelFactory
    from src.infrastructure.agents.store_seam import PostgresTenantStore
    from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool
    from src.infrastructure.agents.tools.manager_memory import build_manager_memory_tools
    from src.infrastructure.agents.tools.manager_propose_intents import (
        build_manager_propose_intents_tool,
    )
    from src.infrastructure.agents.tools.manager_reads import build_manager_read_tools
    from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
    from src.infrastructure.observability.tracing_gateway import TracingModelGateway
    from src.infrastructure.persistence.manager_agent_profile import PostgresManagerAgentProfile
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
    from src.infrastructure.runtime.manager_request_window import manager_request_deadline

    resources: list[Any] = []

    def graph_factory(context: Any, assert_runnable: Callable[[], None]) -> Any:
        assert_runnable()
        access = services.wakeups.resolve_access(context)
        checkpointer = build_graph_checkpointer(
            config.state_db_dsn(), require_durable=True, tenant_id=context.identity.tenant_id
        )
        resources.append(checkpointer)
        tool_policy = StaticToolPolicyGateway(
            registry=services.registry,
            quota=PostgresToolQuotaEnforcer(app_factory),
            audit_sink=RepositoryToolAuditSink(PostgresStateRepository(app_factory)),
            receipt_key=parts._tool_receipt_key(),
        )
        read_tools = list(
            build_manager_read_tools(
                ctx=context,
                access=access,
                sources=services.sources,
                gateway=tool_policy,
                scope=scope,
                assert_runnable=assert_runnable,
            )
        )
        service_tools = [
            build_manager_answer_tool(services.messages, context=context),
            build_manager_propose_intents_tool(services.intents, context=context),
        ]
        memory_loader: Callable[[], str] | None = None
        if access.role in {"owner", "hq_admin"}:
            service_tools.extend(
                build_manager_memory_tools(
                    services.memory,
                    access=access,
                    store_id=context.identity.store_id,
                    run_id=context.identity.run_id,
                )
            )

            def load_memory() -> str:
                return str(services.memory.context(access, store_id=context.identity.store_id))

            memory_loader = load_memory
        read_tools = [tool for tool in read_tools if tool.name in context.policy.allowed_tools]
        service_tools = [
            tool for tool in service_tools if tool.name in context.policy.allowed_tools
        ]
        if not {"manager_answer", "manager_propose_intents"} <= {
            tool.name for tool in service_tools
        }:
            raise InvalidValue("native manager policy does not admit its answer and proposal tools")
        store = ProtectedManagerMemoryStore(PostgresTenantStore(app_factory, scope=scope))
        container = parts._default_agent_container(
            store=store,
            notifier=parts.build_agent_notifier(ctx=context, scope=scope, app_factory=app_factory),
            grounding=parts.build_agent_grounding(ctx=context, gateway=gateway),
            stale_sources=lambda: parts.run_source_health_check(conn_factory=app_factory),
            kernel_tools=(),
            kernel_middleware=None,
            run_guard=RunAuthorityMiddleware(assert_runnable=assert_runnable),
            runaway_brake=RunawayBrakeMiddleware.from_control(context.control),
        )
        container = replace(container, retrieval_tools=read_tools)
        model = GatewayBoundModelFactory(
            ctx=context,
            gateway=TracingModelGateway(
                inner=gateway, tracer=tracer, context_for=lambda _request: context
            ),
            purpose="manager_intake",
            data_class="confidential",
            data_classification_row_id="DCM-009",
            trace_policy="metrics_only",
            legal_basis="contract",
            allowed_provider_transfer=False,
        )(context.identity.model_name or "")
        return build_manager_agent(
            container,
            model=model,
            tools=service_tools,
            profile_loader=lambda store_id: PostgresManagerAgentProfile(
                app_factory, access=access
            ).load(DomainStoreId(store_id.value)),
            checkpointer=checkpointer,
            max_model_calls=min(DEFAULT_MAX_MODEL_CALLS, context.control.max_turns),
            subagent_tools={
                "margin-research": [
                    tool for tool in read_tools if tool.name == "manager_margin_evidence"
                ],
                "grant-research": [
                    tool for tool in read_tools if tool.name == "manager_grant_context"
                ],
            },
            extra_middleware=[
                ManagerServiceToolMiddleware(ctx=context, gateway=tool_policy),
                ManagerReferenceContextMiddleware(
                    prepared_at=datetime.fromisoformat(
                        context.identity.authority_context["manager_input_prepared_at"]
                    ),
                    assert_runnable=assert_runnable,
                    memory_loader=memory_loader,
                ),
            ],
            assert_runnable=assert_runnable,
        )

    outer_timing = parts._outer_run_timing_from_env()
    runner = ManagerAgentGraphRunner(
        graph_factory=graph_factory,
        resolve_context=lambda current, current_scope: resolver.resolve(
            current.run_id,
            current_scope,
            lease_owner=current.lease_owner,
            run_version=current.run_version,
        ),
        runtime_context_for=parts._agent_context,
        wakeups=services.wakeups,
        messages=services.messages,
        deadline_monotonic=manager_request_deadline,
        safety_margin_seconds=outer_timing.safety_margin_seconds,
        minimum_call_window_seconds=outer_timing.run_window_seconds / outer_timing.inner_max_turns,
    )
    try:
        return runner(claimed, scope)
    finally:
        for resource in resources:
            connection = getattr(resource, "conn", None)
            if connection is not None:
                connection.close()
