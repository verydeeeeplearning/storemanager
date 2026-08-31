"""api 컨테이너 ASGI 앱 — PLAN_34 A.2 (`src.infrastructure.api.main:app`).

`/healthz`(liveness)·`/readyz`(readiness)를 기존 결정론 계약(`deploy.contracts`)에 위임한다.
실제 외부 어댑터(Supabase·checkpointer·ModelGateway·KP DB) probe는 어댑터 배선 시
composition root에서 `readiness_probe`로 주입한다 — 그 전까지는 liveness 수준 readiness.
`POST /tick`(자율 루프 구동 — PLAN_34 §3.2)은 Cloud Scheduler가 주기 호출한다. tick_runner는
composition root에서 주입하며 미설정(개발·DB 없음)이면 503(not configured). 멱등은 run_tick이 보장.
"""

from __future__ import annotations

import hmac
import logging
import os
import signal
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any
from uuid import UUID

import jwt
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductAction, ProductIdentity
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
from src.infrastructure.api.assistant import AssistantService, create_assistant_router
from src.infrastructure.api.auth import IdentityResolver, resolve_product_identity
from src.infrastructure.api.automation import (
    PostgresAutomationService,
    create_automation_router,
)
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
from src.infrastructure.api.eval_promotion import (
    PostgresEvalPromotionService,
    create_eval_promotion_router,
)
from src.infrastructure.api.feature_flags import (
    Plan40FeatureFlags,
    required_plan40_flag,
)
from src.infrastructure.api.finance import PostgresFinanceService, create_finance_router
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
from src.infrastructure.api.operations import (
    PostgresOperationsService,
    create_operations_router,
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
from src.infrastructure.api.schedules import (
    PostgresScheduleService,
    create_schedule_router,
)
from src.infrastructure.api.standards import (
    StandardCardService,
    create_standards_router,
)
from src.infrastructure.app_env import is_prod
from src.infrastructure.composition import (
    build_assistant_service,
    build_automation_service,
    build_control_plane_service,
    build_customer_case_service,
    build_dashboard_service,
    build_eval_promotion_service,
    build_finance_service,
    build_grant_service,
    build_growth_service,
    build_incident_service,
    build_internal_operations_service,
    build_invitation_acceptance_service,
    build_invitation_service,
    build_knowledge_upload_service,
    build_manager_service,
    build_notification_preference_service,
    build_onboarding_service,
    build_operation_session_service,
    build_operations_service,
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
    build_tick_runtime,
    build_tick_token_verifier,
    build_trace_exporter,
    build_user_scope_resolver,
    build_workspace_provisioning_service,
    trace_sink_ready,
)
from src.infrastructure.deploy.contracts import (
    DependencyStatus,
    ProbeResult,
    healthz,
    readyz,
)
from src.infrastructure.kernel.approval_reader import (
    ApprovalNotFound,
    ApprovalStateConflict,
)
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


def _body(result: ProbeResult) -> dict[str, object]:
    return {
        "status": result.status,
        "checked": list(result.checked_dependencies),
        "failed": list(result.failed_dependencies),
    }


def _install_drain_handler(app: FastAPI, trace_exporter: Any) -> None:
    """SIGTERM → accepting_traffic=False + trace span drain (graceful drain, PLAN_34 §3.5).

    신규 트래픽·claim 중단 후, BatchSpanProcessor 버퍼를 force_flush/shutdown으로 비운다(감사
    otel-flush: scale-to-zero에 trailing span 유실 방지). drain은 어떤 실패에도 종료를 막지 않는다.
    """

    def _drain(*_: object) -> None:
        app.state.accepting_traffic = False
        try:
            trace_exporter.force_flush()
            trace_exporter.shutdown()
        except Exception as exc:  # noqa: BLE001 — drain은 flush 실패로도 종료를 차단하지 않는다
            _log.warning("trace drain flush 실패(무시): %s", exc)
        # 풀을 닫는 것은 span flush **뒤**다 — flush가 커넥션을 쓸 수 있다(PLAN_51 Phase 2).
        from src.infrastructure.composition import close_connection_pools

        close_connection_pools()

    app.state._drain = _drain  # 테스트/명시 호출용
    try:
        signal.signal(signal.SIGTERM, _drain)
    except (ValueError, OSError):
        pass  # 비-메인 스레드(테스트 등)에서는 시그널 등록 불가 — 무시.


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
    assistant_service: AssistantService | None = None,
    invitation_acceptance: PostgresInvitationAcceptanceService | None = None,
    schedule_service: PostgresScheduleService | None = None,
    operation_session_service: PostgresOperationSessionService | None = None,
    pos_webhook_service: PostgresPosWebhookService | None = None,
    review_webhook_service: ReviewWebhookService | None = None,
    dashboard_service: PostgresDashboardService | None = None,
    manager_service: PostgresManagerService | None = None,
    customer_case_service: PostgresCustomerCaseService | None = None,
    growth_service: PostgresGrowthService | None = None,
    mcp_runtime: Any | None = None,
    sandbox_runtime: Any | None = None,
    runtime_artifact_resolver: RuntimeArtifactResolver | None = None,
    plan40_feature_flags: Plan40FeatureFlags | None = None,
) -> FastAPI:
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
    if assistant_service is None:
        assistant_service = build_assistant_service()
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
    if pos_webhook_service is None:
        pos_webhook_service = build_pos_webhook_service()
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
    if tick_runner is None:
        tick_runner = build_tick_runtime(
            mcp_runtime=mcp_runtime,
            sandbox_runtime=sandbox_runtime,
            trace_exporter=trace_exporter,
            artifact_resolver=runtime_artifact_resolver,
        )
    app = FastAPI(title="Store OS API", version="0.1.0")
    app.state.accepting_traffic = True
    app.state.trace_exporter = trace_exporter
    app.state.mcp_runtime = mcp_runtime
    app.state.sandbox_runtime = sandbox_runtime
    app.state.runtime_artifact_resolver = runtime_artifact_resolver
    app.state.plan40_feature_flags = plan40_feature_flags
    _install_drain_handler(app, trace_exporter)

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

    @app.middleware("http")
    async def _access_log(request: Request, call_next: Any) -> Any:
        # method/path/status/duration만 — Authorization 등 헤더·바디는 절대 로깅하지 않는다.
        start = time.monotonic()
        response = await call_next(request)
        _log.info(
            "access method=%s path=%s status=%s dur_ms=%d",
            request.method,
            request.url.path,
            response.status_code,
            int((time.monotonic() - start) * 1000),
        )
        return response

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        # 내부 traceback/메시지는 절대 응답에 노출하지 않고 server-side로만 로깅(safe 500).
        _log.exception("unhandled error: %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500, content={"status": "error", "detail": "internal_error"}
        )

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

    def _internal_request_authorized(request: Request) -> bool:
        if tick_secret is None and tick_token_verifier is None:
            # 인증 수단 미구성: dev에서만 open. prod 판정이면 무조건 거부 —
            # composition 기동 가드(TICK_SHARED_SECRET 강제)와 요청 경로 가드의 이중화(진단 #11).
            return not is_prod()
        authorization = request.headers.get("Authorization", "")
        token = authorization[7:] if authorization.startswith("Bearer ") else ""
        if tick_secret is not None:
            return hmac.compare_digest(token, tick_secret)
        try:
            return bool(tick_token_verifier and tick_token_verifier(token))
        except Exception:  # noqa: BLE001 -- authentication fails closed
            return False

    @app.get("/healthz")
    def _liveness(response: Response) -> dict[str, object]:
        result = healthz()
        response.status_code = result.status_code
        return _body(result)

    @app.get("/readyz")
    def _readiness(request: Request, response: Response) -> dict[str, object]:
        if not _internal_request_authorized(request):
            response.status_code = 401
            return {"status": "unauthorized"}
        result = readyz(
            list(readiness_probe()),
            accepting_traffic=bool(app.state.accepting_traffic),
        )
        response.status_code = result.status_code
        return _body(result)

    @app.post("/tick")
    def _tick(request: Request, response: Response) -> dict[str, object]:
        # app-level 인증(defense-in-depth, IAM/OIDC 위) — drain/config보다 先(익명 상태누설 금지).
        # tick_secret=None이면 dev open(하위호환). compare_digest로 timing-safe 비교.
        if not _internal_request_authorized(request):
            response.status_code = 401
            return {"status": "unauthorized"}
        # drain 중이면 새 claim 금지(graceful drain — 진행 중 run은 다음 인스턴스가 resume).
        if not app.state.accepting_traffic:
            response.status_code = 503
            return {"status": "draining"}
        if tick_runner is None:
            response.status_code = 503
            return {"status": "tick_not_configured"}
        result = tick_runner()
        if result.get("errors"):
            response.status_code = 500
            return {**result, "status": "tick_errors"}
        return {**result, "status": "ok"}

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
        create_assistant_router(
            identity_resolver=product_identity_resolver,
            service=assistant_service,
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

app = create_app(
    tick_secret=build_tick_auth_secret(),
    tick_token_verifier=build_tick_token_verifier(),
    plan40_feature_flags=Plan40FeatureFlags.from_env(os.environ),
)
