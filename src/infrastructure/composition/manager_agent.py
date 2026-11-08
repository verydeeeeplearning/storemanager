"""PLAN_70의 메시지·초안·기억을 같은 실제 실행 권위에 결속합니다."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, cast

from src.domain.errors import InvalidValue
from src.domain.services.loop_limits import (
    LOOP_GUARD_TERMINATION,
    WorkKind,
    loop_guard_reason,
    run_limits,
)
from src.infrastructure.app_env import env_int, env_text
from src.infrastructure.composition import config, parts

_log = logging.getLogger(__name__)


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
    operational_sources: Any = None
    followups: Any = None
    case_wakeups: Any = None
    case_claims: Any = None
    due_attention: Any = None
    source_inbox: Any = None
    output: Any = None
    attestations: Any = None
    action_choices: Any = None
    native_responsibilities: Any = None
    native_rounds: Any = None
    native_round_claims: Any = None
    staff_contacts: Any = None
    morning_days: Any = None
    operating_instructions: Any = None
    current_delegations: Any = None
    derived_tasks: Any = None
    goal_criteria: Any = None
    goal_plan: Any = None
    inventory: Any = None
    message_task_commands: Any = None
    workflow_commands: Any = None


def build_manager_agent_services(
    app_factory: Callable[[], Any],
    *,
    artifacts: Any,
    mcp_runtime: Any = None,
    budget_limits: Mapping[str, int] | None = None,
) -> ManagerAgentServices | None:
    """API와 tick이 같은 저장 계약을 조립합니다. 모델이나 run을 실행하지 않습니다."""
    if not parts.manager_message_worker_configured() or artifacts is None:
        return None
    from src.application.use_cases.autonomous_manager_intents import AutonomousManagerIntents
    from src.application.use_cases.manager_agent_action_choices import ManagerAgentActionChoices
    from src.application.use_cases.operating_instructions import OperatingInstructions
    from src.infrastructure.composition.runtime import build_runtime_policy_provider
    from src.infrastructure.persistence.autonomous_manager_intents import (
        PostgresAutonomousManagerIntents,
    )
    from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
    from src.infrastructure.persistence.delegation_policy_repository import (
        PostgresDelegationPolicyRepository,
    )
    from src.infrastructure.persistence.manager_agent_message_processing import (
        PostgresManagerAgentMessageProcessingRepository,
    )
    from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
    from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
    from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
    from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks
    from src.infrastructure.persistence.manager_goal_criteria import PostgresManagerGoalCriteria
    from src.infrastructure.persistence.manager_goal_plan import PostgresManagerGoalPlan
    from src.infrastructure.persistence.manager_inventory import PostgresManagerInventory
    from src.infrastructure.persistence.manager_message_input import (
        PostgresManagerMessageInputSource,
    )
    from src.infrastructure.persistence.manager_message_task_commands import (
        PostgresManagerMessageTaskCommands,
    )
    from src.infrastructure.persistence.operating_instructions import (
        PostgresCurrentDelegations,
        PostgresOperatingInstructions,
    )
    from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation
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
    policies = build_runtime_policy_provider(
        app_factory,
        registry=registry,
        **({"budget_limits": budget_limits} if budget_limits is not None else {}),
    )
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
    from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP
    from src.infrastructure.persistence.manager_agent_action_choices import (
        PostgresManagerAgentActionChoices,
    )
    from src.infrastructure.persistence.manager_agent_attestations import (
        PostgresManagerAgentAttestations,
    )
    from src.infrastructure.persistence.manager_agent_case_wakeups import (
        PostgresManagerAgentCaseWakeups,
    )
    from src.infrastructure.persistence.manager_agent_due_attention import (
        PostgresManagerAgentDueAttention,
    )
    from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
    from src.infrastructure.persistence.manager_agent_operational_output import (
        PostgresManagerAgentOperationalOutput,
    )
    from src.infrastructure.persistence.manager_agent_operational_sources import (
        PostgresManagerAgentOperationalSources,
    )
    from src.infrastructure.persistence.manager_source_receipts import PostgresSourceReceiptInbox
    from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
    from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

    cases = PostgresManagerCaseRepository(app_factory)
    operational_sources = PostgresManagerAgentOperationalSources(
        app_factory, access_resolver=access
    )
    attestations = PostgresManagerAgentAttestations(app_factory)
    ledger = PostgresWakeupLedger(app_factory)
    followups = PostgresManagerAgentFollowups(
        app_factory,
        operational_sources=operational_sources,
        cases=cases,
        ledger=ledger,
        work_sources=sources,
        retention_policy_ref=retention_ref,
        retention_seconds=retention_seconds,
        attestations=attestations,
    )
    case_wakeups = PostgresManagerAgentCaseWakeups(operational_sources, runs)
    case_claims = PostgresManagerWakeupClaims(app_factory, purpose=CASE_AGENT_FOLLOWUP)
    due_attention = PostgresManagerAgentDueAttention(
        case_wakeups,
        canonical_handover=followups.handover_due_in_transaction,
    )
    source_inbox = PostgresSourceReceiptInbox(app_factory)
    output = PostgresManagerAgentOperationalOutput(app_factory, sources=operational_sources)
    action_choices = ManagerAgentActionChoices(
        PostgresManagerAgentActionChoices(app_factory, followups=followups)
    )
    native_responsibilities = native_rounds = native_round_claims = None
    if native_rounds_enabled():
        from src.domain.entities.wakeup_commitment import RESPONSIBILITY_ROUND
        from src.infrastructure.persistence.manager_native_responsibilities import (
            PostgresManagerNativeResponsibilities,
        )
        from src.infrastructure.persistence.manager_native_rounds import PostgresManagerNativeRounds

        native_responsibilities = PostgresManagerNativeResponsibilities(
            app_factory, operational_sources=operational_sources, ledger=ledger
        )
        native_rounds = PostgresManagerNativeRounds(operational_sources, runs, ledger=ledger)
        native_round_claims = PostgresManagerWakeupClaims(app_factory, purpose=RESPONSIBILITY_ROUND)

    morning_days = None
    if morning_check_enabled():
        from src.infrastructure.persistence.manager_morning_days import PostgresManagerMorningDays

        # The feature flag only provides the feature. Each store opens only when its owner turned
        # it on with a time and a monthly limit of their own (no operator default exists).
        morning_days = PostgresManagerMorningDays(
            operational_sources,
            runs,
            retention_policy_ref=retention_ref,
            retention_seconds=retention_seconds,
        )

    # No flag: nothing opens until the owner delegates that kind of work, and withdrawing the
    # delegation stops it. The service only exists for operational runs (see the tool wiring).
    derived_tasks = PostgresManagerDerivedTasks(
        operational_sources,
        runs,
        retention_policy_ref=retention_ref,
        retention_seconds=retention_seconds,
        salt_version=env_text("RUNTIME_CANARY_SALT_VERSION", ""),
        delegation=PostgresStandingDelegation(),
    )
    # 목표 성공 기준과 계획(PLAN71 R2). 도구가 보이는지는 run의 종류와 점주 역할이 정한다.
    goal_criteria = PostgresManagerGoalCriteria(wakeups, operational_sources)
    goal_plan = PostgresManagerGoalPlan(derived_tasks)

    def activate_accepted(cur: Any, snapshot_id: str, owner_access: Any) -> None:
        # One acceptance transaction: a CHECK registers its time, a responsibility its parent.
        followups.activate_accepted_check_in_transaction(
            cur, snapshot_id=snapshot_id, access=owner_access
        )
        if native_responsibilities is not None:
            native_responsibilities.adopt_in_transaction(
                cur, snapshot_id=snapshot_id, access=owner_access
            )

    from src.infrastructure.api.schedules import PostgresScheduleService

    staff_contacts = parts.build_manager_staff_contacts(
        conn_factory=app_factory, schedules=PostgresScheduleService(app_factory)
    )
    repository = PostgresAutonomousManagerIntents(
        wakeups,
        sources=sources,
        cases=cases,
        current_policy=lambda cursor, context: policies.snapshot_from_cursor(
            cursor, context.identity, capability="mgr01"
        ),
        retention_policy_ref=retention_ref,
        retention_seconds=retention_seconds,
        accepted_check_activation=activate_accepted,
        standing_delegation=PostgresStandingDelegation(),
    )
    intents = AutonomousManagerIntents(
        repository,
        access,
        run_access=wakeups.resolve_access,
        assert_current=wakeups.assert_current,
    )
    return ManagerAgentServices(
        processing,
        sources,
        registry,
        policies,
        access,
        wakeups,
        messages,
        memory,
        intents,
        operational_sources,
        followups,
        case_wakeups,
        case_claims,
        due_attention,
        source_inbox,
        output,
        attestations,
        action_choices,
        native_responsibilities,
        native_rounds,
        native_round_claims,
        staff_contacts,
        morning_days,
        OperatingInstructions(
            PostgresOperatingInstructions(wakeups),
            run_access=wakeups.resolve_access,
            assert_current=wakeups.assert_current,
        ),
        PostgresCurrentDelegations(PostgresDelegationPolicyRepository(app_factory)),
        derived_tasks=derived_tasks,
        goal_criteria=goal_criteria,
        goal_plan=goal_plan,
        inventory=PostgresManagerInventory(derived_tasks),
        message_task_commands=PostgresManagerMessageTaskCommands(wakeups),
        workflow_commands=_workflow_commands(wakeups, app_factory),
    )


def _workflow_commands(wakeups: Any, app_factory: Any) -> Any:
    from src.infrastructure.composition import decision_routing
    from src.infrastructure.persistence.manager_workflow_commands import (
        PostgresManagerWorkflowCommands,
    )
    from src.infrastructure.persistence.store_workflow_trials import PostgresStoreWorkflowTrials
    from src.infrastructure.persistence.store_workflow_worker import PostgresWorkflowWorkerHealth
    from src.infrastructure.runtime.store_workflow_engine import PostgresStoreWorkflowEngine

    return PostgresManagerWorkflowCommands(
        wakeups,
        PostgresStoreWorkflowEngine(app_factory, decisions=_workflow_decisions),
        trial_service=PostgresStoreWorkflowTrials(app_factory),
        scheduling_configured=parts.manager_message_worker_configured(),
        worker_status=PostgresWorkflowWorkerHealth(
            app_factory, parts.manager_maintenance_connector()
        ).status,
        decision_available=decision_routing.workflow_decisions_available,
    )


def _workflow_decisions(context: Any) -> Any:
    """Decision port for workflow Decision steps; None (withheld) unless on and budgeted.

    A workflow branch acts on the answer, so shadow (record, never act) supplies no port either.
    The owner notice reads the same predicate, so a notice and a withheld run never disagree.
    """
    from src.infrastructure.composition import decision_routing

    if not decision_routing.workflow_decisions_available():
        return None
    return decision_routing.runtime_decision_port(decision_routing.binding_for_run(context))


def native_rounds_enabled() -> bool:
    """Native repeating rounds run only when this explicit flag opens them."""
    return parts._flag_enabled("MANAGER_NATIVE_ROUNDS_ENABLED")


def morning_check_enabled() -> bool:
    """Whether the morning check is provided at all (PLAN_70 7.8, user decision D2-10).

    The flag answers 'is the feature offered'. It never turns a store on: each store's owner does
    that on the settings screen, and the store's time and monthly limit are the owner's values.
    """
    return parts._flag_enabled("MANAGER_MORNING_CHECK_ENABLED")


def _handover_after_framework_limit(services: Any, context: Any, outcome: Any) -> Any:
    reasons = {
        "agent.limit.model_calls": "model_calls",
        "agent.limit.repeated_tool_calls": "repeated_tool_calls",
        "agent.limit.no_progress_turns": "no_progress_turns",
        "agent.limit.subagent_calls": "subagent_calls",
    }
    reason = reasons.get(outcome.event_name)
    if not outcome.done or reason is None:
        return outcome
    from src.infrastructure.runtime.tick import DriveOutcome

    if services.followups.handover_after_limit(context, reason) is None:
        raise InvalidValue("framework limit handover lacks its actual operational Case")
    receipt = services.followups.terminal_receipt(context)
    if (
        receipt is None
        or not receipt.terminal
        or receipt.action != "handover"
        or receipt.run_id != context.identity.run_id
        or receipt.producer_run_version != context.run_version
        or receipt.producer_lease_owner != context.lease_owner
        or not receipt.own_run_stop
    ):
        raise InvalidValue("framework limit handover has no exact current stop receipt")
    # This is cancellation after an actual guarded limit and canonical handover,
    # not a claim that the failed inner graph produced a completed AI answer.
    return DriveOutcome(True, outcome.event_name, receipt.result_ref, "cancelled")


def _record_loop_guard_block(tracer: Any, services: Any, context: Any, run_id: str) -> None:
    """한도에 닿아 사람에게 넘긴 run 의 이유를 `guardrail.block` 으로 남깁니다 (P71 loop).

    인계로 끝난 run 은 `cancelled` 로 닫히는데, `cancelled` 는 `guardrail.block` 을 내는 종료
    사유가 아니라서 trace 에는 한도 때문에 멈춘 흔적이 없었다. 인계 영수증의 호출 id 가
    이유를 담고 있으므로(`loop_limits.loop_guard_reason`) 그것을 C04 가 연 경로로 낸다.
    일반 인계(사람이 판단해야 하는 경우)는 한도가 아니므로 내지 않는다.
    관측은 run 을 죽이지 않는다. 영수증을 읽다 실패하면 예외 종류만 남기고 지나간다.
    """
    try:
        receipt = services.followups.terminal_receipt(context)
    except Exception as exc:  # noqa: BLE001 - 관측은 run 을 죽이지 않는다
        _log.warning("loop guard receipt read failed type=%s", type(exc).__name__)
        return
    if receipt is None or receipt.action != "handover" or receipt.run_id != context.identity.run_id:
        return
    reason = loop_guard_reason(receipt.tool_call_id)
    if reason is None:
        return
    tracer.record_guarded(
        context,
        "guardrail.block",
        f"agent:run:{run_id}:loop-guard",
        payload_ref=f"loop-guard:{reason}",
        termination_reason=LOOP_GUARD_TERMINATION[reason],
    )


def _merge_consumption(first: Any, second: Any) -> Any:
    return replace(
        first,
        claimed=first.claimed + second.claimed,
        runs=first.runs + second.runs,
        waiting=first.waiting + second.waiting,
        quarantined=first.quarantined + second.quarantined,
        outcomes=(*first.outcomes, *second.outcomes),
        errors=(*first.errors, *second.errors),
        details=(*first.details, *second.details),
    )


def build_native_due_pass(
    services: ManagerAgentServices, *, worker_id: str, salt_version: str
) -> Callable[[str], Any]:
    """The tick's due pass: adopt, then followup promises, then repeating-round promises."""
    from src.application.use_cases.consume_manager_agent_inputs import consume_manager_agent_due
    from src.application.use_cases.consume_manager_native_rounds import (
        consume_manager_native_rounds,
    )
    from src.application.use_cases.manager_morning_check import consume_manager_morning_checks

    def native_due_pass(tenant_id: str) -> Any:
        adoptions: tuple[tuple[str, str], ...] = ()
        if services.native_responsibilities is not None:
            adoptions = tuple(
                (snapshot_id, f"responsibility_{status}")
                for snapshot_id, status in services.native_responsibilities.adopt_pending(tenant_id)
            )
        activations = services.followups.activate_pending_checks(tenant_id)
        result = consume_manager_agent_due(
            tenant_id,
            claims=services.case_claims,
            wakeups=services.case_wakeups,
            attention_handover=services.due_attention,
            owner=f"{worker_id}:agent-due",
            salt_version=salt_version,
        )
        if services.native_rounds is not None and services.native_round_claims is not None:
            result = _merge_consumption(
                result,
                consume_manager_native_rounds(
                    tenant_id,
                    claims=services.native_round_claims,
                    rounds=services.native_rounds,
                    owner=f"{worker_id}:agent-round",
                    salt_version=salt_version,
                ),
            )
        morning_days = getattr(services, "morning_days", None)
        if morning_days is not None:
            result = _merge_consumption(
                result,
                consume_manager_morning_checks(
                    tenant_id, days=morning_days, salt_version=salt_version
                ),
            )
        return _with_check_activation_outcomes(result, (*adoptions, *activations))

    return native_due_pass


def _with_check_activation_outcomes(result: Any, activations: Any) -> Any:
    return replace(
        result,
        outcomes=(*activations, *result.outcomes),
        errors=(
            *(
                (snapshot_id, "check_activation_failed")
                for snapshot_id, status in activations
                if status in {"failed", "responsibility_failed"}
            ),
            *result.errors,
        ),
    )


def build_manager_agent_message_runtime(  # noqa: PLR0913
    app_factory: Callable[[], Any],
    *,
    artifacts: Any,
    mcp_runtime: Any,
    gateway: Any,
    worker_id: str,
    tracer: Any,
    processing: Any | None = None,
    budget_limits: Mapping[str, int] | None = None,
) -> Any | None:
    services = build_manager_agent_services(
        app_factory,
        artifacts=artifacts,
        mcp_runtime=mcp_runtime,
        **({"budget_limits": budget_limits} if budget_limits is not None else {}),
    )
    if services is None:
        return None
    if processing is not None:
        services = replace(services, processing=processing)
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
            initial_context=_context,
        )

    from src.application.use_cases.consume_manager_agent_inputs import (
        consume_manager_agent_sources,
    )

    native_due_pass = build_native_due_pass(
        services,
        worker_id=worker_id,
        salt_version=env_text("RUNTIME_CANARY_SALT_VERSION", ""),
    )

    def native_source_pass(tenant_id: str) -> Any:
        return consume_manager_agent_sources(
            tenant_id,
            inbox=services.source_inbox,
            wakeups=services.case_wakeups,
            owner=f"{worker_id}:agent-source",
            salt_version=env_text("RUNTIME_CANARY_SALT_VERSION", ""),
        )

    return ManagerMessageRuntime(
        staged_admission=parts.manager_staged_admission(),
        run_pass=message_pass.run,
        record_heartbeat=_heartbeat_recorder(),
        agent_for=agent_for,
        wakeup_pass=native_due_pass,
        source_event_pass=native_source_pass,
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
    initial_context: Any,
) -> Any:
    from src.application.use_cases.manager_agent_followups import ManagerAgentFollowups
    from src.application.use_cases.manager_decision_evaluations import (
        ManagerDecisionEvaluations,
    )
    from src.application.use_cases.manager_derived_tasks import ManagerDerivedTasks
    from src.application.use_cases.manager_document_search import ManagerDocumentSearch
    from src.application.use_cases.manager_goal_criteria import AgentGoalCriteria, OwnerGoalCriteria
    from src.application.use_cases.manager_goal_plan import ManagerGoalPlans
    from src.application.use_cases.manager_inventory import ManagerInventory
    from src.application.use_cases.manager_staff_contact import ManagerStaffContacts
    from src.application.use_cases.okf_retrieval import RetrieveKnowledgeUseCase
    from src.domain.value_objects.identifiers import StoreId as DomainStoreId
    from src.infrastructure.agents.manager_agent import build_manager_agent
    from src.infrastructure.agents.manager_memory_store import ProtectedManagerMemoryStore
    from src.infrastructure.agents.manager_operational_runner import (
        ManagerAgentOperationalGraphRunner,
    )
    from src.infrastructure.agents.manager_runner import ManagerAgentGraphRunner
    from src.infrastructure.agents.middleware.manager_operational_terminal import (
        OperationalTerminalMiddleware,
        PublishedAnswerEndMiddleware,
    )
    from src.infrastructure.agents.middleware.manager_reference_context import (
        ManagerReferenceContextMiddleware,
    )
    from src.infrastructure.agents.middleware.manager_tool_policy import (
        ManagerServiceToolMiddleware,
    )
    from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
    from src.infrastructure.agents.middleware.runaway_brake import RunawayBrakeMiddleware
    from src.infrastructure.agents.model_seam import GatewayBoundModelFactory
    from src.infrastructure.agents.quota_wrap_up import QuotaWrapUp
    from src.infrastructure.agents.store_seam import PostgresTenantStore
    from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool
    from src.infrastructure.agents.tools.manager_case_followups import build_manager_case_tools
    from src.infrastructure.agents.tools.manager_documents import (
        build_manager_document_search_tool,
    )
    from src.infrastructure.agents.tools.manager_evaluate_decision import (
        build_manager_evaluate_decision_tool,
    )
    from src.infrastructure.agents.tools.manager_inventory import (
        build_manager_inventory_tool,
        build_manager_reallocation_tool,
    )
    from src.infrastructure.agents.tools.manager_memory import build_manager_memory_tools
    from src.infrastructure.agents.tools.manager_open_task import build_manager_open_task_tool
    from src.infrastructure.agents.tools.manager_operational_answer import (
        build_manager_operational_answer_tool,
    )
    from src.infrastructure.agents.tools.manager_plan import (
        build_manager_read_plan_tool,
        build_manager_revise_plan_tool,
    )
    from src.infrastructure.agents.tools.manager_propose_intents import (
        build_manager_propose_intents_tool,
    )
    from src.infrastructure.agents.tools.manager_reads import build_manager_read_tools
    from src.infrastructure.agents.tools.manager_record_delegation import (
        build_manager_record_delegation_tool,
    )
    from src.infrastructure.agents.tools.manager_refine_goal_outcome import (
        build_manager_refine_goal_outcome_tool,
    )
    from src.infrastructure.agents.tools.manager_set_goal_outcome import (
        build_manager_set_goal_outcome_tool,
    )
    from src.infrastructure.agents.tools.manager_staff_contact import (
        build_manager_staff_contact_tool,
    )
    from src.infrastructure.agents.tools.manager_store_query import (
        build_manager_store_query_tool,
    )
    from src.infrastructure.agents.tools.manager_task_interaction import (
        build_manager_task_interaction_tool,
    )
    from src.infrastructure.assistant.manager_store_query import build_manager_store_query
    from src.infrastructure.composition import decision_routing
    from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
    from src.infrastructure.observability.tracing_gateway import TracingModelGateway
    from src.infrastructure.okf.uploaded_document_search import PostgresUploadedDocumentSearch
    from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
    from src.infrastructure.persistence.manager_agent_profile import PostgresManagerAgentProfile
    from src.infrastructure.persistence.manager_decision_calls import PostgresManagerDecisionCalls
    from src.infrastructure.persistence.manager_interaction import PostgresManagerInteraction
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
    from src.infrastructure.runtime.manager_request_window import manager_request_deadline

    resources: list[Any] = []
    operational = initial_context.identity.authority_context.get("manager_wakeup_kind") in {
        "scheduled",
        "source_receipt",
        "responsibility_round",
        "morning_check",
        "derived_task",
    }
    kind = WorkKind.MANAGER_OPERATIONAL if operational else WorkKind.MANAGER_CONVERSATION
    input_source = services.operational_sources if operational else services.wakeups

    def graph_factory(
        context: Any,
        assert_runnable: Callable[[], None],
        terminal_probe: Any = None,
        *,
        terminal_recovery: bool = False,
    ) -> Any:
        if terminal_recovery:
            if terminal_probe is None or terminal_probe() is None:
                raise InvalidValue("terminal-only graph construction requires its current receipt")
        else:
            assert_runnable()
        access = input_source.resolve_access(context)

        def interaction_loader() -> str:
            import json

            assert_runnable()
            item = PostgresManagerInteraction(app_factory).for_run(
                access,
                store_id=context.identity.store_id,
                case_id=context.identity.authority_context["manager_case_id"],
            )
            return json.dumps(
                {
                    "mode": item.mode,
                    "version": item.version,
                    "source": item.source,
                    "feedback_artifact_ref": item.feedback_artifact_ref,
                }
                if item is not None
                else {"mode": None}
            )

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
        # 조회가 도구 호출 한도를 다 써도 모델이 남은 답변 몫으로 답하도록, 한도 거부만 안내로
        # 돌려준다. 읽기 도구와 서비스 도구가 같은 객체를 써서 안내 횟수를 함께 센다.
        quota_wrap_up = QuotaWrapUp()
        authorized_choice = None
        if operational:
            if services.action_choices is None:
                raise InvalidValue("operational manager requires durable business action choices")

            def choose(name: str, arguments: Any, selection_id: str, call_id: str) -> Any:
                outcome = services.action_choices.choose(
                    context,
                    tool_name=name,
                    selection_id=selection_id,
                    tool_call_id=call_id,
                    arguments=arguments,
                )
                return (
                    {
                        "status": "needs_takeover",
                        "result_ref": outcome.result_ref,
                        "case_version": outcome.case_version,
                    }
                    if outcome.handed_over
                    else None
                )

            authorized_choice = choose
        read_tools = list(
            build_manager_read_tools(
                ctx=context,
                access=access,
                sources=services.sources,
                gateway=tool_policy,
                scope=scope,
                assert_runnable=assert_runnable,
                authorized_choice=authorized_choice,
                tracer=tracer,
                quota_wrap_up=quota_wrap_up,
            )
        )
        # A research child observes evidence under its inherited read authority;
        # only the parent chooses the next business action for the bound Case.
        research_tools = (
            list(
                build_manager_read_tools(
                    ctx=context,
                    access=access,
                    sources=services.sources,
                    gateway=tool_policy,
                    scope=scope,
                    assert_runnable=assert_runnable,
                    tracer=tracer,
                )
            )
            if operational
            else read_tools
        )
        service_tools = (
            [
                build_manager_operational_answer_tool(services.output, context=context),
                *build_manager_case_tools(
                    ManagerAgentFollowups(
                        services.followups,
                        assert_current=services.operational_sources.assert_current,
                    ),
                    context=context,
                ),
            ]
            if operational
            else [
                build_manager_answer_tool(services.messages, context=context),
                build_manager_propose_intents_tool(services.intents, context=context),
            ]
        )
        if operational and services.inventory is not None:
            inventory_service = ManagerInventory(
                services.inventory,
                assert_current=services.operational_sources.assert_current,
            )
            service_tools.extend(
                builder(inventory_service, context=context)
                for builder in (build_manager_inventory_tool, build_manager_reallocation_tool)
            )
        if operational and services.staff_contacts is not None:
            service_tools.append(
                build_manager_staff_contact_tool(
                    ManagerStaffContacts(
                        services.staff_contacts,
                        assert_current=services.operational_sources.assert_current,
                        # ctp: a prepared contact settles the due promise this run was opened
                        # for, so a run that ends without a settling tool keeps its approval.
                        followup_settlement=services.followups,
                    ),
                    context=context,
                )
            )
        # 파생 업무(PLAN71 R2): 운영 run이 점주의 현재 위임 안에서 새 업무를 연다. 이미 파생
        # 업무인 run에는 주지 않는다. 연쇄 열기는 항상 거절되므로 도구가 보일 이유가 없다.
        if (
            operational
            and services.derived_tasks is not None
            and context.identity.authority_context.get("manager_wakeup_kind") != "derived_task"
        ):
            service_tools.append(
                build_manager_open_task_tool(
                    ManagerDerivedTasks(
                        services.derived_tasks,
                        assert_current=services.operational_sources.assert_current,
                    ),
                    context=context,
                )
            )
        wakeup_kind = context.identity.authority_context.get("manager_wakeup_kind")
        # 목표 성공 기준(PLAN71 R2, DEC-R03). 점주의 말을 기준으로 적는 도구는 점주 본인의 대화
        # run만, 측정 서술과 보조 지표를 고치는 도구는 운영 run만 받는다.
        if (
            not operational
            and access.role in {"owner", "hq_admin"}
            and services.goal_criteria is not None
        ):
            service_tools.append(
                build_manager_set_goal_outcome_tool(
                    OwnerGoalCriteria(
                        services.goal_criteria,
                        run_access=services.wakeups.resolve_access,
                        assert_current=services.wakeups.assert_current,
                    ),
                    context=context,
                )
            )
        if operational and services.goal_criteria is not None:
            service_tools.append(
                build_manager_refine_goal_outcome_tool(
                    AgentGoalCriteria(
                        services.goal_criteria,
                        assert_current=services.operational_sources.assert_current,
                    ),
                    context=context,
                )
            )
        # 계획 읽기와 수정(PLAN71 R2, RT-01). 파생 업무 안에서는 단계를 더할 수 없으므로
        # 주지 않는다.
        if operational and services.goal_plan is not None and wakeup_kind != "derived_task":
            plans = ManagerGoalPlans(
                services.goal_plan, assert_current=services.operational_sources.assert_current
            )
            service_tools.append(build_manager_read_plan_tool(plans, context=context))
            service_tools.append(build_manager_revise_plan_tool(plans, context=context))
        # 동적 Decision(PLAN71 R2, DEC-11~18). 판단 기능이 꺼져 있거나 공급자가 없으면 주지 않는다.
        # 결과는 참고 자료이며 이 도구가 권한, 예산, 완료 판정을 바꾸지 않는다.
        decision_port = decision_routing.runtime_decision_port(
            decision_routing.binding_for_run(context)
        )
        if decision_port is not None:
            service_tools.append(
                build_manager_evaluate_decision_tool(
                    ManagerDecisionEvaluations(
                        PostgresManagerDecisionCalls(
                            app_factory,
                            input_source.resolve_access,
                            services.operational_sources._metadata,
                            retention_policy_ref=env_text(
                                "MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF", ""
                            ),
                            retention_seconds=env_int(
                                "MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS",
                                0,
                                minimum=1,
                                maximum=31_536_000,
                            ),
                        ),
                        port=decision_port,
                        mode=decision_routing.decision_mode(),
                        timeout_s=decision_routing.decision_thresholds().dynamic_timeout_s,
                        assert_current=input_source.assert_current,
                    ),
                    context=context,
                )
            )
        # 업로드 문서 검색(P71-F053): 모델은 질의만 정하고 매장·권한은 실행 신원에 결속한다.
        service_tools.append(
            build_manager_document_search_tool(
                ManagerDocumentSearch(
                    RetrieveKnowledgeUseCase(
                        PostgresUploadedDocumentSearch(
                            app_factory, access=access, store_id=context.identity.store_id
                        )
                    ),
                    scope,
                ),
                context=context,
            )
        )
        # 매장 조회(P71-Q87): 질문 패널과 같은 계산을 읽는다. 모델은 조회 종류와 매장 id만 정하고
        # 범위는 접수자의 현재 멤버십으로 호출마다 서버가 정한다.
        service_tools.append(
            build_manager_store_query_tool(
                build_manager_store_query(
                    app_factory, PostgresManagerConversationAccess(app_factory), access
                ),
                context=context,
                access=access,
            )
        )
        # 구두 위임(PLAN71 R1-A): 점주 본인이 말한 대화 run에서만 준다. 원천 사건으로 깨어난
        # 운영 run은 위임을 만들 수 없다. 사건에 실린 문장이 권한이 되지 않게 하는 경계다.
        if (
            not operational
            and access.role in {"owner", "hq_admin"}
            and services.operating_instructions is not None
        ):
            service_tools.append(
                build_manager_record_delegation_tool(
                    services.operating_instructions, context=context
                )
            )
        task_context_loader: Callable[[], str] | None = None
        task_commands = getattr(services, "message_task_commands", None)
        selected_task = bool(
            not operational and task_commands is not None and task_commands.context(context)
        )
        if selected_task:
            assert task_commands is not None
            service_tools.append(
                build_manager_task_interaction_tool(task_commands, context=context)
            )

            def load_selected_task() -> str:
                return str(task_commands.context(context))

            task_context_loader = load_selected_task
        workflow_context_loader: Callable[[], str] | None = None
        workflow_commands = getattr(services, "workflow_commands", None)
        selected_workflow = False
        if not operational and not selected_task and workflow_commands is not None:
            from src.infrastructure.agents.tools.manager_workflow import build_manager_workflow_tool

            service_tools.append(
                build_manager_workflow_tool(
                    workflow_commands, context=context, assert_runnable=assert_runnable
                )
            )

            def load_selected_workflow() -> str:
                return str(workflow_commands.context(context))

            workflow_context_loader = load_selected_workflow
            selected_workflow = bool(load_selected_workflow())
        memory_loader: Callable[[str | None], str] | None = None
        delegation_loader: Callable[[], str] | None = None
        if access.role in {"owner", "hq_admin"} and services.current_delegations is not None:

            def load_delegations() -> str:
                return str(
                    services.current_delegations.context(access, store_id=context.identity.store_id)
                )

            delegation_loader = load_delegations
        if access.role in {"owner", "hq_admin"}:
            service_tools.extend(
                build_manager_memory_tools(
                    services.memory,
                    access=access,
                    store_id=context.identity.store_id,
                    run_id=context.identity.run_id,
                )
            )

            def load_memory(query: str | None) -> str:
                return str(
                    services.memory.context(access, store_id=context.identity.store_id, query=query)
                )

            memory_loader = load_memory
        if selected_task:
            service_tools = [
                tool
                for tool in service_tools
                if tool.name
                in {
                    "manager_answer",
                    "manager_change_task_interaction",
                    "manager_document_search",
                    "manager_store_query",
                    "memory_query",
                }
            ]
        read_tools = [tool for tool in read_tools if tool.name in context.policy.allowed_tools]
        if selected_workflow:
            service_tools = [
                tool
                for tool in service_tools
                if tool.name in {"manager_answer", "manager_workflow"}
            ]
            read_tools = []
        service_tools = [
            tool for tool in service_tools if tool.name in context.policy.allowed_tools
        ]
        required = (
            {"manager_answer", "manager_workflow"}
            if selected_workflow
            else {"manager_answer", "manager_change_task_interaction"}
            if selected_task
            else {"manager_answer"}
            if operational
            else {"manager_answer", "manager_propose_intents"}
        )
        if not required <= {tool.name for tool in service_tools}:
            raise InvalidValue("native manager policy does not admit the required message tools")
        store = ProtectedManagerMemoryStore(PostgresTenantStore(app_factory, scope=scope))
        container = parts._default_agent_container(
            store=store,
            notifier=parts.build_agent_notifier(ctx=context, scope=scope, app_factory=app_factory),
            grounding=parts.build_agent_grounding(ctx=context, gateway=gateway),
            stale_sources=lambda: parts.run_source_health_check(conn_factory=app_factory),
            kernel_tools=(),
            kernel_middleware=None,
            run_guard=RunAuthorityMiddleware(assert_runnable=assert_runnable),
            runaway_brake=RunawayBrakeMiddleware.from_control(context.control, kind=kind),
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

        def published_answer_is_final() -> bool:
            if operational:
                return services.output.finished_waiting_output(context) is not None
            services.messages.assert_run_lease(context)
            return services.messages.published_answer(context) is not None

        return build_manager_agent(
            container,
            model=model,
            tools=service_tools,
            profile_loader=lambda store_id: PostgresManagerAgentProfile(
                app_factory, access=access
            ).load(DomainStoreId(store_id.value)),
            checkpointer=checkpointer,
            max_model_calls=min(run_limits(kind).model_calls, context.control.max_turns),
            subagent_tools={
                "margin-research": [
                    tool for tool in research_tools if tool.name == "manager_margin_evidence"
                ],
                "grant-research": [
                    tool for tool in research_tools if tool.name == "manager_grant_context"
                ],
            },
            extra_middleware=[
                ManagerServiceToolMiddleware(
                    ctx=context,
                    gateway=tool_policy,
                    authorized_choice=authorized_choice,
                    tracer=tracer,
                    quota_wrap_up=quota_wrap_up,
                ),
                ManagerReferenceContextMiddleware(
                    prepared_at=datetime.fromisoformat(
                        context.identity.authority_context["manager_input_prepared_at"]
                    ),
                    assert_runnable=assert_runnable,
                    memory_loader=memory_loader,
                    delegation_loader=delegation_loader,
                    interaction_loader=interaction_loader if operational else None,
                    task_context_loader=task_context_loader,
                    workflow_context_loader=workflow_context_loader,
                ),
            ],
            assert_runnable=assert_runnable,
            prefix_middleware=[
                *([OperationalTerminalMiddleware(terminal_probe)] if operational else []),
                PublishedAnswerEndMiddleware(published_answer_is_final),
            ],
        )

    outer_timing = parts._outer_run_timing_from_env()
    runner_kwargs: dict[str, Any] = dict(
        graph_factory=graph_factory,
        resolve_context=lambda current, current_scope: resolver.resolve(
            current.run_id,
            current_scope,
            lease_owner=current.lease_owner,
            run_version=current.run_version,
        ),
        runtime_context_for=parts._agent_context,
        deadline_monotonic=manager_request_deadline,
        safety_margin_seconds=outer_timing.safety_margin_seconds,
        minimum_call_window_seconds=outer_timing.run_window_seconds / outer_timing.inner_max_turns,
    )
    runner = (
        ManagerAgentOperationalGraphRunner(
            **runner_kwargs,
            operational_sources=services.operational_sources,
            followups=services.followups,
            output=services.output,
            assert_run_lease=services.output.assert_run_lease,
            terminal_graph_factory=lambda context, no_execution_guard, receipt_probe: graph_factory(
                context,
                no_execution_guard,
                receipt_probe,
                terminal_recovery=True,
            ),
        )
        if operational
        else ManagerAgentGraphRunner(
            **runner_kwargs,
            wakeups=services.wakeups,
            messages=services.messages,
        )
    )
    try:
        # 🔒 native 매니저 run 도 다른 실행 유형과 같은 root 와 종결을 가진다(P71-C04).
        #    root 를 빠뜨리면 모든 span 이 존재하지 않는 부모를 가리키고, 종결을 빠뜨리면
        #    커버리지 판정이 한 번도 일어나지 않는다. 발화는 전부 `record_guarded` 라 관측이
        #    run 을 죽이지 않고, 키가 run 기준 결정론이라 재시도와 resume 에서 중복이 없다.
        tracer.record_guarded(initial_context, "agent.run", f"agent:run:{claimed.run_id}:start")
        tracer.record_guarded(initial_context, "agent.step", f"agent:run:{claimed.run_id}:drive")
        outcome = runner(claimed, scope)
        if operational:
            outcome = _handover_after_framework_limit(services, initial_context, outcome)
            if outcome.done:
                _record_loop_guard_block(tracer, services, initial_context, claimed.run_id)
        parts._record_terminal_events(tracer, initial_context, claimed.run_id, outcome)
        return outcome
    finally:
        for resource in resources:
            connection = getattr(resource, "conn", None)
            if connection is not None:
                connection.close()
