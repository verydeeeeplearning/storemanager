"""Composition root — env 기반으로 실 어댑터를 조립한다 (Clean Arch: DI는 여기서만).

도메인/애플리케이션은 포트(`ports` 패키지)에만 의존하고, 실제 구현 선택·배선은 이 모듈이 한다.
개발 환경은 일부 외부 exporter를 비활성화할 수 있지만, production 필수 dependency는
구성 누락 시 fail-closed한다. ModelGateway·LangGraph·HITL·MCP·sandbox 배선도 여기서 조립한다.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final, cast

from src.domain.errors import AgentRuntimeUnavailable, InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.capability_catalog import (
    DEFAULT_REQUIRED_CAPABILITIES,
    require_agent_run_capability,
)
from src.domain.services.korea_time import KST
from src.infrastructure.app_env import app_env as canonical_app_env
from src.infrastructure.app_env import env_float, env_int, env_text
from src.infrastructure.app_env import is_prod as canonical_is_prod
from src.infrastructure.batch_env import (
    SERVICE_DSN_ENV,
    ServiceConnFactory,
    resolve_service_dsn,
)
from src.infrastructure.deploy.contracts import DependencyStatus
from src.infrastructure.onboarding_config import grace_policy_from_env
from src.infrastructure.runtime.tick_maintenance import (
    MaintenanceSweepTotals,
    run_maintenance_sweeps,
)
from src.infrastructure.runtime.tick_policy import (
    golden_budget_exhausted,
    golden_child_worker_id,
    golden_drain_deadline,
    rotate_tenants_for_fairness,
)

if TYPE_CHECKING:
    from src.application.automations.create_automation_run import AutomationEventWorker
    from src.domain.interfaces.ports import RunContext, ToolRegistryPort
    from src.infrastructure.api.automation import PostgresAutomationService
    from src.infrastructure.api.control_plane import PostgresControlPlaneService
    from src.infrastructure.api.customer_cases import PostgresCustomerCaseService
    from src.infrastructure.api.dashboard import PostgresDashboardService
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
        from src.infrastructure.auth.identity_platform_jwt import IdentityPlatformJWTVerifier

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
        if _is_prod():
            raise RuntimeError(
                "APP_ENV=prod requires a service-role DSN for workspace provisioning "
                f"({' or '.join(SERVICE_DSN_ENV)})"
            )
        return None
    if directory is None:
        if _is_prod():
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
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.notification_preferences import (
        PostgresNotificationPreferenceService,
    )

    return PostgresNotificationPreferenceService(lambda: psycopg.connect(dsn))


#: 대화 표면 한 호출의 상한 — **우리가 정한 값이지 API 한계가 아니다** (PLAN_58 Phase 2).
#:
#: 🔒 근거: 이 경로가 보내는 것은 시스템 지시(약 400자) + 매장 이름 12개 + 질문 한 문장
#: (300자 상한)이고, 받는 것은 `{"intent": …, "stores": […]}` **한 줄**이다. 실측 사용량은
#: 입력 700 · 출력 40 토큰 수준이라 아래 값은 그 **10배 이상**의 여유다.
#:
#: 🔴 좁게 잡는 이유가 있다: durable 원장이 안 붙는 경로라(아래 참조) 여기가 **유일한
#: 봉쇄**다. 테넌트 월 상한을 그대로 호출당 상한으로 쓰면 질문 한 번이 월 예산을 통째로
#: 쓸 수 있다([[whose-limit-is-this]] — 상한의 출처를 물어라).
#:
#: 🔴 **출력 상한을 512 → 2,048 로 넓혔다** (2026-08-29, PLAN_60 P5.1 실측).
#: 위 근거는 **분류**(한 줄 JSON)만 보고 쓴 것인데, 같은 상한이 **문장 생성**에도 걸린다.
#: 그리고 `max_tokens` 는 답변 길이가 아니라 **추론 토큰까지 합친 상한**이다 — v4-flash 는
#: 이 프롬프트에서 추론에 186~1,059 토큰을 쓴다(실측 6회). 512 로 자르면 모델이 **본문을
#: 한 글자도 내기 전에** 잘리고, 그 결과는 오류가 아니라 **빈 응답**이다.
#:
#: ⚠️ 그 실패는 조용하다: 빈 응답 → 인용 검증기가 받을 것이 없음 → 결정론적 문장으로
#: 저하 → **화면은 멀쩡하다.** 실측 거절률이 그래서 1/3 이었다(cap 없이 0/6, cap 512 로
#: 2/6, 잘린 호출은 전부 `output_tokens=512` 정확히).
#:
#: 🔒 **돈의 벽은 그대로다.** 입력 509 · 출력 2,048 은 **4원**이고 호출당 상한은 여전히
#: 50원이다. 답변 길이는 토큰이 아니라 `model_phrasing._MAX_CHARS`(400자)가 잡는다 —
#: 즉 토큰 상한은 애초에 길이를 재는 자가 아니었다.
ASSISTANT_MAX_INPUT_TOKENS: Final = 8_000
ASSISTANT_MAX_OUTPUT_TOKENS: Final = 2_048
ASSISTANT_MAX_COST_KRW: Final = 50


def build_assistant_model_context(
    *, tenant_id: str, actor_id: str, actor_role: str, request_scope: str
) -> Any | None:
    """대화 표면 한 번의 **모델 호출 문맥** (PLAN_58 Phase 2).

    돌려주는 것은 `(gateway, policy, budget, identity)` 이고, 조립할 수 없으면 `None` 이다 —
    그때 표면은 규칙 기반으로 **저하 동작**한다(죽지 않는다).

    ## 🔒 왜 `platform_snapshot_for` 인가

    이 호출은 **그래프 실행이 아니다**(run 이 없다). 그런데 OKF 인입과 달리 **테넌트는
    진짜다** — 점주가 자기 매장을 묻는다. 그 둘을 동시에 만족시키는 자리가 정확히
    `platform_snapshot_for(purpose=...)` 다(사용자 결정 2026-08-19 로 생긴 진입점):

    * 도구 목록이 **빈다** → `policy_hook` 에서 *"not in tenant allowlist"* 로 **전부 거부**.
      이 표면이 아무것도 실행하지 못하는 것이 **프롬프트가 아니라 정책으로** 보장된다.
    * 위임을 컴파일하지 않고 **부재를 선언**한다 — F01~F10 중 하나를 빌리면 그 기능의
      위임 권한이 대화에 얼어붙는다.
    * 예산 상한이 테넌트 정책에서 온다 — 대화가 월 예산 밖으로 나갈 수 없다.

    ⚠️ **`snapshot_for(capability=...)` 를 쓰면 안 된다.** 카탈로그에 대화 표면이 없고,
       가장 가까운 capability 를 빌리면 그 도구 집합이 열린다.

    🔒 **신원의 핀을 정책에 맞춘다.** 예산 원장이 둘의 버전 핀 일치를 보는데, 반대로
       하면 정책을 지어내게 된다(`build_okf_ingest_run_context` 와 같은 이유).
    """
    from dataclasses import replace

    from src.domain.interfaces.ports import TokenBudget
    from src.infrastructure.model.deepseek_provider import DEFAULT_MODEL

    dsn = state_db_dsn()
    if not dsn:
        return None
    if not deepseek_api_key():
        # 🔴 키가 없으면 **조립하지 않는다.** 게이트웨이는 조립되고 provider 만 저하되면
        #    모든 호출이 빈 문자열을 돌려주는데, 그것은 *"모델이 이렇게 답했다"* 와
        #    구별되지 않는다 — 호출자가 규칙 기반으로 갈라설 기회를 잃는다.
        return None

    conn_factory = _conn_factory(dsn)
    model = os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    identity = replace(
        _ingest_identity(request_scope, model_name=model),
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_role=actor_role,
        # 🔒 점주가 자기 이름으로 묻는다 — 서비스 계정이 아니다.
        auth_type="on_behalf_of",
    )
    provider = build_runtime_policy_provider(
        conn_factory, registry=build_runtime_tool_registry(None)
    )
    try:
        policy = provider.platform_snapshot_for(identity, purpose="assistant_query")
    except InvalidValue:
        # 테넌트 정책 미설정·모델 불허·예산 0 — 전부 *"모델을 쓸 수 없다"* 이고,
        # 그 경우 규칙 기반으로 답하는 것이 옳다.
        return None
    identity = replace(
        identity,
        policy_version=policy.policy_version,
        model_policy_version=policy.model_policy_version,
    )
    caps = policy.budget_caps
    budget = TokenBudget(
        max_input_tokens=min(caps["max_input_tokens"], ASSISTANT_MAX_INPUT_TOKENS),
        max_output_tokens=min(
            caps.get("max_output_tokens_per_call", caps["max_output_tokens"]),
            ASSISTANT_MAX_OUTPUT_TOKENS,
        ),
        max_cost_krw=min(caps["max_cost_krw"], ASSISTANT_MAX_COST_KRW),
    )
    # 🔴 **`conn_factory` 를 그대로 넘기지 않는다** — 그러면 `PostgresModelBudgetLedger`
    #    가 붙고, 그것은 `graph_runs` 의 **살아 있는 리스**를 요구한다(실측 2026-08-26:
    #    `run claim mismatch`). 대화 한 번은 run 이 아니므로 그 요구를 만족시킬 수 없고,
    #    만족시키려고 run 행을 만들면 브리핑의 *"자동 처리 중"* 이 질문마다 올라간다.
    #
    # ✅ **대신 run 없는 지출 원장을 붙인다** (PLAN_60 P5.3). 판정은 in-memory 원장에
    #    위임하고 정산만 `model_spend_events` 에 남긴다 — 그래서 이 경로의 지출이
    #    운영 대시보드의 *"이번 달 사용액"* 에 실제로 쌓인다(그전에는 응답 필드가
    #    언제나 `None` 이었고, 그것을 읽는 화면도 없었다).
    #
    # ⚠️ **회계이지 집행이 아니다.** 월 누적으로 막는 자리는 아직 없고(지금 막는 것은
    #    `max_runs_per_day` 하나) 그 부재는 `test_monthly_budget_accounting.py`
    #    가 등재한다. 호출당 상한은 위에서 좁게 조인 그대로다.
    from src.infrastructure.model.spend_ledger import PostgresRunlessSpendLedger

    return (
        build_model_gateway(budget_ledger=PostgresRunlessSpendLedger(conn_factory)),
        policy,
        budget,
        identity,
    )


def build_assistant_service() -> Any | None:
    """대화 표면 (PLAN_55 Phase 5.B · PLAN_58 Phase 3).

    🔒 **app 롤로 충분하다.** 읽기 전용이고 RLS 아래에서 자기 테넌트만 본다 —
       service 롤을 쓰면 대화 하나가 RLS 밖에서 도는 유일한 읽기 경로가 된다.

    🔒 **모델 문맥은 요청마다 만든다** — 테넌트·주체가 요청마다 다르고, 정책은 그
       테넌트의 것이어야 한다. 그래서 조립 시점이 아니라 **빌더를 넘긴다.**
    """
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.assistant import AssistantService

    return AssistantService(
        lambda: psycopg.connect(dsn), model_context=build_assistant_model_context
    )


def build_invitation_service() -> Any | None:
    """F0 초대 **발급·목록·취소** — 발급자는 이미 테넌트 소속이라 app 롤로 충분하다."""
    dsn = state_db_dsn()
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
        if _is_prod():
            raise RuntimeError(
                "APP_ENV=prod requires a service-role DSN for invitation acceptance "
                f"({' or '.join(SERVICE_DSN_ENV)})"
            )
        return None
    if directory is None:
        if _is_prod():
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


def build_runtime_tool_registry(mcp_runtime: Any | None = None) -> ToolRegistryPort:
    """Build the canonical registry used by both run freeze and active execution."""

    from src.infrastructure.kernel.capability_sensors import CONTEXT_SENSOR_TOOL_NAMES
    from src.infrastructure.kernel.policy_hook import StaticToolRegistry
    from src.infrastructure.runtime.tool_execution import LOCAL_SYNC_TOOL_NAMES

    local_names = [
        *LOCAL_SYNC_TOOL_NAMES,
        *CONTEXT_SENSOR_TOOL_NAMES,
        "schedule_confirm",
    ]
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


def build_automation_event_worker(
    *,
    mcp_runtime: Any | None = None,
    artifact_resolver: RuntimeArtifactResolver | None = None,
) -> AutomationEventWorker | None:
    """Private trusted-event entrypoint; intentionally absent from FastAPI routers.

    ## 🔴 왜 이것이 있어야 승인 행이 **보이는가** (PLAN_58 Phase 6.10·7)

    여기 *"PLAN_44 Phase 3 에서 제거됐다 — PLAN_45 가 새 에이전트를 배선하면 다시
    조립한다"* 고 적힌 채 `None` 을 돌려주고 있었다. **PLAN_45 는 끝났다**(2026-08-14).
    낡은 주석이 미구현을 정책처럼 보이게 하고 있었다([[red-gate-hides-defects]]).

    그리고 이것은 편의 기능이 아니라 **인가 경계**다. 제품 경로
    (`PostgresProductWorkflowGateway`)는 run 에 `actor_id=identity.actor_id` — 즉
    **점주 본인** — 을 싣는다. 그 run 의 에이전트가 집행하면 `executor_seam` 이
    `requester_actor_id=점주` 로 승인 행을 만들고, 검토함 질의는
    `approval.requester_actor_id <> %s`(= 조회자)로 **그 행을 제외한다.**

    🔒 그 제외는 결함이 아니라 **직무분리**다 — 자기가 낸 요청을 자기가 승인할 수 없다.
       그러니 고칠 자리는 질의가 아니라 **요청자**다: 에이전트의 자율 run 은 사람이
       아니라 **서비스 주체**가 소유해야 한다. 이 워커가 그 경로다
       (`resolve_platform_service_principal_from_cursor` → `create_automation_run`).

    ⚠️ 요구 사항 셋이 다 있어야 선다. 하나라도 없으면 `None` 이고, 그때 증상은
       *"승인 요청이 안 보인다"* 하나뿐이라 원인을 가리키지 않는다:
       DSN · `RUNTIME_CANARY_SALT_VERSION` · 아티팩트 manifest.
       그리고 DB 쪽에 `proactive_service_principals` 1행과 `automation_registry` 1행이
       필요하다(시드가 심는다 — `seed_agent_automation`).
    """

    dsn = state_db_dsn()
    if not dsn:
        return None
    salt_version = os.environ.get("RUNTIME_CANARY_SALT_VERSION", "").strip()
    if not salt_version:
        if _is_prod():
            raise RuntimeError("APP_ENV=prod requires RUNTIME_CANARY_SALT_VERSION")
        return None
    artifacts = artifact_resolver or build_runtime_artifact_resolver(required=_is_prod())
    if artifacts is None:
        if _is_prod():
            raise RuntimeError("APP_ENV=prod requires a runtime artifact manifest")
        return None

    # ⚠️ `AutomationEventWorker` 는 위에서 `TYPE_CHECKING` 아래로만 import 돼 있다 —
    #    런타임에는 이름이 없으므로 여기서 다시 가져온다. 이 함수가 `None` 만 돌려주던
    #    동안에는 생성자를 부르지 않아 그 사실이 드러나지 않았다.
    from src.application.automations.create_automation_run import AutomationEventWorker
    from src.infrastructure.runtime.automation_worker import (
        PostgresPlatformServicePrincipalResolver,
    )
    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    factory = _conn_factory(dsn)
    return AutomationEventWorker(
        resolve_principal=PostgresPlatformServicePrincipalResolver(factory),
        gateway=PostgresAgentRunFactory(
            factory,
            # 🔒 제품 경로와 **같은 정책 공급자**를 쓴다. 갈리면 자율 run 만 다른 예산·
            #    도구 집합을 갖게 되고, 그 차이는 승인 뒤에야 드러난다.
            policy_provider=build_runtime_policy_provider(
                factory, registry=build_runtime_tool_registry(mcp_runtime)
            ),
            artifact_resolver=artifacts,
        ),
        salt_version=salt_version,
        # 🔒 낡은 이벤트로 run 을 만들지 않는다. 스케줄러가 밀렸다가 한꺼번에 깨어나면
        #    지난 트리거가 무더기로 되살아나 **오늘 아닌 판정**이 나간다.
        max_event_age=timedelta(hours=1),
        # 🔒 매장 없는(테넌트 전체) 자동화는 열지 않는다 — 판정은 매장 단위다.
        allow_tenant_wide=False,
    )


def build_operations_service() -> PostgresOperationsService | None:
    """PEO-02/LAB-01/AutomationInbox product API service; DB 미설정 시 fail-closed."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.operations import PostgresOperationsService

    # 🔴 **여기가 비어 있었다** (PLAN_57 Phase 6 실측). 서비스는 `storage=` 를 받도록
    #    만들어 뒀는데 조립 지점이 그것을 넘기지 않아, 사진 제출은 **어느 환경에서도**
    #    `503 feature_not_configured` 였다 — 라우트도 BFF 도 화면도 다 있는데 첫 요청이
    #    곧 첫 실행이었다([[wiring-exists-vs-wiring-runs]]).
    # 🔒 Supabase 가 먼저다. 로컬 파일은 **명시적으로 켰을 때만**(그리고 prod 가 아닐 때만)
    #    대신 들어간다 — 둘 다 없으면 `None` 이고, 그때 제출은 조용한 성공이 아니라 거부다.
    storage = build_storage_adapter() or build_local_file_storage()
    return PostgresOperationsService(lambda: psycopg.connect(dsn), storage=storage)  # type: ignore[arg-type]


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


def build_redacted_summary_service() -> Any:
    """PLAN_50 정제 요약 저장소; DB 미설정 시 fail-closed(503)."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.redacted_summaries import PostgresRedactedSummaryService

    return PostgresRedactedSummaryService(lambda: psycopg.connect(dsn))


def build_standard_card_service() -> Any:
    """PLAN_61 확인 카드 서비스; DB 미설정 시 fail-closed(503).

    ⚠️ **`app` DSN 을 쓴다** — 부트스트랩·파생과 달리 여기에는 **사람 행위자가 있다.**
    그래서 RLS 가 세 번째 겹으로 걸린다(`0103` 의 `WITH CHECK`). service-role 로 열면
    그 겹이 통째로 사라지고, 남는 것은 우리 코드의 allowlist 뿐이다.
    """
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.standards import StandardCardService

    return StandardCardService(lambda: psycopg.connect(dsn))


# 🔒 API 층 업로드 상한(기본 10MB). 도메인 기본값(20MB)보다 **좁다** — 본문이 base64 라
#    JSON 파서가 ~1.33배를 먼저 메모리에 올린다. 가장자리에서 더 조이는 것은 언제나 허용.
KNOWLEDGE_UPLOAD_MAX_BYTES_ENV = "KNOWLEDGE_UPLOAD_MAX_BYTES"
_KNOWLEDGE_UPLOAD_DEFAULT_MAX_BYTES = 10 * 1024 * 1024

# 🔒 매장별 보유 상한(결정 c, 2026-08-18) — 가공비는 회사가 내고 남용은 여기서 막는다.
#    도메인 기본값(200건·500MB)을 그대로 쓰되 운영에서 env 로 조인다.
KNOWLEDGE_TENANT_MAX_DOCUMENTS_ENV = "KNOWLEDGE_TENANT_MAX_DOCUMENTS"
KNOWLEDGE_TENANT_MAX_BYTES_ENV = "KNOWLEDGE_TENANT_MAX_BYTES"

# 🔒 흐름 상한(계획서 §3 step1 per-tenant rate limit) — 보유량과 **다른 축**이다.
#    지웠다 올리기를 반복하면 보유량은 제자리인데 가공비는 매번 든다.
KNOWLEDGE_TENANT_MAX_UPLOADS_PER_HOUR_ENV = "KNOWLEDGE_TENANT_MAX_UPLOADS_PER_HOUR"


def build_knowledge_upload_service() -> Any:
    """PLAN_32 §3 지식 문서 업로드; DB·스토리지 미설정 시 fail-closed(503).

    ⚠️ **스토리지가 없으면 None 이다.** 큐에만 넣고 객체를 못 올리면 워커가 읽을 것이 없는
    잡이 쌓인다 — 그건 "부분 동작" 이 아니라 조용한 실패다. 둘 다 있을 때만 표면을 연다.
    """
    dsn = state_db_dsn()
    storage = build_storage_adapter()
    if not dsn or storage is None:
        return None

    from src.domain.services.knowledge_quota import (
        DEFAULT_MAX_DOCUMENTS,
        DEFAULT_MAX_TOTAL_BYTES,
        DEFAULT_MAX_UPLOADS_PER_HOUR,
    )
    from src.infrastructure.api.knowledge import PostgresKnowledgeUploadService

    conn_factory = _conn_factory(dsn)
    # 🔒 큐는 **기존 빌더**로 만든다. 어댑터 클래스를 직접 부르면 그 빌더의 호출자를 세는
    #    센서(`test_the_upload_half_is_two_problems_not_one`)가 이 변화를 못 본다 — 배선이
    #    생겼는데 "아직 아무도 안 쓴다" 로 남는다.
    ingestion = build_knowledge_ingestion(conn_factory=conn_factory)
    if ingestion is None:  # pragma: no cover - 위에서 dsn 을 이미 확인했다
        return None
    return PostgresKnowledgeUploadService(
        conn_factory,
        storage=cast(Any, storage),
        ingestion=ingestion,
        max_bytes=env_int(KNOWLEDGE_UPLOAD_MAX_BYTES_ENV, _KNOWLEDGE_UPLOAD_DEFAULT_MAX_BYTES),
        max_documents=env_int(KNOWLEDGE_TENANT_MAX_DOCUMENTS_ENV, DEFAULT_MAX_DOCUMENTS),
        max_total_bytes=env_int(KNOWLEDGE_TENANT_MAX_BYTES_ENV, DEFAULT_MAX_TOTAL_BYTES),
        max_uploads_per_hour=env_int(
            KNOWLEDGE_TENANT_MAX_UPLOADS_PER_HOUR_ENV, DEFAULT_MAX_UPLOADS_PER_HOUR
        ),
    )


def build_runtime_policy_provider(
    conn_factory: Any,
    *,
    registry: Any,
) -> Any:
    """frozen `PolicySnapshot`을 만드는 **단일 정의**.

    🔒 `provider_allowlist`·`allowed_models`는 보안 게이트다. 정책은 **run 생성 경계에서
    얼고** `/tick`은 `graph_runs.policy_snapshot`을 그대로 복원해 집행한다. 그래서 생성자가
    둘이면 *집행되는 정책이 갈라진다* — 만드는 쪽이 넓으면 런타임이 넓어진다.
    새 run 생산자를 추가할 때 `PostgresPolicyProvider`를 직접 부르지 말고 이 함수를 써라.
    """

    from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider

    embedding_route = _embedding_route(required=_is_prod())
    providers = ("deepseek",) + ((embedding_route[0],) if embedding_route is not None else ())
    return PostgresPolicyProvider(
        conn_factory,
        registry=registry,
        provider_allowlist=providers,
        embedding_provider=(embedding_route[0] if embedding_route else None),
        embedding_model=(embedding_route[1] if embedding_route else None),
    )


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

    factory = _conn_factory(dsn)
    artifacts = artifact_resolver or build_runtime_artifact_resolver()
    golden_max_cases = _bounded_int_env("GOLDEN_EVAL_MAX_CASES", 5, minimum=1, maximum=100)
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
        policy_provider = build_runtime_policy_provider(factory, registry=registry)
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
        evaluator_version=_golden_evaluator_version(),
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


def build_review_webhook_service() -> Any | None:
    """GRO-01 외부 리뷰 플랫폼 인입 (진단 A13). DB 미설정 시 API 는 fail-closed 한다.

    🔒 시크릿 해석기를 **못 만들면 `None` 을 준다** — 그러면 `_verify` 가 항상 거짓이라
    서명 없는 인입이 통과하지 못한다. POS 인입과 같은 모양이다.

    ⚠️ 여기서 `resolver=None` 인 채로 서비스를 세우는 것은 의도적이다. 서비스 자체를
    `None` 으로 두면 라우트가 503(*"기능이 없다"*)을 주는데, 실제로는 **연결은 있고
    시크릿만 없는** 상태일 수 있다. 그 둘은 상대 플랫폼에게 다른 뜻이다 —
    503 은 나중에 다시 오라는 말이고 401 은 서명을 고치라는 말이다.
    """
    dsn = state_db_dsn()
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


PHONE_HASH_PEPPER_ENV = "STOREOS_PHONE_HASH_PEPPER"
"""[D4] 직원 전화 해시의 서버 비밀. 🔒 기본값 없음 — 이유는 `staff_identity` docstring."""


def build_onboarding_service() -> Any | None:
    """온보딩·결제·entitlements 서비스 (PLAN_47 1.4). 미설정이면 fail-closed.

    🔒 **conn factory 를 둘 만든다.** `0074` 가 `billing_subscriptions` 에 app 롤 SELECT 만
    줬기 때문이다 — 에이전트 경로가 스스로 `PAYMENT_ACTIVE` 를 쓸 수 있으면 D-day 게이트가
    무의미해진다. 서비스 롤 해석은 `batch_env` 가 이미 소유하고 있다(app DSN 폴백 금지).

    🔒 **pepper 에 기본값을 주지 않는다.** 주면 "설정 깜빡함"이 조용히 무보호가 되고,
    그 상태로 저장된 해시는 나중에 pepper 를 켜도 되돌릴 수 없다.
    """
    dsn = state_db_dsn()
    if not dsn:
        return None

    pepper = os.environ.get(PHONE_HASH_PEPPER_ENV, "").strip()
    if not pepper:
        if _is_prod():
            raise RuntimeError(f"APP_ENV=prod requires {PHONE_HASH_PEPPER_ENV}")
        return None

    service_dsn = resolve_service_dsn()
    if not service_dsn:
        if _is_prod():
            raise RuntimeError(
                "APP_ENV=prod requires a service-role DSN for billing writes "
                f"({' or '.join(SERVICE_DSN_ENV)})"
            )
        return None

    from src.infrastructure.api.onboarding import PostgresOnboardingService

    return PostgresOnboardingService(
        _conn_factory(dsn),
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
            for name, value in ((PAYMENT_VENDOR_ENV, vendor), (PAYMENT_API_KEY_ENV, api_key))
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
        from src.infrastructure.drivers.naver_local_search import NaverLocalSearchAdapter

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


def build_product_workflow_gateway(
    *,
    artifact_resolver: RuntimeArtifactResolver | None = None,
    mcp_runtime: Any | None = None,
) -> Any | None:
    """제품 준비 → `graph_runs` 생산자 (PLAN_47 B5). DB/salt 미설정 시 fail-closed.

    이 조립이 없으면 `/tick`이 claim할 run이 **하나도 생기지 않는다**. 큐가 비어 있는 것은
    "할 일이 없다"와 구분되지 않아 조용히 아무 일도 일어나지 않는다 — 그래서 운영에서는
    빠뜨림이 아니라 **기동 실패**로 드러나야 한다.
    """

    dsn = state_db_dsn()
    if not dsn:
        return None
    salt_version = os.environ.get("RUNTIME_CANARY_SALT_VERSION", "").strip()
    if not salt_version:
        if _is_prod():
            raise RuntimeError("APP_ENV=prod requires RUNTIME_CANARY_SALT_VERSION")
        return None
    artifacts = artifact_resolver or build_runtime_artifact_resolver(required=_is_prod())
    if artifacts is None:
        if _is_prod():
            raise RuntimeError("APP_ENV=prod requires a runtime artifact manifest")
        return None

    from src.infrastructure.runtime.product_workflow_gateway import (
        PostgresProductWorkflowGateway,
    )
    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    factory = _conn_factory(dsn)
    return PostgresProductWorkflowGateway(
        PostgresAgentRunFactory(
            factory,
            # 🔒 집행되는 정책은 생성 시점에 언다. 단일 정의를 반드시 경유한다.
            policy_provider=build_runtime_policy_provider(
                factory, registry=build_runtime_tool_registry(mcp_runtime)
            ),
            artifact_resolver=artifacts,
        ),
        salt_version=salt_version,
    )


def build_schedule_service(*, runtime_gateway: Any | None = None) -> PostgresScheduleService | None:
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


PROVIDER_CREDENTIAL_ENV: Final = (
    "DEEPSEEK_API_KEY",
    "OPENAI_API_KEY",
    "TAVILY_API_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_HOST",
)
"""`.env`에서 env로 올리는 **유일한** 이름 집합 — 외부 provider 크레덴셜.

⚠️ **`.env` 전체를 올리지 않는다.** 실측(2026-08-15)으로 확인한 이유가 있다:
실제 `.env`는 `.env.example`에서 파생돼 값 자리에 **설명 문구**가 남아 있다. 예를 들어
`RUNTIME_ARTIFACT_MANIFEST_JSON=# prod: schema v2 compact <=30 KiB ...`.
전량 로딩하면 이 문자열이 런타임 파서로 들어가 42개 테스트 수집이 통째로 깨졌다.

즉 `.env`는 "설정 파일"이 아니라 "기입 양식"에 가깝다. 크레덴셜만 꺼내 쓰고,
나머지 설정은 각자의 정본(`Settings`·명시 env·매니페스트)에 맡긴다.
"""


def load_local_env(
    *,
    path: str = ".env",
    environ: MutableMapping[str, str] | None = None,
    names: Sequence[str] = PROVIDER_CREDENTIAL_ENV,
) -> tuple[str, ...]:
    """개발 환경에서 `.env`의 **provider 크레덴셜만** env로 올린다. 로드된 이름을 돌려준다.

    ## 왜 필요한가 (2026-08-15 실측 결함)

    이 레포에는 `.env`를 `os.environ`으로 올리는 코드가 **한 줄도 없었다**. 그런데
    설정을 읽는 경로는 둘이다 — `Settings`(pydantic-settings, `env_file=".env"`)는
    파일을 보고, `deepseek_api_key()`·`init_chat_model()`은 `os.environ`만 본다.

    그래서 `.env`에 `DEEPSEEK_API_KEY`를 채우면 Tavily만 켜지고 ModelGateway는
    **조용히 미설정**으로 남았다. 에러가 나지 않으니 넣은 사람은 넣었다고 믿는다.
    Cloud Run은 실 env를 주입하므로 프로드에선 안 터진다 — **로컬에서만 다르게 동작**한다.

    ## 규칙

    - 🔒 **allowlist(`names`)에 있는 이름만** 올린다 — 실측으로 배운 규칙이다(위 상수 참조)
    - 🔒 **이미 있는 env는 덮지 않는다.** 배포가 주입한 값이 항상 이긴다
    - 🔒 **`APP_ENV=prod`면 읽지 않는다.** 프로드 시크릿의 출처는 Secret Manager 하나다
      — 이미지에 `.env`가 섞여 들어와도 자격증명이 되지 않는다
    - 빈 값은 올리지 않는다 — 올리면 `"KEY" in environ`이 참이 되어 '설정됨'으로 읽힌다
    - 값이 아니라 **이름만** 반환한다(로그·테스트에 시크릿이 새지 않게)

    호출은 **프로세스 진입점에서만** 한다(import 부수효과 금지). 테스트는 개발자의
    `.env`가 새어들면 머신마다 결과가 달라지므로 live opt-in에서만 부른다.
    """
    target = os.environ if environ is None else environ
    # 🔒 `APP_ENV` 판정은 손으로 하지 않는다. 직접 `== "prod"`로 비교하면
    # `APP_ENV=production` 배포에서 이 가드가 조용히 풀린다 — 감사 #11이 이미 잡은 결함이다.
    if canonical_is_prod(target):
        return ()
    from dotenv import dotenv_values

    parsed = dotenv_values(path)
    loaded: list[str] = []
    for name in names:
        value = parsed.get(name)
        if not _is_filled(value) or name in target:
            continue
        target[name] = cast(str, value)
        loaded.append(name)
    return tuple(loaded)


def _is_filled(value: str | None) -> bool:
    """`.env`의 그 자리에 **실제 값이 적혔는가**.

    ⚠️ `not value`만으로는 부족하다. `dotenv_values`는 **값이 있을 때만** 꼬리주석을
    떼고, 값이 비면 주석 전체를 값으로 돌려준다(실측 2026-08-15):

        KEY=  # 설명     → `'# 설명'`   ← 비었는데 truthy
        KEY=real # 설명  → `'real'`
        KEY=             → `''`

    `uv run --env-file`은 셋 다 올바로 읽는다 — 두 파서가 갈리는 유일한 지점이다.
    그리고 커밋된 `.env.example`의 148개 중 47개가 앞의 형태이며, 거기에 이 함수가
    올리는 키가 **5개** 들어 있다. 즉 `cp .env.example .env`만으로 크레덴셜 자리에
    설명 문구가 앉는다.

    그러면 위 docstring이 약속한 "빈 값은 올리지 않는다"가 깨진다 — `"KEY" in environ`이
    참이 되어 모든 가드가 '설정됨'으로 읽고, 크레덴셜 부재가 fail-closed가 아니라
    **먼 곳의 인증 실패**로 늦게 드러난다.

    `#`로 시작하는 값을 미기입으로 보는 것은 안전한 방향이기도 하다 — 실제 크레덴셜은
    `#`로 시작하지 않고, 설령 그런 값이 있어도 판정은 fail-closed로 떨어진다.
    """
    if not value:
        return False
    return not value.lstrip().startswith("#")


def openai_api_key() -> str | None:
    """OpenAI 키(env 전용). OKF embedding/vision에만 사용한다."""
    return os.environ.get("OPENAI_API_KEY")


def deepseek_api_key() -> str | None:
    """DeepSeek hosted inference key (env only)."""
    return os.environ.get("DEEPSEEK_API_KEY")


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
    # 🔒 정책을 안 넘기면 드라이버가 **전 egress를 차단**한다(fail-closed). 실측 2026-08-16:
    #    여기가 비어 있어서 실 키가 생기자마자 라이브 수집이 통째로 죽었다.
    catalogs = driver.fetch_all(  # type: ignore[attr-defined]
        credential_ref=_BIZINFO_CRED_REF,
        rows=rows,
        max_pages=max_pages,
        policy=build_bizinfo_egress_policy(),
    )
    return ingest_grants(
        catalogs=catalogs,
        source="bizinfo",
        repo=cast(StateRepository, repo),
        scope=cast(TenantScope, scope),
        extracted_at=extracted_at,
    )


_WATCHED_SOURCE_IDS = ("bizinfo",)
"""감시 대상 소스 레지스트리 — 헬스 점검이 도는 대상.

여기가 비면 `check_source_health`가 거절한다. 빈 목록이 "위반 없음"으로 읽히면
감시 공백이 매일 GREEN으로 보고되기 때문이다(`source_health_runner` 참조).
"""

_SOURCE_STALE_AFTER = timedelta(hours=48)
"""소스 신선도 SLO. 일 1회 배치 기준 **연속 2회 실패**부터 위반으로 본다.

24시간으로 잡으면 배치가 한 번 밀리기만 해도 경보가 난다(플래핑). 48시간이면
"한 번은 놓칠 수 있다, 두 번은 아니다"가 된다. `detect_changes`가 성공할 때마다
시각을 갱신하므로, 소스가 실제로 멈춘 경우에만 이 창을 넘긴다.
"""


def run_source_watch(
    *,
    service_conn_factory: Callable[[], Any],
    rows: int = 100,
    max_pages: int = 1,
    clock: Any = None,
) -> tuple[Any, ...]:
    """전역 소스 감시 배치 (PLAN_46 Phase 6.2a) — 기업마당 목록 감지 + 성공 시각 기록.

    전역 행(tenant_id 없음) 쓰기라 `service_conn_factory`는 **플랫폼 service-role**
    경로여야 한다. app role 팩토리를 주면 DB가 거절한다(0073 GRANT) — 그게 설계다:
    에이전트 경로가 헬스를 쓸 수 있으면 낡은 소스를 신선하다고 기록한 뒤
    "공고 없음"을 단정할 수 있다.

    반환은 소스별 `SourceOutcome`이다. 실패한 소스는 `error`를 싣고 성공 시각을
    남기지 않는다 — 그래서 stale이 되고 헬스 점검이 집어낸다.
    """
    from src.application.agents.use_cases.detect_changes import DetectChangesUseCase
    from src.infrastructure.agents.batch.bizinfo_source import BizinfoWatchSource
    from src.infrastructure.agents.batch.watch_runner import detect_all
    from src.infrastructure.agents.external.clock import SystemClock
    from src.infrastructure.agents.persistence.watch_repo import (
        PostgresDetectionQueue,
        PostgresSourceHealth,
    )

    driver = build_bizinfo_driver()

    def fetch() -> Any:
        # 🔒 `ingest_bizinfo_grants`와 같은 이유로 정책이 필수다 — 없으면 fail-closed.
        return driver.fetch_all(  # type: ignore[attr-defined]
            credential_ref=_BIZINFO_CRED_REF,
            rows=rows,
            max_pages=max_pages,
            policy=build_bizinfo_egress_policy(),
        )

    use_case = DetectChangesUseCase(
        queue=PostgresDetectionQueue(service_conn_factory),
        health=PostgresSourceHealth(service_conn_factory),
        clock=clock if clock is not None else SystemClock(),
    )
    return detect_all(use_case, [BizinfoWatchSource(source_id="bizinfo", fetch=fetch)])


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
    from src.application.agents.use_cases.check_source_health import CheckSourceHealthUseCase
    from src.infrastructure.agents.batch.source_health_runner import check_source_health
    from src.infrastructure.agents.external.clock import SystemClock
    from src.infrastructure.agents.persistence.watch_repo import PostgresSourceHealth

    use_case = CheckSourceHealthUseCase(
        health=PostgresSourceHealth(conn_factory),
        clock=clock if clock is not None else SystemClock(),
        slo=slo if slo is not None else _SOURCE_STALE_AFTER,
    )
    return check_source_health(use_case, list(_WATCHED_SOURCE_IDS))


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
    collisions: list[tuple[str, str, str, str]] | None = None,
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
    if policy is None:
        # 🔒 정책이 없으면 실 드라이버가 **전 egress를 차단**한다(fail-closed). 조립 root가
        #    호스트 하나짜리 최소 정책을 만들어 준다 — `build_law_egress_policy`는 이 목적으로
        #    쓰였는데 **src 호출자가 0건**이었다(실측 2026-08-16, 기업마당과 같은 결함).
        #    fake driver를 주입하는 테스트는 egress를 타지 않으므로 영향이 없다.
        policy = build_law_egress_policy()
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
    # 🔴 **같은 `concept_id` 두 번 = 조문 하나가 조용히 사라진다** (실측 2026-08-19).
    #
    #    저장은 `ON CONFLICT (cid) DO UPDATE` 라 나중 것이 앞엣것을 **덮어쓴다.** 전14법령
    #    적재에서 2,014조문을 가져와 1,988행만 남았다(-26). 손실이 소득세법(-11)·
    #    산업안전보건법(-5)·부가가치세법(-5) 처럼 편장절이 많은 법령에 몰려 있었다 —
    #    `article_key` 가 없어 조문번호로 떨어질 때 충돌한다(`law_concept` docstring 이
    #    이미 한 번 고쳤다고 적은 그 문제의 **잔여**다).
    #
    #    🔒 **여기서 세는 이유**: 반환값 `count` 는 *가져온* 조문 수지 *저장된* 수가 아니다.
    #    그 둘을 구별하지 않으면 배치가 자기 손실을 성공으로 보고한다
    #    ([[true-return-value-is-not-delivery]]). 충돌은 upsert 전에 이미 알 수 있다.
    seen: dict[str, str] = {}
    for article in articles:
        if not article.body.strip():
            continue
        concept = law_text_to_concept(article, law_name=law_name)
        concept_id = str(concept["concept_id"])
        title = str(concept.get("title", ""))
        if concept_id in seen:
            if collisions is not None:
                collisions.append((law_name, concept_id, seen[concept_id], title))
            _log.error(
                "law-ingest cid 충돌 — 조문이 덮어써진다: %s / %s ← %s (cid=%s)",
                law_name,
                seen[concept_id],
                title,
                concept_id,
            )
        else:
            seen[concept_id] = title
        okf_adapter.upsert(concept, scope, workspace="law_common")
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
    from src.domain.interfaces.ports import UNPINNED_NO_GRAPH, PolicySnapshot, TokenBudget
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
    if _is_prod():
        # 🔒 조립 시점에 죽는다. 조용히 무시하면 *"켰는데 왜 안 되지"* 가 되고, 더 나쁘게는
        #    누군가 prod 에서 이것으로 파일을 받고 있었다는 뜻이 된다.
        raise RuntimeError("STOREOS_LOCAL_UPLOAD_DIR is a dev-only switch and APP_ENV=prod")
    from pathlib import Path

    from src.infrastructure.storage.local_file_storage import LocalFileStorage

    return LocalFileStorage(Path(root))


def _bounded_int_env(name: str, default: int, *, minimum: int, maximum: int) -> int:
    # 🔒 빈 값은 **미설정**이다(`app_env.env_text` 참조) — `KEY=`를 "형식 오류"로 읽으면
    #    아직 안 채운 항목이 기동을 막는다.
    raw = env_text(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer — got {raw!r}") from exc
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} must be between {minimum} and {maximum}")
    return value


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

    deepseek_timeout = _bounded_int_env("DEEPSEEK_TIMEOUT_S", 60, minimum=10, maximum=300)
    deepseek_retries = _bounded_int_env("DEEPSEEK_MAX_RETRIES", 1, minimum=0, maximum=3)
    inner_turns = _bounded_int_env("INNER_AGENT_MAX_TURNS", 4, minimum=1, maximum=10)
    lease_seconds = _bounded_int_env("OUTER_RUN_LEASE_SECONDS", 600, minimum=30, maximum=3600)
    heartbeat_seconds = _bounded_int_env(
        "OUTER_RUN_LEASE_HEARTBEAT_SECONDS", 60, minimum=5, maximum=600
    )
    tick_timeout = _bounded_int_env("TICK_REQUEST_TIMEOUT_SECONDS", 900, minimum=120, maximum=3600)
    live_limit = _bounded_int_env("TICK_LIVE_RUNS_PER_REQUEST", 1, minimum=1, maximum=10)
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


def _bounded_float_env(name: str, default: float, *, minimum: float, maximum: float) -> float:
    raw = os.environ.get(name, str(default))
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number") from exc
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} must be between {minimum} and {maximum}")
    return value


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
        audit_store=PostgresSandboxAuditStore(_conn_factory(dsn)),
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


def ingest_corpus(
    *,
    okf_adapter: Any,
    scope: Any,
    laws: Any = None,
    policy: Any = None,
    max_articles: int | None = None,
    driver: Any = None,
    collisions: list[tuple[str, str, str, str]] | None = None,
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
                collisions=collisions,
                driver=driver,
            )
        except Exception as exc:  # 부분 실패 격리(은닉 금지 — 로그)
            counts[name] = 0
            _log.warning("법령 코퍼스 적재 실패(건너뜀): %s — %s", name, exc)
    return counts


_CONNECTION_POOLS: dict[str, Any] = {}
"""DSN → 커넥션 풀. 프로세스 전역이다 — `_conn_factory`가 여러 번 불리므로 캐시가 없으면
풀이 여러 개 생기고, 그러면 풀을 두는 이유(총 커넥션 상한)가 사라진다."""


def _conn_factory(dsn: str) -> Callable[[], Any]:
    """DSN 하나에 **풀 하나**를 두고, 그 풀에서 커넥션을 빌려 주는 팩토리 (PLAN_51 Phase 2).

    ## 왜 풀인가

    이전에는 호출마다 `psycopg.connect(dsn)` 했다. trace 이벤트 1건이 3 커넥션을 쓰고
    ReAct recursion limit이 60이므로 run 하나가 **150~200 커넥션**을 새로 열었다.

    ## 왜 이 교체가 안전한가 (2026-08-17 전수 감사)

    1. `with` 없이 팩토리를 호출하는 소비자(= 풀에 반납되지 않는다) → 🔴 감사에서 **"0건"이라
       결론했으나 틀렸다.** `_list_tenant_ids`가 `conn = conn_factory()` 후 손으로 닫고 있었고,
       grep 제외 조건에 `= `를 넣어 정확히 그 패턴을 걸러냈다. 전체 스위트가 잡았다.
       이제 `test/harness/test_connection_factory_contract.py`가 AST로 강제한다 —
       사람의 열거를 신뢰 근거로 쓰지 않는다.
    2. 🔒 세션 GUC 누수 = cross-tenant → **구조적으로 불가**. `GucTenantScope.apply`가
       `set_config(…, true)` 즉 **트랜잭션 로컬**이고(`tenant_scope.py:33-35`) 주석이
       이유를 *"풀링 누수 방지"*로 명시한다. 그 가정은
       `test/integration/test_connection_pool_pg.py`가 고정한다.

    반환값은 커넥션이 **아니라 컨텍스트 매니저**다. `with factory() as conn:` 의 의미는
    같지만(진입 시 커넥션, 종료 시 커밋), 종료가 **닫기 대신 반납**이다.

    ⚠️ **아직 풀을 타지 않는 경로가 있다**: 제품 API 서비스 17곳이 인라인
    `lambda: psycopg.connect(dsn)`으로 조립된다. PLAN_51 범위 밖이라 남겼다 — 그쪽은
    제품 표면 전수 확인이 따로 필요하다.
    """
    pool = _CONNECTION_POOLS.get(dsn)
    if pool is None:
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            dsn,
            # min_size=0: CLI·스크립트가 커넥션을 미리 열지 않게 한다. 첫 요청에 만든다.
            min_size=0,
            max_size=env_int("STOREOS_DB_POOL_MAX", 10, minimum=1, maximum=100),
            timeout=env_float("STOREOS_DB_POOL_TIMEOUT_S", 30.0),
            open=True,
        )
        _CONNECTION_POOLS[dsn] = pool

    def factory() -> Any:
        return pool.connection()

    return factory


def close_connection_pools() -> None:
    """드레인 시 풀을 닫는다. 어떤 실패도 종료를 막지 않는다."""
    for dsn, pool in list(_CONNECTION_POOLS.items()):
        try:
            pool.close()
        except Exception as exc:  # noqa: BLE001 — drain은 실패로 종료를 차단하지 않는다
            _log.warning("connection pool close 실패(무시): %s", type(exc).__name__)
        _CONNECTION_POOLS.pop(dsn, None)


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


def _list_tenant_ids(conn_factory: Callable[[], Any]) -> list[str]:
    """List only scheduler-visible tenant ids through the reviewed DB function.

    🔴 **`with` 를 쓴다 — 손으로 `close()` 하지 않는다**(PLAN_51 Phase 2). 팩토리는 이제 풀의
    컨텍스트 매니저를 돌려주므로 `close()` 를 부르면 `AttributeError` 다. 그리고 닫는 것과
    **반납**하는 것은 다르다 — 손으로 닫으면 커넥션이 풀로 돌아가지 않는다.

    ⚠️ 이 함수가 레포에서 팩토리 결과를 변수에 담던 **유일한** 곳이었고, 풀 전환 감사에서
    이것을 놓쳤다(grep 제외 조건에 `= ` 를 넣어 바로 이 패턴을 걸러냈다). 전체 스위트가 잡았다.
    """
    with conn_factory() as conn, conn.cursor() as cur:
        cur.execute("SELECT tenant_id FROM app.list_tick_tenants()")
        return [str(row[0]) for row in cur.fetchall()]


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
        for value in os.environ.get("DEEPSEEK_ALLOWED_MODELS", "").split(",")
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
                (tenant_id, capability) for tenant_id in tenants for capability in capabilities
            ),
        )
        return True
    except Exception as exc:  # noqa: BLE001 -- readiness reports unhealthy.
        _log.warning("runtime registry readiness failed: %s", exc)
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
        _required_secret_bytes("OUTBOX_DISPATCH_HMAC_KEY")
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
            # 예외 종류를 함께 남긴다 — 메시지만으로는 무엇이 실패했는지 분류할 수 없다.
            _log.warning("tick 테넌트 격리 실패(건너뜀) %s — %s: %s", tid, type(exc).__name__, exc)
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

    initial_percent = _bounded_int_env("RUNTIME_CANARY_INITIAL_PERCENT", 5, minimum=1, maximum=50)
    service = PostgresEvalPromotionService(
        conn_factory,
        initial_canary_percent=initial_percent,
        artifact_resolver=(artifact_resolver or build_runtime_artifact_resolver()),
        evaluator_version=_golden_evaluator_version(),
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


def build_agent_tick_driver(
    *,
    resolve_context: Any,
    approvals: Any,
    gateway: Any,
    instruction_for: Callable[[str], str | None],
    checkpointer_for: Callable[[str], Any],
    graph_factory: Callable[..., Any] | None = None,
    container_factory: Callable[..., Any] | None = None,
    store_for: Callable[[Any], Any] | None = None,
    notifier_for: Callable[[Any, Any], Any] | None = None,
    grounding_for: Callable[[Any], Any] | None = None,
    research_for: Callable[[Any, Any], tuple[str, ...]] | None = None,
    tracer: Any = None,
    stale_sources_for: Callable[[], tuple[str, ...]] | None = None,
    subagents_for: Callable[..., list[Any]] | None = None,
    executor_for: Callable[[Any, Any], Any] | None = None,
    executes: Callable[[str], bool] | None = None,
    prepared_decision_for: Callable[[Any, Any], Any] | None = None,
    kernel_tools_for: Callable[[Any, Any], tuple[Any, Any]] | None = None,
    work_engine_for: Callable[[Any, Any, Any], tuple[Any, Any]] | None = None,
) -> Callable[[Any, Any], Any]:
    """도너 에이전트를 `/tick`의 `GraphDriver`로 조립한다 (PLAN_45 Phase 3.3).

    driver는 `ClaimedRun`(run_id·version·status)만 받는다. **이 run이 어느 매장·어느 정책·
    어떤 예산으로 도는지는 저장소에서 읽는다** — 모델이 주거나 프로세스 전역에서 오면
    그것이 곧 권한 상승이다(F-D-2).

    🚨 **`instruction_for`에 기본값을 두지 않는다.** capability가 무엇을 하라고 지시받는지는
    제품 결정이지 코드가 지어낼 값이 아니다. 기본 프롬프트를 두면 "무엇을 하라고 했는지
    아무도 모르는" 실행이 실제로 나간다. 매핑이 없는 capability는 구동하지 않는다.

    🚨 **`store_for`에도 기본값을 두지 않는다** (PLAN_45 Phase 5). 도너 컨테이너는 store를
    안 주면 `InMemoryStore()`로 떨어지는데, 그러면 관측·원장이 매 tick 증발한다 — MON-03
    지시의 "이미 처분한 건인지 확인해 중복 알림을 내지 마십시오"가 성립할 수 없다.
    조용히 인메모리로 도는 것보다 구동을 거부하는 편이 낫다.

    🚨 **`notifier_for`도 마찬가지다** (PLAN_46 Phase 2). 안 주면 도너 `ConsoleNotifier()`로
    떨어져 알림이 `print()`로 stdout에 나가고 사라진다 — 점주는 아무것도 못 받고,
    승인·감사·재시도 경계도 없다. 같은 부류의 세 번째 사례였다.

    🚨 **`research_for`도 명시 주입이다** (PLAN_46 Phase 5.2). F06 dossier 조사는 tick
    안에서만 큐에 오를 수 있다(트리거가 리스를 요구). 기본값을 "조사 안 함"으로 두면
    조사가 **조용히** 멈춘 채 tick은 정상으로 보인다 — 점주 화면에서 케이스가 영원히
    `matched_candidate`에 머무는데 아무도 이유를 모른다. 조사를 끄고 싶으면 그렇게
    말하는 함수를 주면 된다(`lambda _ctx, _scope: ()`). 침묵이 기본값이 되면 안 된다.
    """
    if not callable(instruction_for):
        raise InvalidValue(
            "agent tick driver requires an instruction source — "
            "capability별 지시는 제품 결정이라 기본값을 두지 않는다(PLAN_45 Phase 3.3)"
        )
    # 🚨 **결정론 갈래도 명시 주입이다** (PLAN_54 C6 Phase 6). 없으면 서버가 preparation 에
    #    얼려 둔 결정이 갈 곳을 잃고, 그 run 은 지시 매핑이 없어 조용히 거부된다 —
    #    검토함은 비어 있고 그 0행은 "승인할 것이 없다" 와 구별되지 않는다. 이 갈래를
    #    끄고 싶으면 그렇게 말하는 함수를 주면 된다(`lambda _c, _s: None`).
    if prepared_decision_for is None:
        raise InvalidValue(
            "agent tick driver requires a prepared-decision branch — "
            "서버가 얼려 둔 F03 확정 집행은 모델이 다시 판단할 대상이 아니다"
            "(PLAN_54 C6 Phase 6)"
        )
    # 🚨 **커널 도구도 명시 주입이다** (PLAN_60 P2.5 · 진단 A5/A6). 기본값을 "도구 없음"
    #    으로 두면 에이전트가 `okf_search` 조차 못 부르는데 **예외가 나지 않는다** — run 은
    #    끝나고 결과만 빈약하다. 그 침묵이 정확히 A5 가 여섯 달 동안 안 보인 이유다.
    #    도구를 안 주고 싶으면 그렇게 말하는 함수를 주면 된다(`lambda _c, _s: ((), None)`).
    if kernel_tools_for is None:
        raise InvalidValue(
            "agent tick driver requires a kernel-tool binding — "
            "빈 도구 목록은 조립 실수와 구별되지 않는다(PLAN_60 P2.5)"
        )
    build_graph = graph_factory or _default_agent_graph
    build_deps = container_factory or _default_agent_container

    def driver(claimed: Any, scope: Any) -> Any:
        from src.infrastructure.agents.model_seam import GatewayBoundModelFactory
        from src.infrastructure.agents.tick_driver import AgentGraphDriver
        from src.infrastructure.observability.tracing_gateway import TracingModelGateway

        # `RunContextResolver`를 쓴다 — 손으로 RunContext를 만들면 이것들이 전부 빠진다:
        # durable stop 요청 확인, stale claim(run_version) 확인, 아티팩트 가용성, 그리고
        # **정책 autonomy_limits에서 오는 token_budget**. 실제로 손으로 만들었다가
        # token_budget이 None이 돼 모델 팩토리가 fail-closed 했다(실측 2026-08-14).
        ctx = resolve_context(
            claimed.run_id,
            scope,
            lease_owner=claimed.lease_owner or None,
            run_version=claimed.run_version,
        )
        # 🔑 **지시 조회보다 먼저다.** preparation 에 얼려 둔 결정은 모델이 다시 판단할
        #    대상이 아니고, 그 대상인 peo01 에는 지시 매핑이 없어 아래 조회가 곧바로
        #    fail-closed 한다. 해당 없는 run 은 `None` 이 돌아와 그대로 아래로 흐른다 —
        #    권위 경계가 넓어지지 않는 것이 이 배치의 전제다.
        staged = prepared_decision_for(ctx, scope)
        if staged is not None:
            return staged
        # 🔴 **결속이 그래프를 고른다** (PLAN_61 Phase 9.5). 여기가 그 갈림이다 —
        #    `WorkflowBinding` 이 있는 run 은 선언 기반 업무 엔진으로 가고, 없는 run
        #    (`exe01`·`mon03`)은 도너 경로 그대로다.
        #
        # 🔒 **지시 조회보다 먼저다.** 엔진은 프롬프트가 아니라 선언으로 돈다 — 뒤에 두면
        #    매핑 없는 capability 가 여기 닿기도 전에 fail-closed 한다.
        if getattr(ctx, "workflow", None) is not None:
            return _drive_bound_run(
                ctx,
                claimed,
                scope,
                work_engine_for=work_engine_for,
                checkpointer_for=checkpointer_for,
                approvals=approvals,
                tracer=tracer,
            )
        instruction = instruction_for(ctx.capability)
        if not isinstance(instruction, str) or not instruction.strip():
            raise InvalidValue(
                f"no agent instruction mapped for capability {ctx.capability!r} — "
                "빈 프롬프트로 구동하지 않는다"
            )
        # 🚨 **집행 판정도 명시 주입이다** (PLAN_54 C3 Phase 3·4). 기본값을 "집행 안 함"
        #    으로 두면 승인 대기열이 **조용히** 비고, 그 0행은 "승인할 것이 없다" 와
        #    구별되지 않는다 — 이 레포가 네 번 겪은 침묵 기본값의 다섯 번째 자리다.
        #    집행을 끄고 싶으면 그렇게 말하는 함수를 주면 된다(`lambda _c: False`).
        if executes is None or executor_for is None:
            raise InvalidValue(
                "agent tick driver requires an execution decision and an approval-bound "
                "executor — 침묵이 기본값이 되면 승인 대기열이 왜 비는지 아무도 모른다"
                "(PLAN_54 C3 Phase 3·4)"
            )
        # 🔑 모델 경계 관측은 **run 스코프**로 감싼다(PLAN_51 Phase 5a). 게이트웨이는 driver
        #    조립 시 한 번 만들어지지만 `ctx`(identity·policy·capability)는 run 마다 다르므로,
        #    데코레이터를 여기서 씌워야 어느 run 의 span 인지 말할 수 있다.
        #    발화는 `record_guarded` 만 쓴다 — 관측이 모델 호출을 죽이지 않는다(SC-7).
        traced_gateway = TracingModelGateway(
            inner=gateway,
            tracer=tracer,
            context_for=lambda _request, _ctx=ctx: _ctx,
        )
        model = GatewayBoundModelFactory(ctx=ctx, gateway=traced_gateway)(
            ctx.identity.model_name or "deepseek:deepseek-v4-flash"
        )
        if store_for is None:
            raise InvalidValue(
                "agent tick driver requires a durable tenant store — "
                "없으면 도너 컨테이너가 InMemoryStore로 떨어져 원장이 tick마다 증발한다"
                "(PLAN_45 Phase 5)"
            )
        if notifier_for is None:
            raise InvalidValue(
                "agent tick driver requires a bound notifier — "
                "없으면 도너 컨테이너가 ConsoleNotifier로 떨어져 알림이 stdout으로 사라진다"
                "(PLAN_46 Phase 2)"
            )
        if grounding_for is None:
            raise InvalidValue(
                "agent tick driver requires a bound grounding axis — "
                "없으면 도너 컨테이너가 AlwaysGrounded로 떨어져 근거 대조가 무조건 통과한다"
                "(PLAN_46 Phase 3)"
            )
        if research_for is None:
            raise InvalidValue(
                "agent tick driver requires a dossier research step — "
                "F06 조사는 tick 안에서만 큐에 오를 수 있고, 없으면 조용히 멈춘다"
                "(PLAN_46 Phase 5.2)"
            )
        if tracer is None:
            raise InvalidValue(
                "agent tick driver requires a runtime tracer — "
                "없으면 실 tenant run이 조용히 관측 밖으로 나간다"
                "(PLAN_46 Phase 5.4 · PLAN_45 C2)"
            )
        if stale_sources_for is None:
            raise InvalidValue(
                "agent tick driver requires a source freshness probe — "
                "없으면 수집이 3주 멈춰도 관측 결과가 '공고 없음'과 똑같아 보인다"
                "(PLAN_46 Phase 6.2c)"
            )
        # 🔑 그래프 **앞**이다. 조사 착수는 이번 tick의 모델 판정과 독립이어야 한다 —
        #    뒤에 두면 모델이 실패한 tick에서 조사까지 함께 밀린다.
        research_for(ctx, scope)
        # 🔒 착수 흔적은 그래프가 움직이기 **전에** 남긴다. 구동 중 죽으면 아무 흔적도
        #    없이 사라져 "돌긴 돌았나"에 답할 수 없다.
        # 🔒 `record_guarded` 다(SC-7 · PLAN_51 Phase 1). 관측 발화의 raise 지점은 10곳
        #    이상이고 대부분 `fail_closed` 앞이며, tick 은 그것을 잡지 않는다 —
        #    `tick.py:196-206` 이 lease 반납 후 재-raise 하므로 관측 결함 하나가 결정론적
        #    무한 재시도가 된다. 유실은 ERROR 로그 + `dropped_events` 로 보인다.
        tracer.record_guarded(ctx, "agent.run", f"agent:run:{claimed.run_id}:start")
        checkpointer = checkpointer_for(scope.tenant_id)
        try:
            # 🔒 도구와 미들웨어는 **한 번에** 온다. 둘을 따로 주면 한쪽만 배선된
            #    조립이 가능해지고, 그 상태는 각각 다르게 나쁘다(컨테이너가 막는다).
            kernel_tools, kernel_middleware = kernel_tools_for(ctx, scope)
            agent_container = build_deps(
                store=store_for(scope),
                notifier=notifier_for(ctx, scope),
                grounding=grounding_for(ctx),
                stale_sources=stale_sources_for,
                kernel_tools=kernel_tools,
                kernel_middleware=kernel_middleware,
            )
            # 🔒 집행 권한은 **capability 매핑**이 정한다. 여기서 `executor_for` 유무로
            #    가르면 "주입했으니 집행한다" 가 되고, 그 결정이 조립 실수와 구별되지 않는다.
            executor = executor_for(ctx, scope) if executes(ctx.capability) else None
            graph = build_graph(
                container=agent_container,
                executor=executor,
                subagents=(
                    None
                    if subagents_for is None
                    else subagents_for(
                        ctx=ctx,
                        scope=scope,
                        container=agent_container,
                        model=model,
                        # 도구 경계 관측(PLAN_51 Phase 5b) — run 스코프로 내려보낸다.
                        tracer=tracer,
                    )
                ),
                model=model,
                checkpointer=checkpointer,
            )
            tracer.record_guarded(ctx, "agent.step", f"agent:run:{claimed.run_id}:drive")
            outcome = AgentGraphDriver(
                graph=graph,
                context_for=lambda _c, _s: _agent_context(ctx),
                initial_input=lambda _c, _s: {
                    "messages": [{"role": "user", "content": instruction}]
                },
                resume_for=lambda c, s: approvals.decision_for_run(c.run_id, s),
                # 🔴 **인터럽트 → 검토함 행** (PLAN_58 Phase 7). 이것이 없으면 run 이
                #    영원히 `waiting_approval` 이다 — 승인 행을 만드는 유일한 생산자가
                #    도구 **안**(`ApprovalBoundExecutor.stage`)에 있는데, HITL 은 도구가
                #    실행되기 **전**에 멈추므로 그 코드에 영영 닿지 않는다.
                #    실측 2026-08-26: `status='waiting_approval'` · `approval_requests` 0행.
                #
                # 🔒 `executor` 가 없으면(=집행 capability 가 아니면) 다리도 없다. patrol 은
                #    `agent_execute` 자체가 없으므로 인터럽트가 생기지 않는다 — 여기에
                #    기본값을 두면 "집행 안 하는데 승인 행이 생기는" 경로가 열린다.
                stage_for=(
                    None
                    if executor is None
                    else (
                        lambda _c, _s, action, detail: executor.stage(action=action, detail=detail)
                    )
                ),
            )(claimed, scope)
            # 🔒 종결 어휘는 **종료 사유**를 따른다(PLAN_51 Phase 4). `_terminal`이 실패에도
            #    `done=True`를 주므로 `trace.persist`만 보면 실패 run이 성공 경로로 읽힌다.
            #    그리고 `driver.call`은 여기서 내지 않는다 — SPEC:1290의 필수 속성이
            #    driver name·endpoint class·retry·degraded·latency 로 **외부 드라이버 호출**을
            #    뜻하므로 "tick이 끝났다"에 붙이면 SPEC 위반이고, 카나리가 완료 run을
            #    `sync_success`(9종 요구)로 읽어 전부 error로 센다(검토 R-10·V-3).
            #    실측: 이 레포의 외부 드라이버는 배치 경로(전역 행·run 컨텍스트 없음)에서 돈다.
            # 🔒 업무 엔진 갈래(`_drive_bound_run`)가 **같은 함수**를 쓴다 — 어휘가
            #    갈리면 카나리가 한쪽 run 을 통째로 미달로 센다.
            _record_terminal_events(tracer, ctx, claimed.run_id, outcome)
            return outcome
        finally:
            # PostgresSaver는 전용 커넥션을 수명 동안 소유한다. run마다 새로 열면서 닫지
            # 않으면 tick이 돌수록 커넥션이 샌다 — 지운 driver도 close()를 갖고 있었다.
            _close_checkpointer(checkpointer)

    return driver


def build_dossier_research(app_factory: Callable[[], Any]) -> Callable[[Any, Any], tuple[str, ...]]:
    """tick 안의 조사 착수 스텝을 조립한다 (PLAN_46 Phase 5.2).

    선택자·생산자·링크를 한자리에서 묶는다. 세 조각 모두 **tick 스코프**를 받아야 하므로
    run마다 새로 세운다 — 프로세스 전역에 두면 어느 테넌트의 스코프인지 알 수 없다.

    🔒 **링크는 아웃터 런타임 전용 어댑터**를 쓴다(`PostgresDossierJobLink`). 제품 서비스의
    `link_dossier_job`은 이름과 달리 제품 사용자를 전제한다 — `_require_write`와
    `_require_membership`이 tick의 `platform_service_account`를 막는다(실측). 통과시키려면
    역할을 빌려야 하는데, 그것이 Phase 7이 걷어낸 거짓 권위다(사람 판정 2026-08-15).
    """
    from datetime import UTC, datetime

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
    dossier_max_attempts = _bounded_int_env("DEEP_AGENT_MAX_ATTEMPTS", 3, minimum=1, maximum=10)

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


def build_dossier_worker(
    *,
    app_factory: Callable[[], Any] | None = None,
    admin_factory: Callable[[], Any] | None = None,
    storage: Any | None = None,
    gateway: Any | None = None,
    worker_id: str | None = None,
    jobs_per_tenant: int | None = None,
) -> Any | None:
    """MON-03 조사 워커 조립 — **tick 밖** 실행 경로 (PLAN_60 P1.3).

    ## 🔒 왜 `/tick` 이 아닌가

    `deep_agent_jobs.timeout_seconds` 는 최대 **24시간**인데 run lease 는 최대 1시간이다
    (`run_queue._validate_lease_seconds`). tick 안에서 조사를 끝내는 설계는 `0033` 스키마가
    이미 배제했고, 코드 두 곳이 독립으로 그렇게 적고 있었다(`dossier_runner.py:5` ·
    `dossier_draft_seam.py:10`). 근거가 취향이 아니라 **물리**다.

    ## ⚠️ DSN 이 없으면 `None` — 그러나 prod 에서는 조립 실패다

    `build_tick_runtime` 과 같은 규칙이다. 개발에서는 없는 것이 정상이고, prod 에서
    조용히 `None` 이 되면 **업로드가 큐에 쌓이는데 아무도 모른다**(OKF 인입에서 이미 겪은
    모양 — 진단 §10 A10). 그래서 prod 는 저장소·게이트웨이 부재를 예외로 낸다.

    🔒 **`storage` 는 필수다.** 초안 본문은 Postgres 에 넣지 않는다 — `deep_agent_results`
    는 content-addressed 참조만 받고 store 가 `storage:` 접두사를 강제한다(`0033`).
    저장소가 없으면 조사는 돌 수 없다(`[[hard-fail-default-needs-a-supplier]]`).
    """
    from src.application.run_context import RunContextResolver
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.dossier_draft_seam import GraphDossierDraft
    from src.infrastructure.agents.dossier_graph_seam import (
        DOSSIER_MAX_MODEL_CALLS,
        FrozenPinDossierGraphs,
    )
    from src.infrastructure.agents.dossier_runner import DossierJobRunner
    from src.infrastructure.agents.dossier_worker import MAX_JOBS_PER_TENANT, DossierWorker
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    prod = _is_prod()
    if app_factory is None:
        app_dsn = state_db_dsn()
        if not app_dsn:
            if prod:
                raise RuntimeError("APP_ENV=prod requires a state DSN for the dossier worker")
            return None
        app_factory = _conn_factory(app_dsn)
    if admin_factory is None:
        admin_factory = app_factory
    if storage is None:
        storage = build_storage_adapter() or build_local_file_storage()
    if storage is None:
        if prod:
            raise RuntimeError("production dossier worker requires object storage for drafts")
        return None
    if gateway is None:
        try:
            gateway = build_model_gateway(app_factory)
        except Exception as exc:  # noqa: BLE001 — 개발에서는 키 없이도 조립을 시도한다
            if prod:
                raise
            _log.warning("dossier worker unavailable: model gateway (%s)", type(exc).__name__)
            return None
    if jobs_per_tenant is None:
        limit = _bounded_int_env(
            "DOSSIER_JOBS_PER_TENANT", 1, minimum=1, maximum=MAX_JOBS_PER_TENANT
        )
    elif type(jobs_per_tenant) is not int or not 1 <= jobs_per_tenant <= MAX_JOBS_PER_TENANT:
        raise ValueError(f"jobs_per_tenant must be between 1 and {MAX_JOBS_PER_TENANT}")
    else:
        limit = jobs_per_tenant
    # 🔒 워커 id 는 리스 소유자다. 인스턴스마다 달라야 두 워커가 서로의 job 을 뺏지 않는다 —
    #    Cloud Run Job 은 `CLOUD_RUN_EXECUTION`/`CLOUD_RUN_TASK_INDEX` 를 주므로 그것을 쓴다.
    identity = worker_id or _dossier_worker_id()
    artifacts = build_runtime_artifact_resolver()
    store = PostgresDeepAgentJobStore(app_factory)
    # 🔴 2026-09-05. `DEEP_AGENT_MAX_MODEL_CALLS` 도 읽는 곳이 없었다. 기본값은 **코드가
    #    쓰던 40** 을 그대로 둔다 - `.env.example` 은 12 라고 적었지만 그 숫자에는 근거가
    #    없고, 40 에는 있다(`dossier_graph_seam.DOSSIER_MAX_MODEL_CALLS` 머리말: 도구 없는
    #    에이전트가 40 을 넘기면 진행이 아니라 루프다). 문서 쪽 숫자를 코드에 맞춘다.
    #    ⚠️ 반대로 했다면 안전 상한이 조용히 40 에서 12 로 좁아졌을 것이다.
    dossier_max_model_calls = _bounded_int_env(
        "DEEP_AGENT_MAX_MODEL_CALLS", DOSSIER_MAX_MODEL_CALLS, minimum=1, maximum=400
    )
    resolver = RunContextResolver(
        run_store=PostgresRunStateStore(app_factory),
        # 🔒 이 배포판이 들고 있지 않은 아티팩트를 가리키는 job 은 돌리지 않는다 —
        #    `VersionUnavailable` 은 재시도 가능하므로, 맞는 리비전의 워커가 집으면 돈다.
        artifact_available=None if artifacts is None else artifacts.identity_available,
    )

    def runner_for(tenant_id: str, scope: Any) -> Any:
        del tenant_id  # 스코프가 이미 테넌트를 들고 있다 — 두 출처를 만들지 않는다.
        return DossierJobRunner(
            store=store,
            run_draft=GraphDossierDraft(
                graph_for=FrozenPinDossierGraphs(
                    resolve_context=resolver.resolve,
                    gateway=gateway,
                    scope=scope,
                    store=store,
                    worker_id=identity,
                    max_model_calls=dossier_max_model_calls,
                ),
                storage=cast(Any, storage),
            ),
            worker_id=identity,
        )

    return DossierWorker(
        tenant_ids=lambda: _list_tenant_ids(cast(Any, admin_factory)),
        scope_for=GucTenantScope,
        runner_for=runner_for,
        jobs_per_tenant=limit,
    )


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


def build_prepared_decision_driver(app_factory: Callable[[], Any]) -> Callable[[Any, Any], Any]:
    """서버가 얼려 둔 결정을 승인 대기열에 올리는 갈래를 조립한다 (PLAN_54 C6 Phase 6).

    🔴 **이 조립이 없어서 F03 확정 승인이 검토함에 오르지 못했다.** 조각은 전부 있었다 —
       `PostgresSchedulePreparedDecisionResolver`(preparation 복원 + 정책 통과) ·
       `PostgresApprovalStager`(멱등 승인행). 그런데 resolver 를 부르는 곳이 `src/` 에
       **0건**이었다. 소비자였던 `build_capability_driver` 의 `decide` 노드가 PLAN_44
       Phase 3 에서 사라졌고 PLAN_45 의 도너 그래프는 결정론 경로를 다시 붙이지 않았다.

    🔒 **집행 capability 를 늘리지 않는다.** 이 갈래는 `executes`/`executor_for` 를 지나지
       않는다 — 모델이 고른 행동이 아니라 **서버가 얼려 둔** 행동이기 때문이다.
       그래서 `EXECUTING_CAPABILITIES` 는 여전히 비어 있고 그 센서와 어긋나지 않는다.

    🔒 registry 를 게이트웨이와 **같은 객체**로 준다. 둘이 갈리면 resolver 가 찾은 스펙과
       게이트웨이가 검증하는 스펙이 달라지고, 그 어긋남은 인자 검증에서야 드러난다.
    """
    from src.infrastructure.agents.prepared_decision_seam import PreparedDecisionDriver
    from src.infrastructure.kernel.approval_reader import PostgresApprovalStager
    from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway, StaticToolRegistry
    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.runtime.schedule_approval import (
        PostgresSchedulePreparedDecisionResolver,
    )

    registry = StaticToolRegistry()
    return PreparedDecisionDriver(
        resolve=PostgresSchedulePreparedDecisionResolver(
            app_factory,
            # 🔴 **quota·audit 를 빼면 R3 는 영구 거부된다** (실측 2026-08-24). 게이트웨이가
            #    "durable quota enforcer unavailable" 로 fail-close 하는데, 그 거부는 정책이
            #    막은 것과 모양이 같아 바깥에서는 그냥 *"검토함이 비어 있다"* 로 보인다.
            #    단위 테스트는 게이트웨이를 통째로 대역으로 바꾸므로 이 자리를 못 본다 —
            #    실 PG 통합 테스트가 유일한 증인이다([[hard-fail-default-needs-a-supplier]]).
            tool_policy=StaticToolPolicyGateway(
                registry=registry,
                quota=PostgresToolQuotaEnforcer(app_factory),
                audit_sink=RepositoryToolAuditSink(PostgresStateRepository(app_factory)),
                receipt_key=_tool_receipt_key(),
            ),
            registry=registry,
        ),
        stage_approval=PostgresApprovalStager(app_factory),
    )


def build_automation_scheduler(
    *,
    app_factory: Callable[[], Any] | None = None,
    admin_factory: Callable[[], Any] | None = None,
    mcp_runtime: Any | None = None,
) -> Any | None:
    """자동화 스케줄러 조립 — **tick 밖** 실행 경로 (PLAN_60 P2.7 · 진단 A4).

    ## 🔴 자율 자동화가 한 번도 돌지 않았다

    `build_automation_event_worker` 는 실물이 있는데 **부르는 곳이 시연 시드뿐**이었다.
    그리고 그 워커는 편의가 아니라 **인가 경계**다 — 제품 경로가 만든 run 은
    `actor_id=점주` 라 그 승인 요청이 검토함에서 **제외**된다(자기가 낸 요청을 자기가
    승인할 수 없다). 자율 run 은 **서비스 주체**가 소유해야 하고 이 경로가 그것이다.

    ## 🔴 `cron_expr` 를 읽는 코드가 처음 생긴다

    등록부는 그 필드를 *"비어 있지 않다"* 만 검사한다 — `"매일 아침"` 도 저장된다. 읽는
    쪽이 없어서 무해했는데, 지금 그것이 바뀐다([[readers-without-a-writer]] 의 반대편).
    파싱 실패는 **건너뛰기가 아니라 오류**로 세어 종료 코드에 도달시킨다.

    ## ⚠️ DSN 이 없으면 `None` — 그러나 prod 에서는 조립 실패다

    `build_dossier_worker` 와 같은 규칙이다.
    """
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.runtime.automation_scheduler import (
        AutomationScheduler,
        ScheduledAutomation,
    )

    prod = _is_prod()
    worker = build_automation_event_worker(mcp_runtime=mcp_runtime)
    if worker is None:
        if prod:
            raise RuntimeError(
                "APP_ENV=prod requires an automation event worker "
                "(DSN · RUNTIME_CANARY_SALT_VERSION · artifact manifest)"
            )
        return None
    if app_factory is None:
        app_dsn = state_db_dsn()
        if not app_dsn:
            return None
        app_factory = _conn_factory(app_dsn)
    if admin_factory is None:
        admin_dsn = os.environ.get("STOREOS_SERVICE_DSN", "").strip() or state_db_dsn()
        if not admin_dsn:
            if prod:
                raise RuntimeError("APP_ENV=prod requires a service DSN to enumerate tenants")
            return None
        admin_factory = _conn_factory(admin_dsn)

    factory = app_factory

    def _schedules(tenant_id: str, scope: Any) -> tuple[ScheduledAutomation, ...]:
        # 🔒 `apply` 를 **질의 앞**에 둔다 — 뒤에 두면 첫 질의가 스코프 없이 지나간다.
        #    그리고 RLS 가 걸러도 예외가 아니라 **조용한 0행**이라 눈치챌 수 없다.
        with factory() as conn:
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, cron_expr, store_id FROM automation_registry "
                    "WHERE tenant_id=%s AND trigger_kind='schedule' AND enabled "
                    "ORDER BY created_at",
                    (tenant_id,),
                )
                rows = cur.fetchall()
        return tuple(
            ScheduledAutomation(
                automation_id=str(row[0]),
                cron_expr=str(row[1] or ""),
                store_id=str(row[2]) if row[2] is not None else None,
            )
            for row in rows
        )

    return AutomationScheduler(
        tenant_ids=lambda: _list_tenant_ids(cast(Any, admin_factory)),
        scope_for=GucTenantScope,
        schedules_for=_schedules,
        handle=worker.handle,
        # 🔒 **서울 시각**으로 잰다. 배포 Scheduler 도 `--time-zone "Asia/Seoul"` 이고
        #    제품의 하루도 서울이다 — UTC 로 재면 KST 00~09시에만 하루가 밀려
        #    **낮에 확인하면 영원히 정상**으로 보인다([[timezone-boundary-defects]]).
        now=lambda: datetime.now(KST).replace(tzinfo=None),
    )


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
        app_dsn = state_db_dsn()
        if not app_dsn:
            return None
        app_factory = _conn_factory(app_dsn)
    if admin_factory is None:
        admin_dsn = os.environ.get("STOREOS_SERVICE_DSN", "").strip()
        if not admin_dsn:
            # 🔴 여기서 `state_db_dsn()` 으로 떨어지지 않는다. 앱 DSN 은 서비스 주체를 만들
            #    권한이 **없으므로**, 폴백하면 `InsufficientPrivilege` 가 테넌트 격리에
            #    먹혀 조용한 errors 한 줄이 된다 — 원인이 *"DSN 미설정"* 이라는 것을
            #    되짚을 수 없다([[hard-fail-default-needs-a-supplier]]).
            if _is_prod():
                raise RuntimeError(
                    "APP_ENV=prod requires STOREOS_SERVICE_DSN to provision service principals"
                )
            return None
        admin_factory = _conn_factory(admin_dsn)
    return AutomationProvisioner(
        tenant_ids=lambda: _list_tenant_ids(cast(Any, admin_factory)),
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
    from src.infrastructure.agents.persistence.observation_refresh import refresh_observations
    from src.infrastructure.agents.persistence.observation_worker import ObservationWorker
    from src.infrastructure.agents.store_seam import PostgresTenantStore
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    prod = _is_prod()
    if app_factory is None:
        app_dsn = state_db_dsn()
        if not app_dsn:
            if prod:
                raise RuntimeError("APP_ENV=prod requires DATABASE_URL for observation projection")
            return None
        app_factory = _conn_factory(app_dsn)
    if admin_factory is None:
        admin_dsn = os.environ.get("STOREOS_SERVICE_DSN", "").strip() or state_db_dsn()
        if not admin_dsn:
            if prod:
                raise RuntimeError("APP_ENV=prod requires a service DSN to enumerate tenants")
            return None
        admin_factory = _conn_factory(admin_dsn)

    factory = app_factory

    return ObservationWorker(
        tenant_ids=lambda: _list_tenant_ids(cast(Any, admin_factory)),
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
    from src.infrastructure.persistence.observation_series import PostgresObservationSeries
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.runtime.standard_observations import StandardObservationWorker

    prod = _is_prod()
    if app_factory is None:
        app_dsn = state_db_dsn()
        if not app_dsn:
            if prod:
                raise RuntimeError("APP_ENV=prod requires DATABASE_URL for standard observations")
            return None
        app_factory = _conn_factory(app_dsn)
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
        admin_factory = _conn_factory(admin_dsn)

    return StandardObservationWorker(
        tenant_ids=lambda: _list_tenant_ids(cast(Any, admin_factory)),
        app_factory=cast(Any, app_factory),
        series=PostgresObservationSeries(cast(Any, admin_factory)),
        writer=PostgresStandardsWriter(cast(Any, admin_factory)),
        scope_for=GucTenantScope,
    )


def build_agent_kernel_tools(
    app_factory: Callable[[], Any],
    *,
    mcp_runtime: Any = None,
    sandbox_runtime: Any = None,
) -> Callable[[Any, Any], tuple[Any, Any]]:
    """run 마다 커널 도구와 그 인가 미들웨어를 만든다 (PLAN_60 P2.5 · 진단 A5/A6).

    🔴 **이 자리가 비어 있는 동안 `ToolExecutionRegistry` 가 실행할 줄 아는 도구를
    에이전트가 볼 수 없었다.** 카탈로그는 capability 마다 선언하는데 모델의 목록에는
    `retrieve_*` 5종 + `emit_signal` 뿐이었다 — 진단 A5 의 *"선언된 도구가 자리를 못 찾음"*.

    🔒 **광고는 테넌트 허용목록까지 좁힌다.** `policy.allowed_tools` 에 없는 도구는 어차피
    게이트웨이가 거절하므로, 그것을 모델에게 **보여 주지 않는다**. 보여 주면 모델이 계속
    고르고 계속 거절당한다 — `sandbox_execute` 부재에서 배운 것과 같은 두 겹이다
    (① 없으면 광고하지 않는다 ② 그래도 불리면 명시 거절한다).

    🔴 **quota·audit 를 빼면 R3 는 영구 거부된다** — 게이트웨이가 *"durable quota enforcer
    unavailable"* 로 fail-close 하고, 그 거부는 정책이 막은 것과 모양이 같다(실측
    2026-08-24, `_build_prepared_decision_driver` 와 같은 이유).

    ⚠️ **MCP·샌드박스는 런타임이 있을 때만 붙는다**(A6). `supported_tools` 가 이미 그
    판정을 하므로 목록을 두 벌로 만들지 않는다 — 여기서 손으로 더하면 런타임이 없을 때
    모델이 없는 도구를 계속 고른다.
    """
    from src.infrastructure.agents.middleware.kernel_tools import build_kernel_tool_middleware
    from src.infrastructure.agents.tools.kernel import build_kernel_tools
    from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry

    # 🔴 **`StaticToolRegistry()` 를 그냥 쓰면 MCP 도구가 전부 거절된다.** 게이트웨이는
    #    registry 로 스펙을 찾고, 못 찾으면 *"has no registered category/spec"* 로 DENY
    #    한다 — 즉 A6 으로 도구를 보여 주고서 부르면 막는 상태가 된다. run freeze 와
    #    활성 실행이 쓰는 **정본 registry** 를 그대로 쓴다.
    tool_registry = build_runtime_tool_registry(mcp_runtime)
    # 🔒 게이트웨이와 resolver 가 **같은 registry** 를 본다. 갈리면 스펙 불일치가 인자
    #    검증에서야 드러난다(`_build_prepared_decision_driver` 의 같은 주석 참조).
    gateway = StaticToolPolicyGateway(
        registry=tool_registry,
        quota=PostgresToolQuotaEnforcer(app_factory),
        audit_sink=RepositoryToolAuditSink(PostgresStateRepository(app_factory)),
        receipt_key=_tool_receipt_key(),
    )

    mcp_executor = None
    if mcp_runtime is not None:
        from src.infrastructure.mcp import MCPToolExecutor

        mcp_executor = MCPToolExecutor(mcp_runtime)
    sandbox_executor = (
        build_sandbox_tool_executor_from_env(sandbox_runtime, gateway)
        if sandbox_runtime is not None
        else None
    )

    def _for(ctx: Any, scope: Any) -> tuple[Any, Any]:
        execution = ToolExecutionRegistry(
            PostgresStateRepository(app_factory),
            # 🔒 `build_knowledge_retrieval` 은 여태 **호출자가 0건**이었다 — 검색측
            #    injection 게이트를 단일 경로로 강제하려고 만든 use case 인데 아무도
            #    쓰지 않아, `okf_search` 가 붙는 순간 그 게이트가 함께 켜진다.
            okf_factory=lambda run_ctx: cast(
                Any,
                build_knowledge_retrieval(run_context=run_ctx, state_conn_factory=app_factory),
            ),
            sandbox_executor=sandbox_executor,
            mcp_executor=mcp_executor,
        )
        allowed = getattr(getattr(ctx, "policy", None), "allowed_tools", {}) or {}
        capability = str(getattr(ctx, "capability", "") or "")
        # 🔴 **capability 도 함께 좁힌다.** 31개 스펙 중 8개가 capability 로 묶여 있고
        #    그중 5개가 로컬 6종이다(`propose_schedule`→peo01, `review_labor_calculation`
        #    →lab01 …). 안 좁히면 mon03 run 이 peo01 도구를 보고 부르고 **거절당한다** —
        #    모델은 왜 거절인지 모른 채 계속 고른다.
        # 🔒 판정을 다시 쓰지 않고 **게이트웨이가 쓰는 그 함수**로 묻는다. 복제하면 둘이
        #    갈릴 때 광고와 인가가 어긋나고, 그 어긋남이 곧 위 증상이다.
        resolved = {
            name: tool_registry.resolve(name, capability) for name in execution.supported_tools
        }
        specs = tuple(
            spec for name, spec in resolved.items() if name in allowed and spec is not None
        )
        if not specs:
            # 허용된 커널 도구가 하나도 없으면 **미들웨어도 주지 않는다** — 컨테이너가
            # 짝을 검사하므로 한쪽만 주면 조립이 죽는다.
            return (), None
        middleware = build_kernel_tool_middleware(
            ctx=ctx,
            scope=scope,
            registry=execution,
            gateway=gateway,
            # 🔒 미들웨어도 **같은 capability 로** 스펙을 푼다. 여기서 빈 문자열을 주면
            #    광고는 좁혀 놓고 봉투는 넓은 스펙으로 조립돼 둘이 갈린다.
            resolve_spec=lambda name: tool_registry.resolve(name, capability),
        )
        return build_kernel_tools(specs), middleware

    return _for


def build_work_engine_supplier(
    app_factory: Callable[[], Any],
    *,
    gateway: Any,
    tracer: Any,
    mcp_runtime: Any = None,
    service_factory: Callable[[], Any] | None = None,
) -> Callable[[Any, Any, Any], tuple[Any, Any]]:
    """`WorkflowBinding` 이 있는 run 에 **업무 엔진과 그 컨텍스트**를 공급한다 (PLAN_61 P9.4).

    공급자 다섯이 여기서 만난다: 센서(관측) · 계산 도구(산술) · 판정자(모델) · outbox(집행)
    · 집행 결속(등록된 도구). 🔒 `build_product_work_engine` 이 그 결속을 **등록부와
    대조한 뒤에만** 조립한다 — 등록 안 된 도구는 실패하지 않고 *"아무것도 안 한다"*.

    ## 🔴 여기서 채우지 못하는 두 칸이 있다 — 조용히 메우지 않았다

    - `violated` — 게이트 조건(`Gate.condition`)은 **자유 문장**이고 평가기가 없다.
      `()` 를 주면 *"위반 없음"* 이 되므로 경고조차 안 뜬다.
    - `approval_ref` — 이미 있는 승인 행은 **읽는다**(아래). 없을 때 만드는 생산자는
      없다 — `act` 가 요구하는 `ENQUEUE_OUTBOX_AFTER_APPROVAL` 은 M2 단정 뒤에야 나온다.

    둘 다 `test/harness/test_work_engine_context_gaps.py` 가 **센서로 등재**한다.
    산문으로만 적으면 다음 사람이 그것을 현재 상태로 읽는다([[register-gaps-as-sensors]]).
    """
    from src.domain.value_objects.enums import AutonomyLevel
    from src.infrastructure.agents.standard_judge import build_standard_judge_model
    from src.infrastructure.agents.work_engine import ActionBinding
    from src.infrastructure.agents.work_engine_cutover import build_product_work_engine
    from src.infrastructure.agents.work_engine_judges import standard_check_judge
    from src.infrastructure.kernel.capability_sensors import CapabilitySensorRegistry
    from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
    from src.infrastructure.observability.tracing_gateway import TracingModelGateway
    from src.infrastructure.outbox.worker import OutboxService
    from src.infrastructure.persistence.grounding_repository import PostgresGroundingRepository
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

    registry = build_runtime_tool_registry(mcp_runtime)
    repository = PostgresStateRepository(app_factory)
    policy_gateway = StaticToolPolicyGateway(
        registry=registry,
        quota=PostgresToolQuotaEnforcer(app_factory),
        audit_sink=RepositoryToolAuditSink(repository),
        receipt_key=_tool_receipt_key(),
    )
    sensors = CapabilitySensorRegistry(
        repository,
        tool_policy=policy_gateway,
        tool_registry=registry,
        policy_provider=build_runtime_policy_provider(app_factory, registry=registry),
    )
    outbox = OutboxService(app_factory)
    approvals = PostgresRunApprovalRef(app_factory)

    def supply(ctx: Any, scope: Any, checkpointer: Any) -> tuple[Any, Any]:
        binding = ctx.workflow
        # 🔴 **이 둘은 service-role 로 읽는다** (실측 2026-09-01, 두 번 틀린 뒤).
        #
        #    ① 처음엔 `app_factory` 를 그대로 줬다 → GUC 없는 연결이라 RLS 가 0행.
        #    ② 그래서 범위를 걸어 봤다 → **여전히 0행**. `operation_templates_read` 는
        #       `app.f02_has_store_role(store_id, …)` 를 요구하는데 tick 은 매장 구성원이
        #       아니라 **서비스 계정**이다. 걸 수 있는 actor 가 애초에 없다.
        #
        # ⇒ `PostgresGroundingRepository` 가 자기 머리말에 적어 둔 그대로다: *"service-role
        #    로 읽는다 … 질의가 직접 `tenant_id` 를 걸러야 한다."* 두 어댑터 다 그렇게 돼 있다.
        # 🔒 그 0행이 위험한 이유: *"선언이 없다"* 와 **글자 하나 다르지 않다**
        #    ([[service-role-fixture-skips-rls]]).
        reader = _service_conn_factory(service_factory)
        work_plans = PostgresWorkPlanRepository(reader)
        groundings = PostgresGroundingRepository(reader)
        plan = work_plans.find_pinned(
            tenant_id=str(scope.tenant_id), declaration_ref=binding.declaration_ref
        )
        if plan is None:
            # 🔴 핀이 가리키는 선언이 없다. `None` 을 흘리면 `_plan` 노드가 `AttributeError`
            #    로 죽고 증상이 *"엔진이 깨졌다"* 로 보인다 — 실제 원인은 **선언이 지워졌다**.
            raise InvalidValue(
                f"결속이 가리키는 선언을 찾을 수 없다: {binding.declaration_ref} — "
                "핀이 가리키는 버전이 없으면 판정하지 않는다"
            )
        sensor = sensors.resolve(ctx.capability)
        if sensor is None:
            raise InvalidValue(f"capability {ctx.capability!r} 에 센서가 없다")
        # 🔴 **모델 경계 관측은 run 스코프로 감싼다** (PLAN_51 Phase 5a). 게이트웨이는 조립
        #    시 한 번 만들어지지만 `ctx` 는 run 마다 다르므로, 여기서 씌워야 어느 run 의
        #    span 인지 말할 수 있다. 도너 갈래가 같은 이유로 같은 것을 한다 — 안 씌우면
        #    엔진의 판정 호출이 **통째로 관측 밖**이다.
        traced = TracingModelGateway(
            inner=gateway, tracer=tracer, context_for=lambda _request, _ctx=ctx: _ctx
        )
        engine = build_product_work_engine(
            model_gateway=traced,
            policy=policy_gateway,
            sensors={ctx.capability: sensor},
            compute_tools={"observation": observed_row_count},
            judges={
                ctx.capability: standard_check_judge(
                    binding=binding,
                    tenant_id=str(scope.tenant_id),
                    autonomy_level=_autonomy_for(ctx, default=AutonomyLevel.L3),
                    groundings=groundings,
                    # 🔒 게이트웨이는 **job 에서** 온다 — 엔진이 그것을 판정에만 싣는다.
                    model_for=lambda job: build_standard_judge_model(
                        ctx=ctx, gateway=job.model_gateway, budget=ctx.control.token_budget
                    ),
                )
            },
            outbox=outbox,
            checkpointer=checkpointer,
            action=ActionBinding(
                tool_name=WORK_ENGINE_ACTION_TOOL,
                category="notify",
                action_risk_tier=ActionRiskTier.R2,
                args_schema_ref="schema:notify_in_app",
                target="owner",
            ),
        )
        context = {
            "plan": plan,
            "identity": ctx.identity,
            "policy": ctx.policy,
            "scope": scope,
            "capability": ctx.capability,
            "at": datetime.now(UTC),
            # ⚠️ `P1`(주기)에서는 언제나 `None` 인 선택 필드다 — 계획서 §3 의 대가.
            "target_date": None,
            # 🔴 위 docstring 참조 — 평가기가 없다. 센서로 등재돼 있다.
            "violated": (),
            "confirmed_items": groundings.confirmed_items(
                declaration_ref=binding.declaration_ref, tenant_id=str(scope.tenant_id)
            ),
            "approval_ref": approvals.approved_ref_for(ctx.identity.run_id, scope),
        }
        return engine, context

    return supply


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
    return _conn_factory(dsn)


WORK_ENGINE_ACTION_TOOL = "notify_in_app"
"""엔진의 `act` 가 집행하는 도구. 🔒 등록부(`TOOL_SPECS`)에 있는 이름이어야 한다 —
없으면 정책이 언제나 DENY 하고 엔진은 *"집행이 없었다"* 로 조용히 지나간다."""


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


def _build_default_agent_driver(
    app_factory: Callable[[], Any],
    *,
    tracer: Any,
    mcp_runtime: Any = None,
    sandbox_runtime: Any = None,
) -> Any:
    """도너 에이전트를 `/tick` 기본 driver로 조립한다 (PLAN_45 Phase 3.3).

    조립 실패는 삼키지 않고 `None`으로 떨어뜨린다 — 그러면 호출 지점이
    `_unconfigured_agent_driver`로 fail-closed 하며 이유를 로그에 남긴다. 여기서 예외를
    올리면 에이전트와 무관한 `/tick` 책무(스위퍼·outbox·canary)까지 함께 죽는다.
    """
    from src.application.run_context import RunContextResolver
    from src.infrastructure.agents.instructions import executes, instruction_for
    from src.infrastructure.agents.store_seam import PostgresTenantStore
    from src.infrastructure.kernel.approval_reader import PostgresApprovalDecisionReader
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

    checkpoint_dsn = state_db_dsn()
    if not checkpoint_dsn:
        _log.warning("agent driver unavailable: no state DSN for a durable checkpointer")
        return None
    try:
        gateway = build_model_gateway()
    except Exception as exc:  # noqa: BLE001 — 게이트웨이 부재가 tick 전체를 죽이지 않는다
        _log.warning("agent driver unavailable: model gateway (%s)", type(exc).__name__)
        return None
    return build_agent_tick_driver(
        resolve_context=RunContextResolver(run_store=PostgresRunStateStore(app_factory)).resolve,
        approvals=PostgresApprovalDecisionReader(app_factory),
        gateway=gateway,
        instruction_for=instruction_for,
        prepared_decision_for=build_prepared_decision_driver(app_factory),
        checkpointer_for=lambda tenant_id: build_graph_checkpointer(
            checkpoint_dsn, tenant_id=tenant_id
        ),
        # 관측·원장·프로필·감사·검색캐시가 여기 담긴다. 격리는 RLS가 한다(0072).
        store_for=lambda scope: PostgresTenantStore(app_factory, scope=scope),
        # 인앱은 notification_deliveries로, 그 밖의 채널은 outbox로 (PLAN_46 Phase 2).
        notifier_for=lambda ctx, scope: build_agent_notifier(
            ctx=ctx, scope=scope, app_factory=app_factory
        ),
        # 🔴 **A5/A6** — 커널 도구를 모델의 목록에 올린다. 여태 `retrieve_*` 5종 +
        #    `emit_signal` 뿐이라 `ToolExecutionRegistry` 가 실행할 줄 아는 6종이
        #    **자리를 못 찾고 있었다**(PLAN_60 P2.5). MCP·샌드박스는 런타임이 있을 때만.
        kernel_tools_for=build_agent_kernel_tools(
            app_factory, mcp_runtime=mcp_runtime, sandbox_runtime=sandbox_runtime
        ),
        # 근거 대조는 review 슬롯으로 간다 — 판정 모델이 자기 판정을 검토하지 않는다.
        grounding_for=lambda ctx: build_agent_grounding(ctx=ctx, gateway=gateway),
        # 집행은 승인 경계 뒤에서만. 어느 capability 가 집행하는지는 매핑이 말한다
        # (PLAN_54 C3 Phase 3·4) — 지금 그 매핑은 비어 있고, 그 사실이 센서로 등재돼 있다.
        executes=executes,
        executor_for=build_run_executor(app_factory),
        # 조사 착수는 tick 안의 결정론 코드 경로다 — 모델에게 "지금 조사할까"를 묻지 않는다.
        research_for=build_dossier_research(app_factory),
        # 관측: 에이전트 run이 trajectory에 남아야 트레이스 싱크(Langfuse)에서 보이고
        # `validate_terminal` 커버리지가 성립한다 (PLAN_45 C2).
        # 🔒 **호출자가 넘긴 트레이서를 쓴다**(PLAN_51 Phase 2 · G6). 여기서 새로 만들면
        #    `build_trace_exporter()`가 env를 다시 읽어 **두 번째 TracerProvider**가 생기고,
        #    ① `create_app(trace_exporter=…)` 주입이 이 경로를 검증하지 못하며
        #    ② SIGTERM drain이 `app.state.trace_exporter` 하나만 flush하므로 두 번째 버퍼가
        #       비워지지 않아 scale-to-zero에서 span이 유실된다. 기본값을 두지 않는 이유는
        #    잊었을 때 조용히 두 번째 provider가 생기는 것보다 조립 실패가 낫기 때문이다.
        tracer=tracer,
        # 수집 멈춤을 관측 결과에 실어 보낸다 — 빈 공고 목록이 "없다"와 "못 봤다"
        # 중 무엇인지 에이전트가 알 수 있어야 한다 (PLAN_46 Phase 6.2c).
        # app role 팩토리로 충분하다: 헬스는 읽기만 한다(쓰기는 service-role 전용, 0073).
        stale_sources_for=lambda: run_source_health_check(conn_factory=app_factory),
        # analyst(판정)·searcher(외부 탐색). searcher는 Tavily 키가 있을 때만 붙는다.
        subagents_for=build_agent_subagents,
        # 🔴 **결속이 있는 run 은 여기로 간다** (PLAN_61 Phase 9.5). 없으면 위 도너 경로
        #    그대로다 — 전환이 `exe01`·`mon03` 을 건드리지 않는 것이 이 배치의 전부다.
        work_engine_for=build_work_engine_supplier(
            app_factory, gateway=gateway, tracer=tracer, mcp_runtime=mcp_runtime
        ),
    )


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


_SEARCH_MAX_CALLS = 100
"""한 실행이 낼 수 있는 외부 검색 호출 수. 상한에 닿으면 미확인이 돌아온다."""

_SEARCH_MAX_TOKENS = 1_000_000
"""검색 결과가 컨텍스트를 먹는 상한. subagent 격리와 함께 비용 폭발을 막는다."""


def build_search_axis(*, ctx: Any, scope: Any, container: Any, searcher: Any, tracer: Any) -> Any:
    """외부 검색 툴 1개를 정책 경계 뒤에 조립한다 (PLAN_46 Phase 6.1).

    `searcher`(`SearchPort`)는 실 Tavily 어댑터다. 그것을 **직접** 에이전트에 주지 않는다 —
    네이티브 툴 이름이 `tavily_search`라 `web_search`로 매칭하는 미들웨어 3종을 통째로
    우회한다. 그래서 `SearchPort` → 정책 경계 → `web_search` 툴 순으로 감싼다.

    반환은 `(tool, middleware)`다. 미들웨어 값(민감 용어·상한)은 조립의 몫이므로 여기서 정한다.
    """
    from src.domain.interfaces.ports import ToolResult
    from src.infrastructure.agents.middleware.query_masking import QueryMaskingMiddleware
    from src.infrastructure.agents.middleware.search_budget import SearchBudgetMiddleware
    from src.infrastructure.agents.middleware.source_tier import SourceTierMiddleware
    from src.infrastructure.agents.search_seam import PolicyBoundSearch, ServerOwnedSearchCall
    from src.infrastructure.agents.tools.search import build_web_search_tool
    from src.infrastructure.kernel.policy_hook import (
        PolicyBoundExecutor,
        StaticToolPolicyGateway,
    )
    from src.infrastructure.observability.tracing_tools import TracingToolExecutor

    gateway = StaticToolPolicyGateway(receipt_key=_tool_receipt_key())

    def handler(arguments: Any) -> Any:
        """frozen 인자로 실제 검색을 수행한다. 결과는 **sanitized projection**으로만 나간다."""
        hits = searcher.search(arguments["query"], max_results=arguments["max_results"])
        # tool_call_id는 접합부가 결속한다(`PolicyBoundSearch.search`의 bound).
        return ToolResult(
            tool_call_id="",
            success=True,
            trusted_projection={
                "results": [{"url": h.url, "title": h.title, "content": h.content} for h in hits]
            },
        )

    # 🔑 도구 경계 관측(PLAN_51 Phase 5b). 거부는 `guardrail.block` 만, 실행 실패는
    #    `tool.call`+`guardrail.block` 을 낸다 — 그 구분이 커버리지 판정(Phase 6)의 입력이다.
    #    발화는 `record_guarded` 만 쓰므로 관측 실패가 도구 실행을 죽이지 않는다.
    traced_run = TracingToolExecutor(
        inner=PolicyBoundExecutor(gateway=gateway),
        tracer=tracer,
        context_for=lambda _call, _ctx=ctx: _ctx,
    ).execute

    seam = PolicyBoundSearch(
        ctx=ctx,
        scope=scope,
        run=traced_run,
        build_call=ServerOwnedSearchCall(ctx=ctx),
        handler=handler,
    )

    def sensitive_terms(store_id: Any) -> frozenset[str]:
        """매장 상호·상세주소. 못 읽으면 **빈 집합이 아니라 예외**여야 하는가?

        아니다 — 여기서만은 빈 집합이 옳다. 사업자번호·전화·이메일 패턴은 매장별 용어
        없이 `query_reveals_identity`와 `PolicyBoundSearch._safe_query`가 무조건 막는다.
        프로필이 없는 신규 매장에서 검색을 통째로 막으면 기능이 죽는다.
        """
        try:
            profile = container.profiles.get(store_id)
        except Exception:
            return frozenset()
        return frozenset(
            value.strip()
            for key, value in profile.attributes.items()
            if key in {"name", "store_name", "address", "detail_address"} and value.strip()
        )

    return build_web_search_tool(seam), [
        QueryMaskingMiddleware(sensitive_terms=sensitive_terms),
        SearchBudgetMiddleware(max_calls=_SEARCH_MAX_CALLS, max_tokens=_SEARCH_MAX_TOKENS),
        SourceTierMiddleware(),
    ]


def build_agent_subagents(
    *, ctx: Any, scope: Any, container: Any, model: Any, tracer: Any
) -> list[Any]:
    """patrol에 붙일 subagent 목록 (PLAN_46 Phase 6.1).

    - `analyst`: 판정 후보 생성. 조회 툴만 준다 — 명시하지 않으면 상속 툴이 전부 딸려가
      판정하다가 집행하는 일이 생긴다.
    - `searcher`: 외부 탐색. **Tavily 키가 있을 때만** 만든다.

    키가 없으면 searcher를 만들지 않는다. 이것은 조용한 낙하가 아니라 **설정된 상태**다 —
    `Settings.use_tavily`가 키 유무로 결정하고, 키 없이 searcher를 만들면 검색 툴이
    "있는데 항상 실패하는" 상태가 되어 모델이 재시도로 예산을 태운다.
    ⚠️ 다만 검색이 꺼진 채로도 판정은 돌아간다 — `external_notice`가 BEST_EFFORT이고
    수집 멈춤 표시(6.2c)가 빈 결과의 의미를 말해주므로, 없음을 단정하지는 않는다.
    """
    from src.infrastructure.agents.config.settings import Settings
    from src.infrastructure.agents.external.tavily_searcher import TavilySearcher
    from src.infrastructure.agents.subagents.analyst import build_analyst
    from src.infrastructure.agents.subagents.searcher import build_searcher

    settings = Settings()
    subagents: list[Any] = [build_analyst(model=model, tools=list(container.retrieval_tools))]
    if settings.use_tavily:
        assert settings.tavily_api_key is not None  # use_tavily가 키 유무로 결정한다
        tool, middleware = build_search_axis(
            ctx=ctx,
            scope=scope,
            container=container,
            searcher=TavilySearcher(settings.tavily_api_key),
            tracer=tracer,
        )
        subagents.append(build_searcher(model=model, tools=[tool], middleware=middleware))
    return subagents


def _default_agent_graph(
    *, container: Any, model: Any, checkpointer: Any, subagents: Any = None, executor: Any = None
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
    # PLAN_44 Phase 3: soft memory 보존 스위퍼는 에이전트 층과 함께 제거됐다.
    retention_sweeper = memory_sweeper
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
    # `drive is None`은 "주입된 driver가 없다" = **실 production 배선을 여기서 만든다**는
    # 플래그다. 에이전트 driver를 `drive`에 바로 넣으면 아래 배선(dispatcher·스위퍼·prod
    # 게이트)이 통째로 건너뛰어진다 — 그래서 별도 변수에 담고 호출 지점에서만 고른다.
    agent_driver: Any = None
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
        # 트레이서는 위에서 이미 주입 exporter로 만들었다 — 하나만 존재해야 drain이 전부
        # 비운다(PLAN_51 Phase 2). 새로 만들면 버퍼가 둘이 된다.
        agent_driver = _build_default_agent_driver(
            app_factory,
            tracer=runtime_tracer,
            # 🔒 dispatcher 와 **같은 런타임**을 준다. 각자 만들면 MCP 세션이 둘이 되고,
            #    도구 목록이 갈려 모델이 고른 도구를 dispatcher 가 모를 수 있다.
            mcp_runtime=mcp_runtime,
            sandbox_runtime=sandbox_runtime,
        )
    relay: Any = dispatcher or (lambda ref: "ok")
    if canary_reconciler is None:
        canary_reconciler = build_runtime_canary_reconciler(
            app_factory, artifact_resolver=artifacts
        )
    # PLAN_44 Phase 3: MON-03 Deep Agent 런타임은 에이전트 층과 함께 제거됐다.
    # 주입된 것만 사용한다 — 짧은 job 을 tick 예산 안에서 앞당길 여지를 남긴다.
    #
    # 🔴 **prod 요구를 걷었다** (PLAN_60 P1.3, 2026-08-29). 조사는 tick **밖**에서 돈다:
    #    `timeout_seconds` 최대 24h > run lease 최대 1h 라 tick 안에서 끝낼 수 없고,
    #    `dossier_runner.py:5` · `dossier_draft_seam.py:10` 이 독립으로 그렇게 적고 있었다.
    #    요구를 남겨 두면 **아무도 만족시킬 수 없는 조건**이라 prod 조립이 영구 실패한다
    #    (넘겨주는 production 코드가 0건이었다 — 실측 2026-08-28).
    #
    # ⚠️ **완화이지 삭제가 아니다.** 이 자리가 막던 것(*"조사가 아무 데서도 안 돈다"*)은
    #    사라지지 않았고, 그 자리를 `test/unit/deploy/test_dossier_worker_entrypoint.py`
    #    가 대신 지킨다 — 워커 진입점·composition 빌더·배포 Job 등재 셋을 함께 본다.
    #    가드를 지우면서 자리를 비우면 조사가 영원히 안 도는 것이 **아무 신호도 내지
    #    않는다**(`[[register-gaps-as-sensors]]`).
    deep_runtime = deep_agent_runtime
    if golden_eval_limit is None:
        golden_limit = _bounded_int_env("GOLDEN_EVAL_JOBS_PER_TENANT", 1, minimum=1, maximum=10)
    elif type(golden_eval_limit) is not int or not 1 <= golden_eval_limit <= 10:
        raise ValueError("golden_eval_limit must be an integer between one and ten")
    else:
        golden_limit = golden_eval_limit
    if golden_eval_global_limit is None:
        golden_global_limit = _bounded_int_env(
            "GOLDEN_EVAL_JOBS_PER_TICK", 1, minimum=1, maximum=50
        )
    elif type(golden_eval_global_limit) is not int or not 1 <= golden_eval_global_limit <= 50:
        raise ValueError("golden_eval_global_limit must be an integer between one and fifty")
    else:
        golden_global_limit = golden_eval_global_limit
    if golden_eval_drain_seconds is None:
        golden_drain_seconds = _bounded_int_env(
            "GOLDEN_EVAL_DRAIN_BUDGET_SECONDS", 300, minimum=30, maximum=1800
        )
    elif type(golden_eval_drain_seconds) is not int or not 30 <= golden_eval_drain_seconds <= 1800:
        raise ValueError("golden_eval_drain_seconds must be between 30 and 1800")
    else:
        golden_drain_seconds = golden_eval_drain_seconds
    golden_max_cases = _bounded_int_env("GOLDEN_EVAL_MAX_CASES", 5, minimum=1, maximum=100)
    golden_configured = artifacts is not None and (
        drive is None or golden_eval_runtime_factory is not None
    )
    if prod and drive is None and not golden_configured:
        raise RuntimeError("production /tick requires the golden evaluation runtime")
    if deep_agent_limit is None:
        deep_limit = _bounded_int_env("DEEP_AGENT_JOBS_PER_TENANT", 1, minimum=1, maximum=10)
    elif type(deep_agent_limit) is not int or not 1 <= deep_agent_limit <= 10:
        raise ValueError("deep_agent_limit must be an integer between one and ten")
    else:
        deep_limit = deep_agent_limit
    if deep_agent_global_limit is None:
        deep_global_limit = _bounded_int_env("DEEP_AGENT_JOBS_PER_TICK", 1, minimum=1, maximum=50)
    elif type(deep_agent_global_limit) is not int or not 1 <= deep_agent_global_limit <= 50:
        raise ValueError("deep_agent_global_limit must be an integer between one and fifty")
    else:
        deep_global_limit = deep_agent_global_limit
    if deep_agent_drain_seconds is None:
        deep_drain_seconds = _bounded_int_env(
            "DEEP_AGENT_DRAIN_BUDGET_SECONDS", 300, minimum=30, maximum=3600
        )
    elif type(deep_agent_drain_seconds) is not int or not 30 <= deep_agent_drain_seconds <= 3600:
        raise ValueError("deep_agent_drain_seconds must be between 30 and 3600")
    else:
        deep_drain_seconds = deep_agent_drain_seconds
    deep_job_timeout = _bounded_int_env(
        "DEEP_AGENT_JOB_TIMEOUT_SECONDS", 240, minimum=30, maximum=240
    )
    deep_model_timeout = _bounded_int_env(
        "DEEP_AGENT_MODEL_TIMEOUT_SECONDS", 60, minimum=10, maximum=120
    )
    deep_model_retries = _bounded_int_env("DEEP_AGENT_MODEL_MAX_RETRIES", 0, minimum=0, maximum=1)
    deep_lease_seconds = _bounded_int_env("DEEP_AGENT_LEASE_SECONDS", 120, minimum=30, maximum=240)
    tick_request_timeout = outer_timing.tick_timeout_seconds
    provider_window = deep_model_timeout * (deep_model_retries + 1) + 2
    safety_margin = outer_timing.safety_margin_seconds
    if (
        golden_configured
        and golden_drain_seconds + provider_window + safety_margin > tick_request_timeout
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
    # PLAN_44가 capability driver를 제거하면서 `driver is None`의 의미가 뒤집혔다 —
    # "여기서 실 driver를 만든다"에서 "driver가 없다"로. 라벨이 따라오지 않아 `/tick`이
    # driver 하나 없이 `capability`를 보고하고 있었다(실측 2026-08-14). 없는 것을 있다고
    # 말하는 신호는 관측이 아니라 오정보다.
    if driver is not None:
        driver_kind = "injected"
    elif agent_driver is not None:
        driver_kind = "agent"
    else:
        driver_kind = "unconfigured"
    model_configured = deepseek_api_key() is not None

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
        # 공정성 회전 정책은 tick_policy가 소유한다(진단 #22) — PG lease가 겹침을 중재한다.
        tenant_ids = rotate_tenants_for_fairness(
            _list_tenant_ids(admin_factory), now_epoch_seconds=time.time()
        )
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
        sweeps = MaintenanceSweepTotals()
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
            nonlocal outer_deadline_exhausted
            nonlocal incident_signals_scanned, incidents_created
            nonlocal incident_signals_deduplicated, incident_signal_observations
            # 유지보수 스윕 3종의 조율은 tick_maintenance가 소유한다(진단 #22).
            run_maintenance_sweeps(
                tid,
                hitl_expiry=hitl_expiry,
                checkpoint_retention=checkpoint_retention,
                retention_sweeper=retention_sweeper,
                totals=sweeps,
                error_sink=errors,
            )
            # 미배선은 버그가 아니라 상태다 — `None`을 그대로 넘기면 claim된 run이
            # `TypeError: 'NoneType' object is not callable`로 넘어져 원인을 감춘다.
            tenant_driver = drive or agent_driver or _unconfigured_agent_driver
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
                outer_deadline_exhausted = outer_deadline_exhausted or report.deadline_exhausted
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
                    golden_eval_drain_deadline = golden_drain_deadline(
                        now_monotonic=time.monotonic(),
                        drain_seconds=golden_drain_seconds,
                        hard_deadline_monotonic=tick_hard_deadline,
                        safety_margin_seconds=safety_margin,
                    )
                for index in range(min(golden_limit, max(0, remaining))):
                    assert golden_eval_drain_deadline is not None
                    if golden_budget_exhausted(
                        now_monotonic=time.monotonic(),
                        provider_window_seconds=provider_window,
                        safety_margin_seconds=safety_margin,
                        drain_deadline_monotonic=golden_eval_drain_deadline,
                    ):
                        break
                    golden_runtime = None
                    shadow_checkpointer = None
                    golden_eval_attempts += 1
                    try:
                        if golden_eval_runtime_factory is not None:
                            golden_runtime = golden_eval_runtime_factory(tid)
                        else:
                            # PLAN_44 Phase 3: 테넌트 그래프 런타임이 제거돼 자체 조립이
                            # 불가하다. PLAN_45 배선 전까지 주입된 factory만 지원한다.
                            raise RuntimeError(
                                "golden runtime requires an injected runtime factory"
                            )
                        child_worker = golden_child_worker_id(worker_id, attempt=index + 1)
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
                        time.monotonic() + deep_job_timeout + provider_window + safety_margin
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
            "soft_memory_expired": sweeps.soft_memory_expired,
            "soft_memory_errors": sweeps.soft_memory_errors,
            "checkpoint_retention_configured": checkpoint_retention is not None,
            "checkpoint_threads_pruned": sweeps.checkpoint_threads_pruned,
            "checkpoint_retention_errors": sweeps.checkpoint_retention_errors,
            "checkpoint_retention_backlog_tenants": sweeps.checkpoint_retention_backlog_tenants,
            "hitl_expiry_configured": hitl_expiry is not None,
            "hitl_approvals_timed_out": sweeps.hitl_approvals_timed_out,
            "hitl_expiry_invalid_policy_runs": sweeps.hitl_expiry_invalid_policy_runs,
            "hitl_expiry_errors": sweeps.hitl_expiry_errors,
            "hitl_expiry_backlog_tenants": sweeps.hitl_expiry_backlog_tenants,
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
    deepseek_timeout_s: int | None = None,
    deepseek_max_retries: int | None = None,
    budget_ledger: Any | None = None,
) -> object:
    """ModelGateway 조립. DeepSeek text provider와 선택적 OpenAI embedding을 배선한다.

    privacy/redaction/allowlist 강제는 StaticModelGateway가 담당하고, provider는 전송만 한다
    (Clean Arch: DI는 여기 composition root에서만). 실 provider는 make_resilient_provider로 감싸
    transient(429/5xx/timeout) 재시도를 적용한다(감사 R1·F-F).
    """
    from src.infrastructure.model.deepseek_provider import DEFAULT_MODEL
    from src.infrastructure.model.gateway import StaticModelGateway

    model = text_model or os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL)
    deepseek_key = deepseek_api_key()
    if not deepseek_key and _is_prod():
        raise RuntimeError("APP_ENV=prod requires DEEPSEEK_API_KEY for ModelGateway")
    if deepseek_key:
        from src.infrastructure.model.deepseek_provider import make_deepseek_provider
        from src.infrastructure.model.resilient_provider import make_resilient_provider

        primary = make_deepseek_provider(
            api_key=deepseek_key,
            model=model,
            timeout_s=deepseek_timeout_s,
        )
        provider = make_resilient_provider(
            primary,
            max_retries=(
                deepseek_max_retries
                if deepseek_max_retries is not None
                else env_int("DEEPSEEK_MAX_RETRIES", 2)
            ),
        )
    else:
        provider = _degraded_provider

    # 🔴 **별칭은 이 검사를 통과하면서 거짓말을 한다**(실측 2026-08-19). 예전 기본값
    #    `deepseek-reasoner` 는 `deepseek-chat` 과 **똑같이 `deepseek-v4-flash` 로 해소**돼,
    #    이름은 달라 아래 `!=` 를 통과하는데 실제로는 자기가 자기를 검토하고 있었다.
    #    게다가 추론은 이제 별도 모델이 아니라 파라미터(`thinking`)라 이름으로는 살 수 없다.
    #    ⇒ 실재하는 **다른** 모델(`deepseek-v4-pro`)을 쓴다(사용자 결정 2026-08-19).
    review_model = os.environ.get("DEEPSEEK_REVIEW_MODEL", "deepseek-v4-pro").strip()
    review_provider: Any = None
    if deepseek_key and review_model and review_model != model:
        # 🔒 근거 대조는 **판정과 다른 모델**이어야 한다(도너 설계서 7.1). 같으면 슬롯을
        # 비워 두고, 게이트웨이가 review 호출을 차단하게 한다 — 자기검토로 조용히
        # 되돌아가는 것보다 근거 대조 불가를 드러내는 편이 낫다.
        from src.infrastructure.model.deepseek_provider import make_deepseek_provider
        from src.infrastructure.model.resilient_provider import make_resilient_provider

        review_provider = make_resilient_provider(
            make_deepseek_provider(
                api_key=deepseek_key, model=review_model, timeout_s=deepseek_timeout_s
            ),
            max_retries=(
                deepseek_max_retries
                if deepseek_max_retries is not None
                else env_int("DEEPSEEK_MAX_RETRIES", 2)
            ),
        )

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
    # 🔴 **주입은 `conn_factory` 와 독립이다**(실측 2026-08-29). 이 대입이 아래 `if` 안에
    #    있던 동안, `conn_factory` 없이 부르는 대화 경로의 `budget_ledger=` 인자는 **조용히
    #    버려졌다** — 호출부에는 원장이 적혀 있고 게이트웨이는 기본 in-memory 를 쓰는
    #    [[wiring-exists-vs-wiring-runs]] 다. 소스를 읽는 센서는 그때도 초록이었다.
    if budget_ledger is not None:
        gateway_kwargs["budget_ledger"] = budget_ledger
    if conn_factory is not None:
        from src.infrastructure.model.audit_sink import RepositoryAuditSink
        from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
        from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

        # 🔒 `budget_ledger` 주입은 **전역 코퍼스 인입 전용 탈출구**다(결정 ⓑ, 2026-08-18).
        #    기본값은 언제나 run 범위 durable 원장이다 — 주입하지 않으면 아무것도 안 바뀐다.
        gateway_kwargs.setdefault("budget_ledger", PostgresModelBudgetLedger(conn_factory))
        gateway_kwargs["audit_sink"] = RepositoryAuditSink(PostgresStateRepository(conn_factory))
        gateway_kwargs["audit_required"] = _is_prod()
    return StaticModelGateway(
        provider=provider,
        embedding_provider=embedding_provider,
        review_provider=review_provider,
        review_provider_name="deepseek" if review_provider is not None else None,
        review_model_name=review_model if review_provider is not None else None,
        provider_name="deepseek" if deepseek_key else None,
        embedding_provider_name=embedding_provider_name,
        model_name=model if deepseek_key else None,
        embedding_model_name=embedding_model,
        **gateway_kwargs,
    )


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

    key = deepseek_api_key()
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
        kwargs["audit_required"] = _is_prod()
    return StaticModelGateway(
        provider=provider,
        provider_name="deepseek",
        model_name=model,
        vision_capable=True,
        **kwargs,
    )


def build_runtime_model_gateway(
    conn_factory: Callable[[], Any],
    *,
    deepseek_timeout_s: int | None = None,
    deepseek_max_retries: int | None = None,
) -> object:
    """Build the active text gateway router for frozen baseline/canary identities."""
    from src.infrastructure.model.deepseek_provider import DEFAULT_MODEL
    from src.infrastructure.model.routing_gateway import FrozenModelGatewayRouter

    configured_model = os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL).strip()
    allowed_models = frozenset(
        value.strip()
        for value in os.environ.get("DEEPSEEK_ALLOWED_MODELS", configured_model).split(",")
        if value.strip()
    )
    if not allowed_models or configured_model not in allowed_models:
        raise RuntimeError("DEEPSEEK_MODEL must be present in DEEPSEEK_ALLOWED_MODELS")
    embedding_gateway = cast(
        Any,
        build_model_gateway(
            conn_factory,
            deepseek_timeout_s=deepseek_timeout_s,
            deepseek_max_retries=deepseek_max_retries,
        ),
    )

    def build_text_gateway(model: str) -> Any:
        return build_model_gateway(
            conn_factory,
            text_model=model,
            deepseek_timeout_s=deepseek_timeout_s,
            deepseek_max_retries=deepseek_max_retries,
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


def _make_okf_gateway_embedder(
    *,
    run_context: RunContext | None,
    state_conn_factory: Callable[[], Any] | None,
    budget_ledger: Any | None,
    gateway: Any | None = None,
) -> Any | None:
    """정책이 승인한 OKF 임베더 — **이 값을 만드는 유일한 자리다.**

    🔒 두 소비자가 있다: 검색 어댑터(`_build_okf_adapter`)와 인입 워커의 LightRAG 콜백
    (`build_okf_ingest_callbacks`). 각자 만들면 `make_gateway_embedder` 호출이 둘이 되고,
    더 나쁘게는 **원장이 둘**이 되어 `OKF_INGEST_CEILING_KRW` 상한이 두 배가 된다.

    `gateway` 를 주면 그것을 쓴다 — 인입 워커는 같은 게이트웨이를 추출 LLM 과 **공유**해야
    지출이 한 원장에 모인다.

    전제가 하나라도 어긋나면 `None`(fail-closed) — 호출자가 조립을 포기한다.
    """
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
    if gateway is None:
        gateway = build_model_gateway(state_conn_factory, budget_ledger=budget_ledger)
    return make_gateway_embedder(
        gateway=cast(Any, gateway),
        policy=run_context.policy,
        budget=run_context.control.token_budget,
        identity=run_context.identity,
        logical_call_id=run_context.model_call_id,
        lease_owner=run_context.lease_owner,
        run_version=run_context.run_version,
        data_class="internal",
        allowed_provider_transfer=True,
    )


def _build_okf_adapter(
    *,
    conn_factory: Callable[[], Any],
    embedder: Callable[[str], Any] | None = None,
    writer_conn_factory: Callable[[], Any] | None = None,
    run_context: RunContext | None = None,
    state_conn_factory: Callable[[], Any] | None = None,
    budget_ledger: Any | None = None,
) -> object | None:
    """Assemble a reader or explicitly privileged ingestion adapter."""
    from src.infrastructure.okf.age_adapter import AgeOKFAdapter

    if embedder is not None and _is_prod():
        raise RuntimeError("APP_ENV=prod forbids injected embedder")
    if embedder is None:
        embedder = _make_okf_gateway_embedder(
            run_context=run_context,
            state_conn_factory=state_conn_factory,
            budget_ledger=budget_ledger,
        )
        if embedder is None:
            return None
    return AgeOKFAdapter(
        conn_factory,
        embedder=embedder,
        usage_sink=_okf_embed_usage_sink,
        writer_conn_factory=writer_conn_factory,
        embedding_tenant_id=(run_context.identity.tenant_id if run_context is not None else None),
    )


#: 인입 워커의 **고정 행위자 id**. 감사 컬럼이 uuid 라 문자열을 쓸 수 없다(실측).
#: 결정적 값이라 배포마다 바뀌지 않는다 — 감사에서 같은 주체로 묶인다.
OKF_INGEST_WORKER_ACTOR_ID = str(uuid.uuid5(uuid.NAMESPACE_DNS, "okf-ingest-worker.storeos"))

OKF_INGEST_TENANT_ENV = "OKF_INGEST_TENANT_ID"
"""전역 코퍼스 인입의 **신원·privacy·감사를 귀속시킬 테넌트**.

🔒 이것은 *데이터의 소유자*가 아니다. 법령 코퍼스는 전역(`tenant=''`)으로 적재되고 모든
테넌트가 읽는다. 여기서 정하는 것은 **누구의 신원으로 provider 를 호출하는가**다 —
ModelGateway 는 신원 없는 호출을 받지 않으므로 누군가는 있어야 한다.

⚠️ **2026-08-18 정정 — 더 이상 "비용" 을 귀속시키지 않는다.** 결정 ⓑ 이후 인입은
`PlatformCorpusBudgetLedger`(자체 상한)로 돌기 때문에 이 테넌트의 예산은 **차감되지 않는다.**
예전 문구는 *"아무 테넌트나 넣으면 그 매장의 월 예산이 조용히 소진된다"* 였고, 그것이
기본값을 두지 않는 이유였다. 그 이유는 사라졌다.

🔒 **그런데 기본값을 두지 않는 규칙은 남는다 — 이유가 바뀐 것뿐이다.** 남는 위험은 예산이
아니라 **감사 귀속**이다: 여기에 실 고객 테넌트를 넣으면 그 매장의 감사 기록에 플랫폼
코퍼스 적재 행이 섞인다. 조용히 틀린 기록이라 나중에 되짚기 어렵다.
운영에서는 이 용도로만 쓰는 테넌트를 지정한다(PLAN_32 A10).
"""

_OKF_INGEST_CAPABILITY = "okf_ingest"
"""인입 잡의 capability 라벨 — **아직 canonical 카탈로그에 없다**(실측 2026-08-18).

✅ **2026-08-18 정정 — 이것은 더 이상 적재를 막지 않는다.** 결정 ⓑ 로 인입이
`PlatformCorpusBudgetLedger` 를 타면서 `graph_runs` 행이 필요 없어졌고, 따라서 capability 도
필요 없어졌다. 아래 서술은 **"왜 그 길로 가지 않았는가"** 의 기록이지 현재의 차단이 아니다.

⚠️ 그래도 이 상수와 카탈로그 가드는 남긴다 — 누가 인입 종을 카탈로그에 넣으려 하면 그건
ⓑ 를 뒤집는 변경이고, 아래 이유들이 그때 다시 유효해진다.

🔴 이것이 적재 경로에 남은 **마지막 한 겹**이고, 앞의 두 겹과 성격이 다르다.
앞의 둘(run context 공급자 부재 · 전역 코퍼스 임베딩 테넌트 대조)은 배선 결함이라 고쳤다.
이것은 **개념이 없는 것**이다.

`PostgresPolicyProvider.snapshot_from_cursor`는 `require_capability(capability)`로 정의를
찾아 `definition.feature_ids[0]`으로 **위임 정책을 컴파일**한다(`postgres_policy_provider.py`
:157-164). 즉 capability는 라벨이 아니라 **어느 기능의 위임 권한을 얼릴지**를 정하는
권위 입력이다. 그래서 남의 capability를 빌려 쓸 수 없다 — `lab01`을 적으면 노무 기능의
위임 정책이 코퍼스 적재 잡에 얼어붙는다.

그리고 플랫폼 코퍼스 적재는 **테넌트의 기능이 아니다.**

🔴 **이건 내 판단이 아니라 도메인 불변식이다**(2026-08-18 실측). `CapabilityDefinition
.__post_init__`이 `feature_ids`는 **비어 있을 수 없고** `F01`~`F10` 중이어야 한다고 강제한다
(`capability_catalog.py:63`). `capability_id`도 `mon03` 꼴 슬러그라 `okf_ingest`는 **형식부터**
거부된다 — 카탈로그는 "잡 종류" 레지스트리가 아니라 **"제품 기능" 레지스트리**다.

게다가 run을 만들려면 그 capability가 **agent-run-enabled**여야 하고
(`run_factory.py:114` `require_agent_run_capability`), 그러면 `capability_sensors.py:167`의
**import 시점 단언**이 context sensor·projector를 요구하며 `DEFAULT_REQUIRED_CAPABILITIES`에
들어가 **배포 readiness 게이트**까지 건드린다.

따라서 인입을 durable ledger 위에 올리려면 **불변식을 바꿔야** 하고, 그건 구현이 아니라
제품 아키텍처 결정이다.

🔴 **그리고 카탈로그 항목을 더하는 것만으로는 부족하다** (2026-08-18 실측으로 확인).
`PostgresModelBudgetLedger.reserve`(`budget_ledger.py:367-387`)는 `graph_runs`에서
**`tenant_id`+`run_id` 행을 `FOR UPDATE`로 잡고**, `runtime_identity`·`policy_snapshot`이
**바이트 단위로 일치**하며 `lease_owner`/`run_version`의 **리스가 살아 있고**(`lease_expires_at
> now()`) status가 model-callable일 것을 요구한다. 행이 없으면:

    RuntimeError: OKF embedding blocked: run budget ledger unavailable

즉 인입은 *어댑터를 조립하는 일*이 아니라 **run이 되는 일**이다 — 행을 만들고 claim하고
리스를 갱신하고 끝나면 놓아야 한다. 이 함수는 그 전 단계(신원·정책·예산 하이드레이션)까지만
만든다. **A10이 소유하는 것은 그 위의 run 수명주기다.**

⚠️ **그래서 여기서 멈춘다.** `test/unit/okf/test_ingest_run_context.py`가 이 공백을 센서로
등재해 뒀다 — 카탈로그에 `okf_ingest`가 생기는 순간 그 테스트가 빨개지며 나머지를 요구한다.
"""


def build_okf_ingest_run_context(
    *,
    job_id: str | None = None,
    state_conn_factory: Callable[[], Any] | None = None,
) -> Any | None:
    """인입 잡의 `RunContext` — **없어서 적재 경로가 죽어 있던 조각**이다.

    ## 🔴 무엇이 부러져 있었나 (실측 2026-08-18)

    2026-06-26에 217개 조문을 적재했으나, PLAN_39가 임베딩에 ModelGateway 예산 회계를
    강제하며 `run_context`를 요구하게 됐고 배치 호출부는 갱신되지 않았다. 그 뒤로
    `build_okf_ingest_adapter()`는 **자격증명이 다 있어도 `None`** 이었다 —
    `_build_okf_adapter`가 run context 없이는 조용히 `None`을 돌려주기 때문이다.

    🔒 **`_ingest_identity`를 그대로 쓸 수 없다.** 그것은 `tenant_id=""`인데
    `_build_okf_adapter`는 truthy를 요구한다. 둘은 서로 다른 전제로 쓰였고, 그래서
    "인입 신원은 있는데 인입 run context는 만들 수 없는" 상태였다.

    🔒 **정책은 지어내지 않고 `build_runtime_policy_provider`에서 받는다.** 그 함수의
    docstring이 *"새 run 생산자를 추가할 때 직접 부르지 말고 이 함수를 써라"*고 적는다.
    손으로 `PolicySnapshot`을 만들면 버전 핀이 실값이 아니게 되고, 그러면 게이트웨이의
    버전 대조가 **공허하게** 통과한다(`test_tool_policy_graph_pin`이 금지하는 그것).

    ⚠️ 그래프 핀(`graph_version`·`prompt_version`·`agent_version`)은 `UNPINNED_NO_GRAPH`로
    남는다 — 인입은 진짜로 그래프 실행이 아니다. 금지되는 것은 *정책*이 부재를 선언하는
    것이지 신원이 아니다.
    """
    import uuid
    from dataclasses import replace

    from src.domain.interfaces.ports import RunContext, RuntimeControlKnobs, TokenBudget
    from src.infrastructure.model.deepseek_provider import DEFAULT_MODEL

    tenant_id = env_text(OKF_INGEST_TENANT_ENV, "").strip()
    if not tenant_id:
        if _is_prod():
            raise RuntimeError(
                f"APP_ENV=prod requires {OKF_INGEST_TENANT_ENV} for OKF corpus ingestion"
            )
        _log.warning(
            "%s 미설정 — 코퍼스 인입 어댑터를 조립하지 않는다(임베딩 비용을 귀속시킬 "
            "테넌트가 없다). 적재를 돌리려면 플랫폼 테넌트 id를 지정한다.",
            OKF_INGEST_TENANT_ENV,
        )
        return None

    if _embedding_route(required=_is_prod()) is None:
        return None

    # 🔒 **커넥션 팩토리를 여기서 확정한다 — 없다고 곧장 돌아가지 않는다.**
    #    한 번 `return None`으로 빠져나가게 썼다가 뒤쪽 조립 전체가 조용히 건너뛰어졌다
    #    (`test_the_default_ingest_path_actually_asks_for_a_run_context`가 정확히 그
    #    회귀를 잡았다). 없으면 DSN에서 만들고, 그때도 없을 때만 포기한다.
    if state_conn_factory is None:
        dsn = state_db_dsn()
        if not dsn:
            if _is_prod():
                raise RuntimeError("APP_ENV=prod requires a state DSN for OKF ingest accounting")
            return None
        state_conn_factory = _conn_factory(dsn)

    identity = replace(
        _ingest_identity(
            job_id or uuid.uuid4().hex,
            model_name=os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        ),
        tenant_id=tenant_id,
    )
    provider = build_runtime_policy_provider(
        state_conn_factory, registry=build_runtime_tool_registry(None)
    )
    # 🔴 **capability 를 쓰지 않는다** (사용자 결정 2026-08-19 — 선택지 ②).
    #
    #    예전엔 여기서 `snapshot_for(capability="okf_ingest")` 를 불렀고, 카탈로그에 그 종이
    #    없어 조립이 언제나 `None` 이었다. 카탈로그에 넣는 것(①)은 **F01~F10 중 하나를
    #    주장하는 일**이라 택하지 않았다 — 그 열거는 번호마다 비즈니스 SLI 를 하나씩 답하는데
    #    코퍼스 인입은 그 질문에 답하지 않는다. 빌리면 그 기능의 위임 권한이 배치에 얼어붙는다.
    #
    #    ⚠️ 그 벽은 카탈로그보다 깊었다 — `compile_delegation_policy` 자체가 F01~F10 을
    #    강제한다(실측). 즉 카탈로그 등재만으로는 풀리지 않았다.
    #
    #    ⇒ 위임을 컴파일하지 않고 **부재를 선언**한다(`declare_no_delegation`). 도구는 빈
    #    목록이 되고 그것은 "제한 없음" 이 아니라 **전부 거부**다(`policy_hook` 실측).
    policy = provider.platform_snapshot_for(identity, purpose="okf_ingest")

    # 🔒 예산 원장은 신원과 정책의 **버전 핀이 같은지**를 본다. 정책이 정본이므로 신원을
    #    거기에 맞춘다 — 반대로 하면 정책을 지어내게 된다.
    identity = replace(
        identity,
        policy_version=policy.policy_version,
        model_policy_version=policy.model_policy_version,
    )
    caps = policy.budget_caps
    # 🔒 호출당 슬라이스를 넘긴다 — 누적 상한이 아니다. 인입은 청크마다 추출 LLM 을
    #    부르므로 이 구별이 없으면 **문서 하나당 호출 1회**에서 멈춘다(PLAN_52 실측:
    #    호출 2 부터 `remaining model budget exhausted`).
    control = RuntimeControlKnobs(
        token_budget=TokenBudget(
            max_input_tokens=caps["max_input_tokens"],
            # 🔒 레거시 스냅샷 폴백 — `run_context.py` 와 같은 이유(주석 참조).
            max_output_tokens=caps.get("max_output_tokens_per_call", caps["max_output_tokens"]),
            max_cost_krw=caps["max_cost_krw"],
        )
    )
    return RunContext(
        identity=identity,
        policy=policy,
        control=control,
        capability=_OKF_INGEST_CAPABILITY,
        # 인입은 큐에서 claim하지 않으므로 리스가 없다. 그래도 예약 키는 잡마다 갈라져야
        # 하므로 잡 신원을 그대로 쓴다 — 상수면 두 잡의 예약이 서로를 중복으로 본다.
        lease_owner=identity.run_id,
        run_version=0,
        model_call_id=f"{identity.run_id}:embed",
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
    # 🔴 **호출자가 안 주면 여기서 만든다.** 이전에는 `run_context=None`이 그대로 흘러
    #    `_build_okf_adapter`가 조용히 `None`을 돌려줬고, 그것이 적재 경로가 죽은 채로
    #    두 달 가까이 안 보인 이유다. 옵션 인자를 안 넘긴 것이 "미설정"이 아니라
    #    **동작**이었다.
    ledger: Any | None = None
    if run_context is None and embedder is None:
        # 🔴 **팩토리를 여기서 확정한다 — 안 그러면 같은 병을 한 겹 더 앓는다** (실측 2026-08-19).
        #
        #    예전엔 `state_conn_factory` 를 그대로 넘겼고, 호출자가 안 주면 run context 는
        #    **내부에서 자기 것을 만들어** 성공했다. 그런데 바깥 변수는 여전히 `None` 이라
        #    아래 `_build_okf_adapter` 로 `None` 이 흘러가 `_make_okf_gateway_embedder` 가
        #    전제 검사에서 **조용히 `None`** 을 돌려줬다 — 경고 한 줄도 없이 어댑터가 없어진다.
        #    위 주석이 경고한 바로 그 형태("옵션 인자를 안 넘긴 것이 미설정이 아니라 동작")를
        #    한 겹 아래에서 그대로 반복하고 있었다.
        # 🔒 **여기서 반환하지 않는다.** 처음엔 DSN 이 없으면 곧장 `return None` 했는데,
        #    그러면 run context 공급자가 **아예 안 불린다** — 그 부재가 적재 경로를 두 달
        #    죽였던 원인이고 `test_the_default_ingest_path_actually_asks_for_a_run_context`
        #    가 그것을 지킨다(실제로 이 실수를 잡았다). 미설정 보고는 그 함수가 소유한다.
        if state_conn_factory is None:
            state_dsn = state_db_dsn()
            if state_dsn:
                state_conn_factory = _conn_factory(state_dsn)
        run_context = build_okf_ingest_run_context(state_conn_factory=state_conn_factory)
        if run_context is None:
            return None
        # 🔒 **결정 ⓑ (2026-08-18): run 범위 예약만 면제하고 상한은 남긴다.**
        #
        #    durable 원장은 `graph_runs` 행을 요구하는데, 그 행은 테넌트와 capability 를
        #    요구하고 capability 는 `F01~F10` 제품 기능을 요구한다. 플랫폼 코퍼스는 그중
        #    무엇도 아니다 — 회계 모델에 "플랫폼 자신" 이라는 주체가 없었다.
        #
        #    ⓐ(플랫폼 소유 테넌트 행)를 택하지 않은 이유: `tenants` 를 읽는 모든 곳
        #    (RLS·과금·리포팅)이 "이건 진짜 고객인가" 를 새로 묻게 된다 — 한 행이 두 가지를
        #    뜻하게 되는, 이 레포가 이미 겪은 실패 모양이다. 그리고 인입 비용 정책이
        #    이미 "상한 = runaway backstop 만" 으로 정해져 있다(2026-06-26).
        #
        #    privacy·redaction·감사·caps 검증은 전부 그대로다. 면제는 예약 하나뿐이다.
        ledger = _build_platform_corpus_ledger()
    return _build_okf_adapter(
        conn_factory=conn_factory,
        embedder=embedder,
        writer_conn_factory=conn_factory,
        run_context=run_context,
        state_conn_factory=state_conn_factory,
        budget_ledger=ledger,
    )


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


def build_okf_ingest_callbacks(
    *,
    job_id: str | None = None,
    state_conn_factory: Callable[[], Any] | None = None,
) -> OkfIngestCallbacks | None:
    """인입 워커가 LightRAG 에 넘길 콜백을 조립한다. 전제가 없으면 `None`(fail-closed).

    ⚠️ 이 함수는 **워커 전용**이다. public API/tick 경로에 주입하면 안 된다 — 플랫폼 원장은
    테넌트 예산을 우회하므로(결정 ⓑ·c) 일반 실행 경로가 이것을 쓰면 회계가 새어 나간다.
    """
    from src.infrastructure.okf.age_adapter import EMBED_DIM
    from src.infrastructure.okf.lightrag_bridge import (
        as_lightrag_embedding_func,
        build_okf_text_llm_func,
    )

    run_context = build_okf_ingest_run_context(job_id=job_id, state_conn_factory=state_conn_factory)
    if run_context is None:
        return None
    ledger = _build_platform_corpus_ledger()
    gateway = build_model_gateway(state_conn_factory, budget_ledger=ledger)
    embedder = _make_okf_gateway_embedder(
        run_context=run_context,
        state_conn_factory=state_conn_factory,
        budget_ledger=ledger,
        gateway=gateway,
    )
    if embedder is None:
        return None
    budget = run_context.control.token_budget
    if budget is None:  # pragma: no cover - 위 헬퍼가 이미 걸러낸다(방어)
        return None
    return OkfIngestCallbacks(
        embedding_func=as_lightrag_embedding_func(embedder),
        llm_model_func=build_okf_text_llm_func(
            cast(Any, gateway),
            run_context.policy,
            budget,
            identity=run_context.identity,
        ),
        vision_model_func=build_okf_ingest_vision(
            gateway=gateway,
            policy=run_context.policy,
            budget=budget,
            identity=run_context.identity,
        ),
        embedding_dim=EMBED_DIM,
    )


OKF_INGEST_CEILING_ENV = "OKF_INGEST_CEILING_KRW"
"""전역 코퍼스 인입의 **누적 지출 상한**(원). runaway backstop 이지 예산 편성이 아니다."""

# 사용자 결정 2026-08-19: 비용 상한 해제(운영 기본값까지). runaway backstop 만 남긴다.
AT_REST_KEY_ENV = "AT_REST_KEY"
"""원본 업로드 암호화 보관(D9/A10)의 대칭 키. `pgp_sym_encrypt` 에 그대로 쓴다."""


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
    if _is_prod():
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
        otel_exporter=(trace_exporter if trace_exporter is not None else build_trace_exporter()),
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
    # 🔒 목적지를 먼저 검증한다 — 인증 헤더를 붙이기 **전**이다(P0.3).
    endpoint = _validated_otlp_endpoint(endpoint)
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    from src.infrastructure.observability.pinned_ids import PinnedIdGenerator
    from src.infrastructure.observability.span_export_metrics import CountingSpanExporter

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
        tracer=provider.get_tracer("store-os"), provider=provider, metrics=metrics, ids=ids
    )


_LANGFUSE_OTLP_PATH = "/api/public/otel"
"""self-host Langfuse의 OTLP 수신 경로(공식 docs, context7 확인 2026-08-15)."""


def _validated_otlp_endpoint(endpoint: str) -> str:
    """목적지 정책은 `observability.trace_destination`이 소유한다(P0.3).

    규칙 본문을 여기 두지 않는 이유: hosted 도메인 문자열이 `src/` 에 흩어지면 P0.4 센서의
    면제 목록이 늘어나고, 늘어난 만큼 센서가 약해진다.
    """
    from src.infrastructure.observability.trace_destination import validated_otlp_endpoint

    return validated_otlp_endpoint(endpoint)


def trace_sink_ready(counts: Any | None = None) -> bool:
    """readiness 판정(공개 표면) — `create_app` 이 실 카운터를 실어 부른다(D-9).

    `counts` 없이 부르면 `configured_unverified` 까지만 본다(= 예전 동작). 규칙은 하나다.
    """
    return _trace_sink_configured(counts)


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
    runtime_artifact_resolver: RuntimeArtifactResolver | None = None,
) -> Callable[[], Sequence[DependencyStatus]]:
    """api `/readyz`용 probe. State DB가 설정돼 있으면 실제 도달성을 확인한다.

    미설정(개발)이면 빈 deps → liveness 수준 readiness. 운영은 env 설정으로 실제 게이트.
    `reachable`는 테스트에서 주입 가능.

    ⚠️ **`False if <param> is None`으로 기본값을 주는 의존은 반드시 `create_app`이 그 인자를
    넘겨야 한다.** 안 넘기면 운영 `/readyz`가 영원히 503이고 배포 자체가 성립하지 않는다.
    이 짝은 `test/harness/test_readiness_gate_reachability.py`가 강제한다 — 과거
    `soft_memory_retention`이 정확히 그 상태로 남아 있었다(PLAN_47 B4).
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
                deepseek_api_key() is not None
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
            # PLAN_47 B4: `soft_memory_retention` 의존을 제거했다. PLAN_44가 soft memory 층을
            # 지웠는데 **게이트만 남았다** — `agent_soft_memory` 참조 0건, 보존 성공을 기록하는
            # 코드 0건, `memory_sweeper`를 넘기는 production 호출자 0건. 게다가 넘기는 쪽이
            # 없어서 위 `False if ... is None` 기본값에 걸려 운영 `/readyz`가 **영구 503**이었다.
            # probe를 배선하는 것도 답이 아니었다 — `app.soft_memory_retention_ready()`는 health
            # 행이 없는 tenant가 하나라도 있으면 false이고, 성공을 적는 주체가 없으니 영원히
            # false다. 지워진 하위체계를 지키는 문지기라 문지기를 치우는 것이 맞다.
        return deps

    return probe


def _readiness_check(name: str, check: Callable[[], bool]) -> bool:
    try:
        return bool(check())
    except Exception:  # noqa: BLE001 -- dependency failures must produce 503, not a 500
        _log.warning("readiness dependency check failed: %s", name)
        return False
