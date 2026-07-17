"""Composition root — env 기반으로 실 어댑터를 조립한다 (Clean Arch: DI는 여기서만).

도메인/애플리케이션은 포트(`ports.py`)에만 의존하고, 실제 구현 선택·배선은 이 모듈이 한다.
개발 환경은 일부 외부 exporter를 비활성화할 수 있지만, production 필수 dependency는
구성 누락 시 fail-closed한다. ModelGateway·LangGraph·HITL·MCP·sandbox 배선도 여기서 조립한다.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from src.domain.errors import InvalidValue
from src.domain.services.capability_catalog import (
    DEFAULT_REQUIRED_CAPABILITIES,
    require_agent_run_capability,
)
from src.infrastructure.app_env import app_env as canonical_app_env
from src.infrastructure.app_env import is_prod as canonical_is_prod
from src.infrastructure.deploy.contracts import DependencyStatus

if TYPE_CHECKING:
    from src.application.automations.create_automation_run import AutomationEventWorker
    from src.domain.interfaces.ports import RunContext, ToolRegistryPort
    from src.infrastructure.api.agent_runs import PostgresAgentRunService
    from src.infrastructure.api.automation import PostgresAutomationService
    from src.infrastructure.api.control_plane import PostgresControlPlaneService
    from src.infrastructure.api.customer_cases import PostgresCustomerCaseService
    from src.infrastructure.api.dashboard import PostgresDashboardService
    from src.infrastructure.api.deep_agent_jobs import PostgresDeepAgentJobService
    from src.infrastructure.api.eval_promotion import PostgresEvalPromotionService
    from src.infrastructure.api.finance import PostgresFinanceService
    from src.infrastructure.api.grants import PostgresGrantService
    from src.infrastructure.api.growth import PostgresGrowthService
    from src.infrastructure.api.incidents import PostgresIncidentService
    from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
    from src.infrastructure.api.manager import PostgresManagerService
    from src.infrastructure.api.operation_sessions import PostgresOperationSessionService
    from src.infrastructure.api.operations import PostgresOperationsService
    from src.infrastructure.api.pos_webhooks import PostgresPosWebhookService
    from src.infrastructure.api.schedules import PostgresScheduleService
    from src.infrastructure.api.soft_memory import PostgresSoftMemoryService
    from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver

_log = logging.getLogger(__name__)


def state_db_dsn() -> str | None:
    """운영 State Plane(Postgres RLS) 연결 문자열. 미설정이면 None."""
    return os.environ.get("DATABASE_URL") or os.environ.get("STOREOS_APP_DSN")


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

    required = _is_prod() if required is None else required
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


def build_product_identity_resolver() -> Callable[[str], object] | None:
    """Supabase JWT verifier. 미설정 시 product API는 503으로 fail-closed."""
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_PUBLISHABLE_KEY") or os.environ.get("SUPABASE_ANON_KEY")
    if not url or not key:
        return None
    from src.infrastructure.auth.supabase_jwt import SupabaseJWTVerifier

    return SupabaseJWTVerifier(url, key).verify


def build_product_action_stager() -> Callable[[object, object], object] | None:
    """검증된 product action과 승인 요청을 한 tenant 트랜잭션에 staging한다."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.product_approvals import PostgresProductApprovalService

    service = PostgresProductApprovalService(lambda: psycopg.connect(dsn))
    return cast(Callable[[object, object], object], service.stage)


def build_product_approval_service() -> object | None:
    """HITL approval queue + atomic resume/reject service."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.product_approvals import PostgresProductApprovalService

    return PostgresProductApprovalService(lambda: psycopg.connect(dsn))


def build_soft_memory_store() -> object | None:
    """Governed soft-preference store; DB 미설정 시 API/runtime이 fail-closed한다."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    from src.infrastructure.memory import PostgresSoftMemoryStore

    return PostgresSoftMemoryStore(_conn_factory(dsn))


def build_soft_memory_service() -> PostgresSoftMemoryService | None:
    """Authenticated proposal/approval/export/delete surface for governed memory."""

    dsn = state_db_dsn()
    if not dsn:
        return None
    from src.infrastructure.api.soft_memory import PostgresSoftMemoryService

    return PostgresSoftMemoryService(_conn_factory(dsn))


def build_runtime_tool_registry(mcp_runtime: Any | None = None) -> ToolRegistryPort:
    """Build the canonical registry used by both run freeze and active execution."""

    from src.domain.services.soft_memory import SOFT_MEMORY_PROPOSAL_TOOL
    from src.infrastructure.kernel.capability_sensors import CONTEXT_SENSOR_TOOL_NAMES
    from src.infrastructure.kernel.policy_hook import StaticToolRegistry
    from src.infrastructure.runtime.tool_execution import LOCAL_SYNC_TOOL_NAMES

    local_names = [
        *LOCAL_SYNC_TOOL_NAMES,
        *CONTEXT_SENSOR_TOOL_NAMES,
        "schedule_confirm",
        SOFT_MEMORY_PROPOSAL_TOOL,
    ]
    if os.environ.get("SANDBOX_ENABLED", "").lower() in {"1", "true", "on"}:
        local_names.append("sandbox_execute")
    local_registry = StaticToolRegistry().bind_executables(local_names)
    if mcp_runtime is None:
        return local_registry
    from src.infrastructure.mcp import CompositeToolRegistry

    remote_names = {
        tool.exposed_name
        for server in mcp_runtime.manifest.servers
        for tool in server.tools
    }
    collisions = sorted(
        name for name in remote_names if local_registry.resolve(name, "") is not None
    )
    if collisions:
        raise RuntimeError(
            "MCP exposed tool names collide with the local registry: "
            + ",".join(collisions)
        )

    return CompositeToolRegistry(
        (local_registry, cast(Any, mcp_runtime.gateway.registry))
    )


def _build_agent_run_components(
    *,
    mcp_runtime: Any | None = None,
    artifact_resolver: RuntimeArtifactResolver | None = None,
) -> tuple[Any, Any, str] | None:
    dsn = state_db_dsn()
    if not dsn:
        return None
    salt = os.environ.get("RUNTIME_CANARY_SALT_VERSION")
    if not salt:
        if _is_prod():
            raise RuntimeError("APP_ENV=prod requires RUNTIME_CANARY_SALT_VERSION")
        salt = "local-v1"
    from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    factory = _conn_factory(dsn)
    if (
        _is_prod()
        and os.environ.get("MCP_ENABLED", "").lower() in {"1", "true", "on"}
        and mcp_runtime is None
    ):
        raise RuntimeError("production agent run service requires the composed MCP runtime")
    registry = build_runtime_tool_registry(mcp_runtime)
    embedding_route = _embedding_route(required=_is_prod())
    providers = ("nvidia",) + (
        (embedding_route[0],) if embedding_route is not None else ()
    )
    policy_provider = PostgresPolicyProvider(
        factory,
        registry=registry,
        provider_allowlist=providers,
        embedding_provider=(embedding_route[0] if embedding_route else None),
        embedding_model=(embedding_route[1] if embedding_route else None),
    )
    run_factory = PostgresAgentRunFactory(
        factory,
        policy_provider=policy_provider,
        artifact_resolver=(artifact_resolver or build_runtime_artifact_resolver()),
    )
    return factory, run_factory, salt


def build_agent_run_service(
    *,
    mcp_runtime: Any | None = None,
    artifact_resolver: RuntimeArtifactResolver | None = None,
) -> PostgresAgentRunService | None:
    """Authenticated run creation with tenant policy + atomic runtime canary freeze."""

    components = _build_agent_run_components(
        mcp_runtime=mcp_runtime, artifact_resolver=artifact_resolver
    )
    if components is None:
        return None
    from src.infrastructure.api.agent_runs import PostgresAgentRunService

    factory, run_factory, salt = components
    return PostgresAgentRunService(factory, run_factory=run_factory, salt_version=salt)


def build_automation_event_worker(
    *,
    mcp_runtime: Any | None = None,
    artifact_resolver: RuntimeArtifactResolver | None = None,
) -> AutomationEventWorker | None:
    """Private trusted-event entrypoint; intentionally absent from FastAPI routers."""

    components = _build_agent_run_components(
        mcp_runtime=mcp_runtime, artifact_resolver=artifact_resolver
    )
    if components is None:
        return None
    from datetime import timedelta

    from src.application.automations.create_automation_run import AutomationEventWorker
    from src.infrastructure.runtime.automation_worker import (
        PostgresPlatformServicePrincipalResolver,
    )

    factory, run_factory, salt = components
    return AutomationEventWorker(
        resolve_principal=PostgresPlatformServicePrincipalResolver(factory),
        gateway=run_factory,
        salt_version=salt,
        max_event_age=timedelta(
            seconds=_bounded_int_env(
                "PROACTIVE_EVENT_MAX_AGE_SECONDS", 300, minimum=1, maximum=86_400
            )
        ),
        allow_tenant_wide=os.environ.get(
            "PROACTIVE_ALLOW_TENANT_WIDE", "false"
        ).lower()
        in {"1", "true", "on"},
    )


def build_deep_agent_job_service() -> PostgresDeepAgentJobService | None:
    """Authenticated tenant/store-scoped read and cancellation surface for M5 jobs."""

    dsn = state_db_dsn()
    if not dsn:
        return None
    from src.infrastructure.api.deep_agent_jobs import PostgresDeepAgentJobService

    return PostgresDeepAgentJobService(_conn_factory(dsn))


def build_operations_service() -> PostgresOperationsService | None:
    """PEO-02/LAB-01/AutomationInbox product API service; DB 미설정 시 fail-closed."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.operations import PostgresOperationsService

    return PostgresOperationsService(lambda: psycopg.connect(dsn))


def build_automation_service() -> PostgresAutomationService | None:
    """PLAN_07 local registry/review inbox path; no scheduler or event-bus worker."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.automation import PostgresAutomationService

    return PostgresAutomationService(lambda: psycopg.connect(dsn))


def build_control_plane_service() -> PostgresControlPlaneService | None:
    """PLAN_08 internal control-plane service; DB 미설정 시 API는 fail-closed한다."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.control_plane import PostgresControlPlaneService

    return PostgresControlPlaneService(lambda: psycopg.connect(dsn))


def build_eval_promotion_service(
    *,
    artifact_resolver: RuntimeArtifactResolver | None = None,
    mcp_runtime: Any | None = None,
) -> PostgresEvalPromotionService | None:
    """PLAN_11 eval/promotion control plane; DB 미설정 시 API는 fail-closed한다."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    from src.infrastructure.api.eval_promotion import PostgresEvalPromotionService
    from src.infrastructure.evaluation.curation import PostgresGoldenCaseCurator
    from src.infrastructure.evaluation.runtime_eval import PostgresGoldenEvalRunner
    from src.infrastructure.kernel.capability_sensors import CapabilitySensorRegistry
    from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
    from src.infrastructure.observability.runtime_trace import PostgresTrajectoryStore
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider

    factory = _conn_factory(dsn)
    artifacts = artifact_resolver or build_runtime_artifact_resolver()
    golden_max_cases = _bounded_int_env(
        "GOLDEN_EVAL_MAX_CASES", 5, minimum=1, maximum=100
    )
    curator = None
    if artifacts is not None:
        trajectory = PostgresTrajectoryStore(factory)
        repository = PostgresStateRepository(factory)
        registry = build_runtime_tool_registry(mcp_runtime)
        sensor_policy = StaticToolPolicyGateway(
            registry=registry,
            quota=PostgresToolQuotaEnforcer(factory),
            audit_sink=RepositoryToolAuditSink(repository),
            receipt_key=_tool_receipt_key(),
        )
        embedding_route = _embedding_route(required=_is_prod())
        providers = ("nvidia",) + (
            (embedding_route[0],) if embedding_route is not None else ()
        )
        policy_provider = PostgresPolicyProvider(
            factory,
            registry=registry,
            provider_allowlist=providers,
            embedding_provider=(embedding_route[0] if embedding_route else None),
            embedding_model=(embedding_route[1] if embedding_route else None),
        )
        sensors = CapabilitySensorRegistry(
            repository,
            tool_policy=sensor_policy,
            tool_registry=registry,
            policy_provider=policy_provider,
        )
        curator = PostgresGoldenCaseCurator(
            factory,
            sensor_resolver=sensors.resolve,
            case_registry=PostgresGoldenEvalRunner(
                factory,
                trajectory,
                max_cases=golden_max_cases,
            ),
            artifact_resolver=artifacts,
        )
    return PostgresEvalPromotionService(
        factory,
        golden_case_curator=curator,
        artifact_resolver=artifacts,
        golden_max_cases=golden_max_cases,
    )


def build_growth_service() -> PostgresGrowthService | None:
    """PLAN_12~14/17 local-only growth drafts; DB 미설정 시 fail-closed."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.growth import PostgresGrowthService

    return PostgresGrowthService(lambda: psycopg.connect(dsn))


def build_internal_operations_service() -> PostgresInternalOperationsService | None:
    """PLAN_15/16/18/19 internal operations service; DB 미설정 시 fail-closed."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.internal_operations import (
        PostgresInternalOperationsService,
    )

    return PostgresInternalOperationsService(lambda: psycopg.connect(dsn))


def build_pos_webhook_service() -> PostgresPosWebhookService | None:
    """PLAN_10 local signed webhook service; DB 미설정 시 API는 fail-closed한다."""
    dsn = state_db_dsn()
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


def build_dashboard_service() -> PostgresDashboardService | None:
    """PLAN_23 redacted dashboard read model; DB 미설정 시 fail-closed."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.dashboard import PostgresDashboardService

    return PostgresDashboardService(lambda: psycopg.connect(dsn))


def build_finance_service() -> PostgresFinanceService | None:
    """PLAN_40 F05 direct-cost margin read model; fail closed without State Plane DB."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.finance import PostgresFinanceService

    return PostgresFinanceService(lambda: psycopg.connect(dsn))


def build_grant_service() -> PostgresGrantService | None:
    """PLAN_40 F06 official-catalog read model; fail closed without State Plane DB."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.grants import PostgresGrantService

    return PostgresGrantService(lambda: psycopg.connect(dsn))


def build_manager_service() -> PostgresManagerService | None:
    """PLAN_40 F01 read-only manager briefing; fail closed without State Plane DB."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.manager import PostgresManagerService

    return PostgresManagerService(lambda: psycopg.connect(dsn))


def build_customer_case_service() -> PostgresCustomerCaseService | None:
    """PLAN_42 F08 manual customer-case vertical; fail closed without State Plane DB."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.customer_cases import PostgresCustomerCaseService

    return PostgresCustomerCaseService(lambda: psycopg.connect(dsn))


def build_incident_service() -> PostgresIncidentService | None:
    """PLAN_43 F09 local incident lifecycle; no external connector is composed."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.incidents import PostgresIncidentService

    return PostgresIncidentService(lambda: psycopg.connect(dsn))


def build_schedule_service(
    *, runtime_gateway: Any | None = None
) -> PostgresScheduleService | None:
    """PLAN_40 F03 product surface plus server-only shared-runtime linkage."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.schedules import PostgresScheduleService

    return PostgresScheduleService(
        lambda: psycopg.connect(dsn),
        runtime_gateway=runtime_gateway,
    )


def build_operation_session_service() -> PostgresOperationSessionService | None:
    """PLAN_40 F02 version-frozen operation sessions; fail closed without DB."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.operation_sessions import PostgresOperationSessionService

    return PostgresOperationSessionService(lambda: psycopg.connect(dsn))


def openai_api_key() -> str | None:
    """OpenAI 키(env 전용). OKF embedding/vision에만 사용한다."""
    return os.environ.get("OPENAI_API_KEY")


def nvidia_api_key() -> str | None:
    """NVIDIA hosted inference key (env only)."""
    return os.environ.get("NVIDIA_API_KEY")


def _embedding_route(*, required: bool = False) -> tuple[str, str] | None:
    """Return the only supported, dimension-pinned OKF embedding route."""
    provider = os.environ.get("KP_EMBEDDING_PROVIDER", "openai").strip()
    model = os.environ.get("KP_EMBEDDING_MODEL", "text-embedding-3-small").strip()
    try:
        dimension = int(os.environ.get("KP_EMBEDDING_DIM", "1536"))
    except ValueError as exc:
        raise RuntimeError("KP_EMBEDDING_DIM must be an integer") from exc
    if provider != "openai":
        raise RuntimeError("KP_EMBEDDING_PROVIDER must be openai for the active gateway")
    if model != "text-embedding-3-small" or dimension != 1536:
        raise RuntimeError(
            "OKF pgvector schema requires the 1536-dimensional text-embedding-3-small model"
        )
    if not openai_api_key():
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
    """POS/카드사 매출 드라이버 조립 — [Phase2 실POS] SalesSourcePort seam (§5.3).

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


def ingest_bizinfo_grants(
    *,
    repo: object,
    scope: object,
    extracted_at: str,
    rows: int = 100,
    max_pages: int = 1,
) -> object:
    """MON-03 전체 배선 — 기업마당 실수집 → 전역 grants_catalog 적재(idempotent).

    드라이버(infra)로 실 카탈로그를 fetch하고 ingest_grants(use case)로 적재한다. 전역 행
    (tenant_id NULL) 쓰기라 `repo`/`scope`는 플랫폼 service-role 경로여야 한다(RLS WITH CHECK
    상 app role은 전역 INSERT 불가). composition root에서만 driver↔use case를 결합한다(Clean Arch).
    """
    from src.application.use_cases.ingest_grants import ingest_grants
    from src.domain.interfaces.ports import StateRepository, TenantScope

    driver = build_bizinfo_driver()
    catalogs = driver.fetch_all(  # type: ignore[attr-defined]
        credential_ref=_BIZINFO_CRED_REF, rows=rows, max_pages=max_pages
    )
    return ingest_grants(
        catalogs=catalogs,
        source="bizinfo",
        repo=cast(StateRepository, repo),
        scope=cast(TenantScope, scope),
        extracted_at=extracted_at,
    )


def ingest_law(
    *,
    okf_adapter: Any,
    scope: Any,
    law_name: str,
    mst: str | None = None,
    credential_ref: str = _LAW_CRED_REF,
    policy: Any = None,
    max_articles: int | None = None,
    driver: Any = None,
) -> int:
    """법령 전체 배선 — 법제처 실수집 → OKF law_common 적재(RuleReference 근거, PLAN_32B).

    법령명으로 MST 조회(또는 mst 직접) → 조문 fetch → law_text_to_concept → AgeOKFAdapter.upsert
    (전역 scope.tenant_id='', workspace='law_common'). 전역 쓰기라 scope는 service-role 경로여야
    한다. driver↔adapter 결합은 composition root에서만(Clean Arch). 반환=적재 조문 수.
    driver 미주입 시 build_law_driver()(테스트는 fake 주입).
    """
    from src.infrastructure.okf.law_concept import law_text_to_concept

    if driver is None:
        driver = build_law_driver()
    if not mst:
        rows = driver.search(  # type: ignore[attr-defined]
            law_name=law_name, credential_ref=credential_ref, policy=policy
        )
        if not rows:
            return 0
        mst = rows[0]["mst"]
    articles = driver.fetch_law(  # type: ignore[attr-defined]
        credential_ref=credential_ref, mst=mst, policy=policy
    )
    if max_articles is not None:
        articles = articles[:max_articles]
    count = 0
    for article in articles:
        if not article.body.strip():
            continue
        okf_adapter.upsert(
            law_text_to_concept(article, law_name=law_name), scope, workspace="law_common"
        )
        count += 1
    return count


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
    """
    from src.domain.interfaces.ports import RuntimeIdentity
    from src.infrastructure.runtime.executable_digest import current_executable_digest

    scoped = f"okf-ingest:{job_id}"
    return RuntimeIdentity(
        tenant_id="",
        store_id=None,
        actor_id="okf-ingest-worker",
        actor_role="platform_service_account",
        session_id=scoped,
        thread_id=scoped,
        run_id=scoped,
        trace_id=scoped,
        event_id=scoped,
        idempotency_key=scoped,
        graph_version="g1",
        executable_digest=current_executable_digest(),
        prompt_version="p1",
        agent_version="a1",
        model_name=model_name,
        tool_registry_version="tr1",
        model_policy_version="mp1",
        policy_version="pv1",
        okf_commit_sha="",
        ruleset_version="r1",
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
    from src.domain.interfaces.ports import PolicySnapshot, TokenBudget
    from src.infrastructure.model.gateway import StaticModelGateway
    from src.infrastructure.model.openai_provider import make_openai_vision_provider

    key = api_key or openai_api_key()
    if not key:
        return None
    if identity is None:
        import uuid

        identity = _ingest_identity(job_id or uuid.uuid4().hex, model_name=model)
    gateway = StaticModelGateway(
        provider=make_openai_vision_provider(api_key=key, model=model),
        provider_name="openai",
        model_name=model,
    )
    policy = PolicySnapshot(
        tenant_id="",
        snapshot_hash="okf-vision",
        policy_version="pv1",
        tool_registry_version="tr1",
        model_policy_version="mp1",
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
    budget = TokenBudget(max_input_tokens=8000, max_output_tokens=2000, max_cost_krw=10000)
    return build_okf_ingest_vision(
        gateway=gateway,
        policy=policy,
        budget=budget,
        identity=identity,
        data_class=data_class,
        allowed_provider_transfer=allowed_provider_transfer,
    )


def build_storage_adapter() -> object | None:
    """Supabase Storage 어댑터 조립 (E4). SUPABASE_URL+SERVICE_ROLE_KEY 미설정 시 None.

    bucket은 SUPABASE_STORAGE_BUCKET(기본 'uploads'). service_role 키는 env 전용.
    """
    from src.infrastructure.storage.supabase_storage import SupabaseStorageAdapter

    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not (url and key):
        return None
    bucket = os.environ.get("SUPABASE_STORAGE_BUCKET", "uploads")
    return SupabaseStorageAdapter(base_url=url, service_key=key, bucket=bucket)


def _bounded_int_env(name: str, default: int, *, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} must be between {minimum} and {maximum}")
    return value


@dataclass(frozen=True)
class _OuterRunTiming:
    nvidia_timeout_seconds: int
    nvidia_max_retries: int
    inner_max_turns: int
    run_window_seconds: float
    lease_seconds: int
    heartbeat_seconds: int
    tick_timeout_seconds: int
    live_runs_per_request: int
    safety_margin_seconds: int = 30


def _outer_run_timing_from_env() -> _OuterRunTiming:
    """Validate one consistent provider → inner loop → lease → request window."""

    nvidia_timeout = _bounded_int_env(
        "NVIDIA_TIMEOUT_S", 60, minimum=10, maximum=300
    )
    nvidia_retries = _bounded_int_env(
        "NVIDIA_MAX_RETRIES", 1, minimum=0, maximum=3
    )
    inner_turns = _bounded_int_env(
        "INNER_AGENT_MAX_TURNS", 4, minimum=1, maximum=10
    )
    lease_seconds = _bounded_int_env(
        "OUTER_RUN_LEASE_SECONDS", 600, minimum=30, maximum=3600
    )
    heartbeat_seconds = _bounded_int_env(
        "OUTER_RUN_LEASE_HEARTBEAT_SECONDS", 60, minimum=5, maximum=600
    )
    tick_timeout = _bounded_int_env(
        "TICK_REQUEST_TIMEOUT_SECONDS", 900, minimum=120, maximum=3600
    )
    live_limit = _bounded_int_env(
        "TICK_LIVE_RUNS_PER_REQUEST", 1, minimum=1, maximum=10
    )
    provider_window = float(nvidia_timeout * (nvidia_retries + 1)) + 0.2 * (
        (2**nvidia_retries) - 1
    )
    run_window = provider_window * inner_turns
    safety_margin = 30
    if heartbeat_seconds * 2 > lease_seconds:
        raise RuntimeError(
            "OUTER_RUN_LEASE_HEARTBEAT_SECONDS must be at most half "
            "OUTER_RUN_LEASE_SECONDS"
        )
    if lease_seconds < run_window + safety_margin:
        raise RuntimeError(
            "OUTER_RUN_LEASE_SECONDS must cover INNER_AGENT_MAX_TURNS times "
            "the NVIDIA retry window plus safety margin"
        )
    if tick_timeout < run_window * live_limit + safety_margin:
        raise RuntimeError(
            "TICK_REQUEST_TIMEOUT_SECONDS must cover all live run windows plus "
            "safety margin"
        )
    return _OuterRunTiming(
        nvidia_timeout_seconds=nvidia_timeout,
        nvidia_max_retries=nvidia_retries,
        inner_max_turns=inner_turns,
        run_window_seconds=run_window,
        lease_seconds=lease_seconds,
        heartbeat_seconds=heartbeat_seconds,
        tick_timeout_seconds=tick_timeout,
        live_runs_per_request=live_limit,
        safety_margin_seconds=safety_margin,
    )


def _bounded_float_env(
    name: str, default: float, *, minimum: float, maximum: float
) -> float:
    raw = os.environ.get(name, str(default))
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number") from exc
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} must be between {minimum} and {maximum}")
    return value


def build_mon03_dossier_runtime(
    *,
    conn_factory: Callable[[], Any] | None = None,
    storage: Any | None = None,
    artifact_resolver: RuntimeArtifactResolver | None = None,
) -> object | None:
    """Compose the production DB-queued, stateless MON-03 Deep Agent worker."""

    if conn_factory is None:
        dsn = state_db_dsn()
        if not dsn:
            return None
        conn_factory = _conn_factory(dsn)
    artifact_storage = storage if storage is not None else build_storage_adapter()
    if artifact_storage is None:
        if _is_prod():
            raise RuntimeError(
                "APP_ENV=prod requires Supabase Storage for MON-03 Deep Agent results"
            )
        return None

    from src.application.run_context import RunContextResolver
    from src.infrastructure.agents import (
        PostgresDeepAgentJobStore,
        build_mon03_deep_agent_runtime,
        default_mon03_specialists,
    )
    from src.infrastructure.kernel.policy_hook import (
        StaticToolPolicyGateway,
        StaticToolRegistry,
    )
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

    registry = StaticToolRegistry()
    repo = PostgresStateRepository(conn_factory)
    tool_policy = StaticToolPolicyGateway(
        registry=registry,
        quota=PostgresToolQuotaEnforcer(conn_factory),
        audit_sink=RepositoryToolAuditSink(repo),
        receipt_key=_tool_receipt_key(),
    )
    artifacts = artifact_resolver or build_runtime_artifact_resolver()
    run_store = PostgresRunStateStore(conn_factory)
    resolver = RunContextResolver(
        run_store=run_store,
        artifact_available=(artifacts.identity_available if artifacts is not None else None),
    )
    return build_mon03_deep_agent_runtime(
        job_store=PostgresDeepAgentJobStore(
            conn_factory,
            lease_seconds=_bounded_int_env(
                "DEEP_AGENT_LEASE_SECONDS", 120, minimum=30, maximum=240
            ),
        ),
        context_resolver=lambda run_id, scope: resolver.resolve(run_id, scope),
        model_gateway=cast(
            Any,
            build_runtime_model_gateway(
                conn_factory,
                nvidia_timeout_s=_bounded_int_env(
                    "DEEP_AGENT_MODEL_TIMEOUT_SECONDS", 60, minimum=10, maximum=120
                ),
                nvidia_max_retries=_bounded_int_env(
                    "DEEP_AGENT_MODEL_MAX_RETRIES", 0, minimum=0, maximum=1
                ),
            ),
        ),
        tool_registry=registry,
        tool_policy=tool_policy,
        storage=cast(Any, artifact_storage),
        tools=(),
        specialists=default_mon03_specialists(),
        max_model_calls=_bounded_int_env(
            "DEEP_AGENT_MAX_MODEL_CALLS", 12, minimum=1, maximum=64
        ),
        max_tool_calls=_bounded_int_env(
            "DEEP_AGENT_MAX_TOOL_CALLS", 24, minimum=1, maximum=128
        ),
        model_call_window_seconds=(
            _bounded_int_env(
                "DEEP_AGENT_MODEL_TIMEOUT_SECONDS", 60, minimum=10, maximum=120
            )
            * (
                _bounded_int_env(
                    "DEEP_AGENT_MODEL_MAX_RETRIES", 0, minimum=0, maximum=1
                )
                + 1
            )
            + 2
        ),
    )


def _scoped_credential_resolver() -> object | None:
    raw = os.environ.get("STOREOS_SCOPED_CREDENTIALS_JSON")
    if not raw:
        return None
    from src.infrastructure.security.credential_resolver import ScopedCredentialResolver

    return ScopedCredentialResolver.from_json(raw)


def build_secure_mcp_runtime_from_env() -> object | None:
    """Build the reviewed MCP allowlist; production cannot silently omit it."""
    enabled = os.environ.get("MCP_ENABLED", "").lower() in {"1", "true", "on"}
    if not enabled:
        if _is_prod():
            raise RuntimeError("APP_ENV=prod requires MCP_ENABLED=true")
        return None
    raw = os.environ.get("MCP_MANIFEST_JSON")
    if not raw:
        raise RuntimeError("MCP_ENABLED requires MCP_MANIFEST_JSON")
    dsn = state_db_dsn()
    storage = build_storage_adapter()
    credentials = _scoped_credential_resolver()
    if not dsn or storage is None or credentials is None:
        raise RuntimeError("MCP requires State DB, Storage, and scoped credentials")
    try:
        source = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("MCP_MANIFEST_JSON is invalid") from exc
    if not isinstance(source, dict) or not isinstance(source.get("servers"), list):
        raise RuntimeError("MCP manifest must contain an explicit server list")

    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
    from src.infrastructure.mcp import (
        build_secure_mcp_runtime,
        parse_mcp_manifest,
    )
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

    try:
        manifest = parse_mcp_manifest(source)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("MCP manifest does not satisfy the pinned contract") from exc
    factory = _conn_factory(dsn)
    repo = PostgresStateRepository(factory)
    return build_secure_mcp_runtime(
        manifest,
        storage=cast(Any, storage),
        credential_resolver=cast(Any, credentials),
        quota=PostgresToolQuotaEnforcer(factory),
        audit_sink=RepositoryToolAuditSink(repo),
        receipt_key=_tool_receipt_key(),
    )


def build_remote_sandbox_from_env() -> object | None:
    """Build the remote-only sandbox adapter; there is intentionally no host fallback."""
    enabled = os.environ.get("SANDBOX_ENABLED", "").lower() in {"1", "true", "on"}
    if not enabled:
        if _is_prod():
            raise RuntimeError("APP_ENV=prod requires SANDBOX_ENABLED=true")
        return None
    endpoint = os.environ.get("SANDBOX_CONTROL_ENDPOINT")
    if not endpoint:
        raise RuntimeError("SANDBOX_ENABLED requires SANDBOX_CONTROL_ENDPOINT")
    dsn = state_db_dsn()
    credentials = _scoped_credential_resolver()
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
        cpu_millis=int(os.environ.get("SANDBOX_MAX_CPU_MILLIS", "2000")),
        memory_mb=int(os.environ.get("SANDBOX_MAX_MEMORY_MB", "1024")),
        max_processes=int(os.environ.get("SANDBOX_MAX_PROCESSES", "32")),
        timeout_ms=int(os.environ.get("SANDBOX_MAX_TIMEOUT_MS", "120000")),
        max_output_bytes=int(os.environ.get("SANDBOX_MAX_OUTPUT_BYTES", "1048576")),
        max_artifact_bytes=int(
            os.environ.get("SANDBOX_MAX_ARTIFACT_BYTES", "8388608")
        ),
    )
    return build_remote_sandbox_adapter(
        endpoint=endpoint,
        api_version=os.environ.get("SANDBOX_API_VERSION", "v1"),
        control_credential_ref=credential_ref,
        credential_resolver=cast(Any, credentials),
        audit_store=PostgresSandboxAuditStore(_conn_factory(dsn)),
        max_limits=limits,
        allowed_network_hosts=_json_list("SANDBOX_ALLOWED_NETWORK_HOSTS_JSON"),
        allowed_secret_refs=_json_list("SANDBOX_ALLOWED_SECRET_REFS_JSON"),
    )


def build_law_egress_policy() -> Any:
    """법령 fetch용 PolicySnapshot — egress allowlist에 www.law.go.kr 포함(allowlist 강제).

    드라이버 egress 불변식(assert_egress_allowed)을 켜기 위한 최소 정책. 법령 호스트만 허용.
    """
    from src.domain.interfaces.ports import PolicySnapshot
    from src.infrastructure.drivers.law import LAW_HOST

    return PolicySnapshot(
        tenant_id="",
        snapshot_hash="law-egress",
        policy_version="pv1",
        tool_registry_version="tr1",
        model_policy_version="mp1",
        tool_policy_version="tp1",
        budget_policy_version="bp1",
        approval_policy_version="ap1",
        data_classification_policy_ref="dc1",
        redaction_policy_ref="rd1",
        trace_policy_ref="trp1",
        delegation_policy_ref="delegation-policy:non-runtime-law-egress",
        delegation_policy_version=1,
        delegation_policy_hash=hashlib.sha256(
            b"delegation-policy:non-runtime-law-egress:v1"
        ).hexdigest(),
        compiled_authorization_digest="sha256:"
        + hashlib.sha256(b"no-runtime-authority:law-egress:v1").hexdigest(),
        revocation_epoch=0,
        provider_allowlist=(LAW_HOST,),
    )


def ingest_corpus(
    *,
    okf_adapter: Any,
    scope: Any,
    laws: Any = None,
    policy: Any = None,
    max_articles: int | None = None,
    driver: Any = None,
) -> dict[str, int]:
    """법령 코퍼스 일괄 적재 — manifest 순회 ingest_law (PLAN_32B). 반환=법령별 조문 수.

    laws 기본=LAW_CORPUS 전체. 한 법령 실패는 격리(0으로 기록·로그)하고 계속 — 부분 실패가
    전체 적재를 막지 않는다. 결정론 cid라 재실행 멱등. driver는 1회 조립해 전 법령 재사용.
    """
    from src.infrastructure.okf.law_corpus import LAW_CORPUS

    items = LAW_CORPUS if laws is None else laws
    if driver is None:
        driver = build_law_driver()
    counts: dict[str, int] = {}
    for law in items:
        name = str(getattr(law, "name", law))
        try:
            counts[name] = ingest_law(
                okf_adapter=okf_adapter,
                scope=scope,
                law_name=name,
                policy=policy,
                max_articles=max_articles,
                driver=driver,
            )
        except Exception as exc:  # 부분 실패 격리(은닉 금지 — 로그)
            counts[name] = 0
            _log.warning("법령 코퍼스 적재 실패(건너뜀): %s — %s", name, exc)
    return counts


def _conn_factory(dsn: str) -> Callable[[], Any]:
    import psycopg

    def factory() -> Any:
        return psycopg.connect(dsn)

    return factory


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
        if _is_prod():
            raise RuntimeError("APP_ENV=prod requires TOOL_RECEIPT_HMAC_KEY")
        return hashlib.sha256(b"store-os-local-tool-receipt-key").digest()
    try:
        decoded = base64.b64decode(configured, validate=True)
    except (ValueError, binascii.Error):
        decoded = configured.encode("utf-8")
    if len(decoded) < 32:
        raise RuntimeError("TOOL_RECEIPT_HMAC_KEY must contain at least 32 bytes")
    return decoded


def _required_secret_bytes(name: str) -> bytes:
    """Decode one 32+ byte env secret without logging or returning its source text."""

    import base64
    import binascii

    configured = os.environ.get(name)
    if not configured:
        raise RuntimeError(f"{name} is required")
    try:
        decoded = base64.b64decode(configured, validate=True)
    except (ValueError, binascii.Error):
        decoded = configured.encode("utf-8")
    if len(decoded) < 32:
        raise RuntimeError(f"{name} must contain at least 32 bytes")
    return decoded


def build_tick_outbox_dispatcher() -> Callable[..., str] | None:
    """Build the real signed HTTPS outbox relay selected by deployment config."""

    mode = os.environ.get("TICK_OUTBOX_DISPATCHER", "").strip().lower()
    if not mode:
        if _is_prod():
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
            signing_key=_required_secret_bytes("OUTBOX_DISPATCH_HMAC_KEY"),
            timeout_ms=_bounded_int_env(
                "OUTBOX_DISPATCH_TIMEOUT_MS", 10_000, minimum=100, maximum=120_000
            ),
        ),
    )


def build_runtime_live_dependency_probes(
    *,
    mcp_runtime: Any | None,
    sandbox_runtime: Any | None,
) -> Any | None:
    """Build the exact authenticated M6 probes required by production `/readyz`."""

    if not _is_prod():
        return None
    raw = os.environ.get("RUNTIME_LIVE_DEPENDENCY_PROBES_JSON")
    profiles = os.environ.get("SANDBOX_EXECUTION_PROFILES_JSON")
    if not raw or not profiles:
        raise RuntimeError("production live dependency probe contract is required")
    dispatcher = build_tick_outbox_dispatcher()
    if dispatcher is None:
        raise RuntimeError("production live dependency probe contract is required")
    from src.infrastructure.deploy.live_readiness import RuntimeLiveDependencyProbes

    try:
        return RuntimeLiveDependencyProbes.from_json(
            raw,
            sandbox_profiles_raw=profiles,
            mcp_runtime=mcp_runtime,
            sandbox_runtime=sandbox_runtime,
            outbox_dispatcher=dispatcher,
        )
    except (TypeError, ValueError) as exc:
        raise RuntimeError("production live dependency probe contract is invalid") from exc


def build_sandbox_tool_executor_from_env(
    sandbox_runtime: Any | None,
    gateway: Any,
) -> object | None:
    """Bind reviewed server-owned execution profiles to the remote sandbox."""

    if sandbox_runtime is None:
        return None
    raw = os.environ.get("SANDBOX_EXECUTION_PROFILES_JSON")
    if not raw:
        if _is_prod():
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


def build_authorized_tick_dispatcher(
    conn_factory: Callable[[], Any],
    *,
    fallback: Callable[..., str] | None,
    sandbox_runtime: Any | None,
    mcp_runtime: Any | None = None,
    artifact_resolver: RuntimeArtifactResolver | None = None,
) -> Callable[..., str] | None:
    """Bind frozen MCP/sandbox effects to the leased outbox worker."""

    if sandbox_runtime is None:
        if _is_prod():
            raise RuntimeError("production /tick requires the remote sandbox runtime")
        return fallback
    if fallback is None:
        raise RuntimeError("sandbox outbox execution requires a real fallback dispatcher")
    artifacts = artifact_resolver or build_runtime_artifact_resolver(required=True)
    assert artifacts is not None

    from src.application.run_context import RunContextResolver
    from src.infrastructure.kernel.policy_hook import (
        StaticToolPolicyGateway,
        StaticToolRegistry,
    )
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.outbox.authorized_dispatcher import (
        AuthorizedOutboxDispatcher,
        PostgresAuthorizedSandboxLoader,
    )
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.runtime.tool_call_store import PostgresToolAuthorizationStore

    gateway = StaticToolPolicyGateway(
        registry=StaticToolRegistry(),
        audit_sink=RepositoryToolAuditSink(PostgresStateRepository(conn_factory)),
        receipt_key=_tool_receipt_key(),
    )
    executor = build_sandbox_tool_executor_from_env(sandbox_runtime, gateway)
    if executor is None:
        raise RuntimeError("sandbox execution profiles are required")
    mcp_executor = None
    mcp_gateway = None
    if mcp_runtime is not None:
        from src.infrastructure.mcp import MCPToolExecutor

        mcp_executor = MCPToolExecutor(mcp_runtime)
        mcp_gateway = mcp_runtime.gateway
    run_store = PostgresRunStateStore(conn_factory)
    loader = PostgresAuthorizedSandboxLoader(
        conn_factory,
        RunContextResolver(
            run_store=run_store,
            artifact_available=artifacts.identity_available,
        ),
        PostgresToolAuthorizationStore(conn_factory),
        artifact_resolver=artifacts,
    )
    return AuthorizedOutboxDispatcher(
        loader,
        cast(Any, executor),
        gateway,
        fallback,
        mcp_executor,
        mcp_gateway,
    )


@dataclass(frozen=True)
class _TenantCapabilityRuntime:
    driver: Any
    service: Any
    sensor_resolver: Any
    run_store: Any
    policy_provider: Any


def _build_default_graph_runtime(
    conn_factory: Callable[[], Any],
    tenant_id: str,
    *,
    runtime_tracer: Any | None = None,
    deep_agent_runtime: Any | None = None,
    mcp_runtime: Any | None = None,
    artifact_resolver: RuntimeArtifactResolver | None = None,
    nvidia_timeout_s: int = 60,
    nvidia_max_retries: int = 1,
    inner_agent_max_turns: int = 4,
) -> _TenantCapabilityRuntime:
    """`/tick` 기본 driver — capability HITL 그래프(sense→decide→stage→gate→consume_resume→act).

    F-D-4: 실 driver 조립 — NVIDIA ModelGateway(privacy/budget/trace 포함) + capability sensor
    레지스트리(mon03/exe01/peo01/peo02/lab01, 미매핑 fail-closed) + ToolPolicyGateway.
    policy는 run 생성 시 저장한 full snapshot만 복원한다. read는 즉시 done,
    write(propose)는 park(durable HITL).
    PG 어댑터(approval stage·nonce 단일소비·outbox·tri-state resume_resolver)는
    `build_capability_driver`가 조립.
    """
    from src.application.capability_tick import CapabilityTickService
    from src.application.mon03_dossier import Mon03DossierDispatcher
    from src.application.run_context import RunContextResolver
    from src.domain.services.soft_memory import (
        SOFT_MEMORY_AGENT_NAME,
        SOFT_MEMORY_PROPOSAL_TOOL,
    )
    from src.infrastructure.api.soft_memory import PostgresSoftMemoryService
    from src.infrastructure.kernel.capability_sensors import (
        CONTEXT_SENSOR_TOOL_NAMES,
        CapabilitySensorRegistry,
    )
    from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway, StaticToolRegistry
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
    from src.infrastructure.memory import (
        PostgresSoftMemoryStore,
        RunSoftMemoryContextProvider,
        RunSoftMemoryProposalHook,
        SoftMemoryContextHook,
    )
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
    from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
    from src.infrastructure.runtime.graph_driver import build_capability_driver
    from src.infrastructure.runtime.schedule_approval import (
        PostgresSchedulePreparedDecisionResolver,
    )
    from src.infrastructure.runtime.tool_call_store import PostgresToolAuthorizationStore
    from src.infrastructure.runtime.tool_execution import (
        LOCAL_SYNC_TOOL_NAMES,
        ToolExecutionRegistry,
    )

    repo = PostgresStateRepository(conn_factory)
    local_names = [
        *LOCAL_SYNC_TOOL_NAMES,
        *CONTEXT_SENSOR_TOOL_NAMES,
        "schedule_confirm",
        SOFT_MEMORY_PROPOSAL_TOOL,
    ]
    if os.environ.get("SANDBOX_ENABLED", "").lower() in {"1", "true", "on"}:
        local_names.append("sandbox_execute")
    local_registry = StaticToolRegistry().bind_executables(local_names)
    local_tool_policy = StaticToolPolicyGateway(
        registry=local_registry,
        quota=PostgresToolQuotaEnforcer(conn_factory),
        audit_sink=RepositoryToolAuditSink(repo),
        receipt_key=_tool_receipt_key(),
    )
    mcp_executor = None
    mcp_tools: tuple[Any, ...] = ()
    registry: Any = local_registry
    tool_policy: Any = local_tool_policy
    if mcp_runtime is not None:
        from src.infrastructure.mcp import (
            MCPToolExecutor,
            RoutingToolPolicyGateway,
            langchain_tools_from_mcp_manifest,
        )

        mcp_executor = MCPToolExecutor(cast(Any, mcp_runtime))
        mcp_tools = langchain_tools_from_mcp_manifest(mcp_runtime.manifest)
        registry = build_runtime_tool_registry(mcp_runtime)
        tool_policy = RoutingToolPolicyGateway(
            local_tool_policy,
            {name: mcp_runtime.gateway for name in mcp_executor.tool_names},
        )
    embedding_route = _embedding_route(required=_is_prod())
    providers = ("nvidia",) + (
        (embedding_route[0],) if embedding_route is not None else ()
    )
    policy_provider = PostgresPolicyProvider(
        conn_factory,
        registry=registry,
        provider_allowlist=providers,
        embedding_provider=(embedding_route[0] if embedding_route else None),
        embedding_model=(embedding_route[1] if embedding_route else None),
    )
    tool_execution = ToolExecutionRegistry(
        repo=repo,
        okf_factory=lambda ctx: cast(
            Any,
            build_knowledge_retrieval(run_context=ctx, state_conn_factory=conn_factory),
        ),
        mcp_executor=mcp_executor,
    )

    from langchain_core.tools import tool

    from src.infrastructure.agents.inner_agent import build_bounded_inner_agent
    from src.infrastructure.agents.model_replay import PostgresInnerModelReplayStore
    from src.infrastructure.model.replay_gateway import ReplayModelGateway

    @tool
    def okf_search(
        query: str,
        type: str | None = None,
        tags: list[str] | None = None,
    ) -> str:
        """Search approved Store OS knowledge and return one opaque result reference."""
        raise RuntimeError("inner read tool must be executed by the Store OS policy middleware")

    @tool
    def check_manual_submission(check_id: str) -> str:
        """Load one tenant-scoped manual check and return its opaque state reference."""
        raise RuntimeError("inner read tool must be executed by the Store OS policy middleware")

    @tool
    def review_labor_calculation(calculation_id: str) -> str:
        """Load one store-scoped labor calculation as a redacted reviewed projection."""
        raise RuntimeError("inner read tool must be executed by the Store OS policy middleware")

    @tool
    def propose_soft_memory(
        kind: str,
        key: str,
        value: str,
        confidence: float,
        ttl_days: int,
    ) -> str:
        """Emit one narrow preference candidate; the outer runtime owns review staging."""
        raise RuntimeError("memory candidates must be captured by the Store OS middleware")

    model_gateway = cast(
        Any,
        build_runtime_model_gateway(
            conn_factory,
            nvidia_timeout_s=nvidia_timeout_s,
            nvidia_max_retries=nvidia_max_retries,
        ),
    )
    model_replay_store = PostgresInnerModelReplayStore(conn_factory)
    memory_context = RunSoftMemoryContextProvider(
        SoftMemoryContextHook(PostgresSoftMemoryStore(conn_factory)),
        agent_name=SOFT_MEMORY_AGENT_NAME,
    )
    memory_proposals = RunSoftMemoryProposalHook(
        PostgresSoftMemoryService(conn_factory),
        conn_factory,
        tool_policy,
    )
    inner_agent = build_bounded_inner_agent(
        model_gateway=model_gateway,
        tool_registry=registry,
        tool_policy=tool_policy,
        tools=[
            okf_search,
            check_manual_submission,
            review_labor_calculation,
            propose_soft_memory,
            *mcp_tools,
        ],
        tool_executor=lambda call, decision, ctx: tool_execution.execute(
            call,
            cast(Any, GucTenantScope(ctx.identity.tenant_id)),
            context=ctx,
            decision=decision,
        ),
        model_replay_store=model_replay_store,
        hard_max_turns=inner_agent_max_turns,
        hard_max_tool_calls=int(os.environ.get("INNER_AGENT_MAX_TOOL_CALLS", "3")),
    )
    outer_model_gateway = ReplayModelGateway(
        gateway=model_gateway,
        replay_store=model_replay_store,
    )
    service = CapabilityTickService(
        sensor=_MissingSensor(),
        model_gateway=outer_model_gateway,
        tool_policy=tool_policy,
        tool_registry=registry,
        inner_agent=inner_agent,
        memory_context=memory_context,
        memory_proposals=memory_proposals,
    )
    run_store = PostgresRunStateStore(conn_factory)
    ctx_resolver = RunContextResolver(
        run_store=run_store,
        artifact_available=(
            artifact_resolver.identity_available
            if artifact_resolver is not None
            else None
        ),
    )
    runtime_tracer = runtime_tracer or build_active_runtime_tracer(
        conn_factory, run_store=run_store
    )
    sensors = CapabilitySensorRegistry(
        repo,
        tool_policy=local_tool_policy,
        tool_registry=local_registry,
    )
    checkpoint_dsn = state_db_dsn()
    checkpointer = build_graph_checkpointer(
        checkpoint_dsn,
        tenant_id=tenant_id if checkpoint_dsn else None,
        require_durable=_is_prod(),
    )
    driver = build_capability_driver(
        service=service,
        ctx_resolver=ctx_resolver,
        conn_factory=conn_factory,
        checkpointer=checkpointer,
        sensor_resolver=sensors.resolve,
        tool_authorization_store=PostgresToolAuthorizationStore(conn_factory),
        tool_execution_registry=tool_execution,
        runtime_tracer=runtime_tracer,
        prepared_decision_resolver=PostgresSchedulePreparedDecisionResolver(
            conn_factory,
            tool_policy=tool_policy,
            registry=registry,
        ),
        dossier_dispatcher=(
            Mon03DossierDispatcher(
                cast(Any, deep_agent_runtime),
                timeout_seconds=_bounded_int_env(
                    "DEEP_AGENT_JOB_TIMEOUT_SECONDS", 240, minimum=30, maximum=240
                ),
                max_attempts=_bounded_int_env(
                    "DEEP_AGENT_MAX_ATTEMPTS", 3, minimum=1, maximum=10
                ),
            )
            if deep_agent_runtime is not None
            else None
        ),
    )
    return _TenantCapabilityRuntime(
        driver=driver,
        service=service,
        sensor_resolver=sensors.resolve,
        run_store=run_store,
        policy_provider=policy_provider,
    )


def _default_graph_driver(
    conn_factory: Callable[[], Any],
    tenant_id: str,
    *,
    runtime_tracer: Any | None = None,
    deep_agent_runtime: Any | None = None,
    mcp_runtime: Any | None = None,
    artifact_resolver: RuntimeArtifactResolver | None = None,
) -> Any:
    """Backward-compatible driver facade over the shared tenant runtime bundle."""

    timing = _outer_run_timing_from_env()
    return _build_default_graph_runtime(
        conn_factory,
        tenant_id,
        runtime_tracer=runtime_tracer,
        deep_agent_runtime=deep_agent_runtime,
        mcp_runtime=mcp_runtime,
        artifact_resolver=artifact_resolver,
        nvidia_timeout_s=timing.nvidia_timeout_seconds,
        nvidia_max_retries=timing.nvidia_max_retries,
        inner_agent_max_turns=timing.inner_max_turns,
    ).driver


def _list_tenant_ids(conn_factory: Callable[[], Any]) -> list[str]:
    """List only scheduler-visible tenant ids through the reviewed DB function."""
    conn = conn_factory()
    try:
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute("SELECT tenant_id FROM app.list_tick_tenants()")
            return [str(r[0]) for r in cur.fetchall()]
    finally:
        conn.close()  # type: ignore[attr-defined]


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
    dsn = state_db_dsn()
    if not dsn:
        return False
    try:
        return bool(_list_tenant_ids(_conn_factory(dsn)))
    except Exception as exc:  # noqa: BLE001 -- readiness reports unhealthy, not traceback.
        _log.warning("tenant catalog readiness failed: %s", exc)
        return False


def _runtime_registry_ready(
    artifact_resolver: RuntimeArtifactResolver | None = None,
) -> bool:
    """Verify DB traffic routes resolve to artifacts shipped in this exact revision."""
    dsn = state_db_dsn()
    if not dsn:
        return False
    capabilities = _runtime_required_capabilities()
    allowed_models = {
        value.strip()
        for value in os.environ.get("NVIDIA_ALLOWED_MODELS", "").split(",")
        if value.strip()
    }
    if not allowed_models:
        return False
    try:
        from psycopg.rows import dict_row

        from src.infrastructure.persistence.tenant_scope import GucTenantScope

        artifacts = artifact_resolver or build_runtime_artifact_resolver(required=True)
        assert artifacts is not None
        factory = _conn_factory(dsn)
        tenants = _list_tenant_ids(factory)
        if not tenants:
            return False
        rows: list[dict[str, Any]] = []
        for tenant_id in tenants:
            with factory() as conn, conn.transaction():
                GucTenantScope(tenant_id).apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT tenant_id::text,capability,version,model_name,status,"
                        "traffic_percent,version_bundle FROM model_versions "
                        "WHERE tenant_id=%s AND status IN ('known_good','canary','active') "
                        "AND traffic_percent > 0",
                        (tenant_id,),
                    )
                    rows.extend(dict(row) for row in cur.fetchall())
        if any(str(row["model_name"]) not in allowed_models for row in rows):
            return False
        artifacts.validate_active_registry_rows(
            rows,
            required_routes=tuple(
                (tenant_id, capability)
                for tenant_id in tenants
                for capability in capabilities
            ),
        )
        return True
    except Exception as exc:  # noqa: BLE001 -- readiness reports unhealthy.
        _log.warning("runtime registry readiness failed: %s", exc)
        return False


def _trace_sink_configured() -> bool:
    langsmith = (
        os.environ.get("LANGSMITH_TRACING", "").lower() in {"1", "true", "on"}
        and bool(os.environ.get("LANGSMITH_API_KEY"))
        and bool(os.environ.get("LANGSMITH_PROJECT"))
    )
    return langsmith or bool(os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"))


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
        _required_secret_bytes("OUTBOX_DISPATCH_HMAC_KEY")
    except RuntimeError:
        return False
    return True


def _mcp_runtime_configured() -> bool:
    return all(
        (
            os.environ.get("MCP_ENABLED", "").lower() in {"1", "true", "on"},
            bool(os.environ.get("MCP_MANIFEST_JSON")),
            bool(os.environ.get("STOREOS_SCOPED_CREDENTIALS_JSON")),
            bool(os.environ.get("SUPABASE_URL")),
            bool(os.environ.get("SUPABASE_SERVICE_ROLE_KEY")),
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
            or set(limits) != {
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


def _run_tenants(
    tenant_ids: Sequence[str], run_one: Callable[[str], Any]
) -> tuple[list[str], list[str], int, list[str]]:
    """테넌트별 tick을 오류 격리하며 순회한다 (감사 F-G).

    한 테넌트의 claim/drive/dispatch 예외가 나머지 테넌트를 막지 않도록 try/except로 격리하고
    `_log.warning`으로 표면화한다(silent skip 금지). lease 기반 claim이라 미완 run은 다음 tick이
    재개하므로 격리가 안전하다. 반환=(advanced, completed, dispatched, errors[실패 테넌트]).
    """
    advanced: list[str] = []
    completed: list[str] = []
    dispatched = 0
    errors: list[str] = []
    for tid in tenant_ids:
        try:
            report = run_one(tid)
        except Exception as exc:  # noqa: BLE001 — 테넌트 격리(부분 실패가 전체 tick을 막지 않게)
            _log.warning("tick 테넌트 격리 실패(건너뜀) %s — %s", tid, exc)
            errors.append(tid)
            continue
        advanced.extend(report.advanced)
        completed.extend(report.completed)
        dispatched += report.dispatched
    return advanced, completed, dispatched, errors


def _app_env() -> str:
    # 정본 위임 — APP_ENV 판정은 src.infrastructure.app_env 단일 출처(스크립트와 공유).
    return canonical_app_env()


def _is_prod() -> bool:
    return canonical_is_prod()


def build_runtime_canary_reconciler(
    conn_factory: Callable[[], Any],
    *,
    artifact_resolver: RuntimeArtifactResolver | None = None,
) -> object | None:
    """Build fixed-window server evidence reconciliation for active canaries."""

    enabled = os.environ.get(
        "RUNTIME_CANARY_RECONCILIATION_ENABLED", "true" if _is_prod() else "false"
    ).lower() in {"1", "true", "on"}
    if not enabled:
        if _is_prod():
            raise RuntimeError("production requires runtime canary reconciliation")
        return None
    from datetime import timedelta

    from src.domain.entities.phase2_foundations import CanaryPolicy
    from src.infrastructure.api.eval_promotion import PostgresEvalPromotionService
    from src.infrastructure.runtime.canary import PostgresRuntimeCanaryReconciler

    initial_percent = _bounded_int_env(
        "RUNTIME_CANARY_INITIAL_PERCENT", 5, minimum=1, maximum=50
    )
    service = PostgresEvalPromotionService(
        conn_factory,
        initial_canary_percent=initial_percent,
        artifact_resolver=(artifact_resolver or build_runtime_artifact_resolver()),
    )
    return PostgresRuntimeCanaryReconciler(
        conn_factory,
        evaluate_canary=service.evaluate_canary_system,
        policy=CanaryPolicy(
            min_samples=_bounded_int_env(
                "RUNTIME_CANARY_MIN_SAMPLES", 30, minimum=1, maximum=1_000_000
            ),
            min_success_rate=_bounded_float_env(
                "RUNTIME_CANARY_MIN_SUCCESS_RATE", 0.95, minimum=0.0, maximum=1.0
            ),
            max_error_rate=_bounded_float_env(
                "RUNTIME_CANARY_MAX_ERROR_RATE", 0.05, minimum=0.0, maximum=1.0
            ),
            max_average_cost_krw=_bounded_int_env(
                "RUNTIME_CANARY_MAX_AVERAGE_COST_KRW",
                5_000,
                minimum=0,
                maximum=100_000_000,
            ),
            rollout_step_percent=_bounded_int_env(
                "RUNTIME_CANARY_ROLLOUT_STEP_PERCENT", 20, minimum=1, maximum=100
            ),
        ),
        window_size=timedelta(
            seconds=_bounded_int_env(
                "RUNTIME_CANARY_WINDOW_SECONDS",
                3_600,
                minimum=60,
                maximum=2_592_000,
            )
        ),
    )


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
    if secret is None and _is_prod():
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
            "google_oidc tick auth requires TICK_OIDC_AUDIENCE and "
            "TICK_OIDC_SERVICE_ACCOUNT"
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

    The default registry contains only the two server-owned F03 effects: an
    exact schedule-version commit and a local in-app notification enqueue.
    External connector work packages must still inject reviewed exact
    tool/schema/risk bindings; configuration alone cannot manufacture or enable
    a handler.
    """

    from src.infrastructure.outbox.aggregate_dispatch import (
        AggregateSagaWorker,
        PostgresAggregateDispatchAuthorizer,
    )
    from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService

    if registry is None:
        from src.infrastructure.runtime.schedule_approval import (
            build_schedule_aggregate_registry,
        )

        owned_registry = build_schedule_aggregate_registry(conn_factory)
    else:
        owned_registry = registry
    return AggregateSagaWorker(
        PostgresAggregateSagaService(conn_factory),
        owned_registry,
        PostgresAggregateDispatchAuthorizer(conn_factory),
    )


def build_tick_runtime(
    *,
    app_factory: Callable[[], Any] | None = None,
    admin_factory: Callable[[], Any] | None = None,
    driver: Callable[..., Any] | None = None,
    dispatcher: Callable[..., str] | None = None,
    worker_id: str = "tick-local",
    deep_agent_runtime: Any | None = None,
    mcp_runtime: Any | None = None,
    sandbox_runtime: Any | None = None,
    canary_reconciler: Any | None = None,
    deep_agent_limit: int | None = None,
    deep_agent_global_limit: int | None = None,
    deep_agent_drain_seconds: int | None = None,
    golden_eval_runtime_factory: Callable[[str], Any] | None = None,
    golden_eval_limit: int | None = None,
    golden_eval_global_limit: int | None = None,
    golden_eval_drain_seconds: int | None = None,
    trace_exporter: Any | None = None,
    artifact_resolver: RuntimeArtifactResolver | None = None,
    memory_sweeper: Any | None = None,
    checkpoint_sweeper: Any | None = None,
    approval_sweeper: Any | None = None,
    aggregate_saga_worker: Any | None = None,
    incident_signal_worker: Any | None = None,
) -> Callable[[], dict[str, object]] | None:
    """`/tick` 런타임 조립 (PLAN_34 §3.2 · IMPL_TRAJECTORY A4).

    테넌트별 GucTenantScope로 run_tick을 순회 구동한다(RLS — 각 run/checkpoint를 소속 테넌트로
    격리). app DSN 미설정(개발)이면 None → `/tick`은 503. production은 durable
    checkpointer, least-privilege tenant catalog, artifact manifest, real dispatcher,
    model/MCP/sandbox/deep-agent/golden-eval
    구성을 모두 검증하고 누락 시 시작 또는 readiness 단계에서 실패한다.
    """
    prod = _is_prod()
    if app_factory is None:
        app_dsn = state_db_dsn()
        if not app_dsn:
            return None
        app_factory = _conn_factory(app_dsn)
    if admin_factory is None:
        admin_factory = app_factory
    outer_timing = _outer_run_timing_from_env()
    if dispatcher is None:
        try:
            dispatcher = build_tick_outbox_dispatcher()
        except RuntimeError as exc:
            raise RuntimeError(f"/tick dispatcher configuration invalid: {exc}") from exc
    if dispatcher is None and prod:
        raise RuntimeError("APP_ENV=prod requires a real /tick dispatcher")
    artifacts = artifact_resolver or build_runtime_artifact_resolver(required=prod)

    drive: Any = driver
    retention_sweeper = memory_sweeper
    if retention_sweeper is None and drive is None:
        from src.infrastructure.memory import PostgresSoftMemoryStore

        retention_sweeper = PostgresSoftMemoryStore(app_factory)
    checkpoint_retention = checkpoint_sweeper
    if checkpoint_retention is None and drive is None:
        checkpoint_dsn = state_db_dsn()
        if checkpoint_dsn:
            from src.infrastructure.runtime.checkpoint_retention import (
                PostgresCheckpointSweeper,
            )
            from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

            checkpoint_retention = PostgresCheckpointSweeper(
                app_factory,
                lambda tenant_id: build_graph_checkpointer(
                    checkpoint_dsn,
                    require_durable=True,
                    tenant_id=tenant_id,
                ),
                retention_days=_bounded_int_env(
                    "CHECKPOINT_RETENTION_DAYS", 30, minimum=1, maximum=3650
                ),
                batch_size=_bounded_int_env(
                    "CHECKPOINT_RETENTION_BATCH_SIZE", 100, minimum=1, maximum=1000
                ),
            )
    if prod and drive is None and checkpoint_retention is None:
        raise RuntimeError("production /tick requires checkpoint retention")
    hitl_expiry = approval_sweeper
    if hitl_expiry is None and drive is None:
        from src.infrastructure.kernel.approval_expiry import (
            PostgresApprovalExpirySweeper,
        )

        hitl_expiry = PostgresApprovalExpirySweeper(
            app_factory,
            batch_size=_bounded_int_env(
                "HITL_APPROVAL_SWEEP_BATCH_SIZE", 100, minimum=1, maximum=1000
            ),
        )
    if prod and drive is None and hitl_expiry is None:
        raise RuntimeError("production /tick requires HITL approval expiry")
    runtime_tracer = build_active_runtime_tracer(
        app_factory,
        trace_exporter=trace_exporter,
    )
    aggregate_runtime = (
        aggregate_saga_worker
        if aggregate_saga_worker is not None
        else build_aggregate_saga_worker(app_factory)
    )
    signal_runtime = incident_signal_worker
    if signal_runtime is None and drive is None:
        from src.infrastructure.api.feature_flags import Plan40FeatureFlags

        if Plan40FeatureFlags.from_env(os.environ).enabled("F09_INCIDENTS"):
            from src.infrastructure.runtime.incident_signals import (
                PostgresIncidentSignalWorker,
            )

            signal_runtime = PostgresIncidentSignalWorker(app_factory)
    if drive is None:
        if mcp_runtime is None:
            mcp_runtime = build_secure_mcp_runtime_from_env()
        if sandbox_runtime is None:
            sandbox_runtime = build_remote_sandbox_from_env()
        dispatcher = build_authorized_tick_dispatcher(
            app_factory,
            fallback=dispatcher,
            sandbox_runtime=sandbox_runtime,
            mcp_runtime=mcp_runtime,
            artifact_resolver=artifacts,
        )
    relay: Any = dispatcher or (lambda ref: "ok")
    if canary_reconciler is None:
        canary_reconciler = build_runtime_canary_reconciler(
            app_factory, artifact_resolver=artifacts
        )
    deep_runtime = deep_agent_runtime
    if deep_runtime is None and drive is None:
        deep_runtime = build_mon03_dossier_runtime(
            conn_factory=app_factory,
            artifact_resolver=artifacts,
        )
    if prod and drive is None and deep_runtime is None:
        raise RuntimeError("APP_ENV=prod requires the MON-03 Deep Agent runtime")
    if golden_eval_limit is None:
        golden_limit = _bounded_int_env(
            "GOLDEN_EVAL_JOBS_PER_TENANT", 1, minimum=1, maximum=10
        )
    elif type(golden_eval_limit) is not int or not 1 <= golden_eval_limit <= 10:
        raise ValueError("golden_eval_limit must be an integer between one and ten")
    else:
        golden_limit = golden_eval_limit
    if golden_eval_global_limit is None:
        golden_global_limit = _bounded_int_env(
            "GOLDEN_EVAL_JOBS_PER_TICK", 1, minimum=1, maximum=50
        )
    elif (
        type(golden_eval_global_limit) is not int
        or not 1 <= golden_eval_global_limit <= 50
    ):
        raise ValueError(
            "golden_eval_global_limit must be an integer between one and fifty"
        )
    else:
        golden_global_limit = golden_eval_global_limit
    if golden_eval_drain_seconds is None:
        golden_drain_seconds = _bounded_int_env(
            "GOLDEN_EVAL_DRAIN_BUDGET_SECONDS", 300, minimum=30, maximum=1800
        )
    elif (
        type(golden_eval_drain_seconds) is not int
        or not 30 <= golden_eval_drain_seconds <= 1800
    ):
        raise ValueError("golden_eval_drain_seconds must be between 30 and 1800")
    else:
        golden_drain_seconds = golden_eval_drain_seconds
    golden_max_cases = _bounded_int_env(
        "GOLDEN_EVAL_MAX_CASES", 5, minimum=1, maximum=100
    )
    golden_evaluator_version = os.environ.get(
        "GOLDEN_EVAL_EVALUATOR_VERSION", "trajectory-grader:v1"
    )
    golden_configured = artifacts is not None and (
        drive is None or golden_eval_runtime_factory is not None
    )
    if prod and drive is None and not golden_configured:
        raise RuntimeError("production /tick requires the golden evaluation runtime")
    if deep_agent_limit is None:
        deep_limit = _bounded_int_env(
            "DEEP_AGENT_JOBS_PER_TENANT", 1, minimum=1, maximum=10
        )
    elif type(deep_agent_limit) is not int or not 1 <= deep_agent_limit <= 10:
        raise ValueError("deep_agent_limit must be an integer between one and ten")
    else:
        deep_limit = deep_agent_limit
    if deep_agent_global_limit is None:
        deep_global_limit = _bounded_int_env(
            "DEEP_AGENT_JOBS_PER_TICK", 1, minimum=1, maximum=50
        )
    elif (
        type(deep_agent_global_limit) is not int
        or not 1 <= deep_agent_global_limit <= 50
    ):
        raise ValueError("deep_agent_global_limit must be an integer between one and fifty")
    else:
        deep_global_limit = deep_agent_global_limit
    if deep_agent_drain_seconds is None:
        deep_drain_seconds = _bounded_int_env(
            "DEEP_AGENT_DRAIN_BUDGET_SECONDS", 300, minimum=30, maximum=3600
        )
    elif (
        type(deep_agent_drain_seconds) is not int
        or not 30 <= deep_agent_drain_seconds <= 3600
    ):
        raise ValueError("deep_agent_drain_seconds must be between 30 and 3600")
    else:
        deep_drain_seconds = deep_agent_drain_seconds
    deep_job_timeout = _bounded_int_env(
        "DEEP_AGENT_JOB_TIMEOUT_SECONDS", 240, minimum=30, maximum=240
    )
    deep_model_timeout = _bounded_int_env(
        "DEEP_AGENT_MODEL_TIMEOUT_SECONDS", 60, minimum=10, maximum=120
    )
    deep_model_retries = _bounded_int_env(
        "DEEP_AGENT_MODEL_MAX_RETRIES", 0, minimum=0, maximum=1
    )
    deep_lease_seconds = _bounded_int_env(
        "DEEP_AGENT_LEASE_SECONDS", 120, minimum=30, maximum=240
    )
    tick_request_timeout = outer_timing.tick_timeout_seconds
    provider_window = deep_model_timeout * (deep_model_retries + 1) + 2
    safety_margin = outer_timing.safety_margin_seconds
    if (
        golden_configured
        and golden_drain_seconds + provider_window + safety_margin
        > tick_request_timeout
    ):
        raise RuntimeError("golden eval drain/provider windows exceed /tick request timeout")
    if deep_runtime is not None:
        if not provider_window + safety_margin <= deep_lease_seconds <= deep_job_timeout:
            raise RuntimeError(
                "Deep Agent lease must cover one provider retry window and not exceed job timeout"
            )
        if (
            deep_drain_seconds + deep_job_timeout + provider_window + safety_margin
            > tick_request_timeout
        ):
            raise RuntimeError(
                "Deep Agent drain/job/provider windows exceed the /tick request timeout"
            )
    # 관측(F-D-4): /tick 응답에 driver 종류·모델 구성 여부 노출(거짓 GREEN 진단·운영 가시성).
    # driver 주입=injected, 미주입=실 capability 그래프. model_configured=실 provider 키 유무.
    driver_kind = "injected" if driver is not None else "capability"
    model_configured = nvidia_api_key() is not None

    def runner() -> dict[str, object]:
        import time

        from src.infrastructure.kernel.run_queue import PostgresRunQueue
        from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
        from src.infrastructure.outbox.worker import OutboxService
        from src.infrastructure.persistence.tenant_scope import GucTenantScope
        from src.infrastructure.runtime.tenant_quota import PostgresTenantRunQuota
        from src.infrastructure.runtime.tick import run_tick

        queue = PostgresRunQueue(
            app_factory,
            lease_seconds=outer_timing.lease_seconds,
        )
        run_store = PostgresRunStateStore(app_factory)
        outbox = OutboxService(
            app_factory,
            trace_hook=runtime_tracer.record_outbox,
            aggregate_worker=aggregate_runtime,
        )
        quota = PostgresTenantRunQuota(app_factory)
        tenant_ids = _list_tenant_ids(admin_factory)
        if tenant_ids:
            # Global child cap must not permanently privilege the first tenant.  Rotate the
            # deterministic admin list once per minute; PG leases still arbitrate overlap.
            offset = int(time.time() // 60) % len(tenant_ids)
            tenant_ids = [*tenant_ids[offset:], *tenant_ids[:offset]]
        errors: list[str] = []
        if not tenant_ids:
            _log.warning(
                "tick: tenant catalog returned zero rows; verify onboarding and "
                "app.list_tick_tenants()"
            )
        if not tenant_ids and prod:
            errors.append("__tenant_enumeration_empty__")
        quota_denied: list[str] = []
        outer_claimed: list[str] = []
        outer_driven: list[str] = []
        outer_lease_lost: list[str] = []
        outer_deadline_exhausted = False
        deep_agent_advanced: list[str] = []
        deep_agent_completed: list[str] = []
        deep_agent_failed: list[str] = []
        golden_eval_outcomes: list[dict[str, object]] = []
        golden_eval_errors: list[str] = []
        golden_eval_attempts = 0
        soft_memory_expired = 0
        soft_memory_errors: list[str] = []
        checkpoint_threads_pruned = 0
        checkpoint_retention_errors: list[str] = []
        checkpoint_retention_backlog_tenants: list[str] = []
        hitl_approvals_timed_out = 0
        hitl_expiry_invalid_policy_runs = 0
        hitl_expiry_errors: list[str] = []
        hitl_expiry_backlog_tenants: list[str] = []
        incident_signals_scanned = 0
        incidents_created = 0
        incident_signals_deduplicated = 0
        incident_signal_observations = 0
        incident_signal_errors: list[str] = []
        tick_started = time.monotonic()
        deep_agent_drain_deadline = tick_started + deep_drain_seconds
        tick_hard_deadline = tick_started + tick_request_timeout
        golden_eval_drain_deadline: float | None = None

        def _run_one(tid: str) -> Any:
            nonlocal golden_eval_attempts, golden_eval_drain_deadline
            nonlocal outer_deadline_exhausted, soft_memory_expired
            nonlocal checkpoint_threads_pruned
            nonlocal hitl_approvals_timed_out, hitl_expiry_invalid_policy_runs
            nonlocal incident_signals_scanned, incidents_created
            nonlocal incident_signals_deduplicated, incident_signal_observations
            if hitl_expiry is not None:
                try:
                    expiry_report = hitl_expiry.sweep(tid)
                    hitl_approvals_timed_out += int(expiry_report.timed_out_runs)
                    hitl_expiry_invalid_policy_runs += int(
                        expiry_report.invalid_policy_runs
                    )
                    if expiry_report.backlog_may_remain:
                        hitl_expiry_backlog_tenants.append(tid)
                except Exception as exc:
                    code = type(exc).__name__
                    _log.warning("HITL approval expiry failed %s: %s", tid, code)
                    hitl_expiry_errors.append(tid)
                    errors.append(f"hitl-expiry:{tid}")
            if checkpoint_retention is not None:
                try:
                    checkpoint_report = checkpoint_retention.sweep(tid)
                    checkpoint_threads_pruned += int(
                        checkpoint_report.deleted_threads
                    )
                    if checkpoint_report.backlog_may_remain:
                        checkpoint_retention_backlog_tenants.append(tid)
                except Exception as exc:
                    code = type(exc).__name__
                    _log.warning(
                        "checkpoint retention sweep failed %s: %s",
                        tid,
                        code,
                    )
                    checkpoint_retention_errors.append(tid)
                    errors.append(f"checkpoint-retention:{tid}")
            if retention_sweeper is not None:
                try:
                    soft_memory_expired += int(retention_sweeper.sweep_expired(tid))
                except Exception as exc:  # cleanup is observable but never run authority
                    code = type(exc).__name__
                    _log.warning(
                        "soft-memory retention sweep failed %s: %s",
                        tid,
                        code,
                    )
                    soft_memory_errors.append(tid)
                    errors.append(f"soft-memory-retention:{tid}")
                    record_failure = getattr(
                        retention_sweeper, "record_retention_failure", None
                    )
                    if callable(record_failure):
                        try:
                            record_failure(tid, code)
                        except Exception as record_exc:  # DB outage may block evidence too.
                            _log.warning(
                                "soft-memory retention failure evidence unavailable %s: %s",
                                tid,
                                type(record_exc).__name__,
                            )
            tenant_runtime = None
            if drive is None:
                tenant_runtime = _build_default_graph_runtime(
                    app_factory,
                    tid,
                    runtime_tracer=runtime_tracer,
                    deep_agent_runtime=deep_runtime,
                    mcp_runtime=mcp_runtime,
                    artifact_resolver=artifacts,
                    nvidia_timeout_s=outer_timing.nvidia_timeout_seconds,
                    nvidia_max_retries=outer_timing.nvidia_max_retries,
                    inner_agent_max_turns=outer_timing.inner_max_turns,
                )
                tenant_driver = tenant_runtime.driver
            else:
                tenant_driver = drive
            report = None
            outer_error: Exception | None = None
            try:
                report = run_tick(
                    queue=queue,
                    run_store=run_store,
                    outbox=outbox,
                    quota=quota,
                    driver=tenant_driver,
                    dispatcher=relay,
                    scope=GucTenantScope(tid),
                    worker_id=worker_id,
                    limit=max(
                        0,
                        outer_timing.live_runs_per_request - len(outer_driven),
                    ),
                    lease_heartbeat_seconds=outer_timing.heartbeat_seconds,
                    deadline_monotonic=tick_hard_deadline - safety_margin,
                    required_run_window_seconds=outer_timing.run_window_seconds,
                )
            except Exception as exc:  # child drain remains independent of a poisoned parent.
                outer_error = exc
            finally:
                if drive is None:
                    close = getattr(tenant_driver, "close", None)
                    if callable(close):
                        close()
            if report is not None:
                quota_denied.extend(report.quota_denied)
                outer_claimed.extend(report.claimed)
                outer_driven.extend(report.driven)
                outer_lease_lost.extend(report.lease_lost)
                outer_deadline_exhausted = (
                    outer_deadline_exhausted or report.deadline_exhausted
                )
            if report is not None and signal_runtime is not None:
                try:
                    signal_report = signal_runtime.ingest_tenant(tid)
                    incident_signals_scanned += int(signal_report.scanned)
                    incidents_created += int(signal_report.created)
                    incident_signals_deduplicated += int(signal_report.deduplicated)
                    incident_signal_observations += int(signal_report.observed)
                except Exception as exc:
                    code = type(exc).__name__
                    _log.warning("incident signal correlation failed %s: %s", tid, code)
                    incident_signal_errors.append(tid)
                    errors.append(f"incident-signals:{tid}")
            if report is not None and golden_configured:
                remaining = golden_global_limit - golden_eval_attempts
                if remaining > 0 and golden_eval_drain_deadline is None:
                    golden_eval_drain_deadline = min(
                        time.monotonic() + golden_drain_seconds,
                        tick_hard_deadline - safety_margin,
                    )
                for index in range(min(golden_limit, max(0, remaining))):
                    assert golden_eval_drain_deadline is not None
                    now = time.monotonic()
                    if now + provider_window + safety_margin > golden_eval_drain_deadline:
                        break
                    golden_runtime = None
                    shadow_checkpointer = None
                    golden_eval_attempts += 1
                    try:
                        if golden_eval_runtime_factory is not None:
                            golden_runtime = golden_eval_runtime_factory(tid)
                        else:
                            if tenant_runtime is None or artifacts is None:
                                raise RuntimeError(
                                    "golden runtime requires active tenant components"
                                )
                            from datetime import UTC, datetime, timedelta

                            from src.infrastructure.evaluation.tenant_runtime import (
                                build_tenant_golden_eval_runtime,
                            )
                            from src.infrastructure.observability.runtime_trace import (
                                PostgresTrajectoryStore,
                            )
                            from src.infrastructure.runtime.checkpointer import (
                                build_graph_checkpointer,
                            )

                            checkpoint_dsn = state_db_dsn()
                            shadow_checkpointer = build_graph_checkpointer(
                                checkpoint_dsn,
                                tenant_id=tid if checkpoint_dsn else None,
                                require_durable=prod,
                            )
                            golden_runtime = build_tenant_golden_eval_runtime(
                                tenant_id=tid,
                                conn_factory=app_factory,
                                policy_provider=tenant_runtime.policy_provider,
                                artifact_resolver=artifacts,
                                run_store=tenant_runtime.run_store,
                                capability_service=tenant_runtime.service,
                                sensor_resolver=tenant_runtime.sensor_resolver,
                                runtime_tracer=runtime_tracer,
                                checkpointer=shadow_checkpointer,
                                trajectory_store=PostgresTrajectoryStore(app_factory),
                                evaluator_version=golden_evaluator_version,
                                max_cases=golden_max_cases,
                            )
                        suffix = f":golden:{index + 1}"
                        child_worker = f"{worker_id}{suffix}"
                        if len(child_worker) > 120:
                            import hashlib

                            digest = hashlib.sha256(
                                child_worker.encode("utf-8")
                            ).hexdigest()[:16]
                            child_worker = f"{worker_id[:95]}:golden:{digest}"
                        from datetime import UTC, datetime, timedelta

                        deadline_at = datetime.now(UTC) + timedelta(
                            seconds=max(
                                1,
                                int(golden_eval_drain_deadline - time.monotonic()),
                            )
                        )
                        outcome = golden_runtime.run_next(
                            worker_id=child_worker,
                            deadline_at=deadline_at,
                        )
                        if outcome is None:
                            break
                        item: dict[str, object] = {
                            "tenant_id": tid,
                            "job_id": str(outcome.job_id),
                            "status": str(outcome.status),
                        }
                        if outcome.eval_run is not None:
                            item["eval_run_id"] = outcome.eval_run.eval_run_id
                            item["evidence_ref"] = outcome.eval_run.evidence_ref
                        if outcome.error_code is not None:
                            item["error_code"] = outcome.error_code
                        golden_eval_outcomes.append(item)
                        if outcome.status != "completed":
                            code = outcome.error_code or str(outcome.status)
                            golden_eval_errors.append(f"{tid}:{outcome.job_id}:{code}")
                            errors.append(f"golden:{tid}")
                    except Exception as exc:  # bounded eval failure cannot roll back live work.
                        code = type(exc).__name__
                        _log.warning("golden eval tenant failure %s: %s", tid, code)
                        golden_eval_errors.append(f"{tid}:{code}")
                        errors.append(f"golden:{tid}")
                        break
                    finally:
                        close = getattr(golden_runtime, "close", None)
                        if callable(close):
                            close()
                        elif shadow_checkpointer is not None:
                            conn = getattr(shadow_checkpointer, "conn", None)
                            if conn is not None and not getattr(conn, "closed", False):
                                conn.close()
            if deep_runtime is not None:
                scope = GucTenantScope(tid)
                remaining = deep_global_limit - len(deep_agent_advanced)
                for index in range(min(deep_limit, max(0, remaining))):
                    if time.monotonic() >= deep_agent_drain_deadline:
                        break
                    if (
                        time.monotonic()
                        + deep_job_timeout
                        + provider_window
                        + safety_margin
                        > tick_hard_deadline
                    ):
                        break
                    suffix = f":deep:{index + 1}"
                    child_worker = f"{worker_id}{suffix}"
                    if len(child_worker) > 120:
                        import hashlib

                        digest = hashlib.sha256(child_worker.encode("utf-8")).hexdigest()[:16]
                        child_worker = f"{worker_id[:97]}:deep:{digest}"
                    result = deep_runtime.run_next(
                        worker_id=child_worker,
                        scope=scope,
                    )
                    if result is None:
                        break
                    job_id = str(result.job_id)
                    deep_agent_advanced.append(job_id)
                    if result.status == "completed":
                        deep_agent_completed.append(job_id)
                    else:
                        deep_agent_failed.append(job_id)
            if outer_error is not None:
                raise outer_error
            if report is None:
                raise RuntimeError("tenant tick returned no report")
            return report

        advanced, completed, dispatched, tenant_errors = _run_tenants(tenant_ids, _run_one)
        errors.extend(tenant_errors)
        canary_outcomes: list[dict[str, Any]] = []
        canary_errors: list[str] = []
        if canary_reconciler is not None:
            from src.infrastructure.runtime.canary_tick import reconcile_runtime_canaries

            canary_outcomes, canary_errors = reconcile_runtime_canaries(
                tenant_ids, canary_reconciler
            )
            errors.extend(f"canary:{tenant_id}" for tenant_id in canary_errors)
        return {
            "tenants": len(tenant_ids),
            "advanced": advanced,
            "completed": completed,
            "dispatched": dispatched,
            "quota_denied": quota_denied,
            "outer_claimed": outer_claimed,
            "outer_driven": outer_driven,
            "outer_lease_lost": outer_lease_lost,
            "outer_deadline_exhausted": outer_deadline_exhausted,
            "outer_run_lease_seconds": outer_timing.lease_seconds,
            "outer_run_heartbeat_seconds": outer_timing.heartbeat_seconds,
            "outer_run_window_seconds": outer_timing.run_window_seconds,
            "live_runs_per_request": outer_timing.live_runs_per_request,
            "deep_agent_advanced": deep_agent_advanced,
            "deep_agent_completed": deep_agent_completed,
            "deep_agent_failed": deep_agent_failed,
            "deep_agent_configured": deep_runtime is not None,
            "deep_agent_global_limit": deep_global_limit,
            "deep_agent_drain_seconds": deep_drain_seconds,
            "golden_eval_outcomes": golden_eval_outcomes,
            "golden_eval_errors": golden_eval_errors,
            "golden_eval_attempts": golden_eval_attempts,
            "golden_eval_configured": golden_configured,
            "golden_eval_per_tenant_limit": golden_limit,
            "golden_eval_global_limit": golden_global_limit,
            "golden_eval_drain_seconds": golden_drain_seconds,
            "golden_eval_max_cases": golden_max_cases,
            "soft_memory_retention_configured": retention_sweeper is not None,
            "soft_memory_expired": soft_memory_expired,
            "soft_memory_errors": soft_memory_errors,
            "checkpoint_retention_configured": checkpoint_retention is not None,
            "checkpoint_threads_pruned": checkpoint_threads_pruned,
            "checkpoint_retention_errors": checkpoint_retention_errors,
            "checkpoint_retention_backlog_tenants": (
                checkpoint_retention_backlog_tenants
            ),
            "hitl_expiry_configured": hitl_expiry is not None,
            "hitl_approvals_timed_out": hitl_approvals_timed_out,
            "hitl_expiry_invalid_policy_runs": hitl_expiry_invalid_policy_runs,
            "hitl_expiry_errors": hitl_expiry_errors,
            "hitl_expiry_backlog_tenants": hitl_expiry_backlog_tenants,
            "incident_signal_worker_configured": signal_runtime is not None,
            "incident_signals_scanned": incident_signals_scanned,
            "incidents_created": incidents_created,
            "incident_signals_deduplicated": incident_signals_deduplicated,
            "incident_signal_observations": incident_signal_observations,
            "incident_signal_errors": incident_signal_errors,
            "canary_outcomes": canary_outcomes,
            "canary_errors": canary_errors,
            "canary_reconciliation_configured": canary_reconciler is not None,
            "errors": errors,
            "driver_kind": driver_kind,
            "model_configured": model_configured,
        }

    return runner


def _degraded_provider(_payload: object) -> str:
    """키 미설정(개발) 시 no-op provider — 외부 호출 없음."""
    return ""


def build_model_gateway(
    conn_factory: Callable[[], Any] | None = None,
    *,
    text_model: str | None = None,
    nvidia_timeout_s: int | None = None,
    nvidia_max_retries: int | None = None,
) -> object:
    """ModelGateway 조립. NVIDIA text provider와 선택적 OpenAI embedding을 배선한다.

    privacy/redaction/allowlist 강제는 StaticModelGateway가 담당하고, provider는 전송만 한다
    (Clean Arch: DI는 여기 composition root에서만). 실 provider는 make_resilient_provider로 감싸
    transient(429/5xx/timeout) 재시도를 적용한다(감사 R1·F-F).
    """
    from src.infrastructure.model.gateway import StaticModelGateway
    from src.infrastructure.model.nvidia_provider import DEFAULT_MODEL

    model = text_model or os.environ.get("NVIDIA_MODEL", DEFAULT_MODEL)
    nvidia_key = nvidia_api_key()
    if not nvidia_key and _is_prod():
        raise RuntimeError("APP_ENV=prod requires NVIDIA_API_KEY for ModelGateway")
    if nvidia_key:
        from src.infrastructure.model.nvidia_provider import make_nvidia_provider
        from src.infrastructure.model.resilient_provider import make_resilient_provider

        primary = make_nvidia_provider(
            api_key=nvidia_key,
            model=model,
            timeout_s=nvidia_timeout_s,
        )
        provider = make_resilient_provider(
            primary,
            max_retries=(
                nvidia_max_retries
                if nvidia_max_retries is not None
                else int(os.environ.get("NVIDIA_MAX_RETRIES", "2"))
            ),
        )
    else:
        provider = _degraded_provider

    embedding_provider: Any = None
    embedding_provider_name = None
    embedding_model = None
    openai_key = openai_api_key()
    embedding_route = _embedding_route(required=_is_prod())
    if openai_key and embedding_route is not None:
        from src.infrastructure.okf.embedding import make_openai_embedder

        embedding_provider_name, embedding_model = embedding_route
        embed_text = make_openai_embedder(api_key=openai_key, model=embedding_model)

        def _embedding_provider(payload: Any) -> Any:
            return embed_text(str(payload.get("text", "")))

        embedding_provider = _embedding_provider
    gateway_kwargs: dict[str, Any] = {}
    if conn_factory is not None:
        from src.infrastructure.model.audit_sink import RepositoryAuditSink
        from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
        from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

        gateway_kwargs["budget_ledger"] = PostgresModelBudgetLedger(conn_factory)
        gateway_kwargs["audit_sink"] = RepositoryAuditSink(
            PostgresStateRepository(conn_factory)
        )
        gateway_kwargs["audit_required"] = _is_prod()
    return StaticModelGateway(
        provider=provider,
        embedding_provider=embedding_provider,
        provider_name="nvidia" if nvidia_key else None,
        embedding_provider_name=embedding_provider_name,
        model_name=model if nvidia_key else None,
        embedding_model_name=embedding_model,
        **gateway_kwargs,
    )


def build_runtime_model_gateway(
    conn_factory: Callable[[], Any],
    *,
    nvidia_timeout_s: int | None = None,
    nvidia_max_retries: int | None = None,
) -> object:
    """Build the active text gateway router for frozen baseline/canary identities."""
    from src.infrastructure.model.nvidia_provider import DEFAULT_MODEL
    from src.infrastructure.model.routing_gateway import FrozenModelGatewayRouter

    configured_model = os.environ.get("NVIDIA_MODEL", DEFAULT_MODEL).strip()
    allowed_models = frozenset(
        value.strip()
        for value in os.environ.get("NVIDIA_ALLOWED_MODELS", configured_model).split(",")
        if value.strip()
    )
    if not allowed_models or configured_model not in allowed_models:
        raise RuntimeError("NVIDIA_MODEL must be present in NVIDIA_ALLOWED_MODELS")
    embedding_gateway = cast(
        Any,
        build_model_gateway(
            conn_factory,
            nvidia_timeout_s=nvidia_timeout_s,
            nvidia_max_retries=nvidia_max_retries,
        ),
    )

    def build_text_gateway(model: str) -> Any:
        return build_model_gateway(
            conn_factory,
            text_model=model,
            nvidia_timeout_s=nvidia_timeout_s,
            nvidia_max_retries=nvidia_max_retries,
        )

    return FrozenModelGatewayRouter(
        allowed_text_models=allowed_models,
        text_gateway_factory=build_text_gateway,
        embedding_gateway=embedding_gateway,
        audit_sink=getattr(embedding_gateway, "audit_sink", None),
        audit_required=_is_prod(),
    )


def _okf_embed_usage_sink(usage: Any) -> None:
    """search/upsert-time 임베딩 비용을 관측 로그로 표면화(감사 F-A: 死 rate 활성화·정직성)."""
    _log.debug(
        "okf embed usage: model=%s tokens=%s cost=%sKRW",
        usage.get("model_name"),
        usage.get("input_tokens"),
        usage.get("estimated_cost_krw"),
    )


def build_okf_adapter(
    *,
    conn_factory: Callable[[], Any] | None = None,
    embedder: Callable[[str], Any] | None = None,
    run_context: RunContext | None = None,
    state_conn_factory: Callable[[], Any] | None = None,
) -> object | None:
    """Build the public API/tick OKF adapter with the RLS reader only."""
    if conn_factory is None:
        dsn = os.environ.get("KP_APP_DATABASE_URL")
        if not dsn:
            if _is_prod():
                raise RuntimeError("APP_ENV=prod requires KP_APP_DATABASE_URL for OKF reader")
            return None
        conn_factory = _conn_factory(dsn)
    return _build_okf_adapter(
        conn_factory=conn_factory,
        embedder=embedder,
        run_context=run_context,
        state_conn_factory=state_conn_factory,
    )


def _build_okf_adapter(
    *,
    conn_factory: Callable[[], Any],
    embedder: Callable[[str], Any] | None = None,
    writer_conn_factory: Callable[[], Any] | None = None,
    run_context: RunContext | None = None,
    state_conn_factory: Callable[[], Any] | None = None,
) -> object | None:
    """Assemble a reader or explicitly privileged ingestion adapter."""
    from src.infrastructure.okf.age_adapter import AgeOKFAdapter

    if embedder is not None and _is_prod():
        raise RuntimeError("APP_ENV=prod forbids injected embedder")
    if embedder is None:
        key = openai_api_key()
        if not key:
            if _is_prod():
                raise RuntimeError("APP_ENV=prod requires OPENAI_API_KEY for OKF embedding")
            return None
        from src.infrastructure.okf.embedding import make_gateway_embedder

        route = _embedding_route(required=True)
        assert route is not None
        embedding_provider, embedding_model = route
        if (
            run_context is None
            or state_conn_factory is None
            or run_context.control.token_budget is None
            or not run_context.identity.tenant_id
            or not run_context.lease_owner
            or type(run_context.run_version) is not int
            or run_context.run_version < 0
            or not run_context.model_call_id
            or run_context.identity.tenant_id != run_context.policy.tenant_id
            or run_context.policy.embedding_provider != embedding_provider
            or run_context.policy.embedding_model != embedding_model
        ):
            return None
        embedder = make_gateway_embedder(
            gateway=cast(Any, build_model_gateway(state_conn_factory)),
            policy=run_context.policy,
            budget=run_context.control.token_budget,
            identity=run_context.identity,
            logical_call_id=run_context.model_call_id,
            lease_owner=run_context.lease_owner,
            run_version=run_context.run_version,
            data_class="internal",
            allowed_provider_transfer=True,
        )
    return AgeOKFAdapter(
        conn_factory,
        embedder=embedder,
        usage_sink=_okf_embed_usage_sink,
        writer_conn_factory=writer_conn_factory,
        embedding_tenant_id=(run_context.identity.tenant_id if run_context is not None else None),
    )


def build_okf_ingest_adapter(
    *,
    conn_factory: Callable[[], Any] | None = None,
    embedder: Callable[[str], Any] | None = None,
    run_context: RunContext | None = None,
    state_conn_factory: Callable[[], Any] | None = None,
) -> object | None:
    """Build the privileged OKF adapter only for migration/ingestion workers."""
    if conn_factory is None:
        dsn = os.environ.get("KP_DATABASE_URL")
        if not dsn:
            if _is_prod():
                raise RuntimeError("APP_ENV=prod requires KP_DATABASE_URL for OKF ingestion")
            return None
        conn_factory = _conn_factory(dsn)
    return _build_okf_adapter(
        conn_factory=conn_factory,
        embedder=embedder,
        writer_conn_factory=conn_factory,
        run_context=run_context,
        state_conn_factory=state_conn_factory,
    )


def build_knowledge_retrieval(
    *,
    okf_adapter: Any = None,
    conn_factory: Callable[[], Any] | None = None,
    run_context: RunContext | None = None,
    state_conn_factory: Callable[[], Any] | None = None,
) -> object | None:
    """capability 검색 라우팅 use case 조립 (PLAN_38 9B sec-okf-corpus).

    노드는 adapter.search를 직접 호출하지 말고 이 use case에 위임한다 — 검색측 injection 게이트
    (quarantine/block 제외)를 단일 경로로 강제. OKF 어댑터 미가용(KP/키 미설정)이면 None.
    """
    from src.application.use_cases.okf_retrieval import RetrieveKnowledgeUseCase
    from src.domain.interfaces.ports import OKFPort

    adapter = okf_adapter
    if adapter is None:
        adapter = build_okf_adapter(
            conn_factory=conn_factory,
            run_context=run_context,
            state_conn_factory=state_conn_factory,
        )
    if adapter is None:
        return None
    return RetrieveKnowledgeUseCase(okf=cast(OKFPort, adapter))


def build_knowledge_ingestion(*, conn_factory: Callable[[], Any] | None = None) -> object | None:
    """KnowledgeIngestionPort(인입 잡 큐) 조립 (PLAN_32 §2.1·§3).

    State Plane(storeos-db, RLS)의 okf_ingest_jobs에 인입 잡을 적재한다(enqueue). 실제 파싱·인입은
    워커 컨테이너가 잡을 소비. state DSN 미설정(개발)이면 None. conn_factory 주입 가능(테스트).
    """
    from src.infrastructure.okf.ingest_queue import PostgresKnowledgeIngestion

    if conn_factory is None:
        dsn = state_db_dsn()
        if not dsn:
            return None
        conn_factory = _conn_factory(dsn)
    return PostgresKnowledgeIngestion(conn_factory)


def build_active_runtime_tracer(
    conn_factory: Callable[[], Any],
    *,
    run_store: Any | None = None,
    trace_exporter: Any | None = None,
    langsmith_tracer: Any | None = None,
) -> Any:
    """Compose the persist-first active runtime trajectory recorder."""
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.observability.runtime_trace import (
        ActiveRuntimeTracer,
        PostgresTrajectoryStore,
        RuntimeTracePublisher,
    )

    trajectory = PostgresTrajectoryStore(conn_factory)
    publisher = RuntimeTracePublisher(
        trajectory_store=trajectory,
        otel_exporter=(
            trace_exporter if trace_exporter is not None else build_trace_exporter()
        ),
        langsmith_tracer=(
            langsmith_tracer
            if langsmith_tracer is not None
            else build_langsmith_tracer()
        ),
        # The durable store is mandatory. External exporters are telemetry and may
        # never abort a model/tool/outbox transaction.
        fail_closed=False,
    )
    return ActiveRuntimeTracer(
        publisher=publisher,
        trajectory_store=trajectory,
        run_store=run_store or PostgresRunStateStore(conn_factory),
        conn_factory=conn_factory,
    )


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
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": "store-os"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    # provider 전달 — SIGTERM drain 시 force_flush/shutdown으로 버퍼 비움(감사 otel-flush).
    return OtelTraceExporter(tracer=provider.get_tracer("store-os"), provider=provider)


def build_langsmith_tracer(*, client: Any | None = None) -> object:
    """LangSmith tracer 조립 (PLAN_29 · IMPL_TRAJECTORY D2).

    `LANGSMITH_TRACING`(true/1/on)일 때만 활성. 미설정/off면 no-op(호출 0). client 미주입 시
    LANGSMITH_API_KEY로 langsmith.Client 생성(키 없으면 off). 운영 project는 사람 결정(완료).
    """
    from src.infrastructure.observability.langsmith_tracer import LangSmithTracer

    enabled = os.environ.get("LANGSMITH_TRACING", "").lower() in {"true", "1", "on"}
    if client is not None:
        return LangSmithTracer(client=client, enabled=enabled)
    if not enabled or not os.environ.get("LANGSMITH_API_KEY"):
        return LangSmithTracer(client=None, enabled=False)
    from langsmith import Client

    return LangSmithTracer(client=Client(), enabled=True)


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


def build_readiness_probe(
    *,
    reachable: Callable[[str], bool] = _postgres_reachable,
    checkpointer_ready: Callable[[], bool] | None = None,
    admin_tenant_listing_ready: Callable[[], bool] | None = None,
    outbox_dispatcher_configured: Callable[[], bool] | None = None,
    model_gateway_configured: Callable[[], bool] | None = None,
    runtime_registry_ready: Callable[[], bool] | None = None,
    trace_sink_configured: Callable[[], bool] | None = None,
    mcp_runtime_configured: Callable[[], bool] | None = None,
    sandbox_runtime_configured: Callable[[], bool] | None = None,
    soft_memory_retention_ready: Callable[[], bool] | None = None,
    runtime_artifact_resolver: RuntimeArtifactResolver | None = None,
) -> Callable[[], Sequence[DependencyStatus]]:
    """api `/readyz`용 probe. State DB가 설정돼 있으면 실제 도달성을 확인한다.

    미설정(개발)이면 빈 deps → liveness 수준 readiness. 운영은 env 설정으로 실제 게이트.
    `reachable`는 테스트에서 주입 가능.
    """

    def probe() -> Sequence[DependencyStatus]:
        deps: list[DependencyStatus] = []
        dsn = state_db_dsn()
        if dsn:
            deps.append(DependencyStatus("state_db", reachable(dsn)))
        elif _is_prod():
            deps.append(DependencyStatus("state_db", False))
        if _is_prod():
            deps.append(
                DependencyStatus(
                    "checkpointer",
                    _checkpointer_ready(dsn)
                    if checkpointer_ready is None
                    else checkpointer_ready(),
                )
            )
            tenant_catalog_ready = (
                _tenant_catalog_ready()
                if admin_tenant_listing_ready is None
                else admin_tenant_listing_ready()
            )
            deps.append(DependencyStatus("tenant_catalog", tenant_catalog_ready))
            dispatcher_ready = (
                False
                if outbox_dispatcher_configured is None
                else _readiness_check("outbox_dispatcher", outbox_dispatcher_configured)
            )
            deps.append(DependencyStatus("outbox_dispatcher", dispatcher_ready))
            model_ready = (
                nvidia_api_key() is not None
                if model_gateway_configured is None
                else model_gateway_configured()
            )
            deps.append(DependencyStatus("model_gateway", model_ready))
            kp_reader = os.environ.get("KP_APP_DATABASE_URL", "").strip()
            deps.append(
                DependencyStatus(
                    "knowledge_plane_reader",
                    bool(kp_reader) and reachable(kp_reader),
                )
            )
            try:
                embedding_ready = _embedding_route(required=True) is not None
            except RuntimeError:
                embedding_ready = False
            deps.append(DependencyStatus("embedding_gateway", embedding_ready))
            deps.append(
                DependencyStatus(
                    "runtime_registry",
                    _runtime_registry_ready(runtime_artifact_resolver)
                    if runtime_registry_ready is None
                    else runtime_registry_ready(),
                )
            )
            deps.append(
                DependencyStatus(
                    "trace_sink",
                    _trace_sink_configured()
                    if trace_sink_configured is None
                    else trace_sink_configured(),
                )
            )
            deps.append(
                DependencyStatus(
                    "mcp_runtime",
                    False
                    if mcp_runtime_configured is None
                    else _readiness_check("mcp_runtime", mcp_runtime_configured),
                )
            )
            deps.append(
                DependencyStatus(
                    "sandbox_runtime",
                    False
                    if sandbox_runtime_configured is None
                    else _readiness_check("sandbox_runtime", sandbox_runtime_configured),
                )
            )
            deps.append(
                DependencyStatus(
                    "soft_memory_retention",
                    False
                    if soft_memory_retention_ready is None
                    else _readiness_check(
                        "soft_memory_retention", soft_memory_retention_ready
                    ),
                )
            )
        return deps

    return probe


def _readiness_check(name: str, check: Callable[[], bool]) -> bool:
    try:
        return bool(check())
    except Exception:  # noqa: BLE001 -- dependency failures must produce 503, not a 500
        _log.warning("readiness dependency check failed: %s", name)
        return False
