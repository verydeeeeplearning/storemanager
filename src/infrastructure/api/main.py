"""api 컨테이너 ASGI 앱 — PLAN_34 A.2 (`src.infrastructure.api.main:app`).

`/healthz`(liveness)·`/readyz`(readiness)를 기존 결정론 계약(`deploy.contracts`)에 위임한다.
실제 외부 어댑터(Supabase·checkpointer·ModelGateway·KP DB) probe는 어댑터 배선 시
composition root에서 `readiness_probe`로 주입한다 — 그 전까지는 liveness 수준 readiness.
🔴 **`POST /tick`은 2026-09-03부터 이 표면에 없다** (PLAN_62 D62-04). 자율 실행 루프는
`src/infrastructure/api/worker_main.py`의 worker 서비스가 들고 간다. 같은 프로세스에 두면
에이전트 tick 하나가 길어질 때 대시보드 요청이 같은 인스턴스에서 대기한다.
이미지는 공유하고 명령만 덮어쓴다(실행 digest가 갈라지면 run 생성이 거부된다).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any
from uuid import UUID

import jwt
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.connection_settings import ConnectionSettings
from src.application.use_cases.manager_activity import ManagerActivityService
from src.application.use_cases.manager_agent_attestations import (
    ManagerCompletionConfirmationService,
)
from src.application.use_cases.manager_agent_questions import ManagerAgentQuestions
from src.application.use_cases.manager_conversation_drafts import ManagerConversationDrafts
from src.application.use_cases.manager_goal_progress import ManagerGoalProgressService
from src.application.use_cases.manager_interaction import ManagerInteraction
from src.application.use_cases.manager_memory import ManagerMemoryService
from src.application.use_cases.manager_morning_check import ManagerMorningCheck
from src.application.use_cases.manager_native_responsibilities import (
    ManagerNativeResponsibilities,
)
from src.application.use_cases.manager_task_feedback import ManagerTaskFeedbackService
from src.application.use_cases.product_actions import ProductAction, ProductIdentity
from src.application.use_cases.sales_import import SalesImportService
from src.application.use_cases.settlement_ledger import SettlementLedgerService
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.application.use_cases.tax_handoff import TaxHandoffService
from src.application.use_cases.tax_handoff_packets import TaxHandoffPacketService
from src.domain.errors import (
    BudgetExhausted,
    ConsentRequired,
    CrossTenantAccess,
    DomainError,
    IllegalTransition,
    InsufficientInputError,
    InvalidValue,
    PermissionDenied,
    RateLimited,
    ThirdPartyDataRejected,
)
from src.domain.interfaces.ports import (
    DeclarationInboxPort,
    DocumentRevisionPort,
    WorkPlanAuthoringPort,
)
from src.infrastructure.agent_execution.port_service import RuntimePortService
from src.infrastructure.agent_execution.registry import ExecutionRegistry
from src.infrastructure.api.agent_executions import create_agent_execution_router
from src.infrastructure.api.agent_runtime import create_agent_runtime_router
from src.infrastructure.api.agent_store import AgentStoreService, create_agent_store_router
from src.infrastructure.api.auth import IdentityResolver, resolve_product_identity
from src.infrastructure.api.automation import (
    PostgresAutomationService,
    create_automation_router,
)
from src.infrastructure.api.connection_settings import create_connection_settings_router
from src.infrastructure.api.control_plane import (
    PostgresControlPlaneService,
    create_control_plane_router,
)
from src.infrastructure.api.customer_cases import (
    PostgresCustomerCaseService,
    create_customer_case_router,
)
from src.infrastructure.api.dashboard import (
    PostgresDashboardService,
    create_dashboard_router,
)
from src.infrastructure.api.declaration_inbox import create_declaration_inbox_router
from src.infrastructure.api.document_revisions import create_document_revision_router
from src.infrastructure.api.ecount_files import create_ecount_files_router
from src.infrastructure.api.eval_promotion import (
    PostgresEvalPromotionService,
    create_eval_promotion_router,
)
from src.infrastructure.api.feature_flags import (
    Plan40FeatureFlags,
    required_plan40_flag,
)
from src.infrastructure.api.finance import PostgresFinanceService, create_finance_router
from src.infrastructure.api.governance import create_governance_router
from src.infrastructure.api.grants import PostgresGrantService, create_grant_router
from src.infrastructure.api.growth import PostgresGrowthService, create_growth_router
from src.infrastructure.api.incidents import (
    PostgresIncidentService,
    create_incident_router,
)
from src.infrastructure.api.internal_operations import (
    PostgresInternalOperationsService,
    create_internal_operations_router,
)
from src.infrastructure.api.internal_surface import (
    install_drain_handler,
    install_health_routes,
    install_request_hardening,
    make_internal_authorizer,
)
from src.infrastructure.api.invitations import (
    PostgresInvitationAcceptanceService,
    PostgresStaffInvitationService,
    create_invitation_router,
)
from src.infrastructure.api.knowledge import (
    PostgresKnowledgeUploadService,
    create_knowledge_router,
)
from src.infrastructure.api.manager import PostgresManagerService, create_manager_router
from src.infrastructure.api.manager_activity import create_manager_activity_router
from src.infrastructure.api.manager_agent_attestations import create_manager_attestations_router
from src.infrastructure.api.manager_agent_questions import create_manager_questions_router
from src.infrastructure.api.manager_conversation_drafts import (
    create_manager_conversation_drafts_router,
)
from src.infrastructure.api.manager_conversations import (
    ManagerConversationService,
    create_manager_conversations_router,
)
from src.infrastructure.api.manager_goal_progress import create_manager_goal_progress_router
from src.infrastructure.api.manager_intents import (
    ManagerIntentService,
    create_manager_intents_router,
)
from src.infrastructure.api.manager_interaction import create_manager_interaction_router
from src.infrastructure.api.manager_memory import create_manager_memory_router
from src.infrastructure.api.manager_morning_check import (
    create_manager_morning_check_router,
)
from src.infrastructure.api.manager_responsibilities import (
    create_manager_responsibilities_router,
)
from src.infrastructure.api.manager_task_feedback import create_manager_task_feedback_router
from src.infrastructure.api.notification_preferences import (
    PostgresNotificationPreferenceService,
    create_notification_preference_router,
)
from src.infrastructure.api.onboarding import (
    PostgresOnboardingService,
    PostgresWorkspaceProvisioningService,
    create_onboarding_router,
)
from src.infrastructure.api.operation_sessions import (
    PostgresOperationSessionService,
    create_operation_session_router,
)
from src.infrastructure.api.operation_standards import create_operation_standards_router
from src.infrastructure.api.operations import (
    PostgresOperationsService,
    create_operations_router,
)
from src.infrastructure.api.pos_reconciliation import (
    PostgresPosReconciliationService,
    create_pos_reconciliation_router,
)
from src.infrastructure.api.pos_webhooks import (
    PostgresPosWebhookService,
    create_pos_webhook_router,
)
from src.infrastructure.api.redacted_summaries import (
    PostgresRedactedSummaryService,
    create_redacted_summary_router,
)
from src.infrastructure.api.review_webhooks import (
    ReviewWebhookService,
    create_review_webhook_router,
)
from src.infrastructure.api.sales_imports import create_sales_import_router
from src.infrastructure.api.schedules import (
    PostgresScheduleService,
    create_schedule_router,
)
from src.infrastructure.api.settlement_ledger import create_settlement_ledger_router
from src.infrastructure.api.standards import (
    StandardCardService,
    create_standards_router,
)
from src.infrastructure.api.store_workflows import create_store_workflows_router
from src.infrastructure.api.tax_handoff import create_tax_handoff_router
from src.infrastructure.api.tax_handoff_packets import create_tax_handoff_packet_router
from src.infrastructure.composition import (
    build_automation_service,
    build_control_plane_service,
    build_customer_case_service,
    build_dashboard_service,
    build_declaration_inbox_service,
    build_default_manager_intents_service,
    build_document_revision_service,
    build_eval_promotion_service,
    build_finance_service,
    build_governance_service,
    build_grant_service,
    build_growth_service,
    build_incident_service,
    build_internal_operations_service,
    build_invitation_acceptance_service,
    build_invitation_service,
    build_knowledge_upload_service,
    build_manager_conversations_service,
    build_manager_service,
    build_notification_preference_service,
    build_onboarding_service,
    build_operation_session_service,
    build_operations_service,
    build_pos_reconciliation_service,
    build_pos_webhook_service,
    build_product_action_stager,
    build_product_approval_service,
    build_product_identity_resolver,
    build_product_workflow_gateway,
    build_readiness_probe,
    build_redacted_summary_service,
    build_remote_sandbox_from_env,
    build_review_webhook_service,
    build_runtime_artifact_resolver,
    build_runtime_live_dependency_probes,
    build_schedule_service,
    build_secure_mcp_runtime_from_env,
    build_standard_card_service,
    build_tick_auth_secret,
    build_tick_token_verifier,
    build_trace_exporter,
    build_user_scope_resolver,
    build_work_plan_authoring_service,
    build_workspace_provisioning_service,
    manager_message_worker_configured,
    manager_worker_delayed,
    trace_sink_ready,
)
from src.infrastructure.composition.parts import (
    build_connection_settings_service,
    build_manager_activity_service,
    build_manager_completion_confirmation_service,
    build_manager_conversation_drafts_service,
    build_manager_goal_progress_service,
    build_manager_interaction_service,
    build_manager_memory_service,
    build_manager_morning_check_service,
    build_manager_questions_service,
    build_manager_responsibilities_service,
    build_manager_task_feedback_service,
    build_store_workflows_service,
)
from src.infrastructure.composition.sales_import import build_default_sales_import_service
from src.infrastructure.composition.settlement_ledger import (
    build_default_settlement_ledger_service,
)
from src.infrastructure.composition.tax_handoff import (
    build_default_tax_handoff_packet_service,
    build_default_tax_handoff_service,
)
from src.infrastructure.deploy.contracts import (
    DependencyStatus,
)
from src.infrastructure.kernel.approval_reader import (
    ApprovalNotFound,
    ApprovalStateConflict,
)
from src.infrastructure.observability.json_formatter import configure_json_logging
from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver

_log = logging.getLogger("storeos.api")

ReadinessProbe = Callable[[], Sequence[DependencyStatus]]
TickRunner = Callable[[], dict[str, Any]]
ProductActionStager = Callable[[object, object], object]


class ProductActionBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    surface: str = Field(min_length=1, max_length=50)
    action: str = Field(min_length=1, max_length=200)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)
    store_id: UUID | None = Field(default=None, alias="storeId")


class ApprovalDecisionBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    decision: str = Field(pattern="^(approve|reject)$")
    expected_preview_hash: str = Field(alias="expectedPreviewHash", pattern="^[0-9a-f]{64}$")


# 🔒 드레인·생존확인·내부 인증의 구현은 `internal_surface` 하나가 소유한다
#    (PLAN_62 Phase 3). api 와 worker 가 그것을 함께 쓴다.


def create_app(
    readiness_probe: ReadinessProbe | None = None,
    tick_runner: TickRunner | None = None,
    trace_exporter: Any | None = None,
    tick_secret: str | None = None,
    tick_token_verifier: Callable[[str], bool] | None = None,
    product_identity_resolver: IdentityResolver | None = None,
    product_action_stager: ProductActionStager | None = None,
    product_approval_service: Any = None,
    operations_service: PostgresOperationsService | None = None,
    automation_service: PostgresAutomationService | None = None,
    control_plane_service: PostgresControlPlaneService | None = None,
    redacted_summary_service: PostgresRedactedSummaryService | None = None,
    standard_card_service: StandardCardService | None = None,
    eval_promotion_service: PostgresEvalPromotionService | None = None,
    finance_service: PostgresFinanceService | None = None,
    grant_service: PostgresGrantService | None = None,
    internal_operations_service: PostgresInternalOperationsService | None = None,
    incident_service: PostgresIncidentService | None = None,
    knowledge_upload_service: PostgresKnowledgeUploadService | None = None,
    onboarding_service: PostgresOnboardingService | None = None,
    user_scope_resolver: Callable[[str], object] | None = None,
    workspace_provisioning: PostgresWorkspaceProvisioningService | None = None,
    invitation_service: PostgresStaffInvitationService | None = None,
    notification_preference_service: PostgresNotificationPreferenceService | None = None,
    manager_conversations_service: ManagerConversationService | None = None,
    store_workflows_service: StoreWorkflowService | None = None,
    manager_memory_service: ManagerMemoryService | None = None,
    agent_store_service: AgentStoreService | None = None,
    agent_execution_registry: ExecutionRegistry | None = None,
    agent_runtime_service: RuntimePortService | None = None,
    manager_interaction_service: ManagerInteraction | None = None,
    manager_task_feedback_service: ManagerTaskFeedbackService | None = None,
    manager_conversation_drafts_service: ManagerConversationDrafts | None = None,
    manager_questions_service: ManagerAgentQuestions | None = None,
    manager_responsibilities_service: ManagerNativeResponsibilities | None = None,
    manager_morning_check_service: ManagerMorningCheck | None = None,
    connection_settings_service: ConnectionSettings | None = None,
    manager_activity_service: ManagerActivityService | None = None,
    manager_completion_confirmation_service: ManagerCompletionConfirmationService | None = None,
    manager_goal_progress_service: ManagerGoalProgressService | None = None,
    manager_intents_service: ManagerIntentService | None = None,
    manager_message_processing_ready: Callable[[], bool] | None = None,
    manager_worker_delayed_probe: Callable[[], bool] | None = None,
    invitation_acceptance: PostgresInvitationAcceptanceService | None = None,
    schedule_service: PostgresScheduleService | None = None,
    operation_session_service: PostgresOperationSessionService | None = None,
    work_plan_authoring_service: WorkPlanAuthoringPort | None = None,
    document_revision_service: DocumentRevisionPort | None = None,
    declaration_inbox_service: DeclarationInboxPort | None = None,
    pos_webhook_service: PostgresPosWebhookService | None = None,
    pos_reconciliation_service: PostgresPosReconciliationService | None = None,
    sales_import_service: SalesImportService | None = None,
    settlement_ledger_service: SettlementLedgerService | None = None,
    tax_handoff_service: TaxHandoffService | None = None,
    tax_handoff_packet_service: TaxHandoffPacketService | None = None,
    review_webhook_service: ReviewWebhookService | None = None,
    dashboard_service: PostgresDashboardService | None = None,
    manager_service: PostgresManagerService | None = None,
    customer_case_service: PostgresCustomerCaseService | None = None,
    growth_service: PostgresGrowthService | None = None,
    governance_service: Any = None,
    mcp_runtime: Any | None = None,
    sandbox_runtime: Any | None = None,
    runtime_artifact_resolver: RuntimeArtifactResolver | None = None,
    plan40_feature_flags: Plan40FeatureFlags | None = None,
) -> FastAPI:
    from src.infrastructure.deployment_scope import TRIAL_SCOPE, deployment_scope

    if deployment_scope() == TRIAL_SCOPE:
        from src.infrastructure.api.cloud_trial import create_cloud_trial_app

        return create_cloud_trial_app()
    if tick_secret is not None and tick_token_verifier is not None:
        raise ValueError("configure exactly one /tick authentication mechanism")
    if runtime_artifact_resolver is None:
        runtime_artifact_resolver = build_runtime_artifact_resolver()
    if trace_exporter is None:
        trace_exporter = build_trace_exporter()
    if mcp_runtime is None:
        mcp_runtime = build_secure_mcp_runtime_from_env()
    if sandbox_runtime is None:
        sandbox_runtime = build_remote_sandbox_from_env()
    if readiness_probe is None:
        live_probes = build_runtime_live_dependency_probes(
            mcp_runtime=mcp_runtime,
            sandbox_runtime=sandbox_runtime,
        )
        # 🔑 카운터를 넘기지 않으면 readiness 는 `configured_unverified` 까지만 보고
        #    **조용한 401(`failing`)이 초록으로 통과한다**(D-9). 배달 증거는 `export()` 의
        #    반환값이 아니라 이 카운터뿐이다 — `[[true-return-value-is-not-delivery]]`.
        _sink = trace_exporter
        readiness_probe = build_readiness_probe(
            runtime_artifact_resolver=runtime_artifact_resolver,
            outbox_dispatcher_configured=(
                None if live_probes is None else live_probes.outbox_ready
            ),
            mcp_runtime_configured=(None if live_probes is None else live_probes.mcp_ready),
            sandbox_runtime_configured=(None if live_probes is None else live_probes.sandbox_ready),
            trace_sink_configured=lambda: trace_sink_ready(getattr(_sink, "export_counts", None)),
        )
    if product_identity_resolver is None:
        product_identity_resolver = build_product_identity_resolver()
    if product_action_stager is None:
        product_action_stager = build_product_action_stager()
    if product_approval_service is None:
        product_approval_service = build_product_approval_service()
    if operations_service is None:
        operations_service = build_operations_service()
    if automation_service is None:
        automation_service = build_automation_service()
    if control_plane_service is None:
        control_plane_service = build_control_plane_service()
    if redacted_summary_service is None:
        redacted_summary_service = build_redacted_summary_service()
    if standard_card_service is None:
        standard_card_service = build_standard_card_service()
    if knowledge_upload_service is None:
        knowledge_upload_service = build_knowledge_upload_service()
    if eval_promotion_service is None:
        eval_promotion_service = build_eval_promotion_service(
            artifact_resolver=runtime_artifact_resolver,
            mcp_runtime=mcp_runtime,
        )
    if finance_service is None:
        finance_service = build_finance_service()
    if grant_service is None:
        grant_service = build_grant_service()
    if internal_operations_service is None:
        internal_operations_service = build_internal_operations_service()
    if incident_service is None:
        incident_service = build_incident_service()
    if onboarding_service is None:
        onboarding_service = build_onboarding_service()
    if user_scope_resolver is None:
        user_scope_resolver = build_user_scope_resolver()
    if workspace_provisioning is None:
        workspace_provisioning = build_workspace_provisioning_service()
    if invitation_service is None:
        invitation_service = build_invitation_service()
    if notification_preference_service is None:
        notification_preference_service = build_notification_preference_service()
    if manager_conversations_service is None:
        manager_conversations_service = build_manager_conversations_service()
    if store_workflows_service is None:
        store_workflows_service = build_store_workflows_service()
    if manager_memory_service is None:
        manager_memory_service = build_manager_memory_service()
    if manager_interaction_service is None:
        manager_interaction_service = build_manager_interaction_service()
    if manager_task_feedback_service is None:
        manager_task_feedback_service = build_manager_task_feedback_service()
    if manager_conversation_drafts_service is None:
        manager_conversation_drafts_service = build_manager_conversation_drafts_service()
    if manager_activity_service is None:
        approval_reader = getattr(product_approval_service, "list_pending", None)
        manager_activity_service = build_manager_activity_service(
            approval_reader=approval_reader if callable(approval_reader) else None,
        )
    if manager_questions_service is None:
        manager_questions_service = build_manager_questions_service()
    if manager_goal_progress_service is None:
        manager_goal_progress_service = build_manager_goal_progress_service()
    if manager_responsibilities_service is None:
        manager_responsibilities_service = build_manager_responsibilities_service()
    if manager_morning_check_service is None:
        manager_morning_check_service = build_manager_morning_check_service()
    if connection_settings_service is None:
        connection_settings_service = build_connection_settings_service()
    if manager_completion_confirmation_service is None:
        manager_completion_confirmation_service = build_manager_completion_confirmation_service()
    if manager_intents_service is None:
        manager_intents_service = build_default_manager_intents_service()
    if manager_message_processing_ready is None:
        # Message intake opens only while this deployment's tick can process it.
        manager_message_processing_ready = manager_message_worker_configured
    if manager_worker_delayed_probe is None:
        manager_worker_delayed_probe = manager_worker_delayed
    if invitation_acceptance is None:
        invitation_acceptance = build_invitation_acceptance_service()
    if schedule_service is None:
        # PLAN_47 B5: 이 주입이 `graph_runs`의 **유일한 production 생산자**다.
        # PLAN_44가 떼어낸 뒤 PLAN_45가 에이전트를 배선했지만 여기로 돌아오지 않아,
        # `/tick`이 claim할 run이 하나도 만들어지지 않았다(큐 영구 공백).
        schedule_service = build_schedule_service(
            runtime_gateway=build_product_workflow_gateway(
                artifact_resolver=runtime_artifact_resolver,
                mcp_runtime=mcp_runtime,
            )
        )
    if operation_session_service is None:
        operation_session_service = build_operation_session_service()
    if work_plan_authoring_service is None:
        work_plan_authoring_service = build_work_plan_authoring_service()
    if document_revision_service is None:
        document_revision_service = build_document_revision_service()
    if declaration_inbox_service is None:
        declaration_inbox_service = build_declaration_inbox_service()
    if pos_webhook_service is None:
        pos_webhook_service = build_pos_webhook_service()
    if pos_reconciliation_service is None:
        pos_reconciliation_service = build_pos_reconciliation_service()
    if sales_import_service is None:
        sales_import_service = build_default_sales_import_service()
    if settlement_ledger_service is None:
        settlement_ledger_service = build_default_settlement_ledger_service()
    if tax_handoff_service is None:
        tax_handoff_service = build_default_tax_handoff_service()
    if tax_handoff_packet_service is None:
        tax_handoff_packet_service = build_default_tax_handoff_packet_service()
    if review_webhook_service is None:
        review_webhook_service = build_review_webhook_service()
    if dashboard_service is None:
        dashboard_service = build_dashboard_service()
    if manager_service is None:
        manager_service = build_manager_service()
    if customer_case_service is None:
        customer_case_service = build_customer_case_service()
    if growth_service is None:
        growth_service = build_growth_service()
    if governance_service is None:
        governance_service = build_governance_service()
    # 🔴 api 는 tick 런타임을 만들지 않는다 (PLAN_62 D62-04). 이 표면에 `/tick` 이 없으므로
    #    만들면 쓰지 않는 에이전트 런타임을 기동마다 조립하는 것이 되고, 그만큼 시작이 느려지고
    #    실패 표면이 넓어진다. 그것을 만드는 곳은 `worker_main.create_worker_app` 하나다.
    app = FastAPI(title="Store OS API", version="0.1.0")
    app.state.accepting_traffic = True
    app.state.trace_exporter = trace_exporter
    app.state.mcp_runtime = mcp_runtime
    app.state.sandbox_runtime = sandbox_runtime
    app.state.runtime_artifact_resolver = runtime_artifact_resolver
    app.state.plan40_feature_flags = plan40_feature_flags
    install_drain_handler(app, trace_exporter)

    @app.middleware("http")
    async def _plan40_feature_gate(request: Request, call_next: Any) -> Any:
        required = required_plan40_flag(request.method, request.url.path)
        if (
            plan40_feature_flags is not None
            and required is not None
            and not plan40_feature_flags.enabled(required)
        ):
            return JSONResponse(
                status_code=503,
                content={"detail": "feature_disabled", "featureFlag": required},
            )
        return await call_next(request)

    # 🔒 접근 로그와 안전한 500 의 구현은 `internal_surface` 하나가 소유한다.
    #    worker 도 같은 것을 쓴다. 두 사본을 두면 한쪽만 느슨해지고, 그 차이는 예외가
    #    실제로 날 때까지 아무 증상도 내지 않는다.
    install_request_hardening(app, logger=_log)

    # 라우터별 translate가 놓친 DomainError의 앱 수준 안전망(진단 #17) — 예: cross-tenant
    # 시도가 403 대신 sanitized 500으로 기록되어 모니터링 의미론이 왜곡되는 것을 막는다.
    # 메시지 본문은 노출하지 않고 타입 기반 고정 detail만 반환한다.
    _DOMAIN_ERROR_STATUS: tuple[tuple[type[DomainError], int, str], ...] = (
        (CrossTenantAccess, 403, "forbidden"),
        (PermissionDenied, 403, "forbidden"),
        (ConsentRequired, 403, "consent_required"),
        (IllegalTransition, 409, "illegal_transition"),
        (BudgetExhausted, 429, "budget_exhausted"),
        # 🔒 속도 상한은 **시간이 지나면 풀린다** — 422(입력 오류)와 갈라 둬야 화면이
        #    "잠시 후 다시" 를 언제 말할지 안다.
        (RateLimited, 429, "rate_limited"),
        (InsufficientInputError, 422, "insufficient_input"),
        (ThirdPartyDataRejected, 422, "third_party_data_rejected"),
        (InvalidValue, 422, "invalid_input"),
    )

    @app.exception_handler(DomainError)
    async def _domain_error(request: Request, exc: DomainError) -> JSONResponse:
        for error_type, status_code, detail in _DOMAIN_ERROR_STATUS:
            if isinstance(exc, error_type):
                _log.warning(
                    "domain error %s -> %d: %s %s",
                    type(exc).__name__,
                    status_code,
                    request.method,
                    request.url.path,
                )
                return JSONResponse(
                    status_code=status_code, content={"status": "error", "detail": detail}
                )
        _log.exception("unmapped domain error: %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500, content={"status": "error", "detail": "internal_error"}
        )

    # 🔒 인증기는 `internal_surface` 하나가 소유한다. api 와 worker 가 각자 구현하면 두
    #    사본이 조용히 갈리고, 한쪽만 느슨해져도 평상시에는 아무 증상이 없다.
    authorized = make_internal_authorizer(tick_secret, tick_token_verifier)
    install_health_routes(app, readiness_probe=readiness_probe, authorized=authorized)

    # 🔴 `POST /tick` 은 **이 표면에 없다** (PLAN_62 D62-04, 2026-09-03).
    #
    #    자율 실행 루프는 `src/infrastructure/api/worker_main.py` 의 worker 서비스가 들고
    #    간다. 같은 프로세스에 두면 에이전트 tick 하나가 길어질 때 대시보드 요청이 같은
    #    인스턴스에서 대기하고, api 의 확장이 두 부하에 함께 반응한다.
    #
    #    ⚠️ 편의를 위해 여기에 되살리고 싶어지면, 되살리는 순간 그 격리가 사라진다.
    #    `test/unit/deploy/test_tick_moved_to_worker.py` 가 이 부재를 지킨다.
    #
    #    ⚠️ `tick_runner` 인자는 **받되 쓰지 않는다.** 호출자 40여 곳이 넘기고 있어서 지금
    #    지우면 이관과 무관한 변경이 대량으로 섞인다. 넘겨도 아무 일도 하지 않는다.
    _ = tick_runner

    @app.post("/v1/actions")
    def _product_action(
        body: ProductActionBody, request: Request, response: Response
    ) -> dict[str, object]:
        """검증된 Supabase identity로 외부효과 없는 pending action만 staging한다."""
        if product_identity_resolver is None or product_action_stager is None:
            response.status_code = 503
            return {"status": "product_api_not_configured"}
        try:
            identity_obj = _product_identity(request)
        except jwt.InvalidTokenError:
            response.status_code = 401
            return {"status": "unauthorized"}
        except Exception:  # noqa: BLE001 — verifier/JWKS outage is availability, not invalid identity
            _log.exception("product identity verification unavailable")
            response.status_code = 503
            return {"status": "identity_verification_unavailable"}
        try:
            effective_identity = (
                replace(identity_obj, store_id=str(body.store_id))
                if body.store_id is not None
                else identity_obj
            )
            staged = product_action_stager(
                effective_identity,
                ProductAction(body.surface, body.action, body.idempotency_key),
            )
        except PermissionDenied:
            response.status_code = 403
            return {"status": "forbidden"}
        except InvalidValue:
            response.status_code = 422
            return {"status": "invalid_action"}
        status = str(getattr(staged, "status", "staged"))
        return {
            "status": status,
            "surface": body.surface,
            "store_id": effective_identity.store_id,
            "risk_tier": str(getattr(staged, "risk_tier", "")),
            "external_effect": False,
            "execution_performed": False,
            "execution_authorized": False,
            "detail": "제안이 저장되었습니다. 실행은 수행되지 않았습니다.",
        }

    def _product_identity(request: Request) -> ProductIdentity:
        if product_identity_resolver is None:
            raise RuntimeError("product identity resolver is not configured")
        return resolve_product_identity(request, product_identity_resolver)

    @app.get("/v1/stores")
    def _store_options(request: Request, response: Response) -> dict[str, object]:
        """Return stores authorized by durable active membership, not JWT defaults."""
        if product_approval_service is None:
            response.status_code = 503
            return {"status": "store_api_not_configured"}
        try:
            identity = _product_identity(request)
        except jwt.InvalidTokenError:
            response.status_code = 401
            return {"status": "unauthorized"}
        except Exception:  # noqa: BLE001 -- verifier/JWKS outage is availability
            _log.exception("store identity verification unavailable")
            response.status_code = 503
            return {"status": "identity_verification_unavailable"}
        try:
            items = product_approval_service.list_stores(identity)
        except PermissionDenied:
            response.status_code = 403
            return {"status": "forbidden"}
        accessible_ids = {item["id"] for item in items}
        return {
            "status": "ok",
            "items": items,
            "default_store_id": (
                identity.store_id if identity.store_id in accessible_ids else None
            ),
        }

    @app.get("/v1/approvals")
    def _approval_queue(request: Request, response: Response) -> dict[str, object]:
        if product_approval_service is None:
            response.status_code = 503
            return {"status": "approval_api_not_configured"}
        try:
            identity = _product_identity(request)
        except jwt.InvalidTokenError:
            response.status_code = 401
            return {"status": "unauthorized"}
        except Exception:  # noqa: BLE001 — verifier/JWKS outage is availability
            _log.exception("approval identity verification unavailable")
            response.status_code = 503
            return {"status": "identity_verification_unavailable"}
        try:
            items = product_approval_service.list_pending(identity)
        except PermissionDenied:
            response.status_code = 403
            return {"status": "forbidden"}
        return {"status": "ok", "items": items}

    @app.post("/v1/approvals/{approval_id}/decision")
    def _approval_decision(
        approval_id: str,
        body: ApprovalDecisionBody,
        request: Request,
        response: Response,
    ) -> dict[str, object]:
        if product_approval_service is None:
            response.status_code = 503
            return {"status": "approval_api_not_configured"}
        try:
            identity = _product_identity(request)
        except jwt.InvalidTokenError:
            response.status_code = 401
            return {"status": "unauthorized"}
        except Exception:  # noqa: BLE001 — verifier/JWKS outage is availability
            _log.exception("approval identity verification unavailable")
            response.status_code = 503
            return {"status": "identity_verification_unavailable"}
        try:
            kind = product_approval_service.decide(
                identity,
                approval_id,
                body.decision,
                body.expected_preview_hash,
            )
        except PermissionDenied:
            response.status_code = 403
            return {"status": "forbidden"}
        except InvalidValue:
            response.status_code = 422
            return {"status": "invalid_approval_item"}
        except ApprovalNotFound:
            response.status_code = 404
            return {"status": "approval_item_not_found"}
        except ApprovalStateConflict:
            response.status_code = 409
            return {"status": "approval_state_conflict"}
        if kind == "proposal":
            verb = "채택" if body.decision == "approve" else "반려"
            return {
                "status": (
                    "proposal_approved" if body.decision == "approve" else "proposal_rejected"
                ),
                "kind": kind,
                "execution_performed": False,
                "execution_authorized": False,
                "detail": f"제안이 {verb}되었습니다. 실행은 수행되지 않았습니다.",
            }
        if kind == "run":
            approved = body.decision == "approve"
            return {
                "status": "runtime_approval_approved" if approved else "runtime_approval_rejected",
                "kind": kind,
                "execution_performed": False,
                "execution_authorized": approved,
                "detail": (
                    "승인이 기록되었습니다. 재개된 실행이 완료되기 전에는 "
                    "외부 작업이 전송되지 않습니다."
                    if approved
                    else "승인 요청이 거절되어 실행이 종료되었습니다."
                ),
            }
        response.status_code = 422
        return {"status": "invalid_approval_item"}

    app.include_router(
        create_operations_router(
            identity_resolver=product_identity_resolver,
            service=operations_service,
        )
    )
    app.include_router(
        create_automation_router(
            identity_resolver=product_identity_resolver,
            service=automation_service,
        )
    )
    app.include_router(
        create_control_plane_router(
            identity_resolver=product_identity_resolver,
            service=control_plane_service,
        )
    )
    app.include_router(
        create_governance_router(
            identity_resolver=product_identity_resolver,
            service=governance_service,
        )
    )
    app.include_router(
        create_redacted_summary_router(
            identity_resolver=product_identity_resolver,
            service=redacted_summary_service,
        )
    )
    app.include_router(
        create_knowledge_router(
            identity_resolver=product_identity_resolver,
            service=knowledge_upload_service,
        )
    )
    app.include_router(
        create_eval_promotion_router(
            identity_resolver=product_identity_resolver,
            service=eval_promotion_service,
        )
    )
    app.include_router(
        create_finance_router(
            identity_resolver=product_identity_resolver,
            service=finance_service,
        )
    )
    app.include_router(
        create_grant_router(
            identity_resolver=product_identity_resolver,
            service=grant_service,
        )
    )
    app.include_router(
        create_internal_operations_router(
            identity_resolver=product_identity_resolver,
            service=internal_operations_service,
        )
    )
    app.include_router(
        create_pos_webhook_router(
            identity_resolver=product_identity_resolver,
            service=pos_webhook_service,
        )
    )
    app.include_router(
        create_pos_reconciliation_router(
            identity_resolver=product_identity_resolver,
            service=pos_reconciliation_service,
        )
    )
    app.include_router(
        create_sales_import_router(
            identity_resolver=product_identity_resolver,
            service=sales_import_service,
        )
    )
    app.include_router(
        create_settlement_ledger_router(
            identity_resolver=product_identity_resolver,
            service=settlement_ledger_service,
        )
    )
    app.include_router(
        create_tax_handoff_router(
            identity_resolver=product_identity_resolver,
            service=tax_handoff_service,
        )
    )
    app.include_router(
        create_tax_handoff_packet_router(
            identity_resolver=product_identity_resolver,
            service=tax_handoff_packet_service,
        )
    )
    app.include_router(create_ecount_files_router(identity_resolver=product_identity_resolver))
    # ✅ **어댑터가 생겼다** (2026-08-29, 진단 A13 · PLAN_60 P6.3). 등재 센서가
    #    실제로 빨개져 이 줄을 고치게 했다 — `service=None` 이던 자리다.
    #    DB 가 없으면 빌더가 `None` 을 주고 라우트는 여전히 503 으로 fail-close 한다.
    app.include_router(create_review_webhook_router(service=review_webhook_service))
    app.include_router(
        create_dashboard_router(
            identity_resolver=product_identity_resolver,
            service=dashboard_service,
        )
    )
    app.include_router(
        create_growth_router(
            identity_resolver=product_identity_resolver,
            service=growth_service,
        )
    )
    app.include_router(
        create_manager_router(
            identity_resolver=product_identity_resolver,
            service=manager_service,
        )
    )
    app.include_router(
        create_customer_case_router(
            identity_resolver=product_identity_resolver,
            service=customer_case_service,
        )
    )
    app.include_router(
        create_incident_router(
            identity_resolver=product_identity_resolver,
            service=incident_service,
        )
    )
    app.include_router(
        create_onboarding_router(
            identity_resolver=product_identity_resolver,
            service=onboarding_service,
            user_scope_resolver=user_scope_resolver,
            provisioning=workspace_provisioning,
        )
    )
    app.include_router(
        create_standards_router(
            identity_resolver=product_identity_resolver,
            service=standard_card_service,
        )
    )
    app.include_router(
        create_manager_intents_router(
            identity_resolver=product_identity_resolver,
            service=manager_intents_service,
        )
    )
    app.include_router(
        create_agent_store_router(
            identity_resolver=product_identity_resolver,
            service=agent_store_service,
        )
    )
    app.include_router(create_agent_execution_router(registry=agent_execution_registry))
    app.include_router(create_agent_runtime_router(service=agent_runtime_service))
    app.include_router(
        create_manager_memory_router(
            identity_resolver=product_identity_resolver,
            service=manager_memory_service,
        )
    )
    app.include_router(
        create_manager_interaction_router(
            identity_resolver=product_identity_resolver,
            service=manager_interaction_service,
        )
    )
    app.include_router(
        create_manager_task_feedback_router(
            identity_resolver=product_identity_resolver,
            service=manager_task_feedback_service,
        )
    )
    app.include_router(
        create_manager_conversation_drafts_router(
            identity_resolver=product_identity_resolver,
            service=manager_conversation_drafts_service,
        )
    )
    app.include_router(
        create_manager_activity_router(
            identity_resolver=product_identity_resolver,
            service=manager_activity_service,
        )
    )
    app.include_router(
        create_manager_goal_progress_router(
            identity_resolver=product_identity_resolver,
            service=manager_goal_progress_service,
        )
    )
    app.include_router(
        create_manager_attestations_router(
            identity_resolver=product_identity_resolver,
            service=manager_completion_confirmation_service,
        )
    )
    app.include_router(
        create_manager_questions_router(
            identity_resolver=product_identity_resolver,
            service=manager_questions_service,
        )
    )
    app.include_router(
        create_manager_responsibilities_router(
            identity_resolver=product_identity_resolver,
            service=manager_responsibilities_service,
        )
    )
    app.include_router(
        create_manager_morning_check_router(
            identity_resolver=product_identity_resolver,
            service=manager_morning_check_service,
        )
    )
    app.include_router(
        create_connection_settings_router(
            identity_resolver=product_identity_resolver,
            service=connection_settings_service,
        )
    )
    app.include_router(
        create_store_workflows_router(
            identity_resolver=product_identity_resolver,
            service=store_workflows_service,
        )
    )
    app.include_router(
        create_manager_conversations_router(
            identity_resolver=product_identity_resolver,
            service=manager_conversations_service,
            processing_configured=manager_message_processing_ready,
            processing_delayed=manager_worker_delayed_probe,
        )
    )
    app.include_router(
        create_notification_preference_router(
            identity_resolver=product_identity_resolver,
            service=notification_preference_service,
        )
    )
    app.include_router(
        create_invitation_router(
            identity_resolver=product_identity_resolver,
            service=invitation_service,
            # 🔒 수락자는 아직 테넌트가 없다 — 그것이 초대의 정의다. `workspaces/provisional`
            #    다음으로 user-scope 를 쓰는 두 번째이자 마지막 자리다.
            user_scope_resolver=user_scope_resolver,
            acceptance=invitation_acceptance,
        )
    )
    app.include_router(
        create_schedule_router(
            identity_resolver=product_identity_resolver,
            service=schedule_service,
        )
    )
    app.include_router(
        create_declaration_inbox_router(
            identity_resolver=product_identity_resolver,
            service=declaration_inbox_service,
        )
    )
    app.include_router(
        create_document_revision_router(
            identity_resolver=product_identity_resolver,
            service=document_revision_service,
        )
    )
    app.include_router(
        create_operation_standards_router(
            identity_resolver=product_identity_resolver,
            service=work_plan_authoring_service,
        )
    )
    app.include_router(
        create_operation_session_router(
            identity_resolver=product_identity_resolver,
            service=operation_session_service,
        )
    )
    # PLAN_44 Phase 2: 에이전트 층 표면(`/v1/agent-runs`·`/v1/deep-agent-jobs`·
    # `/v1/agent-memory`) 라우터 등록 해제. 구현 파일 삭제는 Phase 3.6.
    return app


# ⚠️ 여기서 `.env`를 로드하지 **않는다**. 한 번 넣어봤다가 되돌렸다:
# 이 모듈은 uvicorn의 진입점이지만 동시에 테스트가 `create_app`을 쓰려고 import하는
# 모듈이기도 하다. 모듈 수준 로딩은 **import 부수효과**라서 테스트 프로세스의 env를
# 오염시켰고, `test_prod_probe_...`가 model_gateway를 "설정됨"으로 보게 만들었다
# (실측 — 단독으로는 통과, `test_product_api.py` 뒤에서는 실패).
#
# 로컬에서 `.env`를 물려 서버를 띄우려면 실행 쪽에서 준다:
#     uv run --env-file .env uvicorn src.infrastructure.api.main:app
# 배포는 애초에 파일이 아니라 Secret Manager/Cloud Run env로 주입한다.
# 라이브 테스트만 예외적으로 `conftest.pytest_configure`에서 `load_local_env()`를 부른다.

# 🔒 로깅 설정은 **`create_app` 이 아니라 여기**서 한다. root 로거를 바꾸는 것은 프로세스
#    전역 부수효과라, 앱 팩토리 안에 두면 그 팩토리를 부르는 테스트들이 서로의 로깅을
#    갈아엎는다. 진입점에서만 한 번 부른다.
#
# 🔴 이것을 넣기 전까지 접근 로그는 **한 줄도 나온 적이 없었다** (2026-09-03 실측).
#    root 레벨이 WARNING 이고 핸들러가 0개였다. uvicorn 은 자기 로거 셋만 설정한다.
configure_json_logging(service="storeos-api")


def _default_remote_runtime() -> Any:
    from src.infrastructure.composition.remote_execution_runtime import (
        build_remote_execution_runtime,
    )

    return build_remote_execution_runtime()


def _default_app() -> FastAPI:
    from src.infrastructure.deployment_scope import TRIAL_SCOPE, deployment_scope

    if deployment_scope() == TRIAL_SCOPE:
        return create_app()
    return create_app(
        tick_secret=build_tick_auth_secret(),
        tick_token_verifier=build_tick_token_verifier(),
        plan40_feature_flags=Plan40FeatureFlags.from_env(os.environ),
        agent_execution_registry=_remote_registry,
        agent_runtime_service=None
        if _remote_execution is None
        else _remote_execution.port_service(_remote_registry),
    )


_remote_execution = _default_remote_runtime()
_remote_registry = None if _remote_execution is None else _remote_execution.registry()
app = _default_app()
