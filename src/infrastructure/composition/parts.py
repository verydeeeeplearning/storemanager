"""composition root · 부품 조각 - 개별 어댑터와 작은 서비스를 만든다 (ARCH-5, 2026-09-05).

호출 계층 L0~L1 이다. `config` 만 부르고 `runtime` 은 부르지 않는다. 여기 있는 함수는
각각 **하나의 외부 부품**을 만든다(드라이버·저장소·게이트웨이·정책 등).

공개 표면은 `src.infrastructure.composition` 패키지다.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

from src.domain.errors import AgentRuntimeUnavailable, InvalidValue
from src.domain.services.capability_catalog import (
    DEFAULT_REQUIRED_CAPABILITIES,
    STAGED_ADMISSION_CANDIDATES,
    require_agent_run_capability,
)
from src.infrastructure.app_env import env_int, env_text
from src.infrastructure.app_env import is_prod as canonical_is_prod
from src.infrastructure.batch_env import (
    SERVICE_DSN_ENV,
    ServiceConnFactory,
    resolve_service_dsn,
)
from src.infrastructure.composition import config
from src.infrastructure.onboarding_config import grace_policy_from_env

if TYPE_CHECKING:
    from src.application.use_cases.manager_conversations import ManagerConversations
    from src.application.use_cases.manager_intents import ManagerIntents
    from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
    from src.domain.interfaces.ports import (
        DeclarationInboxPort,
        ManagerDecisionRepositoryPort,
        ManagerEventRepositoryPort,
        ManagerIntelligencePort,
        ManagerIntentAcceptancePort,
        ManagerIntentFamilyRepositoryPort,
        ManagerIntentRepositoryPort,
        ManagerInterpretationRepositoryPort,
        ManagerMessageInputSourcePort,
        ManagerMessageProcessingPort,
        ManagerResponsibilityRepositoryPort,
        ManagerWorkEvidencePort,
        ModelGatewayPort,
        RunContext,
        ToolRegistryPort,
        WorkPlanAuthoringPort,
    )
    from src.domain.services.manager_next_check_display import NextCheckConsumerState
    from src.infrastructure.api.automation import PostgresAutomationService
    from src.infrastructure.api.control_plane import PostgresControlPlaneService
    from src.infrastructure.api.customer_cases import PostgresCustomerCaseService
    from src.infrastructure.api.dashboard import PostgresDashboardService
    from src.infrastructure.api.finance import PostgresFinanceService
    from src.infrastructure.api.grants import PostgresGrantService
    from src.infrastructure.api.growth import PostgresGrowthService
    from src.infrastructure.api.incidents import PostgresIncidentService
    from src.infrastructure.api.internal_operations import (
        PostgresInternalOperationsService,
    )
    from src.infrastructure.api.manager import PostgresManagerService
    from src.infrastructure.api.operation_sessions import (
        PostgresOperationSessionService,
    )
    from src.infrastructure.api.pos_reconciliation import (
        PostgresPosReconciliationService,
    )
    from src.infrastructure.api.pos_webhooks import PostgresPosWebhookService
    from src.infrastructure.api.schedules import PostgresScheduleService
    from src.infrastructure.governance.store import PostgresGovernanceService
    from src.infrastructure.persistence.manager_case_repository import (
        PostgresManagerCaseRepository,
    )
    from src.infrastructure.persistence.manager_decision_repository import (
        PostgresManagerDecisionRepository,
    )
    from src.infrastructure.persistence.manager_instruction_conflict_repository import (
        PostgresManagerInstructionConflictRepository,
    )
    from src.infrastructure.persistence.manager_intent_repository import (
        PostgresManagerIntentRepository,
    )
    from src.infrastructure.persistence.manager_message_processing import (
        PostgresManagerMessageProcessingRepository,
    )
    from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver

_log = logging.getLogger(__name__)


def _runtime_required_capabilities() -> tuple[str, ...]:
    capabilities = tuple(
        value.strip()
        for value in os.environ.get(
            "RUNTIME_REQUIRED_CAPABILITIES", ",".join(DEFAULT_REQUIRED_CAPABILITIES)
        ).split(",")
        if value.strip()
    )
    if not capabilities or len(set(capabilities)) != len(capabilities):
        raise RuntimeError("RUNTIME_REQUIRED_CAPABILITIES must be non-empty and unique")
    for capability in capabilities:
        try:
            require_agent_run_capability(capability)
        except InvalidValue as exc:
            raise RuntimeError(
                "RUNTIME_REQUIRED_CAPABILITIES contains a non-runnable capability"
            ) from exc
    return capabilities


def build_runtime_artifact_resolver(
    *, required: bool | None = None
) -> RuntimeArtifactResolver | None:
    """Load the immutable artifact allowlist bound to this exact service revision."""

    required = config._is_prod() if required is None else required
    raw = os.environ.get("RUNTIME_ARTIFACT_MANIFEST_JSON", "")
    service_version = os.environ.get("SERVICE_VERSION", "").strip()
    if not raw:
        if required:
            raise RuntimeError(
                "runtime requires RUNTIME_ARTIFACT_MANIFEST_JSON and SERVICE_VERSION"
            )
        return None
    if not service_version:
        raise RuntimeError(
            "RUNTIME_ARTIFACT_MANIFEST_JSON and SERVICE_VERSION must be configured together"
        )
    from src.infrastructure.runtime.artifacts import (
        RuntimeArtifactManifestError,
        RuntimeArtifactResolver,
        load_runtime_artifact_manifest,
    )
    from src.infrastructure.runtime.executable_digest import current_executable_digest

    try:
        executable_digest = current_executable_digest()
        resolver = RuntimeArtifactResolver(
            load_runtime_artifact_manifest(
                raw,
                expected_deployment_id=service_version,
                expected_executable_digest=executable_digest,
            )
        )
        resolver.validate_readiness(
            expected_deployment_id=service_version,
            required_capabilities=_runtime_required_capabilities(),
        )
    except RuntimeArtifactManifestError as exc:
        raise RuntimeError("runtime artifact manifest is invalid for this revision") from exc
    return resolver


#: Identity Platform 프로젝트 id. 있으면 인증 공급자가 그쪽이다 (PLAN_63 D63-01).
IDENTITY_PLATFORM_PROJECT_ENV = "IDENTITY_PLATFORM_PROJECT_ID"


def _auth_token_verifier() -> Any | None:
    """토큰 검증기 — **공급자를 고르는 단 한 곳**이다 (PLAN_63 Phase B).

    🔴 **스위치가 둘이면 반쪽 이관이 성립한다.** 검증은 Identity Platform 으로 하는데
    소속 쓰기는 Supabase 로 가는 상태가 조용히 만들어지고, 그때 증상은 *"로그인은 되는데
    권한이 없다"* 다 — 원인이 인증도 인가도 아닌 **배선**이라 추적이 가장 어긋난다.
    그래서 검증기와 디렉터리가 **같은 판단**(`_identity_platform_project()`)을 읽는다.

    🔒 두 verify 메서드는 **같은 객체**에서 나온다. 별도로 만들면 설정이 두 출처가 되고,
    한쪽만 갱신됐을 때 한 경로만 조용히 죽는다.
    """
    project_id = os.environ.get(IDENTITY_PLATFORM_PROJECT_ENV, "").strip()
    if project_id:
        from src.infrastructure.auth.identity_platform_jwt import (
            IdentityPlatformJWTVerifier,
        )

        return IdentityPlatformJWTVerifier(project_id=project_id)

    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_PUBLISHABLE_KEY") or os.environ.get("SUPABASE_ANON_KEY")
    if not url or not key:
        return None
    from src.infrastructure.auth.supabase_jwt import SupabaseJWTVerifier

    return SupabaseJWTVerifier(url, key)


def build_product_identity_resolver() -> Callable[[str], object] | None:
    """토큰 → 제품 신원. 미설정 시 product API는 503으로 fail-closed."""
    verifier = _auth_token_verifier()
    return None if verifier is None else verifier.verify


def build_user_scope_resolver() -> Callable[[str], object] | None:
    """테넌트 이전(user-scope) verifier — `workspaces/provisional` **전용** (PLAN_49 M1.1).

    🔒 `build_product_identity_resolver` 와 **같은 verifier 객체**의 다른 메서드다.
    완화되는 것은 소속 요구 하나뿐이라는 사실이 여기서 보인다.
    """
    verifier = _auth_token_verifier()
    return None if verifier is None else verifier.verify_user_scope


SUPABASE_SERVICE_ROLE_KEY_ENV = "SUPABASE_SERVICE_ROLE_KEY"


def _auth_directory() -> Any | None:
    """소속을 인증 공급자에 적는 어댑터 — 검증기와 **같은 판단**을 읽는다.

    🔒 `_auth_token_verifier` 와 이 함수가 다른 조건을 보면 반쪽 이관이 성립한다
    (`_auth_token_verifier` docstring). 그래서 둘 다 `IDENTITY_PLATFORM_PROJECT_ID` 를
    먼저 보고, 없을 때만 Supabase 로 내려간다.
    """
    project_id = os.environ.get(IDENTITY_PLATFORM_PROJECT_ENV, "").strip()
    if project_id:
        from src.infrastructure.auth.identity_platform_directory import (
            IdentityPlatformAuthDirectory,
        )

        return IdentityPlatformAuthDirectory(project_id=project_id)

    url = os.environ.get("SUPABASE_URL", "").strip()
    admin_key = os.environ.get(SUPABASE_SERVICE_ROLE_KEY_ENV, "").strip()
    if not url or not admin_key:
        return None
    from src.infrastructure.auth.supabase_directory import SupabaseAuthDirectory

    return SupabaseAuthDirectory(url, admin_key)


#: 소속 쓰기 공급자가 하나도 설정되지 않았을 때 prod 가 내는 말.
_NO_AUTH_DIRECTORY = (
    f"{IDENTITY_PLATFORM_PROJECT_ENV}, or SUPABASE_URL and {SUPABASE_SERVICE_ROLE_KEY_ENV}"
)


def build_workspace_provisioning_service() -> Any | None:
    """가입 직후 TRIAL 워크스페이스 생성 (PLAN_49 M1.1 · `23` §2.1·[L3]).

    🔒 **서비스 롤 DSN 이 필수다.** `tenants` 는 FORCE RLS 이고 정책이 `id = app.tenant_id`
    라, app 롤로는 "아직 없는 테넌트"를 만들 수 없다. 폴백을 두면 조립이 조용히 실패한다.

    🔒 **Admin 키가 없으면 조립하지 않는다.** 키 없이 세우면 테넌트는 만들어지는데
    토큰은 영원히 그것을 모르는 계정이 생긴다 — 사용자에게는 401 로만 보인다.
    """
    service_dsn = resolve_service_dsn()
    directory = _auth_directory()

    if not service_dsn:
        if config._is_prod():
            raise RuntimeError(
                "APP_ENV=prod requires a service-role DSN for workspace provisioning "
                f"({' or '.join(SERVICE_DSN_ENV)})"
            )
        return None
    if directory is None:
        if config._is_prod():
            raise RuntimeError(
                f"APP_ENV=prod requires {_NO_AUTH_DIRECTORY} for workspace provisioning"
            )
        return None

    from src.infrastructure.api.onboarding import PostgresWorkspaceProvisioningService

    return PostgresWorkspaceProvisioningService(
        ServiceConnFactory(service_dsn),
        auth_directory=directory,
    )


def build_notification_preference_service() -> Any | None:
    """`E5e` 알림 수신 설정 — 본인 것만 읽고 쓰므로 app 롤로 충분하다."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.notification_preferences import (
        PostgresNotificationPreferenceService,
    )

    return PostgresNotificationPreferenceService(lambda: psycopg.connect(dsn))


def build_invitation_service() -> Any | None:
    """F0 초대 **발급·목록·취소** — 발급자는 이미 테넌트 소속이라 app 롤로 충분하다."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.invitations import PostgresStaffInvitationService

    return PostgresStaffInvitationService(lambda: psycopg.connect(dsn))


def build_invitation_acceptance_service() -> Any | None:
    """F0 초대 **수락** — `build_workspace_provisioning_service` 와 같은 요구사항이다.

    🔒 **서비스 롤 DSN 과 Admin 키가 둘 다 필요하다.** 수락은 `users` 행을 만들고
    `app_metadata` 를 적는다 — 전자는 FORCE RLS 라 GUC 에 넣을 값이 아직 없고(그 값을
    정하는 것이 이 쓰기다), 후자가 없으면 DB 에는 직원인데 토큰은 영원히 모르는 계정이
    남는다. 둘 중 하나만 있으면 조립하지 않는다 — **반쪽 성공이 가장 나쁘다.**
    """
    service_dsn = resolve_service_dsn()
    directory = _auth_directory()

    if not service_dsn:
        if config._is_prod():
            raise RuntimeError(
                "APP_ENV=prod requires a service-role DSN for invitation acceptance "
                f"({' or '.join(SERVICE_DSN_ENV)})"
            )
        return None
    if directory is None:
        if config._is_prod():
            raise RuntimeError(
                f"APP_ENV=prod requires {_NO_AUTH_DIRECTORY} for invitation acceptance"
            )
        return None

    from src.infrastructure.api.invitations import PostgresInvitationAcceptanceService

    return PostgresInvitationAcceptanceService(
        ServiceConnFactory(service_dsn),
        auth_directory=directory,
    )


def build_product_action_stager() -> Callable[[object, object], object] | None:
    """검증된 product action과 승인 요청을 한 tenant 트랜잭션에 staging한다."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.product_approvals import PostgresProductApprovalService

    service = PostgresProductApprovalService(lambda: psycopg.connect(dsn))
    return cast(Callable[[object, object], object], service.stage)


def build_product_approval_service() -> object | None:
    """HITL approval queue + atomic resume/reject service."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.product_approvals import PostgresProductApprovalService
    from src.infrastructure.api.schedules import PostgresScheduleService

    def connect() -> Any:
        return psycopg.connect(dsn)

    schedules = PostgresScheduleService(connect)
    owner = build_manager_contact_preparations(conn_factory=connect, schedules=schedules)
    return PostgresProductApprovalService(connect, manager_contact_owner=owner)


_AUTO_MANAGER_SOURCES = object()


def build_runtime_tool_registry(
    mcp_runtime: Any | None = None, *, manager_sources: Any = _AUTO_MANAGER_SOURCES
) -> ToolRegistryPort:
    """Build the canonical registry used by both run freeze and active execution."""

    from src.infrastructure.kernel.capability_sensors import CONTEXT_SENSOR_TOOL_NAMES
    from src.infrastructure.kernel.policy_hook import StaticToolRegistry
    from src.infrastructure.runtime.tool_execution import LOCAL_SYNC_TOOL_NAMES

    local_names = [
        *LOCAL_SYNC_TOOL_NAMES,
        *CONTEXT_SENSOR_TOOL_NAMES,
        "schedule_confirm",
        "schedule_vacancy_inquire",
    ]
    if manager_sources is _AUTO_MANAGER_SOURCES:
        manager_sources = build_manager_work_sources()
    if manager_sources is not None:
        from src.domain.services.manager_workload_catalog import MANAGER_TOOL_NAMES

        local_names.extend(MANAGER_TOOL_NAMES)
    if os.environ.get("SANDBOX_ENABLED", "").lower() in {"1", "true", "on"}:
        local_names.append("sandbox_execute")
    local_registry = StaticToolRegistry().bind_executables(local_names)
    if mcp_runtime is None:
        return local_registry
    from src.infrastructure.mcp import CompositeToolRegistry

    remote_names = {
        tool.exposed_name for server in mcp_runtime.manifest.servers for tool in server.tools
    }
    collisions = sorted(
        name for name in remote_names if local_registry.resolve(name, "") is not None
    )
    if collisions:
        raise RuntimeError(
            "MCP exposed tool names collide with the local registry: " + ",".join(collisions)
        )

    return CompositeToolRegistry((local_registry, cast(Any, mcp_runtime.gateway.registry)))


def build_automation_service() -> PostgresAutomationService | None:
    """PLAN_07 local registry/review inbox path; no scheduler or event-bus worker."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.automation import PostgresAutomationService

    return PostgresAutomationService(lambda: psycopg.connect(dsn))


def build_control_plane_service() -> PostgresControlPlaneService | None:
    """PLAN_08 internal control-plane service; DB 미설정 시 API는 fail-closed한다."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.control_plane import PostgresControlPlaneService

    return PostgresControlPlaneService(lambda: psycopg.connect(dsn))


def build_governance_service() -> PostgresGovernanceService | None:
    """PLAN_66 GOV-01~03 governance ledger; DB 미설정 시 API는 fail-closed한다."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.governance.store import PostgresGovernanceService

    service_dsn = resolve_service_dsn()
    return PostgresGovernanceService(
        lambda: psycopg.connect(dsn),
        service_conn_factory=ServiceConnFactory(service_dsn) if service_dsn else None,
        storage=cast(Any, build_storage_adapter() or build_local_file_storage()),
    )


def build_redacted_summary_service() -> Any:
    """PLAN_50 정제 요약 저장소; DB 미설정 시 fail-closed(503)."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.redacted_summaries import PostgresRedactedSummaryService

    return PostgresRedactedSummaryService(lambda: psycopg.connect(dsn))


def build_declaration_inbox_service() -> DeclarationInboxPort | None:
    """Build the actor-scoped distribution inbox with app-role RLS."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.persistence.declaration_inbox import (
        PostgresDeclarationInboxService,
    )

    return PostgresDeclarationInboxService(lambda: psycopg.connect(dsn))


def build_work_plan_authoring_service() -> WorkPlanAuthoringPort | None:
    """HQ manual authoring under the authenticated actor and app-role RLS."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.persistence.work_plan_authoring import (
        PostgresWorkPlanAuthoringService,
    )

    return PostgresWorkPlanAuthoringService(lambda: psycopg.connect(dsn))


def build_document_revision_service():
    """Human source/review operations use the same app-role identity boundary."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.persistence.document_revisions import (
        PostgresDocumentRevisions,
    )

    return PostgresDocumentRevisions(lambda: psycopg.connect(dsn))


def build_standard_card_service() -> Any:
    """PLAN_61 확인 카드 서비스; DB 미설정 시 fail-closed(503).

    ⚠️ **`app` DSN 을 쓴다** — 부트스트랩·파생과 달리 여기에는 **사람 행위자가 있다.**
    그래서 RLS 가 세 번째 겹으로 걸린다(`0103` 의 `WITH CHECK`). service-role 로 열면
    그 겹이 통째로 사라지고, 남는 것은 우리 코드의 allowlist 뿐이다.
    """
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.standards import StandardCardService

    return StandardCardService(lambda: psycopg.connect(dsn))


def build_growth_service() -> PostgresGrowthService | None:
    """PLAN_12~14/17 local-only growth drafts; DB 미설정 시 fail-closed."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.growth import PostgresGrowthService

    return PostgresGrowthService(lambda: psycopg.connect(dsn))


def build_internal_operations_service() -> PostgresInternalOperationsService | None:
    """PLAN_15/16/18/19 internal operations service; DB 미설정 시 fail-closed."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.internal_operations import (
        PostgresInternalOperationsService,
    )

    return PostgresInternalOperationsService(lambda: psycopg.connect(dsn))


def build_pos_webhook_service() -> PostgresPosWebhookService | None:
    """PLAN_10 local signed webhook service; DB 미설정 시 API는 fail-closed한다."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.pos_webhooks import PostgresPosWebhookService

    secrets: dict[str, str] = {}
    raw = os.environ.get("POS_SECRET_REFS_JSON", "")
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and all(
                isinstance(key, str) and isinstance(value, str) for key, value in parsed.items()
            ):
                secrets = parsed
            else:
                _log.warning("POS_SECRET_REFS_JSON must be a string-to-string object")
        except json.JSONDecodeError:
            _log.warning("POS_SECRET_REFS_JSON is invalid JSON")
    resolver = (lambda ref: secrets.get(ref)) if secrets else None
    return PostgresPosWebhookService(lambda: psycopg.connect(dsn), secret_resolver=resolver)


def build_pos_reconciliation_service() -> PostgresPosReconciliationService | None:
    """PLAN_66 POS-04 append-only operator reconciliation service.

    The reconciliation ledger is a State Plane capability and is composed only
    when the application database is configured.  The API router remains
    fail-closed (503) when the DSN is absent.
    """
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.pos_reconciliation import (
        PostgresPosReconciliationService,
    )

    return PostgresPosReconciliationService(lambda: psycopg.connect(dsn))


def build_review_webhook_service() -> Any | None:
    """GRO-01 외부 리뷰 플랫폼 인입 (진단 A13). DB 미설정 시 API 는 fail-closed 한다.

    🔒 시크릿 해석기를 **못 만들면 `None` 을 준다** — 그러면 `_verify` 가 항상 거짓이라
    서명 없는 인입이 통과하지 못한다. POS 인입과 같은 모양이다.

    ⚠️ 여기서 `resolver=None` 인 채로 서비스를 세우는 것은 의도적이다. 서비스 자체를
    `None` 으로 두면 라우트가 503(*"기능이 없다"*)을 주는데, 실제로는 **연결은 있고
    시크릿만 없는** 상태일 수 있다. 그 둘은 상대 플랫폼에게 다른 뜻이다 —
    503 은 나중에 다시 오라는 말이고 401 은 서명을 고치라는 말이다.
    """
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.review_webhooks import PostgresReviewWebhookService

    secrets: dict[str, str] = {}
    raw = os.environ.get("REVIEW_WEBHOOK_SECRET_REFS_JSON", "")
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and all(
                isinstance(key, str) and isinstance(value, str) for key, value in parsed.items()
            ):
                secrets = parsed
            else:
                _log.warning("REVIEW_WEBHOOK_SECRET_REFS_JSON must be a string-to-string object")
        except json.JSONDecodeError:
            _log.warning("REVIEW_WEBHOOK_SECRET_REFS_JSON is invalid JSON")
    resolver = (lambda ref: secrets.get(ref)) if secrets else None
    return PostgresReviewWebhookService(lambda: psycopg.connect(dsn), secret_resolver=resolver)


def build_dashboard_service() -> PostgresDashboardService | None:
    """PLAN_23 redacted dashboard read model; DB 미설정 시 fail-closed."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.dashboard import PostgresDashboardService

    return PostgresDashboardService(lambda: psycopg.connect(dsn))


def build_finance_service() -> PostgresFinanceService | None:
    """PLAN_40 F05 direct-cost margin read model; fail closed without State Plane DB."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.finance import PostgresFinanceService

    return PostgresFinanceService(lambda: psycopg.connect(dsn))


def build_grant_service() -> PostgresGrantService | None:
    """PLAN_40 F06 official-catalog read model; fail closed without State Plane DB."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.grants import PostgresGrantService

    return PostgresGrantService(lambda: psycopg.connect(dsn))


def build_manager_service() -> PostgresManagerService | None:
    """PLAN_40 F01 read-only manager briefing; fail closed without State Plane DB."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.manager import PostgresManagerService

    return PostgresManagerService(
        lambda: psycopg.connect(dsn),
        next_check_consumer=manager_next_check_consumer,
        instruction_conflicts=build_manager_instruction_conflict_repository(),
    )


def build_manager_conversations_service() -> ManagerConversations | None:
    """Opt-in durable storage. A flag never claims that a processor is running."""
    if os.environ.get("MANAGER_CONVERSATIONS_ENABLED", "").lower() not in {
        "1",
        "true",
        "on",
    }:
        return None
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    policy = os.environ.get("MANAGER_RETENTION_POLICY_REF", "").strip()
    seconds = os.environ.get("MANAGER_RETENTION_SECONDS", "").strip()
    if not policy or not seconds:
        raise RuntimeError("manager conversations require explicit retention policy and duration")
    try:
        duration = int(seconds)
    except ValueError as exc:
        raise RuntimeError("MANAGER_RETENTION_SECONDS must be an integer") from exc
    key = config._required_secret_bytes("MANAGER_CURSOR_SECRET")

    from src.application.use_cases.manager_conversations import ManagerConversations
    from src.domain.services.conversation_cursor import ConversationCursorCodec
    from src.infrastructure.persistence.conversation_access import (
        PostgresManagerConversationAccess,
    )
    from src.infrastructure.persistence.conversation_repository import (
        PostgresManagerConversationRepository,
    )

    connect = config._conn_factory(dsn)
    return ManagerConversations(
        PostgresManagerConversationRepository(connect),
        PostgresManagerConversationAccess(connect),
        cursor_codec=ConversationCursorCodec(key),
        retention_policy_ref=policy,
        retention_seconds=duration,
        # Intake opens only while the tick is configured to process what it accepts.
        processing_ready=manager_message_worker_configured,
    )


def _manager_metadata_settings() -> tuple[str, str, int] | None:
    """Explicit storage settings; independent source/worker admission is not implied."""
    flags = (
        "MANAGER_CONVERSATIONS_ENABLED",
        "MANAGER_MESSAGE_PROCESSING_ENABLED",
        "MANAGER_DECISIONS_ENABLED",
        "MANAGER_INSTRUCTION_CONFLICTS_ENABLED",
    )
    if not any(os.environ.get(flag, "").lower() in {"1", "true", "on"} for flag in flags):
        return None
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    policy = os.environ.get("MANAGER_RETENTION_POLICY_REF", "").strip()
    seconds = os.environ.get("MANAGER_RETENTION_SECONDS", "").strip()
    if not policy or not seconds:
        raise RuntimeError("manager metadata requires explicit retention policy and duration")
    try:
        duration = int(seconds)
    except ValueError as exc:
        raise RuntimeError("MANAGER_RETENTION_SECONDS must be an integer") from exc
    return dsn, policy, duration


def build_manager_event_repository() -> ManagerEventRepositoryPort | None:
    """Construct finite-retention metadata storage; no source consumer is started."""
    settings = _manager_metadata_settings()
    if settings is None:
        return None
    dsn, policy, duration = settings
    from src.infrastructure.persistence.manager_event_repository import (
        PostgresManagerEventRepository,
    )
    from src.infrastructure.persistence.manager_repository_access import (
        PostgresManagerRepositoryAccess,
    )

    return PostgresManagerEventRepository(
        PostgresManagerRepositoryAccess(config._conn_factory(dsn)),
        retention_policy_ref=policy,
        retention_seconds=duration,
    )


def build_manager_responsibility_repository() -> ManagerResponsibilityRepositoryPort | None:
    """Proposed-work storage only. Canonical lifecycle owners and consumers remain gated."""
    settings = _manager_metadata_settings()
    if settings is None:
        return None
    dsn, policy, duration = settings
    from src.infrastructure.persistence.manager_event_repository import (
        PostgresManagerEventRepository,
    )
    from src.infrastructure.persistence.manager_repository_access import (
        PostgresManagerRepositoryAccess,
    )
    from src.infrastructure.persistence.manager_responsibility_repository import (
        PostgresManagerResponsibilityRepository,
    )

    access = PostgresManagerRepositoryAccess(config._conn_factory(dsn))
    return PostgresManagerResponsibilityRepository(
        access,
        PostgresManagerEventRepository(
            access, retention_policy_ref=policy, retention_seconds=duration
        ),
        retention_policy_ref=policy,
        retention_seconds=duration,
    )


def build_manager_decision_repository(
    *, runtime_artifacts: RuntimeArtifactResolver, registry: ToolRegistryPort
) -> ManagerDecisionRepositoryPort | None:
    """Validated decision storage; the runtime supplies its actual artifact/registry owners."""
    if os.environ.get("MANAGER_DECISIONS_ENABLED", "").lower() not in {
        "1",
        "true",
        "on",
    }:
        return None
    settings = _manager_metadata_settings()
    if settings is None:
        return None
    dsn, policy, duration = settings
    try:
        keys = _manager_validation_keys()
        if not env_text("MANAGER_SOURCE_FRESHNESS_SECONDS", ""):
            raise ValueError("explicit source freshness required")
        freshness = env_int("MANAGER_SOURCE_FRESHNESS_SECONDS", 0, minimum=1, maximum=31_536_000)
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            "manager decisions require explicit tenant keys and source freshness"
        ) from exc
    from src.infrastructure.persistence.manager_decision_repository import (
        PostgresManagerDecisionRepository,
    )
    from src.infrastructure.persistence.manager_event_repository import (
        PostgresManagerEventRepository,
    )
    from src.infrastructure.persistence.manager_repository_access import (
        PostgresManagerRepositoryAccess,
    )
    from src.infrastructure.policy.postgres_policy_provider import (
        PostgresPolicyProvider,
    )
    from src.infrastructure.runtime.manager_decision_runtime import (
        ManagerDecisionRuntimeResolver,
    )

    connect = config._conn_factory(dsn)
    access = PostgresManagerRepositoryAccess(connect)
    return PostgresManagerDecisionRepository(
        access,
        PostgresManagerEventRepository(
            access, retention_policy_ref=policy, retention_seconds=duration
        ),
        ManagerDecisionRuntimeResolver(runtime_artifacts, registry),
        PostgresPolicyProvider(connect, registry=registry),
        retention_policy_ref=policy,
        retention_seconds=duration,
        source_freshness_seconds=freshness,
        validation_keys=keys,
    )


def _manager_validation_keys() -> dict[str, bytes]:
    """One configured tenant proof vocabulary; never print keys or derive a fallback."""
    try:
        raw = json.loads(os.environ.get("MANAGER_DECISION_VALIDATION_KEYS_JSON", ""))
        if not isinstance(raw, dict) or not raw:
            raise ValueError("explicit tenant keys required")
        keys = {}
        for tenant, value in raw.items():
            if not isinstance(tenant, str) or str(uuid.UUID(tenant)) != tenant:
                raise ValueError("canonical tenant keys required")
            key = bytes.fromhex(value)
            if len(key) < 32:
                raise ValueError("bounded tenant proof key required")
            keys[tenant] = key
        return keys
    except (ValueError, TypeError) as exc:
        raise RuntimeError("manager metadata requires explicit valid tenant proof keys") from exc


def build_manager_instruction_conflict_repository() -> (
    PostgresManagerInstructionConflictRepository | None
):
    """Opt-in closed human REASSIGN metadata, without admission or conflict resolution."""
    if os.environ.get("MANAGER_INSTRUCTION_CONFLICTS_ENABLED", "").lower() not in {
        "1",
        "true",
        "on",
    }:
        return None
    settings = _manager_metadata_settings()
    if settings is None:
        return None
    dsn, policy, duration = settings
    if not 0 < duration <= 31_536_000 or len(policy) > 512:
        raise RuntimeError("manager instruction metadata requires bounded explicit retention")
    from src.infrastructure.persistence.manager_instruction_conflict_repository import (
        PostgresManagerInstructionConflictRepository,
    )

    return PostgresManagerInstructionConflictRepository(
        config._conn_factory(dsn),
        validation_keys=_manager_validation_keys(),
        retention_seconds=duration,
        retention_policy_ref=policy,
    )


def manager_staged_admission() -> frozenset[str]:
    """PLAN_68 dev/verification-only mgr01 run admission; production cannot opt in.

    🔒 The capability catalog keeps mgr01 staged. This set is the only way to admit it.
    `build_tick_runtime` calls this first at startup, so a production tick configured
    with the dev value refuses to start instead of ignoring it.
    """
    value = os.environ.get("MANAGER_RUN_ADMISSION", "").strip()
    if value in {"", "none"}:
        return frozenset()
    if value != "dev":
        raise RuntimeError("MANAGER_RUN_ADMISSION must be 'dev', 'none' or unset")
    if config._is_prod():
        raise RuntimeError("MANAGER_RUN_ADMISSION=dev is forbidden in production")
    return STAGED_ADMISSION_CANDIDATES


#: Settings the tick needs to assemble the manager message runtime (checked without connecting).
_MANAGER_WORKER_SETTINGS = (
    "MANAGER_MESSAGE_MAINTENANCE_DSN",
    "RUNTIME_CANARY_SALT_VERSION",
    "RUNTIME_ARTIFACT_MANIFEST_JSON",
    "SERVICE_VERSION",
    "MANAGER_RETENTION_POLICY_REF",
    "MANAGER_RETENTION_SECONDS",
    "MANAGER_DECISION_VALIDATION_KEYS_JSON",
    "MANAGER_SOURCE_FRESHNESS_SECONDS",
)
_MANAGER_WORKER_FLAGS = (
    "MANAGER_MESSAGE_PROCESSING_ENABLED",
    "MANAGER_INTENTS_ENABLED",
    "MANAGER_DECISIONS_ENABLED",
)


def _flag_enabled(name: str) -> bool:
    return os.environ.get(name, "").lower() in {"1", "true", "on"}


def manager_message_worker_configured() -> bool:
    """Whether this deployment's tick is configured to process accepted messages.

    Checks, without connecting, every setting `build_manager_message_runtime` needs
    to assemble, so message intake does not open while the tick would build nothing.
    ⚠️ Configuration only: it proves neither a reachable model gateway nor a tick that
    is currently running. `manager_worker_delayed` (D68-17) owns liveness.
    """
    if "mgr01" not in manager_staged_admission():
        return False
    if not all(_flag_enabled(flag) for flag in _MANAGER_WORKER_FLAGS):
        return False
    return bool(config.state_db_dsn()) and all(
        os.environ.get(name, "").strip() for name in _MANAGER_WORKER_SETTINGS
    )


def build_manager_work_sources(*, conn_factory: Callable[[], Any] | None = None) -> Any | None:
    """Construct current-authority read sources only; no manager run/consumer admission."""
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    if conn_factory is None:
        dsn = config.state_db_dsn()
        if not dsn:
            return None
        conn_factory = config._conn_factory(dsn)
    from src.infrastructure.runtime.manager_work_sources import (
        PostgresManagerWorkSources,
    )

    return PostgresManagerWorkSources(
        conn_factory,
        expected_grant_sources=_WATCHED_SOURCE_IDS,
        source_stale_after=_SOURCE_STALE_AFTER,
    )


def build_manager_message_input_source(
    *, processing: PostgresManagerMessageProcessingRepository
) -> ManagerMessageInputSourcePort | None:
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.infrastructure.persistence.manager_message_input import (
        PostgresManagerMessageInputSource,
    )

    if not env_text("MANAGER_SOURCE_FRESHNESS_SECONDS", ""):
        raise RuntimeError("manager input requires explicit source lifetime")
    lifetime = env_int("MANAGER_SOURCE_FRESHNESS_SECONDS", 0, minimum=1, maximum=31_536_000)
    return PostgresManagerMessageInputSource(processing, input_ttl_seconds=lifetime)


def build_manager_intelligence(
    *,
    context: RunContext,
    gateway: ModelGatewayPort,
    source_validator: Callable[[ManagerIntelligenceInput, str], datetime] | None = None,
) -> ManagerIntelligencePort | None:
    """Bind a resolver-supplied run; no source/run producer or worker readiness implied."""
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    if (
        context.capability != "mgr01"
        or context.policy.data_classification_policy_ref != "manager-dc-v1"
    ):
        raise InvalidValue("manager intelligence requires its actual runtime/privacy profile")
    if not callable(source_validator):
        raise InvalidValue("manager intelligence requires a current source validator")
    from src.infrastructure.agents.manager_intelligence import (
        GatewayManagerIntelligence,
    )

    return GatewayManagerIntelligence(context, gateway, source_validator=source_validator)


def build_manager_run_producer(*, inputs: ManagerMessageInputSourcePort, runs: Any) -> Any | None:
    """Use the supplied canonical run factory; never override staged admission."""
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.infrastructure.runtime.manager_run_producer import (
        PostgresManagerRunProducer,
    )

    return PostgresManagerRunProducer(inputs, runs)


def build_manager_message_run_handoff(
    *, inputs: Any, producer: Any, references: Any = None, preparer: Any = None
) -> Any | None:
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.infrastructure.persistence.manager_message_run_handoff import (
        PostgresManagerMessageRunHandoff,
    )

    return PostgresManagerMessageRunHandoff(
        inputs, producer, references=references, preparer=preparer
    )


def build_process_manager_message(
    *,
    store: Any,
    processing: Any,
    handoff: Any,
    lease_seconds: int,
    max_attempts: int,
    settlement: Any = None,
) -> Any | None:
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.application.use_cases.process_manager_message import ProcessManagerMessage

    return ProcessManagerMessage(
        store,
        processing,
        handoff,
        lease_seconds=lease_seconds,
        max_attempts=max_attempts,
        settlement=settlement,
    )


def build_manager_message_settlement(
    *, handoff: Any, results: Any, publication: Any, max_attempts: int
) -> Any | None:
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.infrastructure.persistence.manager_message_item_results import (
        PostgresManagerMessageItemResults,
    )
    from src.infrastructure.persistence.manager_message_settlement import (
        PostgresManagerMessageSettlement,
    )

    # Unsupported and clarification items settle with the same publication; other
    # unplanned items (answers, responsibilities) still wait for their own owners.
    preparer = handoff._preparer
    return PostgresManagerMessageSettlement(
        handoff,
        results,
        publication,
        max_attempts=max_attempts,
        item_results=PostgresManagerMessageItemResults(preparer._work) if preparer else None,
    )


def build_manager_interpretation_repository(
    *, processing: PostgresManagerMessageProcessingRepository, inputs: Any
) -> ManagerInterpretationRepositoryPort | None:
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.infrastructure.persistence.manager_interpretation_repository import (
        PostgresManagerInterpretationRepository,
    )

    return PostgresManagerInterpretationRepository(processing, inputs)


def build_manager_work_evidence(
    *, interpretations: Any, sources: Any
) -> ManagerWorkEvidencePort | None:
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.infrastructure.persistence.manager_work_evidence import (
        PostgresManagerWorkEvidence,
    )

    return PostgresManagerWorkEvidence(interpretations, sources)


def build_manager_plan_preparer(*, work: Any) -> Any | None:
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.infrastructure.persistence.manager_plan_preparation import (
        PostgresManagerPlanPreparer,
    )

    return PostgresManagerPlanPreparer(work)


def build_manager_plan_source(*, preparer: Any, producer: Any, references: Any) -> Any | None:
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.infrastructure.persistence.manager_plan_source import (
        PostgresManagerPlanSource,
    )

    return PostgresManagerPlanSource(preparer, producer, references)


def build_manager_plan_results(*, source: Any) -> Any | None:
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.infrastructure.persistence.manager_plan_results import (
        PostgresManagerPlanResults,
    )

    return PostgresManagerPlanResults(source)


def build_manager_plan_publication(*, results: Any, intents: Any) -> Any | None:
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.infrastructure.persistence.manager_plan_publication import (
        PostgresManagerPlanPublication,
    )

    return PostgresManagerPlanPublication(results, intents)


def build_manager_intent_repository(
    *,
    processing: PostgresManagerMessageProcessingRepository,
    decisions: PostgresManagerDecisionRepository,
) -> ManagerIntentRepositoryPort | None:
    """Assemble supplied live-claim/decision owners; no model worker or intake readiness implied."""
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.infrastructure.persistence.manager_intent_repository import (
        PostgresManagerIntentRepository,
    )

    return PostgresManagerIntentRepository(processing, decisions)


def build_manager_intent_acceptance_repository(
    *,
    intents: PostgresManagerIntentRepository,
    cases: PostgresManagerCaseRepository,
    manager_sources: Any | None = None,
) -> ManagerIntentAcceptancePort | None:
    """Use supplied owners and independent operational retention; never start a consumer."""
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    policy = os.environ.get("MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF", "").strip()
    if not env_text("MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", ""):
        raise RuntimeError("manager acceptance requires explicit operational retention")
    duration = env_int(
        "MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", 0, minimum=1, maximum=31_536_000
    )
    if not policy or len(policy) > 512 or not 0 < duration <= 31_536_000:
        raise RuntimeError("manager acceptance requires explicit bounded operational retention")
    from src.infrastructure.persistence.manager_intent_acceptance_repository import (
        PostgresManagerIntentAcceptanceRepository,
    )

    return PostgresManagerIntentAcceptanceRepository(
        intents,
        cases,
        retention_policy_ref=policy,
        retention_seconds=duration,
        manager_sources=manager_sources,
        responsibilities_enabled=_flag_enabled("MANAGER_RESPONSIBILITIES_ENABLED"),
    )


def build_manager_intent_family_repository(
    *,
    intents: PostgresManagerIntentRepository | None,
    acceptance: ManagerIntentAcceptancePort | None,
) -> ManagerIntentFamilyRepositoryPort | None:
    """Opt-in companion of the supplied immutable publication and current review owners."""
    if not _flag_enabled("MANAGER_INTENT_FAMILIES_ENABLED"):
        return None
    from src.infrastructure.persistence.manager_intent_acceptance_repository import (
        PostgresManagerIntentAcceptanceRepository,
    )
    from src.infrastructure.persistence.manager_intent_family_repository import (
        PostgresManagerIntentFamilyRepository,
    )
    from src.infrastructure.persistence.manager_intent_repository import (
        PostgresManagerIntentRepository,
    )

    if (
        not _flag_enabled("MANAGER_INTENTS_ENABLED")
        or not isinstance(intents, PostgresManagerIntentRepository)
        or not isinstance(acceptance, PostgresManagerIntentAcceptanceRepository)
        or acceptance._intents is not intents
    ):
        raise RuntimeError(
            "family review requires the same actual publication and acceptance owners"
        )
    return PostgresManagerIntentFamilyRepository(intents, acceptance=acceptance)


def build_manager_intents_service(
    *,
    drafts: ManagerIntentRepositoryPort,
    acceptance: ManagerIntentAcceptancePort,
    families_repository: ManagerIntentFamilyRepositoryPort | None = None,
) -> ManagerIntents | None:
    """Runtime supplies its real publishers/acceptance owners; default API stays closed."""
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    from src.application.use_cases.manager_intent_families import ManagerIntentFamilies
    from src.application.use_cases.manager_intents import ManagerIntents
    from src.infrastructure.persistence.conversation_access import (
        PostgresManagerConversationAccess,
    )

    access = PostgresManagerConversationAccess(config._conn_factory(dsn))
    families = ManagerIntentFamilies(families_repository, access) if families_repository else None
    return ManagerIntents(drafts, acceptance, access, families=families)


def build_manager_message_processing_repository() -> ManagerMessageProcessingPort | None:
    """Build storage only; this does not start a worker or open message intake."""
    if os.environ.get("MANAGER_MESSAGE_PROCESSING_ENABLED", "").lower() not in {
        "1",
        "true",
        "on",
    }:
        return None
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    from src.infrastructure.persistence.manager_message_processing import (
        PostgresManagerMessageProcessingRepository,
    )

    return PostgresManagerMessageProcessingRepository(
        config._conn_factory(dsn),
        maintenance_conn_factory=manager_maintenance_connector(),
    )


def manager_maintenance_connector() -> Callable[[], AbstractContextManager[Any]]:
    """One transaction as `manager_message_maintenance` on the separate maintenance DSN."""
    maintenance_dsn = os.environ.get("MANAGER_MESSAGE_MAINTENANCE_DSN", "").strip()
    if not maintenance_dsn:
        raise RuntimeError("manager message processing requires a separate maintenance DSN")
    maintenance_connect = config._conn_factory(maintenance_dsn)

    @contextmanager
    def connect_maintenance() -> Iterator[Any]:
        with maintenance_connect() as conn, conn.transaction():
            # This role must not survive return to the shared connection pool.
            conn.execute("SET LOCAL ROLE manager_message_maintenance")
            yield conn

    return connect_maintenance


def manager_worker_delayed() -> bool:
    """PLAN68 D68-17: whether the configured manager tick has not succeeded recently.

    ⚠️ Configuration is not liveness. Only the last successful tick heartbeat counts, so a
    deployment whose tick never runs reports a delay instead of a healthy worker.
    Compare DB success with the same read's DB clock, independent of the API host clock.
    """
    if not manager_message_worker_configured():
        return False
    from src.domain.services.manager_worker_liveness import is_worker_delayed
    from src.infrastructure.persistence.manager_worker_heartbeat import (
        manager_worker_liveness_snapshot,
    )

    stale = config._bounded_int_env("MANAGER_WORKER_STALE_SECONDS", 300, minimum=60, maximum=86_400)
    dsn = config.state_db_dsn()
    if not dsn:
        return True
    snapshot = manager_worker_liveness_snapshot(config._conn_factory(dsn))
    return is_worker_delayed(
        snapshot.last_success_at,
        now=snapshot.observed_at,
        stale_after=timedelta(seconds=stale),
    )


def manager_next_check_consumer() -> NextCheckConsumerState:
    """Only an assembled wakeup consumer with a recent successful tick can promise a recheck."""
    from src.domain.services.manager_next_check_display import NextCheckConsumerState

    if not _flag_enabled("MANAGER_WAKEUPS_ENABLED") or not manager_message_worker_configured():
        return NextCheckConsumerState.DISCONNECTED
    return (
        NextCheckConsumerState.DELAYED
        if manager_worker_delayed()
        else NextCheckConsumerState.HEALTHY
    )


def build_customer_case_service() -> PostgresCustomerCaseService | None:
    """PLAN_42 F08 manual customer-case vertical; fail closed without State Plane DB."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.customer_cases import PostgresCustomerCaseService

    return PostgresCustomerCaseService(lambda: psycopg.connect(dsn))


def build_incident_service() -> PostgresIncidentService | None:
    """PLAN_43 F09 local incident lifecycle; no external connector is composed."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.incidents import PostgresIncidentService

    return PostgresIncidentService(lambda: psycopg.connect(dsn))


PHONE_HASH_PEPPER_ENV = "STOREOS_PHONE_HASH_PEPPER"


def build_onboarding_service() -> Any | None:
    """온보딩·결제·entitlements 서비스 (PLAN_47 1.4). 미설정이면 fail-closed.

    🔒 **conn factory 를 둘 만든다.** `0074` 가 `billing_subscriptions` 에 app 롤 SELECT 만
    줬기 때문이다 — 에이전트 경로가 스스로 `PAYMENT_ACTIVE` 를 쓸 수 있으면 D-day 게이트가
    무의미해진다. 서비스 롤 해석은 `batch_env` 가 이미 소유하고 있다(app DSN 폴백 금지).

    🔒 **pepper 에 기본값을 주지 않는다.** 주면 "설정 깜빡함"이 조용히 무보호가 되고,
    그 상태로 저장된 해시는 나중에 pepper 를 켜도 되돌릴 수 없다.
    """
    dsn = config.state_db_dsn()
    if not dsn:
        return None

    pepper = os.environ.get(PHONE_HASH_PEPPER_ENV, "").strip()
    if not pepper:
        if config._is_prod():
            raise RuntimeError(f"APP_ENV=prod requires {PHONE_HASH_PEPPER_ENV}")
        return None

    service_dsn = resolve_service_dsn()
    if not service_dsn:
        if config._is_prod():
            raise RuntimeError(
                "APP_ENV=prod requires a service-role DSN for billing writes "
                f"({' or '.join(SERVICE_DSN_ENV)})"
            )
        return None

    from src.infrastructure.api.onboarding import PostgresOnboardingService

    return PostgresOnboardingService(
        config._conn_factory(dsn),
        billing_conn_factory=ServiceConnFactory(service_dsn),
        payment_gateway=build_payment_gateway_adapter(),
        map_search=build_map_search_adapter(),
        grace_policy=grace_policy_from_env(),
        phone_pepper=pepper,
    )


#: 결제 벤더 설정 env. 🔒 **셋이 함께** 있어야 한다 — 벤더만 있고 자격증명이 없으면
#: "설정했다고 믿는 미설정" 이 되고, 그 상태는 첫 실제 결제에서야 발화한다.
PAYMENT_VENDOR_ENV = "PAYMENT_GATEWAY_VENDOR"
PAYMENT_API_KEY_ENV = "PAYMENT_GATEWAY_API_KEY"
PAYMENT_WEBHOOK_SECRET_ENV = "PAYMENT_GATEWAY_WEBHOOK_SECRET"


def build_payment_gateway_adapter(env: Mapping[str, str] | None = None) -> Any:
    """결제 어댑터 — 벤더가 설정돼 있으면 실물, 없으면 (dev 에서만) 모의 (PLAN_60 P1.4).

    🔴 **예전에는 모의를 무조건 조립했다.** 그 모의는 `APP_ENV=prod` 에서 생성 자체를
       거부하므로, 운영에서는 "결제가 안 된다" 가 아니라 **API 전체가 뜨지 않았다** —
       `create_app` 이 `build_onboarding_service` 를 무조건 부르기 때문이다. 지도 어댑터가
       정확히 같은 모양이었고(`build_map_search_adapter`) 같은 방식으로 푼다.

    🔒 그래서 prod 에서는 **무엇이 없는지 말하고** 죽는다. `MockAdapterInProduction` 은
       모의 클래스 이름만 가리켜 원인이 *벤더 미선정*이라는 것을 말해 주지 않았다.

    ✅ **B1 결정(2026-09-04): 토스페이먼츠.** `VENDOR_TRANSPORTS["toss"]` 가
       `toss_billing.TossBillingKeyTransport` 를 만든다. 배포는 `PAYMENT_GATEWAY_VENDOR=toss`
       (워크플로 runtime env)와 `PAYMENT_GATEWAY_API_KEY`(Secret Manager
       `payment-gateway-api-key`)를 준다. 벤더명이 다른 값이면 여전히 `UnknownPaymentVendor`
       로 죽고, 키가 시크릿 키 모양이 아니면 `TossCredentialError` 로 죽는다 — 둘 다 조립
       시점이고, 둘 다 **무엇이 틀렸는지 말한다**.
    """
    from src.infrastructure.drivers.payment_gateway import (
        BillingKeyPaymentGateway,
        build_billing_key_transport,
    )

    values = os.environ if env is None else env
    vendor = (values.get(PAYMENT_VENDOR_ENV) or "").strip()
    api_key = (values.get(PAYMENT_API_KEY_ENV) or "").strip()

    if vendor and api_key:
        return BillingKeyPaymentGateway(
            transport=build_billing_key_transport(
                vendor,
                credentials={
                    "api_key": api_key,
                    "webhook_secret": (values.get(PAYMENT_WEBHOOK_SECRET_ENV) or "").strip(),
                },
            )
        )

    if canonical_is_prod(env):
        missing = [
            name
            for name, value in (
                (PAYMENT_VENDOR_ENV, vendor),
                (PAYMENT_API_KEY_ENV, api_key),
            )
            if not value
        ]
        raise RuntimeError(
            f"APP_ENV=prod requires {' and '.join(missing)} for billing — "
            "벤더는 toss 로 정해졌습니다(2026-09-04). 배포가 그 값을 주지 않았습니다"
        )

    from src.infrastructure.drivers.onboarding_mock import MockPaymentGatewayAdapter

    return MockPaymentGatewayAdapter(env=env)


def build_map_search_adapter(env: Mapping[str, str] | None = None) -> Any:
    """지도 검색 어댑터 — 자격증명이 있으면 실물, 없으면 (dev 에서만) 모의 (PLAN_54 C4 Ph3).

    🔴 **예전에는 모의를 무조건 조립했다.** 그 모의는 `APP_ENV=prod` 에서 생성 자체를
       거부하므로, 운영에서는 "지도가 안 나온다" 가 아니라 **매장 등록 서비스가 서지
       않았다.** 그리고 그때 나는 오류는 모의 클래스 이름을 가리켜, 원인이 *자격증명 부재*
       라는 것을 말해 주지 않는다.

    🔒 그래서 prod 에서는 **무엇이 없는지 말하고** 죽는다.
    """

    values = os.environ if env is None else env
    client_id = (values.get("NAVER_CLIENT_ID") or "").strip()
    client_secret = (values.get("NAVER_CLIENT_SECRET") or "").strip()

    if client_id and client_secret:
        from src.infrastructure.drivers.naver_local_search import (
            NaverLocalSearchAdapter,
        )

        return NaverLocalSearchAdapter(client_id=client_id, client_secret=client_secret)

    # ⚠️ `_is_prod()` 는 프로세스 env 만 본다 — 인자로 받은 env 로 판정해야
    #    호출자가 넘긴 맥락과 어긋나지 않는다(`app_env` 정본이 별칭도 정규화한다).
    if canonical_is_prod(env):
        raise RuntimeError(
            "APP_ENV=prod requires NAVER_CLIENT_ID and NAVER_CLIENT_SECRET for map search"
        )

    # 🔒 로컬에서 키 없이도 등록 화면이 돌아야 한다 — 그것이 모의가 있는 이유다.
    from src.infrastructure.drivers.onboarding_mock import MockMapSearchAdapter

    return MockMapSearchAdapter(env=env)


def build_schedule_service(*, runtime_gateway: Any | None = None) -> PostgresScheduleService | None:
    """PLAN_40 F03 product surface plus server-only shared-runtime linkage."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.schedules import PostgresScheduleService
    from src.infrastructure.persistence.schedule_acknowledgements import (
        PostgresScheduleAcknowledgements,
    )

    def factory() -> Any:
        return psycopg.connect(dsn)

    service = PostgresScheduleService(
        factory,
        runtime_gateway=runtime_gateway,
        participant_receipts=PostgresScheduleAcknowledgements(factory),
    )
    service.contact_preparations = build_manager_contact_preparations(
        conn_factory=factory, schedules=service
    )
    return service


def build_manager_contact_preparations(
    *,
    conn_factory: Callable[[], Any],
    schedules: PostgresScheduleService,
    runtime_artifacts: RuntimeArtifactResolver | None = None,
    registry: ToolRegistryPort | None = None,
) -> Any | None:
    """Use the current source owners; missing configured artifacts remain unavailable."""
    artifacts = runtime_artifacts or build_runtime_artifact_resolver()
    if artifacts is None:
        return None
    source_registry = registry or build_runtime_tool_registry()
    decisions = build_manager_decision_repository(
        runtime_artifacts=artifacts, registry=source_registry
    )
    if decisions is None:
        return None
    from src.infrastructure.persistence.manager_contact_preparations import (
        PostgresManagerContactPreparations,
    )
    from src.infrastructure.persistence.manager_decision_repository import (
        PostgresManagerDecisionRepository,
    )

    return PostgresManagerContactPreparations(
        conn_factory,
        decisions=cast(PostgresManagerDecisionRepository, decisions),
        schedules=schedules,
    )


def build_operation_session_service() -> PostgresOperationSessionService | None:
    """PLAN_40 F02 version-frozen operation sessions; fail closed without DB."""
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.operation_sessions import (
        PostgresOperationSessionService,
    )

    return PostgresOperationSessionService(lambda: psycopg.connect(dsn))


def _embedding_route(*, required: bool = False) -> tuple[str, str] | None:
    """Return the only supported, dimension-pinned OKF embedding route."""
    provider = os.environ.get("KP_EMBEDDING_PROVIDER", "openai").strip()
    model = os.environ.get("KP_EMBEDDING_MODEL", "text-embedding-3-small").strip()
    try:
        dimension = env_int("KP_EMBEDDING_DIM", 1536)
    except ValueError as exc:
        raise RuntimeError("KP_EMBEDDING_DIM must be an integer") from exc
    if provider != "openai":
        raise RuntimeError("KP_EMBEDDING_PROVIDER must be openai for the active gateway")
    if model != "text-embedding-3-small" or dimension != 1536:
        raise RuntimeError(
            "OKF pgvector schema requires the 1536-dimensional text-embedding-3-small model"
        )
    if not config.openai_api_key():
        if required:
            raise RuntimeError("APP_ENV=prod requires OPENAI_API_KEY for OKF embedding")
        return None
    return provider, model


_BIZINFO_CRED_REF = "cred://bizinfo/crtfcKey"


def build_bizinfo_driver() -> object:
    """기업마당 MON-03 드라이버 조립 — 실 HttpxTransport + crtfcKey(env) 주입.

    드라이버는 credential_ref(`bizinfo_crtfc`)만 보고, CredentialInjectingTransport가
    BIZINFO_CRTFC_KEY(env)를 해석해 query param(crtfcKey)에 주입한다(Clean Arch: DI는 여기).
    """
    from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
    from src.infrastructure.drivers.bizinfo import BizinfoDriver
    from src.infrastructure.drivers.credential_transport import (
        CredentialInjectingTransport,
    )

    key = os.environ.get("BIZINFO_CRTFC_KEY")
    transport = CredentialInjectingTransport(
        HttpxTransport(),
        resolver=lambda ref: key if ref == _BIZINFO_CRED_REF else None,
        arg_key="crtfc_key",
        param_name="crtfcKey",
    )
    return BizinfoDriver(base=BaseDriver(transport=transport))


_DATAGOKR_CRED_REF = "cred://datagokr/serviceKey"


def build_datagokr_grant_driver() -> object:
    """기업마당 공고 data.go.kr 라우트 드라이버 조립 (E3 · 증분/분야 수집).

    DATA_GO_KR_API_KEY(env)를 CredentialInjectingTransport가 serviceKey param에 주입한다.
    BizinfoDriver(직접)와 같은 GrantCatalog를 내되 registDe/searchLclasId 필터 지원.
    """
    from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
    from src.infrastructure.drivers.bizinfo import BizinfoDataGoKrDriver
    from src.infrastructure.drivers.credential_transport import (
        CredentialInjectingTransport,
    )

    key = os.environ.get("DATA_GO_KR_API_KEY")
    transport = CredentialInjectingTransport(
        HttpxTransport(),
        resolver=lambda ref: key if ref == _DATAGOKR_CRED_REF else None,
        arg_key="serviceKey",
        param_name="serviceKey",
    )
    return BizinfoDataGoKrDriver(base=BaseDriver(transport=transport))


_LAW_CRED_REF = "cred://law/oc"


def build_law_driver() -> object:
    """법제처 LawDriver 조립 — 실 HttpxTransport + OC키(LAW_OC env) 주입 (PLAN_32B).

    드라이버는 credential_ref(`cred://law/oc`)만 보고, CredentialInjectingTransport가 LAW_OC(env)를
    해석해 query param(OC)에 주입한다(Clean Arch: DI는 여기). LAW_OC 미설정이어도 객체는 생성된다.
    """
    from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
    from src.infrastructure.drivers.credential_transport import (
        CredentialInjectingTransport,
    )
    from src.infrastructure.drivers.law import LawDriver

    key = os.environ.get("LAW_OC")
    transport = CredentialInjectingTransport(
        HttpxTransport(),
        resolver=lambda ref: key if ref == _LAW_CRED_REF else None,
        arg_key="oc",
        param_name="OC",
    )
    return LawDriver(base=BaseDriver(transport=transport))


_TOSSPLACE_CRED_REF = "cred://tossplace/access_token"
_CODEF_CRED_REF = "cred://codef/access_token"


def build_pos_sales_driver(source: str = "tossplace") -> object:
    """POS/카드사 매출 드라이버 조립 — [Phase2 실POS] `fetch` → SalesSnapshot 계약 (§5.3).

    source='tossplace'(Open API, GET) 또는 'codef'(카드 승인, POST). access_token(env)을
    CredentialInjectingTransport가 credential_ref 해석 후 주입한다. 키 미설정이어도 객체는
    생성되며(resolver None → secret 미주입), 실 fetch는 크레덴셜 부재로 fail-closed된다.
    """
    from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
    from src.infrastructure.drivers.credential_transport import (
        CredentialInjectingTransport,
    )
    from src.infrastructure.drivers.pos_sales import (
        CodefCardSalesDriver,
        TossPlaceSalesDriver,
    )

    if source == "tossplace":
        key = os.environ.get("TOSSPLACE_ACCESS_TOKEN")
        transport = CredentialInjectingTransport(
            HttpxTransport(),
            resolver=lambda ref: key if ref == _TOSSPLACE_CRED_REF else None,
            arg_key="access_token",
            param_name="access_token",
        )
        return TossPlaceSalesDriver(base=BaseDriver(transport=transport))
    if source == "codef":
        key = os.environ.get("CODEF_ACCESS_TOKEN")
        transport = CredentialInjectingTransport(
            HttpxTransport(),
            resolver=lambda ref: key if ref == _CODEF_CRED_REF else None,
            arg_key="access_token",
            param_name="access_token",
        )
        return CodefCardSalesDriver(base=BaseDriver(transport=transport))
    raise ValueError(f"알 수 없는 POS 매출 소스: {source!r} (tossplace|codef)")


_NTS_CRED_REF = "cred://nts/serviceKey"


def build_nts_business_driver() -> object:
    """국세청 사업자등록 진위/상태 드라이버 조립 — [Phase2 실POS] (§9-11).

    NTS_SERVICE_KEY(env)를 CredentialInjectingTransport가 serviceKey param에 주입한다. 키
    미설정이어도 객체는 생성되며 실 조회는 fail-closed된다. host=api.odcloud.kr(POST+JSON).
    """
    from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
    from src.infrastructure.drivers.credential_transport import (
        CredentialInjectingTransport,
    )
    from src.infrastructure.drivers.nts_business import NtsBusinessDriver

    key = os.environ.get("NTS_SERVICE_KEY")
    transport = CredentialInjectingTransport(
        HttpxTransport(),
        resolver=lambda ref: key if ref == _NTS_CRED_REF else None,
        arg_key="serviceKey",
        param_name="serviceKey",
    )
    return NtsBusinessDriver(base=BaseDriver(transport=transport))


_WATCHED_SOURCE_IDS = ("bizinfo",)

_SOURCE_STALE_AFTER = timedelta(hours=48)


def run_source_health_check(
    *,
    conn_factory: Callable[[], Any],
    slo: timedelta | None = None,
    clock: Any = None,
) -> tuple[str, ...]:
    """소스 헬스 점검 배치 (PLAN_46 Phase 6.2b) — SLO를 위반한 소스 id.

    읽기만 하므로 app role 팩토리로도 충분하다. 알림 발화는 호출자의 몫이다
    (유스케이스는 "무엇이 멈췄나"만 결정론으로 판정한다).
    """
    from src.application.agents.use_cases.check_source_health import (
        CheckSourceHealthUseCase,
    )
    from src.infrastructure.agents.batch.source_health_runner import check_source_health
    from src.infrastructure.agents.external.clock import SystemClock
    from src.infrastructure.agents.persistence.watch_repo import PostgresSourceHealth

    use_case = CheckSourceHealthUseCase(
        health=PostgresSourceHealth(conn_factory),
        clock=clock if clock is not None else SystemClock(),
        slo=slo if slo is not None else _SOURCE_STALE_AFTER,
    )
    return check_source_health(use_case, list(_WATCHED_SOURCE_IDS))


def build_okf_ingest_vision(
    *,
    gateway: Any,
    policy: Any,
    budget: Any,
    identity: Any,
    data_class: str = "confidential",
    allowed_provider_transfer: bool = False,
    image_sanitizer: Any = None,
) -> Any:
    """OKF 인입용 vision_model_func 조립 (PLAN_32B US-002 · P2 워커 배선).

    별표/이미지/표를 검색가능 캡션으로 만드는 vision 콜백을 **ModelGateway 경유**(egress-0·D5
    async·D10)로 만든다. `build_rag_anything(vision_model_func=...)` 또는 ingest 워커에 주입한다 —
    이로써 PLAN_32A L2(vision enrichment)가 실제 인입 경로에 연결된다. 민감 기본(confidential·
    transfer 미허용)은 redact 후 전송; 공개/합성 문서나 W0.4 동의 후엔 transfer=True.

    9A sec-vision: image_sanitizer를 **기본 PillowImageSanitizer로 배선**한다(composition root에서
    실제 egress 정화 강제 — provider로 가는 이미지 바이트의 EXIF/GPS 제거·decode-bomb 가드). 명시
    None-비활성은 불가(기본 활성). 테스트가 다른 sanitizer를 주입할 수 있다.
    """
    from src.infrastructure.okf.image_sanitizer import PillowImageSanitizer
    from src.infrastructure.okf.vision_gateway import build_okf_vision_func

    sanitizer = image_sanitizer if image_sanitizer is not None else PillowImageSanitizer()
    return build_okf_vision_func(
        gateway,
        policy,
        budget,
        identity=identity,
        data_class=cast(Any, data_class),
        allowed_provider_transfer=allowed_provider_transfer,
        image_sanitizer=sanitizer,
    )


def _ingest_identity(job_id: str, *, model_name: str = "gpt-4o") -> Any:
    """인입 워커용 최소 RuntimeIdentity. vision/모델 호출 메타용.

    trace_id/run_id 등 잡-스코프 필드는 호출자 주입 `job_id`로 유일화한다(감사 infra-mod-okf-10:
    상수면 동시 인입 잡의 trace가 뭉친다). 내부에서 시각/난수를 만들지 않아 결정적·테스트가능하다 —
    실 워커는 composition에서 잡당 고유 id를 주입한다.

    🚨 **그래프 핀은 지어내지 않는다** (PLAN_46 Phase 7.1). 인입 워커는 그래프 실행이
    아니다. 이전에는 20개 필드가 전부 필수라 `graph_version="g1"`·`prompt_version="p1"`·
    `agent_version="a1"`을 발명했고, 게이트는 그것을 **진짜 핀으로 읽었다**.
    이제 `UNPINNED_NO_GRAPH`가 "그래프 실행이 아니다"라고 말한다.

    🔒 `executable_digest`는 여전히 실값이다 — 어떤 이미지가 돌았는지는 언제나 알 수 있고,
    그것이 사후 검증의 유일한 기계적 앵커다.
    """
    from src.domain.interfaces.ports import UNPINNED_NO_GRAPH, RuntimeIdentity
    from src.infrastructure.runtime.executable_digest import current_executable_digest

    scoped = f"okf-ingest:{job_id}"
    return RuntimeIdentity(
        tenant_id="",
        store_id=None,
        # 🔴 **UUID 여야 한다** (실측 2026-08-19). 예전엔 `"okf-ingest-worker"` 문자열이었고
        #    감사 싱크가 조문마다 *"invalid input syntax for type uuid"* 로 죽었다. 그 실패는
        #    **격리돼 삼켜지므로**(`audit sink record failed and was isolated`) 적재는 성공하고
        #    감사만 조용히 비었다 — 계획서 §3 이 요구하는 `audit(actor_id)` 가 0건이었다.
        #    🔒 상수 UUID 다 — 워커는 사람이 아니므로 실행마다 새 id 를 만들면 감사에서
        #    "같은 주체" 를 묶을 수 없다. 값은 `uuid5(DNS, "okf-ingest-worker.storeos")`.
        actor_id=OKF_INGEST_WORKER_ACTOR_ID,
        actor_role="platform_service_account",
        session_id=scoped,
        thread_id=scoped,
        run_id=scoped,
        trace_id=scoped,
        event_id=scoped,
        idempotency_key=scoped,
        graph_version=UNPINNED_NO_GRAPH,
        executable_digest=current_executable_digest(),
        prompt_version=UNPINNED_NO_GRAPH,
        agent_version=UNPINNED_NO_GRAPH,
        model_name=model_name,
        tool_registry_version=UNPINNED_NO_GRAPH,
        model_policy_version=UNPINNED_NO_GRAPH,
        policy_version=UNPINNED_NO_GRAPH,
        okf_commit_sha="",
        ruleset_version=UNPINNED_NO_GRAPH,
        auth_type="platform_service_account",
    )


def build_okf_openai_vision(
    *,
    identity: Any = None,
    api_key: str | None = None,
    model: str = "gpt-4o",
    data_class: str = "public",
    allowed_provider_transfer: bool = True,
    job_id: str | None = None,
) -> Any:
    """실 OpenAI vision을 ModelGateway 경유로 조립한 vision_model_func (PLAN_32B vision docker).

    StaticModelGateway(make_openai_vision_provider) + build_okf_ingest_vision. egress-0(provider는
    gateway 뒤). 공개/합성 문서 기본(data_class=public·transfer=True) — 실 PII는 게이트 후. 키
    미설정 시 None. 워커가 build_rag_anything(vision_model_func=…)로 주입한다.
    """
    from src.domain.interfaces.ports import (
        UNPINNED_NO_GRAPH,
        PolicySnapshot,
        TokenBudget,
    )
    from src.infrastructure.model.gateway import StaticModelGateway
    from src.infrastructure.model.openai_provider import make_openai_vision_provider

    key = api_key or config.openai_api_key()
    if not key:
        return None
    if identity is None:
        import uuid

        identity = _ingest_identity(job_id or uuid.uuid4().hex, model_name=model)
    gateway = StaticModelGateway(
        provider=make_openai_vision_provider(api_key=key, model=model),
        provider_name="openai",
        model_name=model,
        # 🔑 이 슬롯은 **실제로 이미지를 읽는다** — 제품 게이트웨이(DeepSeek)와
        #    갈라지는 지점이다. 기본값은 False(fail-closed)라 이 한 줄이 없으면
        #    OKF 인입 비전이 BLOCK 된다.
        vision_capable=True,
    )
    # 🔑 신원과 **같은** 부재 선언을 쓴다 (PLAN_46 Phase 7.2). 이전에는 양쪽 모두
    #    `"pv1"`/`"mp1"`을 심어서 게이트웨이 버전 검사가 **공허하게** 통과했다 —
    #    지어낸 둘이 서로 동의하는 것은 아무것도 증명하지 않는다(2026-08-15 실측).
    #    이 경로는 tenant가 없는 비-런타임 인입이라 검사가 공허한 것이 사실이고,
    #    사실이면 그렇게 말하는 편이 낫다. tenant를 지닌 정책이 부재를 선언하는 것은
    #    `test_tool_policy_graph_pin.py`가 금지한다.
    policy = PolicySnapshot(
        tenant_id="",
        snapshot_hash="okf-vision",
        policy_version=UNPINNED_NO_GRAPH,
        tool_registry_version=UNPINNED_NO_GRAPH,
        model_policy_version=UNPINNED_NO_GRAPH,
        tool_policy_version="tp1",
        budget_policy_version="bp1",
        approval_policy_version="ap1",
        data_classification_policy_ref="dc1",
        redaction_policy_ref="rd1",
        trace_policy_ref="trp1",
        delegation_policy_ref="delegation-policy:non-runtime-okf-vision",
        delegation_policy_version=1,
        delegation_policy_hash=hashlib.sha256(
            b"delegation-policy:non-runtime-okf-vision:v1"
        ).hexdigest(),
        compiled_authorization_digest="sha256:"
        + hashlib.sha256(b"no-runtime-authority:okf-vision:v1").hexdigest(),
        revocation_epoch=0,
        allowed_models=(model,),
        provider_allowlist=("openai",),
    )
    # 🔒 gpt-4o 의 실제 한계에 맞춘다(실측 2026-08-19). 999,999 를 보내면 OpenAI 가
    #    "This model supports at most 16384 completion tokens" 로 거절한다. 문맥창은
    #    128K. 예전 값(8,000/2,000)은 그 6%·12% 였고 우리가 임의로 조인 것이었다.
    budget = TokenBudget(
        max_input_tokens=128_000, max_output_tokens=16_384, max_cost_krw=100_000_000
    )
    return build_okf_ingest_vision(
        gateway=gateway,
        policy=policy,
        budget=budget,
        identity=identity,
        data_class=data_class,
        allowed_provider_transfer=allowed_provider_transfer,
    )


def build_storage_adapter() -> object | None:
    """오브젝트 스토리지 어댑터 조립 (E4 · PLAN_63 Phase D).

    🔒 **GCS 가 우선이다.** `GCS_STORAGE_BUCKET` 이 있으면 그것을 쓰고, 없을 때만 Supabase 로
    내려간다. 둘 중 어느 것도 없으면 `None` 이고, 소비자는 fail-closed 로 처리한다.

    🔴 **이 순서가 중요하다.** 반대로 하면 Supabase 자격증명이 남아 있는 동안 GCS 로 옮겨도
    아무것도 바뀌지 않고, 그 사실이 Supabase 를 끄는 날에야 드러난다. 전환은 *"새 것을 켜면
    새 것을 쓴다"* 여야 관측된다.

    ⚠️ Supabase 경로는 PLAN_63 Phase E 에서 제거한다. 그때까지는 로컬·기존 배포가 계속
    돌아야 하므로 남긴다.
    """
    gcs_bucket = os.environ.get("GCS_STORAGE_BUCKET")
    if gcs_bucket:
        from src.infrastructure.storage.gcs_storage import GcsStorageAdapter

        return GcsStorageAdapter(
            bucket=gcs_bucket,
            project_id=os.environ.get("GOOGLE_CLOUD_PROJECT") or None,
        )

    from src.infrastructure.storage.supabase_storage import SupabaseStorageAdapter

    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not (url and key):
        return None
    bucket = os.environ.get("SUPABASE_STORAGE_BUCKET", "uploads")
    return SupabaseStorageAdapter(base_url=url, service_key=key, bucket=bucket)


def build_local_file_storage() -> object | None:
    """개발·시연용 파일 스토리지 (PLAN_57 Phase 6). prod 에서는 **절대** 조립되지 않는다.

    🔴 이것이 없으면 로컬에서 직원 사진 제출이 **항상 503** 이다 — `submit_manual_check`
       는 스토리지가 없으면 fail-closed 이고, Supabase 자격증명은 로컬에 없다. 즉 Phase 3
       에서 만든 경로를 로컬에서 한 번도 실행해 볼 수 없다(시연은 로컬에서 돈다).

    🔒 **두 가지를 동시에 요구한다**: prod 가 아닐 것 + 디렉터리를 **명시**할 것.
       하나만 요구하면 언젠가 조용히 켜진다 — 켜진 것을 알아채기 어려운 것이 위험하다
       ([[hard-fail-default-needs-a-supplier]]).
    """
    root = env_text("STOREOS_LOCAL_UPLOAD_DIR", "")
    if not root:
        return None
    if config._is_prod():
        # 🔒 조립 시점에 죽는다. 조용히 무시하면 *"켰는데 왜 안 되지"* 가 되고, 더 나쁘게는
        #    누군가 prod 에서 이것으로 파일을 받고 있었다는 뜻이 된다.
        raise RuntimeError("STOREOS_LOCAL_UPLOAD_DIR is a dev-only switch and APP_ENV=prod")
    from pathlib import Path

    from src.infrastructure.storage.local_file_storage import LocalFileStorage

    return LocalFileStorage(Path(root))


_GOLDEN_EVALUATOR_VERSION_DEFAULT = "trajectory-grader:v1"


def _golden_evaluator_version() -> str:
    """`GOLDEN_EVAL_EVALUATOR_VERSION`. 서버가 소유하는 채점기 식별자다.

    🔴 2026-09-05. 이 키는 `.env.example` 에만 있고 읽는 곳이 레포 어디에도 없었다.
       두 조립 자리(`build_eval_promotion_service`·canary reconciler)가 각각
       `PostgresGoldenEvalJobStore` 의 기본값을 그대로 쓰고 있었으므로, 운영자가 이 값을
       바꿔도 채점 결과의 `evaluator_version` 열은 옛 값 그대로였다.

    🔒 판정은 `PostgresGoldenEvalJobStore.__post_init__` 과 같은 규칙이다. 여기서 먼저
       거절하는 이유는, 조립 시점에 죽는 것이 첫 채점 job 에서 죽는 것보다 원인을 닮기
       때문이다.
    """
    value = env_text("GOLDEN_EVAL_EVALUATOR_VERSION", _GOLDEN_EVALUATOR_VERSION_DEFAULT).strip()
    if not value or len(value) > 200 or any(char.isspace() for char in value):
        raise RuntimeError(
            "GOLDEN_EVAL_EVALUATOR_VERSION must be a bounded token without whitespace "
            f"— got {value!r}"
        )
    return value


@dataclass(frozen=True)
class _OuterRunTiming:
    deepseek_timeout_seconds: int
    deepseek_max_retries: int
    inner_max_turns: int
    run_window_seconds: float
    lease_seconds: int
    heartbeat_seconds: int
    tick_timeout_seconds: int
    live_runs_per_request: int
    safety_margin_seconds: int = 30


def _outer_run_timing_from_env() -> _OuterRunTiming:
    """Validate one consistent provider → inner loop → lease → request window."""

    deepseek_timeout = config._bounded_int_env("DEEPSEEK_TIMEOUT_S", 60, minimum=10, maximum=300)
    deepseek_retries = config._bounded_int_env("DEEPSEEK_MAX_RETRIES", 1, minimum=0, maximum=3)
    inner_turns = config._bounded_int_env("INNER_AGENT_MAX_TURNS", 4, minimum=1, maximum=10)
    lease_seconds = config._bounded_int_env(
        "OUTER_RUN_LEASE_SECONDS", 600, minimum=30, maximum=3600
    )
    heartbeat_seconds = config._bounded_int_env(
        "OUTER_RUN_LEASE_HEARTBEAT_SECONDS", 60, minimum=5, maximum=600
    )
    tick_timeout = config._bounded_int_env(
        "TICK_REQUEST_TIMEOUT_SECONDS", 900, minimum=120, maximum=3600
    )
    live_limit = config._bounded_int_env("TICK_LIVE_RUNS_PER_REQUEST", 1, minimum=1, maximum=10)
    provider_window = float(deepseek_timeout * (deepseek_retries + 1)) + 0.2 * (
        (2**deepseek_retries) - 1
    )
    run_window = provider_window * inner_turns
    safety_margin = 30
    if heartbeat_seconds * 2 > lease_seconds:
        raise RuntimeError(
            "OUTER_RUN_LEASE_HEARTBEAT_SECONDS must be at most half OUTER_RUN_LEASE_SECONDS"
        )
    if lease_seconds < run_window + safety_margin:
        raise RuntimeError(
            "OUTER_RUN_LEASE_SECONDS must cover INNER_AGENT_MAX_TURNS times "
            "the DeepSeek retry window plus safety margin"
        )
    if tick_timeout < run_window * live_limit + safety_margin:
        raise RuntimeError(
            "TICK_REQUEST_TIMEOUT_SECONDS must cover all live run windows plus safety margin"
        )
    return _OuterRunTiming(
        deepseek_timeout_seconds=deepseek_timeout,
        deepseek_max_retries=deepseek_retries,
        inner_max_turns=inner_turns,
        run_window_seconds=run_window,
        lease_seconds=lease_seconds,
        heartbeat_seconds=heartbeat_seconds,
        tick_timeout_seconds=tick_timeout,
        live_runs_per_request=live_limit,
        safety_margin_seconds=safety_margin,
    )


def build_remote_sandbox_from_env() -> object | None:
    """Build the remote-only sandbox adapter; there is intentionally no host fallback."""
    enabled = os.environ.get("SANDBOX_ENABLED", "").lower() in {"1", "true", "on"}
    if not enabled:
        if config._is_prod():
            raise RuntimeError("APP_ENV=prod requires SANDBOX_ENABLED=true")
        return None
    endpoint = os.environ.get("SANDBOX_CONTROL_ENDPOINT")
    if not endpoint:
        raise RuntimeError("SANDBOX_ENABLED requires SANDBOX_CONTROL_ENDPOINT")
    dsn = config.state_db_dsn()
    credentials = config._scoped_credential_resolver()
    credential_ref = os.environ.get("SANDBOX_CONTROL_CREDENTIAL_REF")
    if not dsn or credentials is None or not credential_ref:
        raise RuntimeError("sandbox requires State DB and a scoped control credential")
    from src.domain.interfaces.ports import SandboxLimits
    from src.infrastructure.sandbox import (
        PostgresSandboxAuditStore,
        build_remote_sandbox_adapter,
    )

    def _json_list(name: str) -> frozenset[str]:
        value = json.loads(os.environ.get(name, "[]"))
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            raise RuntimeError(f"{name} must be a JSON string list")
        return frozenset(value)

    limits = SandboxLimits(
        cpu_millis=env_int("SANDBOX_MAX_CPU_MILLIS", 2000),
        memory_mb=env_int("SANDBOX_MAX_MEMORY_MB", 1024),
        max_processes=env_int("SANDBOX_MAX_PROCESSES", 32),
        timeout_ms=env_int("SANDBOX_MAX_TIMEOUT_MS", 120000),
        max_output_bytes=env_int("SANDBOX_MAX_OUTPUT_BYTES", 1048576),
        max_artifact_bytes=env_int("SANDBOX_MAX_ARTIFACT_BYTES", 8388608),
    )
    return build_remote_sandbox_adapter(
        endpoint=endpoint,
        api_version=os.environ.get("SANDBOX_API_VERSION", "v1"),
        control_credential_ref=credential_ref,
        credential_resolver=cast(Any, credentials),
        audit_store=PostgresSandboxAuditStore(config._conn_factory(dsn)),
        max_limits=limits,
        allowed_network_hosts=_json_list("SANDBOX_ALLOWED_NETWORK_HOSTS_JSON"),
        allowed_secret_refs=_json_list("SANDBOX_ALLOWED_SECRET_REFS_JSON"),
    )


def _single_host_egress_policy(*, host: str, label: str) -> Any:
    """호스트 **하나만** 허용하는 비런타임 배치용 PolicySnapshot.

    드라이버의 egress 불변식(`assert_egress_allowed`)은 정책이 없으면 **전 egress를
    차단**한다(fail-closed). 그래서 배치 진입점은 정책을 반드시 만들어 넘겨야 한다.

    ⚠️ 이것은 "optional 파라미터 + dev 기본값"(PLAN_46이 반복해서 잡은 안티패턴)이
    **아니다.** 그 안티패턴은 *조용히 허용적인* 기본값이 문제였다. 여기 만드는 값은
    반대로 **가능한 가장 좁은 정책**이다 — 그 드라이버 자신의 호스트 하나뿐이고,
    런타임 권위는 0(`no-runtime-authority`)이다. 조립 root가 DI를 하는 것이지
    편의 기본값을 까는 것이 아니다.
    """
    from src.domain.interfaces.ports import PolicySnapshot

    return PolicySnapshot(
        tenant_id="",
        snapshot_hash=f"{label}-egress",
        policy_version="pv1",
        tool_registry_version="tr1",
        model_policy_version="mp1",
        tool_policy_version="tp1",
        budget_policy_version="bp1",
        approval_policy_version="ap1",
        data_classification_policy_ref="dc1",
        redaction_policy_ref="rd1",
        trace_policy_ref="trp1",
        delegation_policy_ref=f"delegation-policy:non-runtime-{label}-egress",
        delegation_policy_version=1,
        delegation_policy_hash=hashlib.sha256(
            f"delegation-policy:non-runtime-{label}-egress:v1".encode()
        ).hexdigest(),
        compiled_authorization_digest="sha256:"
        + hashlib.sha256(f"no-runtime-authority:{label}-egress:v1".encode()).hexdigest(),
        revocation_epoch=0,
        provider_allowlist=(host,),
    )


def build_law_egress_policy() -> Any:
    """법령 fetch용 PolicySnapshot — egress allowlist에 www.law.go.kr 포함(allowlist 강제)."""
    from src.infrastructure.drivers.law import LAW_HOST

    return _single_host_egress_policy(host=LAW_HOST, label="law")


def build_bizinfo_egress_policy() -> Any:
    """기업마당 fetch용 PolicySnapshot — www.bizinfo.go.kr 하나만 허용.

    🚨 **2026-08-16 실측으로 생긴 함수다.** 법령 쪽에는 `build_law_egress_policy`가
    있었지만 기업마당에는 짝이 없었고, `ingest_bizinfo_grants`·`run_source_watch`가
    `fetch_all(policy=...)`를 **넘기지 않아** 실 키가 생기자마자 전부
    `DriverError: egress 거부 (fail-closed)`로 죽었다. 키가 비어 있던 동안에는
    라이브 테스트가 skip돼서 이 사실이 드러나지 않았다.
    """
    from src.infrastructure.drivers.bizinfo import BIZINFO_HOST

    return _single_host_egress_policy(host=BIZINFO_HOST, label="bizinfo")


class _MissingSensor:
    """Registry drift must fail instead of turning a required capability into a no-op."""

    def observe(self, identity: Any, scope: Any) -> Any:
        raise RuntimeError(
            f"capability sensor is not bound for run {getattr(identity, 'run_id', 'unknown')}"
        )


def _tool_receipt_key() -> bytes:
    """Stable cross-process HMAC key for stateless tool authorization receipts."""
    import base64
    import binascii
    import hashlib

    configured = os.environ.get("TOOL_RECEIPT_HMAC_KEY")
    if not configured:
        if config._is_prod():
            raise RuntimeError("APP_ENV=prod requires TOOL_RECEIPT_HMAC_KEY")
        return hashlib.sha256(b"store-os-local-tool-receipt-key").digest()
    try:
        decoded = base64.b64decode(configured, validate=True)
    except (ValueError, binascii.Error):
        decoded = configured.encode("utf-8")
    if len(decoded) < 32:
        raise RuntimeError("TOOL_RECEIPT_HMAC_KEY must contain at least 32 bytes")
    return decoded


def build_tick_outbox_dispatcher() -> Callable[..., str] | None:
    """Build the real signed HTTPS outbox relay selected by deployment config."""

    mode = os.environ.get("TICK_OUTBOX_DISPATCHER", "").strip().lower()
    if not mode:
        if config._is_prod():
            raise RuntimeError("APP_ENV=prod requires TICK_OUTBOX_DISPATCHER=http")
        return None
    if mode != "http":
        raise RuntimeError("TICK_OUTBOX_DISPATCHER must be http")
    endpoint = os.environ.get("OUTBOX_DISPATCH_ENDPOINT", "").strip()
    if not endpoint:
        raise RuntimeError("OUTBOX_DISPATCH_ENDPOINT is required")
    from src.infrastructure.outbox.http_dispatcher import build_http_outbox_dispatcher

    return cast(
        Callable[..., str],
        build_http_outbox_dispatcher(
            endpoint=endpoint,
            signing_key=config._required_secret_bytes("OUTBOX_DISPATCH_HMAC_KEY"),
            timeout_ms=config._bounded_int_env(
                "OUTBOX_DISPATCH_TIMEOUT_MS", 10_000, minimum=100, maximum=120_000
            ),
        ),
    )


def build_sandbox_tool_executor_from_env(
    sandbox_runtime: Any | None,
    gateway: Any,
) -> object | None:
    """Bind reviewed server-owned execution profiles to the remote sandbox."""

    if sandbox_runtime is None:
        return None
    raw = os.environ.get("SANDBOX_EXECUTION_PROFILES_JSON")
    if not raw:
        if config._is_prod():
            raise RuntimeError("APP_ENV=prod requires SANDBOX_EXECUTION_PROFILES_JSON")
        return None
    try:
        source = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("SANDBOX_EXECUTION_PROFILES_JSON is invalid") from exc
    if not isinstance(source, dict) or not source:
        raise RuntimeError("sandbox execution profiles must be a non-empty object")
    from src.domain.interfaces.ports import SandboxLimits
    from src.infrastructure.sandbox import SandboxExecutionProfile, SandboxToolExecutor

    profiles: dict[str, Any] = {}
    try:
        for name, value in source.items():
            if not isinstance(name, str) or not isinstance(value, dict):
                raise TypeError
            if set(value) != {
                "image_ref",
                "allowed_capabilities",
                "network_allowlist",
                "credential_refs",
                "limits",
            }:
                raise TypeError
            limits = value["limits"]
            if not isinstance(limits, dict) or set(limits) != {
                "cpu_millis",
                "memory_mb",
                "max_processes",
                "timeout_ms",
                "max_output_bytes",
                "max_artifact_bytes",
            }:
                raise TypeError
            image_ref = value["image_ref"]
            capabilities = value["allowed_capabilities"]
            networks = value["network_allowlist"]
            credential_refs = value["credential_refs"]
            if (
                not isinstance(image_ref, str)
                or not isinstance(capabilities, list)
                or not capabilities
                or any(not isinstance(item, str) for item in capabilities)
                or not isinstance(networks, list)
                or any(not isinstance(item, str) for item in networks)
                or not isinstance(credential_refs, list)
                or any(not isinstance(item, str) for item in credential_refs)
                or any(type(item) is not int for item in limits.values())
            ):
                raise TypeError
            profiles[name] = SandboxExecutionProfile(
                name=name,
                image_ref=image_ref,
                allowed_capabilities=tuple(capabilities),
                network_allowlist=tuple(networks),
                credential_refs=tuple(credential_refs),
                limits=SandboxLimits(
                    cpu_millis=limits["cpu_millis"],
                    memory_mb=limits["memory_mb"],
                    max_processes=limits["max_processes"],
                    timeout_ms=limits["timeout_ms"],
                    max_output_bytes=limits["max_output_bytes"],
                    max_artifact_bytes=limits["max_artifact_bytes"],
                ),
            )
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("sandbox execution profile contract is invalid") from exc
    return SandboxToolExecutor(cast(Any, sandbox_runtime), profiles, gateway)


@dataclass(frozen=True)
class _TenantCapabilityRuntime:
    driver: Any
    service: Any
    sensor_resolver: Any
    run_store: Any
    policy_provider: Any


def _checkpointer_ready(dsn: str | None) -> bool:
    if not dsn:
        return False
    try:
        from src.infrastructure.runtime.checkpointer import (
            build_graph_checkpointer,
            checkpoint_schema_ready,
        )

        saver = build_graph_checkpointer(dsn, require_durable=True, run_setup=False)
        try:
            conn = getattr(saver, "conn", None)
            return saver.__class__.__name__ != "InMemorySaver" and (
                conn is not None and checkpoint_schema_ready(conn)
            )
        finally:
            conn = getattr(saver, "conn", None)
            if conn is not None:
                conn.close()
    except Exception as exc:  # noqa: BLE001 -- readiness reports unhealthy, not traceback.
        _log.warning("checkpointer readiness failed: %s", exc)
        return False


def _tenant_catalog_ready() -> bool:
    dsn = config.state_db_dsn()
    if not dsn:
        return False
    try:
        return bool(config._list_tenant_ids(config._conn_factory(dsn)))
    except Exception as exc:  # noqa: BLE001 -- readiness reports unhealthy, not traceback.
        _log.warning("tenant catalog readiness failed: %s", exc)
        return False


#: readiness 가 **통과**로 보는 싱크 상태 (결정 D-9, 2026-08-17).
#:
#: 허용 목록이지 거부 목록이 아니다 — 5번째 상태가 생기면 조용히 통과하는 대신 빨개진다.
#: `configured_unverified` 를 통과로 두는 이유: 아직 span 을 한 번도 안 보낸 새 인스턴스가
#: 여기서 걸리면 **배포가 자기 자신을 막는다**. `healthy` 를 요구하는 더 강한 검사는
#: **배포 후 스모크**의 것이고 PLAN_34 가 소유한다.
READY_TRACE_SINK_STATES: frozenset[str] = frozenset({"configured_unverified", "healthy"})


def _trace_sink_configured(counts: Any | None = None) -> bool:
    """싱크는 하나다 — self-host Langfuse OTLP(AGENTS.md §5).

    예전에는 `LANGSMITH_*` 3종이 모두 설정된 경우도 "설정됨"으로 쳤다. LangSmith를
    제거하면서 그 갈래를 뺐다 — 남은 조건이 곧 유일한 조건이다.

    🔒 **env 존재만 보지 않는다**(P0.3). 조립이 거부할 목적지를 readiness 가 "설정됨"으로
    답하면 롤아웃 게이트가 거짓 초록으로 통과한다 — 그리고 그 뒤에 오는 것은 트레이스가
    아니라 **조용한 401** 이거나 국외 목적지다. 판정을 조립과 같은 함수로 묶는다.

    🔑 `counts` 를 주면 **실 전송 결과**까지 본다(D-9). 안 주면 `configured_unverified` 까지만
    판정하므로 예전 동작과 같다 — 기본 경로와 배선 경로가 **같은 규칙**을 쓰고 카운터
    유무만 다르다. 규칙을 둘로 갈라 놓으면 이음매만 무검증으로 남는다
    (`[[hard-fail-default-needs-a-supplier]]`).
    """
    from src.infrastructure.observability.trace_sink_health import trace_sink_state

    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    accepted = otlp_endpoint_accepted(endpoint) if endpoint else False
    return trace_sink_state(accepted=accepted, counts=counts) in READY_TRACE_SINK_STATES


def _outbox_dispatcher_configured() -> bool:
    """Readiness contract for the concrete signed HTTPS outbox relay."""

    from urllib.parse import urlsplit

    if os.environ.get("TICK_OUTBOX_DISPATCHER", "").strip().lower() != "http":
        return False
    endpoint = os.environ.get("OUTBOX_DISPATCH_ENDPOINT", "").strip()
    parsed = urlsplit(endpoint)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        return False
    try:
        config._required_secret_bytes("OUTBOX_DISPATCH_HMAC_KEY")
    except RuntimeError:
        return False
    return True


def _object_storage_configured() -> bool:
    """스토리지 어댑터가 설 수 있는가 — **공급자를 묻지 않는다** (PLAN_63 D63-04).

    🔴 이 판단이 종전에는 `SUPABASE_URL`·`SUPABASE_SERVICE_ROLE_KEY` **두 이름으로** 적혀
    있었다. 그래서 GCS 어댑터가 생긴 뒤에도 MCP 는 Supabase 자격증명을 계속 요구했고,
    그 요구는 *"스토리지가 없다"* 가 아니라 *"MCP 가 꺼져 있다"* 로 보였다.
    `build_storage_adapter` 가 고르는 순서와 **같은 조건**을 여기서 읽는다.
    """
    if os.environ.get("GCS_STORAGE_BUCKET"):
        return True
    return bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_ROLE_KEY"))


def _mcp_runtime_configured() -> bool:
    return all(
        (
            os.environ.get("MCP_ENABLED", "").lower() in {"1", "true", "on"},
            bool(os.environ.get("MCP_MANIFEST_JSON")),
            bool(os.environ.get("STOREOS_SCOPED_CREDENTIALS_JSON")),
            _object_storage_configured(),
        )
    )


def _sandbox_runtime_configured() -> bool:
    from urllib.parse import urlsplit

    if os.environ.get("SANDBOX_ENABLED", "").lower() not in {"1", "true", "on"}:
        return False
    endpoint = os.environ.get("SANDBOX_CONTROL_ENDPOINT", "").strip()
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    if not (
        os.environ.get("SANDBOX_CONTROL_CREDENTIAL_REF")
        and os.environ.get("STOREOS_SCOPED_CREDENTIALS_JSON")
    ):
        return False
    try:
        networks = json.loads(os.environ["SANDBOX_ALLOWED_NETWORK_HOSTS_JSON"])
        secrets = json.loads(os.environ["SANDBOX_ALLOWED_SECRET_REFS_JSON"])
        profiles = json.loads(os.environ["SANDBOX_EXECUTION_PROFILES_JSON"])
    except (KeyError, json.JSONDecodeError):
        return False
    if (
        not isinstance(networks, list)
        or any(not isinstance(value, str) for value in networks)
        or not isinstance(secrets, list)
        or any(not isinstance(value, str) for value in secrets)
        or not isinstance(profiles, dict)
        or not profiles
    ):
        return False
    network_allowlist = set(networks)
    secret_allowlist = set(secrets)
    for profile_name, profile in profiles.items():
        if (
            not isinstance(profile_name, str)
            or not isinstance(profile, dict)
            or set(profile)
            != {
                "image_ref",
                "allowed_capabilities",
                "network_allowlist",
                "credential_refs",
                "limits",
            }
        ):
            return False
        capabilities = profile.get("allowed_capabilities")
        profile_networks = profile.get("network_allowlist", [])
        profile_secrets = profile.get("credential_refs", [])
        limits = profile.get("limits")
        if (
            not isinstance(profile.get("image_ref"), str)
            or not isinstance(capabilities, list)
            or not capabilities
            or any(not isinstance(value, str) for value in capabilities)
            or not isinstance(profile_networks, list)
            or any(not isinstance(value, str) for value in profile_networks)
            or not set(profile_networks).issubset(network_allowlist)
            or not isinstance(profile_secrets, list)
            or any(not isinstance(value, str) for value in profile_secrets)
            or not set(profile_secrets).issubset(secret_allowlist)
            or not isinstance(limits, dict)
            or set(limits)
            != {
                "cpu_millis",
                "memory_mb",
                "max_processes",
                "timeout_ms",
                "max_output_bytes",
                "max_artifact_bytes",
            }
            or any(type(value) is not int for value in limits.values())
        ):
            return False
    return True


def build_tick_auth_secret() -> str | None:
    """POST /tick app-level 인증 시크릿(TICK_SHARED_SECRET) — composition root에서만 env 조회.

    미설정이면 None(dev open). prod인데 미설정이면 fail-closed로 시작을 막는다.
    """
    mode = os.environ.get("TICK_AUTH_MODE", "shared_secret").strip().lower()
    if mode == "google_oidc":
        return None
    if mode != "shared_secret":
        raise RuntimeError("TICK_AUTH_MODE must be shared_secret or google_oidc")
    secret = os.environ.get("TICK_SHARED_SECRET") or None
    if secret is None and config._is_prod():
        raise RuntimeError("APP_ENV=prod shared_secret mode requires TICK_SHARED_SECRET")
    return secret


def build_tick_token_verifier() -> Callable[[str], bool] | None:
    """Build exact Cloud Scheduler OIDC verification for production `/tick`."""

    mode = os.environ.get("TICK_AUTH_MODE", "shared_secret").strip().lower()
    if mode == "shared_secret":
        return None
    if mode != "google_oidc":
        raise RuntimeError("TICK_AUTH_MODE must be shared_secret or google_oidc")
    audience = os.environ.get("TICK_OIDC_AUDIENCE", "").strip()
    service_account = os.environ.get("TICK_OIDC_SERVICE_ACCOUNT", "").strip()
    if not audience or not service_account:
        raise RuntimeError(
            "google_oidc tick auth requires TICK_OIDC_AUDIENCE and TICK_OIDC_SERVICE_ACCOUNT"
        )
    from src.infrastructure.security.google_oidc import GoogleOIDCTokenVerifier

    return GoogleOIDCTokenVerifier(
        audience=audience,
        service_account=service_account,
    )


def build_aggregate_saga_worker(
    conn_factory: Callable[[], Any],
    *,
    registry: Any | None = None,
) -> Any:
    """Bind aggregate steps only to explicit server-owned effect handlers.

    The schedule handlers commit exact versions and enqueue local notifications.
    With the concrete current contact source owner configured, the additional
    inquiry handler publishes only its exact approved APP content. External
    connector handlers still require reviewed exact tool/schema/risk bindings.
    """

    from src.infrastructure.api.schedules import PostgresScheduleService
    from src.infrastructure.outbox.aggregate_dispatch import (
        AggregateSagaWorker,
        PostgresAggregateDispatchAuthorizer,
    )
    from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService

    contact_owner = build_manager_contact_preparations(
        conn_factory=conn_factory, schedules=PostgresScheduleService(conn_factory)
    )
    if registry is None:
        from src.infrastructure.runtime.schedule_approval import build_schedule_aggregate_registry

        owned_registry = build_schedule_aggregate_registry(conn_factory)
        if contact_owner is not None:
            from src.domain.services.manager_contact_delivery import (
                CONTACT_DELIVERY_SCHEMA,
                CONTACT_DELIVERY_TOOL,
                INQUIRY_POLICY_TOOL,
            )
            from src.infrastructure.outbox.aggregate_dispatch import AggregateSagaToolSpec
            from src.infrastructure.outbox.manager_contact_app import (
                PostgresManagerContactAppPublisher,
            )

            publisher = PostgresManagerContactAppPublisher(
                conn_factory,
                owner=contact_owner,
                spec_for=lambda claim: owned_registry.resolve(claim),
            )
            owned_registry = owned_registry.extended(
                (
                    AggregateSagaToolSpec(
                        CONTACT_DELIVERY_TOOL,
                        CONTACT_DELIVERY_SCHEMA,
                        "R3",
                        publisher,
                        policy_tool_name=INQUIRY_POLICY_TOOL,
                    ),
                )
            )
    else:
        owned_registry = registry
    return AggregateSagaWorker(
        PostgresAggregateSagaService(conn_factory),
        owned_registry,
        PostgresAggregateDispatchAuthorizer(conn_factory, manager_contact_owner=contact_owner),
    )


def _drive_bound_run(
    ctx: Any,
    claimed: Any,
    scope: Any,
    *,
    work_engine_for: Callable[[Any, Any, Any], tuple[Any, Any]] | None,
    checkpointer_for: Callable[[str], Any],
    approvals: Any,
    tracer: Any,
) -> Any:
    """`WorkflowBinding` 이 있는 run 을 업무 엔진으로 구동한다 (PLAN_61 Phase 9.5).

    ## 🔴 공급자가 없으면 **도너로 낙하하지 않는다**

    가장 자연스러운 구현이 *"엔진이 없으면 도너로"* 인데, 그러면 선언 기반 판정이 한 번도
    일어나지 않는 채 run 이 **완료로** 끝난다. 화면에는 아무 차이가 없다
    ([[wiring-exists-vs-wiring-runs]]). 조립이 아니라 **구동** 시점에 죽는 이유는, 결속
    없는 run 은 공급자 없이도 정상이기 때문이다 — 조립을 막으면 도너 경로가 함께 닫힌다.

    🔒 체크포인터 수명은 **여기가 진다.** 공급자가 열면 tick 마다 커넥션이 샌다(도너 갈래가
    같은 이유로 `finally` 에서 닫는다).
    """
    from src.infrastructure.agents.work_engine_cutover import drive_work_engine

    if work_engine_for is None:
        raise InvalidValue(
            "이 run 은 선언에 결속돼 있는데 업무 엔진 공급자가 없다 — 도너 그래프로 "
            "낙하하지 않는다(work engine supplier required, PLAN_61 Phase 9.5). "
            "낙하하면 선언 판정이 한 번도 없이 run 이 완료로 끝난다"
        )
    if tracer is None:
        raise InvalidValue(
            "agent tick driver requires a runtime tracer — "
            "없으면 실 tenant run이 조용히 관측 밖으로 나간다(PLAN_46 Phase 5.4)"
        )
    tracer.record_guarded(ctx, "agent.run", f"agent:run:{claimed.run_id}:start")
    checkpointer = checkpointer_for(scope.tenant_id)
    try:
        engine, engine_context = work_engine_for(ctx, scope, checkpointer)
        tracer.record_guarded(ctx, "agent.step", f"agent:run:{claimed.run_id}:drive")
        outcome = drive_work_engine(
            engine,
            engine_context,
            claimed=claimed,
            scope=scope,
            resume_for=lambda c, s: approvals.decision_for_run(c.run_id, s),
        )
        _record_terminal_events(tracer, ctx, claimed.run_id, outcome)
        return outcome
    finally:
        _close_checkpointer(checkpointer)


def _record_terminal_events(tracer: Any, ctx: Any, run_id: str, outcome: Any) -> None:
    """종결 관측 — 도너 갈래와 **같은 어휘**를 쓴다 (PLAN_51 Phase 4·6).

    🔒 여기서 어휘가 갈리면 카나리가 업무 엔진 run 을 전부 미달로 센다. 그래서 두 갈래가
    이 함수 하나를 공유한다([[sync-list-cannot-count-itself]]).
    """
    if outcome.termination_reason == "failed":
        tracer.record_guarded(
            ctx,
            "guardrail.block",
            f"agent:run:{run_id}:failed",
            termination_reason=outcome.termination_reason,
        )
    elif not outcome.done:
        tracer.record_guarded(
            ctx,
            "approval.gate",
            f"agent:run:{run_id}:approval",
            termination_reason=outcome.termination_reason,
        )
    if outcome.done:
        tracer.record_guarded(
            ctx,
            "trace.persist",
            f"agent:run:{run_id}:persist",
            termination_reason=outcome.termination_reason,
        )
        tracer.check_terminal_coverage(ctx, terminal_status=outcome.termination_reason)


def build_dossier_research(
    app_factory: Callable[[], Any],
) -> Callable[[Any, Any], tuple[str, ...]]:
    """tick 안의 조사 착수 스텝을 조립한다 (PLAN_46 Phase 5.2).

    선택자·생산자·링크를 한자리에서 묶는다. 세 조각 모두 **tick 스코프**를 받아야 하므로
    run마다 새로 세운다 — 프로세스 전역에 두면 어느 테넌트의 스코프인지 알 수 없다.

    🔒 **링크는 아웃터 런타임 전용 어댑터**를 쓴다(`PostgresDossierJobLink`). 제품 서비스의
    `link_dossier_job`은 이름과 달리 제품 사용자를 전제한다 — `_require_write`와
    `_require_membership`이 tick의 `platform_service_account`를 막는다(실측). 통과시키려면
    역할을 빌려야 하는데, 그것이 Phase 7이 걷어낸 거짓 권위다(사람 판정 2026-08-15).
    """

    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.dossier_link_seam import PostgresDossierJobLink
    from src.infrastructure.agents.dossier_producer import (
        DossierResearchProducer,
        PostgresResearchReadyCases,
        request_ready_research,
    )

    select = PostgresResearchReadyCases(app_factory)
    # 🔴 2026-09-05. `DEEP_AGENT_MAX_ATTEMPTS` 는 `.env.example` 에만 있고 읽는 곳이
    #    레포 어디에도 없었다. 운영자가 그 값을 채워도 job 행에는 enqueue 기본값 3 이
    #    들어갔다. 여기서 읽어 producer 로 넘긴다 - 상한은 job 행의 CHECK 와 같은 1..10 이다.
    dossier_max_attempts = config._bounded_int_env(
        "DEEP_AGENT_MAX_ATTEMPTS", 3, minimum=1, maximum=10
    )

    def research(ctx: Any, scope: Any) -> tuple[str, ...]:
        producer = DossierResearchProducer(
            ctx=ctx,
            scope=scope,
            store=PostgresDeepAgentJobStore(app_factory),
            link_job=PostgresDossierJobLink(
                conn_factory=app_factory, scope=scope, clock=lambda: datetime.now(UTC)
            ),
            max_attempts=dossier_max_attempts,
        )
        return request_ready_research(ctx=ctx, scope=scope, select=select, producer=producer)

    return research


def _dossier_worker_id() -> str:
    """리스 소유자 id. Cloud Run Job 이 주는 실행·태스크 식별자를 쓴다.

    ⚠️ 고정 문자열을 기본값으로 두면 **두 태스크가 같은 소유자**가 되어 서로의 리스를
    유효하다고 읽는다. 그래서 실행 식별자가 없으면 PID 를 섞는다 — 같은 기계에서 두 번
    띄워도 갈린다.
    """
    execution = os.environ.get("CLOUD_RUN_EXECUTION", "").strip()
    task = os.environ.get("CLOUD_RUN_TASK_INDEX", "").strip()
    if execution:
        raw = f"dossier-{execution}-{task or '0'}"
    else:
        raw = f"dossier-local-{os.getpid()}"
    # store 의 `_WORKER` 정규식(영숫자와 `_.:-`, 120자)을 만족시킨다.
    safe = "".join(ch if ch.isalnum() or ch in "_.:-" else "-" for ch in raw)
    return safe[:120]


def build_run_executor(app_factory: Callable[[], Any]) -> Callable[[Any, Any], Any]:
    """승인 대기열의 **생산자**를 조립한다 (PLAN_54 C3 Phase 3·4).

    🔴 **이 조립이 없어서 `approval_requests` 가 운영에서 0행이었다.** 조각은 전부 있었다 —
       `ApprovalBoundExecutor`(도너 `ExecutorPort` 접합부) · `PostgresApprovalStager`(멱등
       승인행 생성) · `PostgresApprovalStatusReader` · `PostgresApprovalOutboxRef`. 그런데
       `src/` 어디에서도 서로 연결되지 않았고, 테스트만 이들을 불렀다. 검토함은 그래서
       **비어 있을 수밖에 없었다** — "승인할 것이 없다" 와 구별되지 않는 방식으로.

    🔒 **효과는 0이다.** 이 executor 는 외부로 아무것도 내보내지 않는다. 승인 행을 만들고
       `approval:{id}` 를 돌려준다. 점주가 `/v1/approvals` 에서 승인하면 그 트랜잭션이
       outbox job 을 만들고, 발신은 워커가 한다. 승인 후 재개돼 다시 불리면 이 executor 는
       그 job 을 **조회만** 한다 — enqueue 권한을 주면 에이전트가 자기 행동을 승인하는
       경로가 열린다.

    🔒 `required_approval_role` 은 기본 `store_mgr` 다. 매장 단위 집행이 기본이고, 테넌트
       전체를 흔드는 행동은 별도 판단이 필요하다 — 기본값을 넓히면 그 판단이 사라진다.
    """
    from src.infrastructure.agents.executor_seam import ApprovalBoundExecutor
    from src.infrastructure.kernel.approval_reader import (
        PostgresApprovalOutboxRef,
        PostgresApprovalStager,
        PostgresApprovalStatusReader,
    )

    stage = PostgresApprovalStager(app_factory)
    status = PostgresApprovalStatusReader(app_factory)
    outbox_ref = PostgresApprovalOutboxRef(app_factory)

    def executor_for(ctx: Any, scope: Any) -> Any:
        return ApprovalBoundExecutor(
            ctx=ctx,
            scope=scope,
            stage_approval=stage,
            approval_status=status,
            outbox_ref=outbox_ref,
        )

    return executor_for


def build_automation_provisioner(
    *,
    app_factory: Callable[[], Any] | None = None,
    admin_factory: Callable[[], Any] | None = None,
) -> Any | None:
    """기본 자동화 프로비저너 조립 — 스케줄러가 **발화할 것을 만든다** (PLAN_60 P2.4 · 진단 A3).

    ## 🔴 스케줄러만으로는 아무 일도 안 일어난다

    P2.7 이 `cron_expr` 를 **읽는 쪽**을 만들었는데, 그 표에 행을 넣는 production 경로가
    없었다 — `POST /v1/automations` 는 웹 BFF 에 호출자가 0건이고,
    `proactive_service_principals` 는 writer 자체가 시연 시드뿐이었다. 그래서 스케줄러가
    매분 돌면서 **매분 0건**을 보고했고, 그것은 한가한 분과 구별되지 않았다.

    ## 🔒 두 커넥션이 필요한 이유는 **권한이 갈려서**다

    `proactive_service_principals` 에는 `app` 역할의 INSERT 권한이 없다(0069 —
    *"Keep the application role read-only"*). 앱이 서비스 주체를 스스로 발급할 수 있으면
    승인 직무분리가 우회된다. 그래서 주체는 service-role, 등록부는 `app`+RLS 다.

    ⚠️ DSN 이 없으면 `None` — `build_automation_scheduler` 와 같은 규칙이다. prod 에서는
    스케줄러 조립이 먼저 예외를 내므로 이 경로가 조용히 꺼진 채 배포되지 않는다.
    """

    from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.runtime.automation_provisioning import AutomationProvisioner

    if app_factory is None:
        app_dsn = config.state_db_dsn()
        if not app_dsn:
            return None
        app_factory = config._conn_factory(app_dsn)
    if admin_factory is None:
        admin_dsn = os.environ.get("STOREOS_SERVICE_DSN", "").strip()
        if not admin_dsn:
            # 🔴 여기서 `state_db_dsn()` 으로 떨어지지 않는다. 앱 DSN 은 서비스 주체를 만들
            #    권한이 **없으므로**, 폴백하면 `InsufficientPrivilege` 가 테넌트 격리에
            #    먹혀 조용한 errors 한 줄이 된다 — 원인이 *"DSN 미설정"* 이라는 것을
            #    되짚을 수 없다([[hard-fail-default-needs-a-supplier]]).
            if config._is_prod():
                raise RuntimeError(
                    "APP_ENV=prod requires STOREOS_SERVICE_DSN to provision service principals"
                )
            return None
        admin_factory = config._conn_factory(admin_dsn)
    return AutomationProvisioner(
        tenant_ids=lambda: config._list_tenant_ids(cast(Any, admin_factory)),
        app_factory=cast(Any, app_factory),
        admin_factory=cast(Any, admin_factory),
        scope_for=GucTenantScope,
        credential_version="provisioned-v1",
        # 🔒 기준 부트스트랩도 **service-role** 로 쓴다 (PLAN_61 P6.9). 선언 INSERT 정책은
        #    `f02_has_store_role` 을 요구하는데 프로비저너에는 행위자가 없다 — 주체 발급이
        #    service-role 인 것과 같은 이유다.
        catalog=JsonIndustryDefaults(),
        standards_writer=PostgresStandardsWriter(cast(Any, admin_factory)),
    )


def build_observation_projection_worker(
    *,
    app_factory: Callable[[], Any] | None = None,
    admin_factory: Callable[[], Any] | None = None,
) -> Any | None:
    """관측 투영 워커 조립 — **tick 밖** 실행 경로 (PLAN_60 P2.6 · 진단 A7).

    ## 🔴 이 경로를 도는 production 코드가 0건이었다

    투영기(`observation_projection`)도 읽기(`observation_source`)도 실물이 있는데, 둘을
    이어 부르는 곳은 **시연 시드 하나뿐**이었다(실측 2026-08-29, AST). 그래서 데모에서는
    표가 차 있고 프로덕션에서는 비어, **같은 코드가 환경에 따라 다른 제품**이 됐다
    ([[readers-without-a-writer]]). 증상은 예외가 아니라 침묵이다 — 도구가 `absent` 를
    돌려주고 지시문이 *"확인 불가 → 알리지 않음"* 을 택한다.

    ## 🔒 왜 `/tick` 이 아닌가

    `build_dossier_worker` 와 같은 이유 계열이다. 투영을 tick 안에서 하면 run 이 자기
    사실을 만들어 자기가 읽게 되고, 그러면 `StoreObservations` 의 `freshness_hours` 창과
    `stale_sources`(*"수집이 3주 멈췄다"* 를 잡는 장치)가 **통째로 죽은 코드**가 된다.
    `test_donor_reachability.py` 가 그 판단을 먼저 적어 뒀다.

    ## ⚠️ DSN 이 없으면 `None` — 그러나 prod 에서는 조립 실패다

    `build_dossier_worker` 와 같은 규칙이다. 개발에서는 없는 것이 정상이고, prod 에서
    조용히 `None` 이 되면 관측이 영원히 비는데 아무도 모른다.
    """
    from src.infrastructure.agents.persistence.observation_refresh import (
        refresh_observations,
    )
    from src.infrastructure.agents.persistence.observation_worker import (
        ObservationWorker,
    )
    from src.infrastructure.agents.store_seam import PostgresTenantStore
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    prod = config._is_prod()
    if app_factory is None:
        app_dsn = config.state_db_dsn()
        if not app_dsn:
            if prod:
                raise RuntimeError("APP_ENV=prod requires DATABASE_URL for observation projection")
            return None
        app_factory = config._conn_factory(app_dsn)
    if admin_factory is None:
        admin_dsn = os.environ.get("STOREOS_SERVICE_DSN", "").strip() or config.state_db_dsn()
        if not admin_dsn:
            if prod:
                raise RuntimeError("APP_ENV=prod requires a service DSN to enumerate tenants")
            return None
        admin_factory = config._conn_factory(admin_dsn)

    factory = app_factory

    return ObservationWorker(
        tenant_ids=lambda: config._list_tenant_ids(cast(Any, admin_factory)),
        scope_for=GucTenantScope,
        # 🔒 스코프마다 새로 세운다 — 전역에 두면 어느 테넌트의 저장소인지 알 수 없고,
        #    그 혼선은 **다른 매장의 관측**으로 나타난다.
        store_for=lambda scope: PostgresTenantStore(factory, scope=scope),
        refresh=lambda *, scope, store: refresh_observations(factory, scope=scope, store=store),
    )


def build_standard_observation_worker(
    *,
    app_factory: Callable[[], Any] | None = None,
    admin_factory: Callable[[], Any] | None = None,
) -> Any | None:
    """기준 관측 워커 조립 (PLAN_61 Phase 6.10).

    ## ⚠️ 새 Job 을 만들지 않는다

    관측 투영 Job(`refresh_agent_observations.py`, 15분)에 얹힌다. 계획서가 6.9 에 적은
    경고가 여기에도 걸린다 — *"새 진입점을 만들면 둘 중 하나만 도는 날이 온다."*

    ## 🔒 커넥션이 둘인 이유

    열거는 `app`+RLS, 쓰기는 service-role 이다. `build_automation_provisioner` 와 같은
    비대칭이고 이유도 같다 — 행위자 없이 도는 Job 이라 선언·근거 쓰기의 RLS 정책
    (`f02_has_store_role`)을 만족시킬 주체가 없다.

    ⚠️ DSN 이 없으면 `None`, prod 에서는 **조립 실패**다. 조용히 꺼지면 기준이 영원히
    안 자라는데 화면은 *"아직 기준이 없어요"* 를 그려 정상 저하처럼 보인다.
    """
    from src.infrastructure.persistence.observation_series import (
        PostgresObservationSeries,
    )
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.runtime.standard_observations import (
        StandardObservationWorker,
    )

    prod = config._is_prod()
    if app_factory is None:
        app_dsn = config.state_db_dsn()
        if not app_dsn:
            if prod:
                raise RuntimeError("APP_ENV=prod requires DATABASE_URL for standard observations")
            return None
        app_factory = config._conn_factory(app_dsn)
    if admin_factory is None:
        admin_dsn = os.environ.get("STOREOS_SERVICE_DSN", "").strip()
        if not admin_dsn:
            # 🔴 앱 DSN 으로 폴백하지 않는다. 그 롤은 RLS 아래라 근거 INSERT 가 조용한
            #    0행이 되고, 증상은 *"기준이 안 자란다"* 라 원인과 안 닮는다
            #    ([[hard-fail-default-needs-a-supplier]]).
            if prod:
                raise RuntimeError(
                    "APP_ENV=prod requires STOREOS_SERVICE_DSN to record observed groundings"
                )
            return None
        admin_factory = config._conn_factory(admin_dsn)

    return StandardObservationWorker(
        tenant_ids=lambda: config._list_tenant_ids(cast(Any, admin_factory)),
        app_factory=cast(Any, app_factory),
        series=PostgresObservationSeries(cast(Any, admin_factory)),
        writer=PostgresStandardsWriter(cast(Any, admin_factory)),
        scope_for=GucTenantScope,
    )


def _service_conn_factory(injected: Callable[[], Any] | None) -> Callable[[], Any]:
    """선언·근거를 읽을 service-role factory (PLAN_61 Phase 9.4).

    🔴 **`app` 롤로 대체하지 않는다.** 그러면 RLS 가 0행을 주고 그 0행은 *"선언이 없다"* 와
    구별되지 않는다 — 조용한 실패가 fail-closed 보다 나쁘다.

    ⚠️ 그래서 미설정이면 **여기서 죽는다.** 메시지가 env 이름을 말하지 않으면 다음 사람은
    *"선언을 못 찾는다"* 를 데이터 문제로 읽는다(증상이 원인을 안 닮는다).
    """
    if injected is not None:
        return injected
    dsn = os.environ.get("STOREOS_SERVICE_DSN", "").strip()
    if not dsn:
        raise InvalidValue(
            "업무 엔진은 선언·근거를 service-role 로 읽는다 — STOREOS_SERVICE_DSN 이 필요하다. "
            "app 롤로 대체하면 RLS 가 0행을 주고 그것은 '선언이 없다' 와 구별되지 않는다"
        )
    return config._conn_factory(dsn)


def observed_row_count(observation: Any) -> dict[str, Any]:
    """관측의 **유일한 숫자**를 결정론으로 낸다 (PLAN_61 Phase 9.4).

    🔒 `compute` 노드가 존재하는 이유가 이것이다 — 모델이 *"3건"* 이라고 답해도 결과에
    실리는 것은 센서가 센 값이다(`_judge` 는 `computed` 를 돌려주지 않는다).

    ⚠️ 센서가 그 신호를 안 주면 **키를 만들지 않는다.** `0` 으로 메우면 *"안 셌다"* 와
    *"0건이었다"* 가 같은 값이 된다([[zero-firings-looks-like-idle]]).
    """
    raw = dict(getattr(observation, "signals", {}) or {}).get("row_count")
    if raw is None:
        return {}
    try:
        return {"observed_rows": int(str(raw))}
    except ValueError:
        return {}


def _autonomy_for(ctx: Any, *, default: Any) -> Any:
    """이 run 의 자율도. 🔒 정책이 말해 주지 않으면 **올리지 않는다**."""
    from src.domain.value_objects.enums import AutonomyLevel

    raw = getattr(getattr(ctx, "policy", None), "autonomy_level", None)
    if raw is None:
        return default
    try:
        return AutonomyLevel(str(raw))
    except ValueError:
        return default


class PostgresRunApprovalRef:
    """이 run 에 **이미 승인된** 요청 id. 없으면 `None` (PLAN_61 Phase 9.4).

    🔴 **읽기만 한다.** 만드는 쪽은 아직 없다 — `test_work_engine_context_gaps.py` 가
    그 공백을 등재한다. 여기서 행을 지어내면 승인 없이 집행이 나간다.
    """

    _SQL = (
        "SELECT id::text AS id FROM approval_requests "
        "WHERE tenant_id=%s AND run_id=%s AND status='approved' "
        "ORDER BY decided_at DESC LIMIT 1"
    )

    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory

    def approved_ref_for(self, run_id: str, scope: Any) -> str | None:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            row = conn.execute(self._SQL, (str(scope.tenant_id), run_id)).fetchone()
        if row is None:
            return None
        return str(row[0] if isinstance(row, tuple) else row["id"])


def _close_checkpointer(checkpointer: Any) -> None:
    """체크포인터가 소유한 커넥션을 반납한다(InMemorySaver 등은 무시)."""
    conn = getattr(checkpointer, "conn", None)
    if conn is not None and not getattr(conn, "closed", False):
        try:
            conn.close()
        except Exception as exc:  # noqa: BLE001 — 반납 실패가 tick을 죽이지 않는다
            _log.warning("checkpointer connection close failed: %s", type(exc).__name__)


def _agent_context(ctx: Any) -> Any:
    """도너 `StoreOsContext` — 매장 스코프는 **frozen identity**에서만 온다."""
    from src.domain.agents.value_objects.ids import StoreId
    from src.infrastructure.agents.context import StoreOsContext

    return StoreOsContext(store_id=StoreId(str(ctx.identity.store_id)))


def build_agent_notifier(
    *, ctx: Any, scope: Any, app_factory: Callable[[], Any], channel: str = "app"
) -> Any:
    """에이전트 발신 접합부를 조립한다 (PLAN_46 Phase 2).

    인앱(`web`·`app`·`magiclink`)은 `notification_deliveries`에 직접 착지하고, 그 밖의
    채널은 **항상 outbox**를 지난다 — 외부 발신은 되돌릴 수 없어서 승인·감사·재시도
    경계를 건너뛸 수 없다.

    🔴 **이전에는 이 조립이 없었다.** `build_container`가 `notifier=` 없이 불려
    도너 `ConsoleNotifier()`로 떨어졌고, 알림이 `print()`로 stdout에 나가고 사라졌다
    (실측 2026-08-15). 골격 `InAppNotifyDriver`조차 `src/`에 생성 지점이 0이었다 —
    발신 경로 자체가 production에 없었고 도너 스텁이 그 부재를 가리고 있었다.
    """
    from src.infrastructure.agents.notifier_seam import (
        ChannelBoundNotifier,
        render_judgment_candidate,
    )
    from src.infrastructure.drivers.notify import (
        InAppNotifyDriver,
        build_state_notification_deliver,
    )
    from src.infrastructure.outbox.worker import OutboxService
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

    repo = PostgresStateRepository(app_factory)
    return ChannelBoundNotifier(
        ctx=ctx,
        scope=scope,
        # `enqueue`는 단순 INSERT다 — tick의 trace_hook·aggregate_worker는 dispatch 경로가
        # 쓰는 것이라 발신 적재에는 필요 없다.
        outbox=OutboxService(app_factory),
        # 🔴 **`opt_out` 을 실제로 채운다** (2026-08-17 · `E5e`). 이전에는 이 인자를 아무도
        #    넘기지 않아 집합이 **항상 비어 있었다** — `notify.py:119` 의 수신거부 분기는
        #    코드로 존재하면서 한 번도 참이 될 수 없었다. 메커니즘이 있는데 공급자가 없는
        #    상태이고, 그건 "수신거부가 된다" 는 거짓 안심을 만든다.
        #
        #    🔒 **주제·채널별로 묻는다.** 사용자 단위로 뭉치면 근무표 알림을 끈 사람이
        #    사고 알림까지 못 받는다 — 그건 안전 문제다.
        inapp=InAppNotifyDriver(
            deliver=build_state_notification_deliver(repo, scope),
            opt_out=_inapp_opt_out(app_factory, scope, channel),
        ),
        render=render_judgment_candidate,
        channel=channel,
    )


def _inapp_opt_out(app_factory: Any, scope: Any, channel: str) -> set[str]:
    """인앱 수신거부 집합 — 조립 시점에 한 번 읽는다.

    🔒 **조회가 실패하면 빈 집합이다(=전원 수신).** 수신거부를 못 읽었다고 알림을 전부
    막으면 근무표가 나왔는데 아무도 모르는 상태가 된다. 두 방향 중 **알림이 가는 쪽**이
    덜 나쁘다 — 원치 않는 알림은 다시 끄면 되지만, 안 온 알림은 되돌릴 수 없다.

    ⚠️ 이 판정은 `channel` 을 주제로 쓴다. 발신 지점이 주제를 알려 주기 시작하면
    그 값으로 바꾼다 — 지금 조립은 채널만 안다.
    """
    from psycopg.rows import dict_row

    from src.infrastructure.api.notification_preferences import (
        NOTIFICATION_TOPICS,
        opted_out_user_ids,
    )

    tenant_id = getattr(scope, "tenant_id", None)
    if not tenant_id:
        return set()
    try:
        with app_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                blocked: set[str] = set()
                for topic in NOTIFICATION_TOPICS:
                    blocked |= opted_out_user_ids(
                        cur, tenant_id=str(tenant_id), topic=topic, channel="inapp"
                    )
                return blocked
    except Exception:  # noqa: BLE001 — 위 docstring: 못 읽으면 막지 않는다
        _log.warning("알림 수신거부 조회 실패 — 이번 발신은 전원 수신으로 진행한다")
        return set()


def build_agent_grounding(*, ctx: Any, gateway: Any) -> Any:
    """근거 대조(환각 게이트)를 게이트웨이 경유로 조립한다 (PLAN_46 Phase 3).

    🔴 **이전에는 이 조립이 없었다.** `build_container`가 `grounding=` 없이 불려
    `AlwaysGrounded()`로 떨어졌고, `is_grounded()`가 **무조건 `True`** 를 돌려줬다
    (실측 2026-08-15). MON-03 지시문은 "지어내지 마십시오"라고 말하지만 지어냈는지
    검사하는 축이 production에 없었다.

    🔒 **도너 빌더를 그대로 쓰지 않는다.** `build_model_grounding`은 도너
    `resolve_chat_model`(= `init_chat_model` 직행)을 쓰는데, 그 경로에는 privacy 판정도
    예산도 감사도 없다. `GatewayBoundModelFactory`로 꽂아 모든 대조 호출이 게이트웨이를
    지나게 한다.

    🔒 **review 슬롯이 없으면 게이트웨이가 차단한다.** 그러면 `is_grounded`가 예외로
    끊기고 판정이 알림이 되지 못한다 — 근거를 대조하지 못한 채 통과시키느니 멈춘다.
    """
    from src.infrastructure.agents.external.grounding import ModelGrounding
    from src.infrastructure.agents.model_seam import GatewayBoundModelFactory

    factory = GatewayBoundModelFactory(
        ctx=ctx,
        gateway=gateway,
        purpose="store_monitor",
        data_class="internal",
        model_route="review",
    )
    # 모델 문자열은 프롬프트 참조용이다 — 실제 슬롯은 frozen 정책의 review_model이고
    # 게이트웨이가 그것과 대조한다.
    return ModelGrounding(factory(str(getattr(ctx.policy, "review_model", "") or "review")))


def _default_agent_container(
    *,
    store: Any,
    notifier: Any,
    grounding: Any,
    stale_sources: Any,
    kernel_tools: Any = (),
    kernel_middleware: Any = None,
) -> Any:
    """도너 컨테이너 — 포트를 **명시 주입**한다 (PLAN_46 Phase 1 센서가 강제).

    `build_container`는 포트 10개가 전부 optional이고 기본값이 도너 dev 구현이다.
    미주입은 조용한 낙하다 — `print()`도 `return True`도 예외를 내지 않는다.
    실측 3종: `store`→`InMemoryStore`, `notifier`→`ConsoleNotifier`,
    `grounding`→`AlwaysGrounded`(무조건 통과).

    `ledger`·`profiles`·`similarity`·`budget`는 주입한 store 위에 세운다 — 도너 기본값과
    같은 구현이지만, **어떤 store 위에 서는지를 composition root가 말하게** 한다.
    """
    # 🔒 `None`을 명시로 넘겨도 무력화되지 않는다. 배선 센서(AST)는 **키워드가 있는지**만
    # 보므로 `grounding=None`은 센서를 통과하고 도너 스텁으로 떨어진다 — 값 자체를 막는다.
    for name, value in (
        ("store", store),
        ("notifier", notifier),
        ("grounding", grounding),
        ("stale_sources", stale_sources),
    ):
        if value is None:
            raise InvalidValue(
                f"agent container requires a real {name} — "
                f"None을 넘기면 도너 dev 스텁으로 떨어진다(PLAN_46 Phase 1~3)"
            )
    from src.infrastructure.agents.config.container import build_container
    from src.infrastructure.agents.external.case_ids import UuidCaseIdFactory
    from src.infrastructure.agents.external.clock import SystemClock
    from src.infrastructure.agents.persistence.ledger_repo import (
        StoreCaseSimilarity,
        StoreLedger,
        StoreSignalBudget,
    )
    from src.infrastructure.agents.persistence.profile_repo import StoreProfiles

    return build_container(
        store=store,
        clock=SystemClock(),
        ledger=StoreLedger(store),
        profiles=StoreProfiles(store),
        similarity=StoreCaseSimilarity(store),
        budget=StoreSignalBudget(store),
        case_ids=UuidCaseIdFactory(),
        notifier=notifier,
        grounding=grounding,
        stale_sources=stale_sources,
        # 🔒 커널 도구는 **run 스코프**다(미들웨어가 `ctx` 를 든다). 다른 포트처럼 조립
        #    시점에 한 번 만들 수 없어 driver 가 run 마다 넘긴다 — 그래서 여기 기본값이
        #    있다. 그 기본값이 곧 A5 의 공백이므로, driver 쪽에서는 명시 주입을 강제한다.
        kernel_tools=kernel_tools,
        kernel_middleware=kernel_middleware,
    )


def _default_agent_graph(
    *,
    container: Any,
    model: Any,
    checkpointer: Any,
    subagents: Any = None,
    executor: Any = None,
) -> Any:
    """capability 에 집행 권한이 있으면 concierge, 아니면 patrol (PLAN_54 C3 Phase 3·4).

    🔒 **executor 유무가 앱을 가른다.** patrol 은 `execute` 툴이 아예 없어서 승인 행을
       만들 수 없고(도너 설계: *"사람 없는 배치에서 인터럽트는 승인이 아니라 정지"*),
       concierge 는 `execute` 를 HITL 로 감싼다. Store OS 에서는 그 인터럽트가 정지가
       아니라 **승인 대기**다 — 검토함이 비동기로 사람을 데려온다.

    🔒 갈림의 근거는 코드가 아니라 매핑이다(`instructions.EXECUTING_CAPABILITIES`).
       "executor 를 주면 집행할 수 있다" 를 암묵 규칙으로 두지 않고, 어느 capability 가
       집행하는지를 **제품 결정 표면 한 곳**에 적는다.
    """
    if executor is None:
        from src.infrastructure.agents.apps import build_patrol_agent

        return build_patrol_agent(
            container, model=model, checkpointer=checkpointer, subagents=subagents
        )
    from src.infrastructure.agents.apps import build_concierge_agent

    return build_concierge_agent(
        container,
        model=model,
        executor=executor,
        checkpointer=checkpointer,
        subagents=subagents,
    )


def _unconfigured_agent_driver(claimed: Any, _scope: Any) -> Any:
    """driver 자리가 비었을 때 쓰는 fail-closed 스텁.

    PLAN_44가 실행 층을 제거해 `/tick`의 driver 자리가 비었다(PLAN_45 Phase 3가 채운다).
    그 자리를 `None`으로 두면 claim된 run이 `TypeError: 'NoneType' object is not callable`로
    넘어져 **원인이 로그에서 사라진다**. 미배선은 상태이므로 상태를 이름으로 말한다.

    재시도 가능한 예외다 — run을 terminal로 보내지 않는다. `run_tick`이 lease를 반납하고
    다음 tick이 같은 run을 다시 claim하므로, 배선이 끝나면 그 run이 그대로 구동된다.
    미배선을 이유로 사용자의 run을 죽이지 않는다.
    """
    raise AgentRuntimeUnavailable(
        f"에이전트 런타임이 배선되지 않아 run을 구동할 수 없습니다"
        f"(run_id={getattr(claimed, 'run_id', '?')}). "
        f"PLAN_45 Phase 3에서 도너 루프를 GraphDriver로 배선한다 — "
        f"그전까지 이 run은 terminal이 아니라 재시도 대기 상태다."
    )


def _degraded_provider(_payload: object) -> str:
    """키 미설정(개발) 시 no-op provider — 외부 호출 없음."""
    return ""


def build_vision_gateway(
    conn_factory: Callable[[], Any] | None = None,
    *,
    vision_model: str | None = None,
    deepseek_timeout_s: int | None = None,
    image_sanitizer: Any = None,
) -> object | None:
    """사진 판정용 게이트웨이. 🔴 **제품 텍스트 게이트웨이와 다른 물건이다.**

    `build_model_gateway()` 의 슬롯은 text·review 둘뿐이고 **둘 다 이미지를 못 받는다**
    (실측: 이미지 블록에 HTTP 400). 그래서 `VisionDriver` 에 그것을 주면 사진이 아니라
    `photo_ref` **문자열**만 모델에 닿고, 모델은 본 적 없는 것에 `pass` 를 준다.

    🔒 여기가 `vision_capable=True` 를 선언하는 **두 자리 중 하나**다(다른 하나는 OKF 인입).
    선언이 늘어나는 것을 `test/security/test_vision_cannot_reach_a_text_model.py` 가 센다.

    ⚠️ 키가 없으면 `None` 을 준다 — 가짜 게이트웨이를 만들지 않는다. 부르는 쪽이 `None` 을
    보고 사진 항목을 **사람 검토로** 보내는 것이 옳은 저하다.
    """
    from src.infrastructure.model.deepseek_provider import (
        DEFAULT_VISION_MODEL,
        make_deepseek_vision_provider,
    )
    from src.infrastructure.model.gateway import StaticModelGateway
    from src.infrastructure.model.resilient_provider import make_resilient_provider
    from src.infrastructure.okf.image_sanitizer import PillowImageSanitizer

    key = config.deepseek_api_key()
    if not key:
        return None
    model = vision_model or os.environ.get("DEEPSEEK_VISION_MODEL", DEFAULT_VISION_MODEL)
    provider = make_resilient_provider(
        make_deepseek_vision_provider(
            api_key=key,
            model=model,
            timeout_s=deepseek_timeout_s,
            # 🔒 **기본 활성.** 직원 사진은 PII 이고 EXIF 에 위치·시각이 들어 있다.
            #    OKF 인입 vision 이 이미 하는 정화를 같은 바이트의 다른 문에서만
            #    빠뜨리지 않는다(9A sec-vision).
            image_sanitizer=image_sanitizer or PillowImageSanitizer(),
        ),
        max_retries=env_int("DEEPSEEK_MAX_RETRIES", 2),
    )
    kwargs: dict[str, Any] = {}
    if conn_factory is not None:
        from src.infrastructure.model.audit_sink import RepositoryAuditSink
        from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
        from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

        kwargs["budget_ledger"] = PostgresModelBudgetLedger(conn_factory)
        kwargs["audit_sink"] = RepositoryAuditSink(PostgresStateRepository(conn_factory))
        kwargs["audit_required"] = config._is_prod()
    return StaticModelGateway(
        provider=provider,
        provider_name="deepseek",
        model_name=model,
        vision_capable=True,
        **kwargs,
    )


def _okf_embed_usage_sink(usage: Any) -> None:
    """search/upsert-time 임베딩 비용을 관측 로그로 표면화(감사 F-A: 死 rate 활성화·정직성)."""
    _log.debug(
        "okf embed usage: model=%s tokens=%s cost=%sKRW",
        usage.get("model_name"),
        usage.get("input_tokens"),
        usage.get("estimated_cost_krw"),
    )


#: 인입 워커의 **고정 행위자 id**. 감사 컬럼이 uuid 라 문자열을 쓸 수 없다(실측).
#: 결정적 값이라 배포마다 바뀌지 않는다 — 감사에서 같은 주체로 묶인다.
OKF_INGEST_WORKER_ACTOR_ID = str(uuid.uuid5(uuid.NAMESPACE_DNS, "okf-ingest-worker.storeos"))


@dataclass(frozen=True)
class OkfIngestCallbacks:
    """LightRAG 인입이 요구하는 콜백 묶음 (PLAN_32 A10).

    🔒 셋이 **한 게이트웨이·한 원장**을 공유한다. 따로 조립하면 `OKF_INGEST_CEILING_KRW`
    상한이 원장 수만큼 늘어난다 — 상한이 두 개면 상한이 아니다.
    """

    embedding_func: Any
    """async · numpy 배열 반환. `EmbeddingFunc(func=...)` 에 그대로 넣는다."""

    llm_model_func: Any
    """async · str 반환. 엔티티 추출용이며 BLOCK 은 예외로 올라온다."""

    vision_model_func: Any
    """async · str 반환. 표·이미지·수식을 검색가능 캡션으로 만든다(PLAN_32A L2).

    ⚠️ `None` 을 넘기면 멀티모달 블록이 **조용히 캡션 없이** 지나간다 — richness-first
    결정(2026-06-26)과 어긋난다. BLOCK 은 빈 캡션으로 degrade 한다(추출 LLM 과 다르다).
    """

    embedding_dim: int


OKF_INGEST_CEILING_ENV = "OKF_INGEST_CEILING_KRW"

# 사용자 결정 2026-08-19: 비용 상한 해제(운영 기본값까지). runaway backstop 만 남긴다.
AT_REST_KEY_ENV = "AT_REST_KEY"


def resolve_at_rest_key() -> str | None:
    """at-rest 보관 키. **prod 에서 미설정이면 조립을 거부한다.**

    🔒 왜 fail-closed 인가: 대안은 *"키가 없으면 그냥 보관을 안 한다"* 인데, 그러면
    개인정보 보호 장치가 **env 하나 빠뜨린 것만으로 조용히 꺼진다.** 이 레포가 privacy
    통제에 일관되게 취하는 자세를 따른다 — 꺼졌다는 사실이 드러나야 한다.

    ⚠️ 그 대가는 명시한다: 운영에서 이 값을 안 넣으면 **인입 워커가 아예 뜨지 않는다.**
    배포 전에 시크릿을 먼저 넣어야 한다.
    """
    key = env_text(AT_REST_KEY_ENV, "").strip()
    if key:
        return key
    if config._is_prod():
        raise RuntimeError(
            f"APP_ENV=prod requires {AT_REST_KEY_ENV} — 원본 at-rest 암호화 보관 키가 없으면 "
            "인입을 실행하지 않는다(개인정보 통제가 조용히 꺼지는 것을 막는다)."
        )
    _log.warning(
        "%s 미설정 — 원본 at-rest 암호화 보관을 하지 않는다(dev 한정). 운영에서는 조립이 거부된다.",
        AT_REST_KEY_ENV,
    )
    return None


_OKF_INGEST_DEFAULT_CEILING_KRW = 1_000_000_000


def _build_platform_corpus_ledger() -> Any:
    """전역 코퍼스 인입 전용 원장 — 상한은 env 로 조정한다.

    🔒 **기본값을 둔다.** 미설정을 "닫힘" 으로 하면 인입 잡이 조용히 아무것도 못 하고
    초록으로 끝난다 — 이 레포가 최근에 두 번 겪은 은폐 모양이다. 대신 기본값을 넉넉하지
    않게 잡아, 폭주가 청구서보다 먼저 이 상한에 닿게 한다.

    ⚠️ 반대로 **0 은 무제한이 아니라 닫힘**이다(`PlatformCorpusBudgetLedger`). 설정 실수로
    빈 값이 들어왔을 때 무제한이 되면 그 실수는 청구서에서 처음 드러난다.
    """
    from src.infrastructure.model.budget_ledger import PlatformCorpusBudgetLedger

    return PlatformCorpusBudgetLedger(
        ceiling_krw=env_int(OKF_INGEST_CEILING_ENV, _OKF_INGEST_DEFAULT_CEILING_KRW)
    )


def build_knowledge_ingestion(*, conn_factory: Callable[[], Any] | None = None) -> object | None:
    """KnowledgeIngestionPort(인입 잡 큐) 조립 (PLAN_32 §2.1·§3).

    State Plane(storeos-db, RLS)의 okf_ingest_jobs에 인입 잡을 적재한다(enqueue). 실제 파싱·인입은
    워커 컨테이너가 잡을 소비. state DSN 미설정(개발)이면 None. conn_factory 주입 가능(테스트).
    """
    from src.infrastructure.okf.ingest_queue import PostgresKnowledgeIngestion

    if conn_factory is None:
        dsn = config.state_db_dsn()
        if not dsn:
            return None
        conn_factory = config._conn_factory(dsn)
    return PostgresKnowledgeIngestion(conn_factory)


def build_trace_exporter(*, tracer: Any | None = None) -> object:
    """OTel trace exporter 조립 (PLAN_29 · IMPL_TRAJECTORY D1).

    `OTEL_EXPORTER_OTLP_ENDPOINT` 설정 시 OTLP HTTP exporter로 span 전송, 미설정이면 no-op.
    tracer 주입 시(테스트) 그대로 사용. 실 collector/endpoint는 배포(PLAN_34)에서 확정.
    """
    from src.infrastructure.observability.otel_exporter import OtelTraceExporter

    if tracer is not None:
        return OtelTraceExporter(tracer=tracer)
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return OtelTraceExporter(tracer=None)  # no-op
    # 🔒 목적지를 먼저 검증한다 — 인증 헤더를 붙이기 **전**이다(P0.3).
    endpoint = _validated_otlp_endpoint(endpoint)
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    from src.infrastructure.observability.pinned_ids import PinnedIdGenerator
    from src.infrastructure.observability.span_export_metrics import (
        CountingSpanExporter,
    )

    # 🔑 결정론 span/trace id를 SDK에 강제한다(PLAN_51 Phase 3). `start_span`은 span_id를
    #    인자로 받지 않으므로 `IdGenerator`를 갈아야 한다. **우리 provider에만** 붙는다 —
    #    `set_tracer_provider` 호출은 레포 전수 0건이라 전역 오염이 없다(3S 실측).
    ids = PinnedIdGenerator()
    provider = TracerProvider(
        resource=Resource.create({"service.name": "store-os"}), id_generator=ids
    )
    headers = _otlp_auth_headers(endpoint)
    exporter = (
        OTLPSpanExporter(endpoint=endpoint, headers=headers)
        if headers
        else OTLPSpanExporter(endpoint=endpoint)
    )
    # 🔒 계측은 `BatchSpanProcessor` **안쪽**이다(PLAN_51 Phase 1 · X-4). 밖에 달면 워커
    #    스레드의 401·타임아웃을 볼 수 없다 — `export()`는 큐에 넣고 True를 돌려준다.
    metrics = CountingSpanExporter(exporter)
    provider.add_span_processor(BatchSpanProcessor(metrics))
    # provider 전달 — SIGTERM drain 시 force_flush/shutdown으로 버퍼 비움(감사 otel-flush).
    return OtelTraceExporter(
        tracer=provider.get_tracer("store-os"),
        provider=provider,
        metrics=metrics,
        ids=ids,
    )


_LANGFUSE_OTLP_PATH = "/api/public/otel"


def _validated_otlp_endpoint(endpoint: str) -> str:
    """목적지 정책은 `observability.trace_destination`이 소유한다(P0.3).

    규칙 본문을 여기 두지 않는 이유: hosted 도메인 문자열이 `src/` 에 흩어지면 P0.4 센서의
    면제 목록이 늘어나고, 늘어난 만큼 센서가 약해진다.
    """
    from src.infrastructure.observability.trace_destination import (
        validated_otlp_endpoint,
    )

    return validated_otlp_endpoint(endpoint)


def otlp_endpoint_accepted(endpoint: str) -> bool:
    """readiness 판정 — 조립과 같은 규칙을 쓴다."""
    from src.infrastructure.observability.trace_destination import (
        otlp_endpoint_accepted as _accepted,
    )

    return _accepted(endpoint)


def _otlp_auth_headers(endpoint: str) -> dict[str, str] | None:
    """OTLP 전송에 실을 인증 헤더. 없으면 `None`(익명 collector).

    ## 왜 파생시키나 — 시크릿 출처를 둘로 만들지 않는다

    `OTEL_EXPORTER_OTLP_HEADERS`에 `Basic base64(pk:sk)`를 손으로 넣어도 동작한다.
    그러나 그러면 **같은 Langfuse 키가 두 곳**에 살고, 키를 갱신할 때 한쪽만 바꾸면
    트레이스가 **조용히 401**로 죽는다 — 아무도 실패를 못 본다(exporter는 배치라
    호출부에 예외를 던지지 않는다). 이 세션이 반복해서 잡은 결함과 같은 형태다.

    그래서 endpoint가 Langfuse일 때는 `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`에서
    **파생**한다. 키의 출처는 하나다.

    명시 `OTEL_EXPORTER_OTLP_HEADERS`가 있으면 건드리지 않는다 — SDK가 그것을 읽으므로
    여기서 `None`을 돌려주면 그대로 쓰인다(다른 collector로 보내는 경로를 막지 않는다).
    """
    if os.environ.get("OTEL_EXPORTER_OTLP_HEADERS"):
        return None  # 운영자가 명시했다 — SDK가 env에서 직접 읽는다
    if _LANGFUSE_OTLP_PATH not in endpoint:
        return None
    public_key = os.environ.get("LANGFUSE_PUBLIC_KEY")
    secret_key = os.environ.get("LANGFUSE_SECRET_KEY")
    if not public_key or not secret_key:
        # 🔒 키 없이 Langfuse로 보내면 401이 배치 안에서 조용히 쌓인다. 경고를 남긴다.
        _log.warning(
            "OTLP endpoint가 Langfuse인데 LANGFUSE_PUBLIC_KEY/SECRET_KEY가 없습니다 — "
            "트레이스가 인증 실패로 버려집니다."
        )
        return None
    import base64

    token = base64.b64encode(f"{public_key}:{secret_key}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def _postgres_reachable(dsn: str) -> bool:
    try:
        import psycopg
    except ImportError:
        # 무로그 흡수 금지(감사 infra-mod-okf-12) — 단 드라이버 부재와 연결실패를 구분.
        _log.warning("psycopg 미설치 — state_db 도달성 미확인")
        return False
    try:
        with psycopg.connect(dsn, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception as exc:  # noqa: BLE001 — 도달성 probe는 모든 실패를 unhealthy로 흡수
        # exc만 로깅(dsn 평문/비번 미노출). DNS/auth/timeout 구분은 exc가 담는다.
        _log.warning("state_db 도달성 확인 실패: %s", exc)
        return False


def _readiness_check(name: str, check: Callable[[], bool]) -> bool:
    try:
        return bool(check())
    except Exception:  # noqa: BLE001 -- dependency failures must produce 503, not a 500
        _log.warning("readiness dependency check failed: %s", name)
        return False


def build_sandbox_control_from_env() -> Any | None:
    """샌드박스 제어 서비스를 조립한다 (PLAN_65 Phase 3).

    ## 🔴 이것은 **서버 쪽**이다

    `build_remote_sandbox_from_env` 는 도구 실행을 위임하는 **클라이언트**를 만들고, 이
    함수는 그 위임을 받는 **서비스**를 만든다. 둘은 같은 프로세스에 있지 않다.

    ## 🔒 버전 문자열은 한 출처에서 온다

    양쪽이 `SANDBOX_API_VERSION` 을 읽는다. 서버에 자기 기본값을 두면 둘 다 기본값으로 뜬
    배포에서 값이 갈릴 수 있고, 그때 모든 요청이 `sandbox_api_version_drift` 로 거절된다.

    ## 🔴 실행기 선택이 곧 격리 여부다

    `SANDBOX_EXECUTOR=local_process` 는 요청이 준 argv 를 그 기계에서 그대로 돌린다. 운영은
    `cloud_run` 만 허용하며, 그 판정은 실행기 자신도 다시 한 번 한다.
    """
    from src.infrastructure.api.sandbox_control import build_sandbox_control_app
    from src.infrastructure.persistence.sandbox_control_ledger import (
        PostgresSandboxControlLedger,
    )

    secret = env_text("SANDBOX_CONTROL_SHARED_SECRET", "")
    dsn = env_text("SANDBOX_CONTROL_DATABASE_URL", "")
    if not secret or not dsn:
        if config._is_prod():
            raise RuntimeError(
                "APP_ENV=prod requires SANDBOX_CONTROL_SHARED_SECRET and "
                "SANDBOX_CONTROL_DATABASE_URL"
            )
        return None

    storage = build_storage_adapter()
    if storage is None:
        # 🔴 저장소가 없으면 출력을 **참조로 돌려줄 수 없다.** 그 상태로 뜨면 실행은 되는데
        #    결과가 아무 데도 없고, 그것은 실패가 아니라 빈 성공으로 보인다.
        raise RuntimeError("sandbox control requires object storage (GCS_STORAGE_BUCKET)")

    return build_sandbox_control_app(
        ledger=PostgresSandboxControlLedger(config._conn_factory(dsn)),
        executor=_build_sandbox_executor(storage),
        authenticate=_sandbox_control_authenticator(secret),
        max_limits=_sandbox_server_limits(),
        api_version=os.environ.get("SANDBOX_API_VERSION", "v1"),
        health_evidence_ref=env_text("SANDBOX_HEALTH_EVIDENCE_REF", "") or None,
        execution_evidence_ref=env_text("SANDBOX_EXECUTION_EVIDENCE_REF", "") or None,
    )


def _sandbox_server_limits() -> Any:
    """서버가 인정하는 최대치. 클라이언트와 **같은 키**를 읽는다."""
    from src.domain.interfaces.ports import SandboxLimits

    return SandboxLimits(
        cpu_millis=env_int("SANDBOX_MAX_CPU_MILLIS", 2000),
        memory_mb=env_int("SANDBOX_MAX_MEMORY_MB", 1024),
        max_processes=env_int("SANDBOX_MAX_PROCESSES", 32),
        timeout_ms=env_int("SANDBOX_MAX_TIMEOUT_MS", 120000),
        max_output_bytes=env_int("SANDBOX_MAX_OUTPUT_BYTES", 1048576),
        max_artifact_bytes=env_int("SANDBOX_MAX_ARTIFACT_BYTES", 8388608),
    )


def _sandbox_control_authenticator(secret: str) -> Any:
    """제어 자격증명 검사기.

    🔒 `compare_digest` 를 쓴다. `==` 는 첫 다른 바이트에서 멈추므로 응답 시간이 맞은
       접두사의 길이를 알려 준다 - 그 누출은 원격에서도 통계적으로 읽힌다.
    """
    import hmac

    def _authenticate(token: str, tenant_id: str) -> bool:
        del tenant_id  # 공유 비밀은 테넌트별이 아니다. 테넌트 경계는 원장이 건다.
        return hmac.compare_digest(token, secret)

    return _authenticate


def _build_sandbox_executor(storage: Any) -> Any:
    """실행 엔진을 고른다."""
    from src.infrastructure.sandbox.executors import (
        CloudRunJobSandboxExecutor,
        LocalProcessSandboxExecutor,
    )

    choice = env_text("SANDBOX_EXECUTOR", "cloud_run")
    if choice == "local_process":
        # 🔴 격리가 없다. 실행기 자신이 운영에서 생성을 거부하지만, 여기서도 한 번 더
        #    막는다 - 조립을 읽는 사람이 그 사실을 여기서 보게 하려는 것이다.
        if config._is_prod():
            raise RuntimeError("APP_ENV=prod refuses SANDBOX_EXECUTOR=local_process")
        return LocalProcessSandboxExecutor(storage=storage, acknowledged_unsafe=True)
    if choice != "cloud_run":
        raise RuntimeError(f"SANDBOX_EXECUTOR must be cloud_run or local_process, got {choice!r}")

    project_id = env_text("GOOGLE_CLOUD_PROJECT", "")
    region = env_text("SANDBOX_RUNNER_REGION", "")
    job_name = env_text("SANDBOX_RUNNER_JOB", "")
    if not project_id or not region or not job_name:
        raise RuntimeError(
            "SANDBOX_EXECUTOR=cloud_run requires GOOGLE_CLOUD_PROJECT, "
            "SANDBOX_RUNNER_REGION and SANDBOX_RUNNER_JOB"
        )
    import httpx

    return CloudRunJobSandboxExecutor(
        storage=storage,
        job_storage=_sandbox_job_storage(storage),
        client=httpx.Client(timeout=30.0),
        token_provider=_google_access_token,
        project_id=project_id,
        region=region,
        job_name=job_name,
    )


def _sandbox_job_storage(storage: Any) -> Any:
    """러너가 출력을 쓰는 버킷.

    ## 🔴 제품 버킷과 같아서는 안 된다

    러너 Job 은 신뢰할 수 없는 코드를 돌리고, Cloud Run 태스크 안에서는 메타데이터 서버가
    그대로 도달 가능하다. 즉 실행된 코드가 그 Job 의 서비스 계정 토큰을 얻을 수 있다.
    그 계정에 제품 버킷 쓰기가 있으면, 샌드박스 하나가 **다른 테넌트의 산출물을 덮어쓸 수
    있는 권한**을 얻는다. 그래서 러너에게는 자기 버킷 하나만 준다.

    🔒 제어 서비스가 그 버킷에서 바이트를 읽어 **제품 버킷으로 옮긴 뒤에** 참조를 원장에
       적는다. 옮기지 않으면 원장이 가리키는 값이 나중에 바뀔 수 있다.

    ⚠️ 개발에서는 버킷을 둘 만들 이유가 없으므로 같은 어댑터로 접는다. 운영에서 접히면
       경계가 사라지므로 조립이 거부된다.
    """
    bucket = env_text("SANDBOX_OUTPUT_BUCKET", "")
    product = env_text("GCS_STORAGE_BUCKET", "")
    if bucket and product and bucket == product:
        raise RuntimeError("SANDBOX_OUTPUT_BUCKET must not equal GCS_STORAGE_BUCKET")
    if not bucket:
        if config._is_prod():
            raise RuntimeError("SANDBOX_EXECUTOR=cloud_run requires SANDBOX_OUTPUT_BUCKET")
        return storage

    from src.infrastructure.storage.gcs_storage import GcsStorageAdapter

    return GcsStorageAdapter(bucket=bucket, project_id=env_text("GOOGLE_CLOUD_PROJECT", "") or None)


def _google_access_token() -> str:
    """Cloud Run Admin API 용 토큰.

    ⚠️ 매번 새로 받는다. 한 번 받아 두고 재사용하면 만료 뒤부터 조용히 실패한다
       (`gcs_storage.py` 가 서명 토큰에서 같은 실측을 적어 두었다).
    """
    import google.auth
    import google.auth.transport.requests

    credentials, _project = google.auth.default(
        scopes=("https://www.googleapis.com/auth/cloud-platform",)
    )
    credentials.refresh(google.auth.transport.requests.Request())
    token = getattr(credentials, "token", None)
    if not isinstance(token, str) or not token:
        raise RuntimeError("google application default credentials produced no access token")
    return token
