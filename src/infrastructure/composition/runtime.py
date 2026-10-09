"""composition root · 조립 조각 - 부품을 엮어 런타임을 세운다 (ARCH-5, 2026-09-05).

호출 계층 L2 이상이다. `config` 와 `parts` 를 부른다. 여기 있는 함수는 여러 부품을 받아
**돌아가는 런타임 하나**를 만든다(`build_tick_runtime` 이 가장 크다).

⚠️ 이 조각이 관심사를 가로지르는 것은 결함이 아니라 composition root 의 일이다. 관심사로
   자르면 어느 조합에서도 모듈 간 순환이 생긴다(실측 2026-09-05).

공개 표면은 `src.infrastructure.composition` 패키지다.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import traceback
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final, cast

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.korea_time import KST
from src.infrastructure.app_env import env_int, env_text
from src.infrastructure.composition import config, parts
from src.infrastructure.deploy.contracts import DependencyStatus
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
    from src.application.use_cases.consume_manager_source_events import (
        ManagerSourceEventPassReport,
    )
    from src.application.use_cases.consume_manager_wakeups import ManagerWakeupPassReport
    from src.application.use_cases.manager_intents import ManagerIntents
    from src.application.use_cases.run_manager_messages import ManagerMessagePassReport
    from src.domain.interfaces.ports import RunContext
    from src.infrastructure.api.eval_promotion import PostgresEvalPromotionService
    from src.infrastructure.api.operations import PostgresOperationsService
    from src.infrastructure.persistence.manager_decision_repository import (
        PostgresManagerDecisionRepository,
    )
    from src.infrastructure.persistence.manager_intent_repository import (
        PostgresManagerIntentRepository,
    )
    from src.infrastructure.persistence.manager_message_processing import (
        PostgresManagerMessageProcessingRepository,
    )
    from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver

_log = logging.getLogger(__name__)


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

    dsn = config.state_db_dsn()
    if not dsn:
        return None
    if not config.deepseek_api_key():
        # 🔴 키가 없으면 **조립하지 않는다.** 게이트웨이는 조립되고 provider 만 저하되면
        #    모든 호출이 빈 문자열을 돌려주는데, 그것은 *"모델이 이렇게 답했다"* 와
        #    구별되지 않는다 — 호출자가 규칙 기반으로 갈라설 기회를 잃는다.
        return None

    conn_factory = config._conn_factory(dsn)
    model = os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    identity = replace(
        parts._ingest_identity(request_scope, model_name=model),
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_role=actor_role,
        # 🔒 점주가 자기 이름으로 묻는다 — 서비스 계정이 아니다.
        auth_type="on_behalf_of",
    )
    provider = build_runtime_policy_provider(
        conn_factory, registry=parts.build_runtime_tool_registry(None)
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
    dsn = config.state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.assistant import AssistantService

    return AssistantService(
        lambda: psycopg.connect(dsn), model_context=build_assistant_model_context
    )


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

    dsn = config.state_db_dsn()
    if not dsn:
        return None
    salt_version = os.environ.get("RUNTIME_CANARY_SALT_VERSION", "").strip()
    if not salt_version:
        if config._is_prod():
            raise RuntimeError("APP_ENV=prod requires RUNTIME_CANARY_SALT_VERSION")
        return None
    artifacts = artifact_resolver or parts.build_runtime_artifact_resolver(
        required=config._is_prod()
    )
    if artifacts is None:
        if config._is_prod():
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

    factory = config._conn_factory(dsn)
    return AutomationEventWorker(
        resolve_principal=PostgresPlatformServicePrincipalResolver(factory),
        gateway=PostgresAgentRunFactory(
            factory,
            # 🔒 제품 경로와 **같은 정책 공급자**를 쓴다. 갈리면 자율 run 만 다른 예산·
            #    도구 집합을 갖게 되고, 그 차이는 승인 뒤에야 드러난다.
            policy_provider=build_runtime_policy_provider(
                factory, registry=parts.build_runtime_tool_registry(mcp_runtime)
            ),
            artifact_resolver=artifacts,
        ),
        salt_version=salt_version,
        # 🔒 낡은 이벤트로 run 을 만들지 않는다. 스케줄러가 밀렸다가 한꺼번에 깨어나면
        #    지난 트리거가 무더기로 되살아나 **오늘 아닌 판정**이 나간다.
        #
        # 🔴 **문서와 코드가 12배 갈려 있었다** (2026-09-05 실측). `.env.example` 은
        #    `PROACTIVE_EVENT_MAX_AGE_SECONDS=300` 이라 적었는데 여기는 한 시간이었고,
        #    그 키를 읽는 곳이 없어 문서 값은 아무 데도 닿지 않았다. 운영자는 5분이 넘은
        #    이벤트가 버려진다고 믿었지만 실제로는 한 시간까지 받았다.
        #    기본값을 **코드가 쓰던 3600** 으로 둔다 - 300 으로 좁히면 지금 도는 자동화가
        #    조용히 폐기되기 시작하고, 그 증상은 *"자동화가 안 돈다"* 하나뿐이다.
        #    5분이 정책이라면 그것은 값을 낮추는 결정이지 이 배선의 판단이 아니다.
        max_event_age=timedelta(
            seconds=config._bounded_int_env(
                "PROACTIVE_EVENT_MAX_AGE_SECONDS", 3600, minimum=1, maximum=86400
            )
        ),
    )


def build_operations_service() -> PostgresOperationsService | None:
    """PEO-02/LAB-01/AutomationInbox product API service; DB 미설정 시 fail-closed."""
    dsn = config.state_db_dsn()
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
    storage = parts.build_storage_adapter() or parts.build_local_file_storage()
    return PostgresOperationsService(lambda: psycopg.connect(dsn), storage=storage)  # type: ignore[arg-type]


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
    dsn = config.state_db_dsn()
    storage = parts.build_storage_adapter() or parts.build_local_file_storage()
    if not dsn or storage is None:
        return None

    from src.domain.services.knowledge_quota import (
        DEFAULT_MAX_DOCUMENTS,
        DEFAULT_MAX_TOTAL_BYTES,
        DEFAULT_MAX_UPLOADS_PER_HOUR,
    )
    from src.infrastructure.api.knowledge import PostgresKnowledgeUploadService

    conn_factory = config._conn_factory(dsn)
    # 🔒 큐는 **기존 빌더**로 만든다. 어댑터 클래스를 직접 부르면 그 빌더의 호출자를 세는
    #    센서(`test_the_upload_half_is_two_problems_not_one`)가 이 변화를 못 본다 — 배선이
    #    생겼는데 "아직 아무도 안 쓴다" 로 남는다.
    ingestion = parts.build_knowledge_ingestion(conn_factory=conn_factory)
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

    embedding_route = parts._embedding_route(required=config._is_prod())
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
    dsn = config.state_db_dsn()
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

    factory = config._conn_factory(dsn)
    artifacts = artifact_resolver or parts.build_runtime_artifact_resolver()
    golden_max_cases = config._bounded_int_env("GOLDEN_EVAL_MAX_CASES", 5, minimum=1, maximum=100)
    curator = None
    if artifacts is not None:
        trajectory = PostgresTrajectoryStore(factory)
        repository = PostgresStateRepository(factory)
        registry = parts.build_runtime_tool_registry(mcp_runtime)
        sensor_policy = StaticToolPolicyGateway(
            registry=registry,
            quota=PostgresToolQuotaEnforcer(factory),
            audit_sink=RepositoryToolAuditSink(repository),
            receipt_key=parts._tool_receipt_key(),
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
        evaluator_version=parts._golden_evaluator_version(),
        # PLAN_70 D-20: 운영 worker 에 골든 평가 실행기 팩토리가 없다(`golden_eval_state`). 요청을
        # 쌓지 않고 409 로 거절한다. 팩토리를 worker 에 꽂는 날 이 값도 함께 켠다.
        golden_runner_available=False,
    )


"""[D4] 직원 전화 해시의 서버 비밀. 🔒 기본값 없음 — 이유는 `staff_identity` docstring."""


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

    dsn = config.state_db_dsn()
    if not dsn:
        return None
    salt_version = os.environ.get("RUNTIME_CANARY_SALT_VERSION", "").strip()
    if not salt_version:
        if config._is_prod():
            raise RuntimeError("APP_ENV=prod requires RUNTIME_CANARY_SALT_VERSION")
        return None
    artifacts = artifact_resolver or parts.build_runtime_artifact_resolver(
        required=config._is_prod()
    )
    if artifacts is None:
        if config._is_prod():
            raise RuntimeError("APP_ENV=prod requires a runtime artifact manifest")
        return None

    from src.infrastructure.runtime.product_workflow_gateway import (
        PostgresProductWorkflowGateway,
    )
    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    factory = config._conn_factory(dsn)
    return PostgresProductWorkflowGateway(
        PostgresAgentRunFactory(
            factory,
            # 🔒 집행되는 정책은 생성 시점에 언다. 단일 정의를 반드시 경유한다.
            policy_provider=build_runtime_policy_provider(
                factory, registry=parts.build_runtime_tool_registry(mcp_runtime)
            ),
            artifact_resolver=artifacts,
        ),
        salt_version=salt_version,
    )


"""`.env`에서 env로 올리는 **유일한** 이름 집합 — 외부 provider 크레덴셜.

⚠️ **`.env` 전체를 올리지 않는다.** 실측(2026-08-15)으로 확인한 이유가 있다:
실제 `.env`는 `.env.example`에서 파생돼 값 자리에 **설명 문구**가 남아 있다. 예를 들어
`RUNTIME_ARTIFACT_MANIFEST_JSON=# prod: schema v2 compact <=30 KiB ...`.
전량 로딩하면 이 문자열이 런타임 파서로 들어가 42개 테스트 수집이 통째로 깨졌다.

즉 `.env`는 "설정 파일"이 아니라 "기입 양식"에 가깝다. 크레덴셜만 꺼내 쓰고,
나머지 설정은 각자의 정본(`Settings`·명시 env·매니페스트)에 맡긴다.
"""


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

    driver = parts.build_bizinfo_driver()
    # 🔒 정책을 안 넘기면 드라이버가 **전 egress를 차단**한다(fail-closed). 실측 2026-08-16:
    #    여기가 비어 있어서 실 키가 생기자마자 라이브 수집이 통째로 죽었다.
    catalogs = driver.fetch_all(  # type: ignore[attr-defined]
        credential_ref=parts._BIZINFO_CRED_REF,
        rows=rows,
        max_pages=max_pages,
        policy=parts.build_bizinfo_egress_policy(),
    )
    return ingest_grants(
        catalogs=catalogs,
        source="bizinfo",
        repo=cast(StateRepository, repo),
        scope=cast(TenantScope, scope),
        extracted_at=extracted_at,
    )


"""감시 대상 소스 레지스트리 — 헬스 점검이 도는 대상.

여기가 비면 `check_source_health`가 거절한다. 빈 목록이 "위반 없음"으로 읽히면
감시 공백이 매일 GREEN으로 보고되기 때문이다(`source_health_runner` 참조).
"""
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

    driver = parts.build_bizinfo_driver()

    def fetch() -> Any:
        # 🔒 `ingest_bizinfo_grants`와 같은 이유로 정책이 필수다 — 없으면 fail-closed.
        return driver.fetch_all(  # type: ignore[attr-defined]
            credential_ref=parts._BIZINFO_CRED_REF,
            rows=rows,
            max_pages=max_pages,
            policy=parts.build_bizinfo_egress_policy(),
        )

    use_case = DetectChangesUseCase(
        queue=PostgresDetectionQueue(service_conn_factory),
        health=PostgresSourceHealth(service_conn_factory),
        clock=clock if clock is not None else SystemClock(),
    )
    return detect_all(use_case, [BizinfoWatchSource(source_id="bizinfo", fetch=fetch)])


def ingest_law(
    *,
    okf_adapter: Any,
    scope: Any,
    law_name: str,
    mst: str | None = None,
    credential_ref: str = parts._LAW_CRED_REF,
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
        driver = parts.build_law_driver()
    if policy is None:
        # 🔒 정책이 없으면 실 드라이버가 **전 egress를 차단**한다(fail-closed). 조립 root가
        #    호스트 하나짜리 최소 정책을 만들어 준다 — `build_law_egress_policy`는 이 목적으로
        #    쓰였는데 **src 호출자가 0건**이었다(실측 2026-08-16, 기업마당과 같은 결함).
        #    fake driver를 주입하는 테스트는 egress를 타지 않으므로 영향이 없다.
        policy = parts.build_law_egress_policy()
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


def build_secure_mcp_runtime_from_env() -> object | None:
    """Build the reviewed MCP allowlist; production cannot silently omit it."""
    enabled = os.environ.get("MCP_ENABLED", "").lower() in {"1", "true", "on"}
    if not enabled:
        if config._is_prod():
            raise RuntimeError("APP_ENV=prod requires MCP_ENABLED=true")
        return None
    raw = os.environ.get("MCP_MANIFEST_JSON")
    if not raw:
        raise RuntimeError("MCP_ENABLED requires MCP_MANIFEST_JSON")
    dsn = config.state_db_dsn()
    storage = parts.build_storage_adapter()
    credentials = config._scoped_credential_resolver()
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
    factory = config._conn_factory(dsn)
    repo = PostgresStateRepository(factory)
    return build_secure_mcp_runtime(
        manifest,
        storage=cast(Any, storage),
        credential_resolver=cast(Any, credentials),
        quota=PostgresToolQuotaEnforcer(factory),
        audit_sink=RepositoryToolAuditSink(repo),
        receipt_key=parts._tool_receipt_key(),
    )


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
        driver = parts.build_law_driver()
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


"""DSN → 커넥션 풀. 프로세스 전역이다 — `_conn_factory`가 여러 번 불리므로 캐시가 없으면
풀이 여러 개 생기고, 그러면 풀을 두는 이유(총 커넥션 상한)가 사라진다."""


def build_runtime_live_dependency_probes(
    *,
    mcp_runtime: Any | None,
    sandbox_runtime: Any | None,
) -> Any | None:
    """Build the exact authenticated M6 probes required by production `/readyz`."""

    if not config._is_prod():
        return None
    raw = os.environ.get("RUNTIME_LIVE_DEPENDENCY_PROBES_JSON")
    profiles = os.environ.get("SANDBOX_EXECUTION_PROFILES_JSON")
    if not raw or not profiles:
        raise RuntimeError("production live dependency probe contract is required")
    dispatcher = parts.build_tick_outbox_dispatcher()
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
        if config._is_prod():
            raise RuntimeError("production /tick requires the remote sandbox runtime")
        return fallback
    if fallback is None:
        raise RuntimeError("sandbox outbox execution requires a real fallback dispatcher")
    artifacts = artifact_resolver or parts.build_runtime_artifact_resolver(required=True)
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
        receipt_key=parts._tool_receipt_key(),
    )
    executor = parts.build_sandbox_tool_executor_from_env(sandbox_runtime, gateway)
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


def _runtime_registry_ready(
    artifact_resolver: RuntimeArtifactResolver | None = None,
) -> bool:
    """Verify DB traffic routes resolve to artifacts shipped in this exact revision."""
    dsn = config.state_db_dsn()
    if not dsn:
        return False
    capabilities = parts._runtime_required_capabilities()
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

        artifacts = artifact_resolver or parts.build_runtime_artifact_resolver(required=True)
        assert artifacts is not None
        factory = config._conn_factory(dsn)
        tenants = config._list_tenant_ids(factory)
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


def build_runtime_canary_reconciler(
    conn_factory: Callable[[], Any],
    *,
    artifact_resolver: RuntimeArtifactResolver | None = None,
) -> object | None:
    """Build fixed-window server evidence reconciliation for active canaries."""

    enabled = os.environ.get(
        "RUNTIME_CANARY_RECONCILIATION_ENABLED", "true" if config._is_prod() else "false"
    ).lower() in {"1", "true", "on"}
    if not enabled:
        if config._is_prod():
            raise RuntimeError("production requires runtime canary reconciliation")
        return None
    from datetime import timedelta

    from src.domain.entities.phase2_foundations import CanaryPolicy
    from src.infrastructure.api.eval_promotion import PostgresEvalPromotionService
    from src.infrastructure.runtime.canary import PostgresRuntimeCanaryReconciler

    initial_percent = config._bounded_int_env(
        "RUNTIME_CANARY_INITIAL_PERCENT", 5, minimum=1, maximum=50
    )
    service = PostgresEvalPromotionService(
        conn_factory,
        initial_canary_percent=initial_percent,
        artifact_resolver=(artifact_resolver or parts.build_runtime_artifact_resolver()),
        evaluator_version=parts._golden_evaluator_version(),
    )
    return PostgresRuntimeCanaryReconciler(
        conn_factory,
        evaluate_canary=service.evaluate_canary_system,
        policy=CanaryPolicy(
            min_samples=config._bounded_int_env(
                "RUNTIME_CANARY_MIN_SAMPLES", 30, minimum=1, maximum=1_000_000
            ),
            min_success_rate=config._bounded_float_env(
                "RUNTIME_CANARY_MIN_SUCCESS_RATE", 0.95, minimum=0.0, maximum=1.0
            ),
            max_error_rate=config._bounded_float_env(
                "RUNTIME_CANARY_MAX_ERROR_RATE", 0.05, minimum=0.0, maximum=1.0
            ),
            max_average_cost_krw=config._bounded_int_env(
                "RUNTIME_CANARY_MAX_AVERAGE_COST_KRW",
                5_000,
                minimum=0,
                maximum=100_000_000,
            ),
            rollout_step_percent=config._bounded_int_env(
                "RUNTIME_CANARY_ROLLOUT_STEP_PERCENT", 20, minimum=1, maximum=100
            ),
        ),
        window_size=timedelta(
            seconds=config._bounded_int_env(
                "RUNTIME_CANARY_WINDOW_SECONDS",
                3_600,
                minimum=60,
                maximum=2_592_000,
            )
        ),
    )


def build_manager_interpretation_consumer(
    *,
    producer: Any,
    inputs: Any,
    interpretations: Any,
    access: Any,
    gateway: Any,
    work_evidence: Any = None,
) -> Any | None:
    """Use the actual source/Gateway owners; does not enable staged mgr01 admission."""
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.application.use_cases.product_actions import ProductIdentity, ProductRole
    from src.infrastructure.runtime.manager_interpretation_consumer import (
        ManagerInterpretationConsumer,
    )

    def current_access(context: Any) -> Any:
        identity = context.identity
        return access.resolve(
            ProductIdentity(
                identity.tenant_id,
                identity.actor_id,
                cast(ProductRole, identity.actor_role),
                identity.store_id,
            )
        )

    def intelligence_for(context: Any, value: Any, current: Any) -> Any:
        def validate(candidate: Any, stage: str) -> datetime:
            if stage != "interpret":
                raise InvalidValue("interpretation consumer cannot borrow a planning model")
            return inputs.validate_interpretation(
                candidate,
                current,
                processor_owner=context.identity.authority_context["manager_processor_owner"],
                now=datetime.now(UTC),
            )

        intelligence = parts.build_manager_intelligence(
            context=context, gateway=gateway, source_validator=validate
        )
        if intelligence is None:
            raise InvalidValue("manager interpretation was disabled before the model call")
        return intelligence

    return ManagerInterpretationConsumer(
        producer=producer,
        access_for=current_access,
        intelligence_for=intelligence_for,
        interpretations=interpretations,
        work_evidence=work_evidence,
    )


def build_manager_plan_consumer(
    *, source: Any, results: Any, access: Any, gateway: Any
) -> Any | None:
    if os.environ.get("MANAGER_INTENTS_ENABLED", "").lower() not in {"1", "true", "on"}:
        return None
    from src.application.use_cases.product_actions import ProductIdentity, ProductRole
    from src.infrastructure.runtime.manager_plan_consumer import ManagerPlanConsumer

    def current_access(context: Any) -> Any:
        identity = context.identity
        return access.resolve(
            ProductIdentity(
                identity.tenant_id,
                identity.actor_id,
                cast(ProductRole, identity.actor_role),
                identity.store_id,
            )
        )

    def intelligence(context: Any, prepared: Any, current: Any) -> Any:
        def validate(value: Any, stage: str) -> datetime:
            if stage != "plan":
                raise InvalidValue("planning model source differs from its frozen preparation")
            return source.validate_input(context, current, value)

        model = parts.build_manager_intelligence(
            context=context, gateway=gateway, source_validator=validate
        )
        if model is None:
            raise InvalidValue("manager plan consumer was disabled before model call")
        return model

    return ManagerPlanConsumer(
        source=source, results=results, access_for=current_access, intelligence_for=intelligence
    )


@dataclass(frozen=True, slots=True)
class ManagerMessageRuntime:
    """The one PLAN_68 manager graph shared by the tick driver and the message pass."""

    staged_admission: frozenset[str]
    intake_for: Callable[[Any, Any, Any], Any] | None
    plan_for: Callable[[Any, Any, Any], Any] | None
    run_pass: Callable[[str], Any]
    # PLAN68 K06: both None unless MANAGER_WAKEUPS_ENABLED (D68-18).
    recheck_for: Callable[[Any, Any, Any], Any] | None = None
    wakeup_pass: Callable[[str], ManagerWakeupPassReport] | None = None
    # PLAN68 K08-A: both None unless MANAGER_REASSESSMENT_ENABLED and the K06 stage exists.
    reassess_for: Callable[[Any, Any, Any], Any] | None = None
    reassessment_pass: Callable[[str], ManagerWakeupPassReport] | None = None
    # PLAN68 rounds: both None unless MANAGER_RESPONSIBILITIES_ENABLED and the K06 stage exists.
    round_for: Callable[[Any, Any, Any], Any] | None = None
    round_pass: Callable[[str], ManagerWakeupPassReport] | None = None
    # PLAN68 K07: None unless MANAGER_SOURCE_EVENTS_ENABLED and the K06 stage is assembled.
    source_event_pass: Callable[[str], ManagerSourceEventPassReport] | None = None
    # PLAN68 D68-17: one liveness row per tick; None only in tests that fake the runtime.
    record_heartbeat: Callable[[bool], Any] | None = None
    agent_for: Callable[[Any, Any, Any], Any] | None = None


def build_manager_message_runtime(
    app_factory: Callable[[], Any],
    *,
    artifacts: Any,
    mcp_runtime: Any,
    gateway: Any,
    worker_id: str,
    tracer: Any = None,
) -> ManagerMessageRuntime | None:
    """Assemble mgr01 intake/plan consumers and the message pass, or nothing.

    🔒 Closed unless `MANAGER_RUN_ADMISSION=dev` outside production (startup fails
    in production). Every owner below is built once and shared: the settlement
    rejects a handoff/results/publication graph whose owners are not identical.
    """
    if parts._flag_enabled("MANAGER_AGENT_ENABLED"):
        from src.infrastructure.composition import manager_agent

        return manager_agent.build_manager_agent_message_runtime(
            app_factory,
            artifacts=artifacts,
            mcp_runtime=mcp_runtime,
            gateway=gateway,
            worker_id=worker_id,
            tracer=tracer,
        )
    admission = parts.manager_staged_admission()
    if not admission:
        return None
    processing = cast(
        "PostgresManagerMessageProcessingRepository | None",
        parts.build_manager_message_processing_repository(),
    )
    if processing is None or artifacts is None:
        _log.warning("manager message runtime unavailable: storage or flags are not configured")
        return None
    inputs = parts.build_manager_message_input_source(processing=processing)
    sources = parts.build_manager_work_sources(conn_factory=app_factory)
    if inputs is None or sources is None:
        _log.warning("manager message runtime unavailable: storage or flags are not configured")
        return None
    salt_version = os.environ.get("RUNTIME_CANARY_SALT_VERSION", "").strip()
    if not salt_version:
        _log.warning("manager message runtime unavailable: no RUNTIME_CANARY_SALT_VERSION")
        return None
    max_attempts = config._bounded_int_env("MANAGER_MESSAGE_MAX_ATTEMPTS", 3, minimum=1, maximum=20)
    lease_seconds = config._bounded_int_env(
        "MANAGER_MESSAGE_LEASE_SECONDS", 120, minimum=1, maximum=300
    )
    per_tenant = config._bounded_int_env("MANAGER_MESSAGES_PER_TENANT", 5, minimum=1, maximum=100)
    registry = parts.build_runtime_tool_registry(mcp_runtime, manager_sources=sources)
    decisions = parts.build_manager_decision_repository(
        runtime_artifacts=artifacts, registry=registry
    )
    if decisions is None:
        # 게시 단계가 최초 Decision 을 같은 transaction 에 쓰므로 없으면 조립하지 않는다.
        _log.warning("manager message runtime unavailable: manager decisions are not configured")
        return None
    from src.application.run_context import RunContextResolver
    from src.application.use_cases.run_manager_messages import RunManagerMessages
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    runs = PostgresAgentRunFactory(
        app_factory,
        policy_provider=build_runtime_policy_provider(app_factory, registry=registry),
        artifact_resolver=artifacts,
        staged_admission=admission,
    )
    # 완료된 run 의 provenance 만 읽는다(reference). 실행 허가가 필요 없다.
    references = RunContextResolver(run_store=PostgresRunStateStore(app_factory))
    interpretations = parts.build_manager_interpretation_repository(
        processing=processing, inputs=inputs
    )
    work = parts.build_manager_work_evidence(interpretations=interpretations, sources=sources)
    preparer = parts.build_manager_plan_preparer(work=work)
    producer = parts.build_manager_run_producer(inputs=inputs, runs=runs)
    handoff = parts.build_manager_message_run_handoff(
        inputs=inputs, producer=producer, references=references, preparer=preparer
    )
    plan_source = parts.build_manager_plan_source(
        preparer=preparer, producer=producer, references=references
    )
    results = parts.build_manager_plan_results(source=plan_source)
    intents = parts.build_manager_intent_repository(
        processing=processing,
        decisions=cast("PostgresManagerDecisionRepository", decisions),
    )
    publication = parts.build_manager_plan_publication(results=results, intents=intents)
    settlement = parts.build_manager_message_settlement(
        handoff=handoff, results=results, publication=publication, max_attempts=max_attempts
    )
    worker = parts.build_process_manager_message(
        store=processing,
        processing=processing,
        handoff=handoff,
        settlement=settlement,
        lease_seconds=lease_seconds,
        max_attempts=max_attempts,
    )
    access = PostgresManagerConversationAccess(app_factory)
    intake = build_manager_interpretation_consumer(
        producer=producer,
        inputs=inputs,
        interpretations=interpretations,
        access=access,
        gateway=gateway,
        work_evidence=work,
    )
    plan = build_manager_plan_consumer(
        source=plan_source, results=results, access=access, gateway=gateway
    )
    # 지금은 위의 MANAGER_INTENTS_ENABLED 검사와 같은 조건이지만, builder 가 갈라질 때의 방어선이다.
    if worker is None or intake is None or plan is None or settlement is None:
        _log.warning("manager message runtime unavailable: a manager owner is not configured")
        return None
    messages = RunManagerMessages(
        processing,
        access,
        worker,
        # 🔒 인스턴스마다 다른 owner 다. 같은 문자열을 공유하면 다른 인스턴스의 live lease 를
        #    claim 이 아니라 renew 로 이어받아 상호 배제가 사라진다. 같은 프로세스 안에서는
        #    고정이므로 다음 tick 이 자기 lease 를 이어 간다. 재시작 뒤에는 lease 만료 후
        #    재claim(generation+1)으로 복구한다.
        owner=f"{worker_id}:{uuid.uuid4().hex[:12]}",
        salt_version=salt_version,
        limit=per_tenant,
    )
    recheck_for, wakeup_pass = _build_manager_wakeups(
        app_factory, runs=runs, sources=sources, salt_version=salt_version, worker_id=worker_id
    )
    # PLAN68 K08-A, responsibility rounds and K07 are assembled only beside the K06 stage.
    reassess_for = reassessment_pass = round_for = round_pass = source_event_pass = None
    if wakeup_pass is not None:
        reassess_for, reassessment_pass = _build_manager_reassessments(
            app_factory,
            runs=runs,
            sources=sources,
            decisions=decisions,
            gateway=gateway,
            mcp_runtime=mcp_runtime,
            salt_version=salt_version,
            worker_id=worker_id,
        )
        round_for, round_pass = _build_manager_responsibility_rounds(
            app_factory,
            runs=runs,
            decisions=decisions,
            salt_version=salt_version,
            worker_id=worker_id,
        )
        source_event_pass = _build_manager_source_events(app_factory, worker_id=worker_id)
    return ManagerMessageRuntime(
        staged_admission=admission,
        intake_for=intake,
        plan_for=plan,
        run_pass=messages.run,
        recheck_for=recheck_for,
        wakeup_pass=wakeup_pass,
        reassess_for=reassess_for,
        reassessment_pass=reassessment_pass,
        round_for=round_for,
        round_pass=round_pass,
        source_event_pass=source_event_pass,
        record_heartbeat=_heartbeat_recorder(),
    )


def manager_tick_succeeded(
    *, tenants: int, message_errors: int, wakeup_errors: int, tenant_errors: int
) -> bool:
    """PLAN68 D68-17: whether this tick may move the last success the intake screen reads.

    🔒 A tick that processed no tenant did not show the worker can process anything, so it is
       not a success. Any manager or tenant error also withholds success. The heartbeat is one
       platform row, so this errs toward showing a delay rather than hiding one.
    """
    return tenants > 0 and not (message_errors or wakeup_errors or tenant_errors)


def _heartbeat_recorder() -> Callable[[bool], Any]:
    from src.infrastructure.persistence.manager_worker_heartbeat import (
        record_manager_worker_heartbeat,
    )

    maintenance = parts.manager_maintenance_connector()
    return lambda success: record_manager_worker_heartbeat(maintenance, success=success)


def _build_manager_wakeups(
    app_factory: Callable[[], Any],
    *,
    runs: Any,
    sources: Any,
    salt_version: str,
    worker_id: str,
) -> tuple[Callable[[Any, Any, Any], Any] | None, Callable[[str], ManagerWakeupPassReport] | None]:
    """PLAN68 K06 재개 약속 소비 단계와 recheck consumer 를 조립한다 (D68-18).

    🔒 `MANAGER_WAKEUPS_ENABLED` 가 꺼져 있으면 둘 다 만들지 않는다. 그러면 due 약속은 원장에
       남고, 업무 상세는 다음 확인을 예정으로 계속 보여 준다.
    """
    if not parts._flag_enabled("MANAGER_WAKEUPS_ENABLED"):
        return None, None
    from src.application.use_cases.consume_manager_wakeups import ConsumeManagerWakeups
    from src.infrastructure.persistence.manager_case_repository import (
        PostgresManagerCaseRepository,
    )
    from src.infrastructure.persistence.manager_wakeup_store import (
        PostgresManagerRecheckHandover,
        PostgresManagerRecheckTargets,
        PostgresManagerWakeupClaims,
    )
    from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
    from src.infrastructure.runtime.manager_recheck_consumer import ManagerRecheckConsumer
    from src.infrastructure.runtime.manager_recheck_runs import PostgresManagerRecheckRuns

    cases = PostgresManagerCaseRepository(app_factory)
    targets = PostgresManagerRecheckTargets(app_factory)
    stage = ConsumeManagerWakeups(
        claims=PostgresManagerWakeupClaims(app_factory),
        targets=targets,
        runs=PostgresManagerRecheckRuns(runs, salt_version=salt_version),
        handover=PostgresManagerRecheckHandover(app_factory, cases),
        # 인스턴스마다 다른 owner 다(메시지 pass 와 같은 이유).
        owner=f"{worker_id}:wakeups:{uuid.uuid4().hex[:12]}",
        lease_seconds=config._bounded_int_env(
            "MANAGER_WAKEUP_LEASE_SECONDS", 60, minimum=1, maximum=300
        ),
        limit=config._bounded_int_env("MANAGER_WAKEUPS_PER_TENANT", 5, minimum=1, maximum=100),
        max_attempts=config._bounded_int_env(
            "MANAGER_WAKEUP_MAX_ATTEMPTS", 3, minimum=1, maximum=20
        ),
    )
    consumer = ManagerRecheckConsumer(
        app_factory,
        sources=sources,
        targets=targets,
        cases=cases,
        ledger=PostgresWakeupLedger(app_factory),
        max_rounds=config._bounded_int_env("MANAGER_RECHECK_MAX_ROUNDS", 6, minimum=1, maximum=100),
        reassess=parts._flag_enabled("MANAGER_REASSESSMENT_ENABLED"),
    )
    return consumer, stage.run


def _build_manager_reassessments(
    app_factory: Callable[[], Any],
    *,
    runs: Any,
    sources: Any,
    decisions: Any,
    gateway: Any,
    mcp_runtime: Any,
    salt_version: str,
    worker_id: str,
) -> tuple[Callable[[Any, Any, Any], Any] | None, Callable[[str], ManagerWakeupPassReport] | None]:
    """PLAN68 K08-A 재판단 claim 단계와 재판단 consumer 를 조립한다.

    🔒 `MANAGER_REASSESSMENT_ENABLED` 가 꺼져 있으면 둘 다 만들지 않는다. 그러면 K06 재확인은
       재판단을 예약하지 않고, 이미 예약된 약속은 원장에 남는다.
    """
    if not parts._flag_enabled("MANAGER_REASSESSMENT_ENABLED"):
        return None, None
    from src.application.use_cases.consume_manager_wakeups import ConsumeManagerWakeups
    from src.application.use_cases.reassess_manager_case import ReassessManagerCase
    from src.domain.entities.wakeup_commitment import CASE_REASSESSMENT
    from src.domain.services.manager_reassessment import DEFAULT_MAX_REASSESSMENTS
    from src.infrastructure.agents.manager_reassessment_judge import (
        GatewayManagerReassessmentJudge,
    )
    from src.infrastructure.agents.middleware.manager_reassess_tools import (
        build_manager_reassess_tool_middleware,
    )
    from src.infrastructure.persistence.manager_case_repository import (
        PostgresManagerCaseRepository,
    )
    from src.infrastructure.persistence.manager_reassessment_store import (
        PostgresManagerReassessments,
        record_reassessment_handover,
    )
    from src.infrastructure.persistence.manager_wakeup_store import (
        PostgresManagerRecheckHandover,
        PostgresManagerRecheckTargets,
        PostgresManagerWakeupClaims,
    )
    from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
    from src.infrastructure.runtime.manager_reassess_consumer import ManagerReassessConsumer
    from src.infrastructure.runtime.manager_reassess_runs import PostgresManagerReassessRuns

    cases = PostgresManagerCaseRepository(app_factory)
    store = PostgresManagerReassessments(
        app_factory,
        decisions=decisions,
        cases=cases,
        ledger=PostgresWakeupLedger(app_factory),
        sources=sources,
    )

    # 첫 재판단 run 에서 한 번 만든다. 재판단을 쓰지 않는 tick 은 도구 조립 비용을 내지 않는다.
    @functools.cache
    def kernel_tools() -> Callable[[Any, Any], tuple[Any, Any]]:
        return build_agent_kernel_tools(
            app_factory,
            mcp_runtime=mcp_runtime,
            middleware_builder=build_manager_reassess_tool_middleware,
        )

    def kernel_tools_for(ctx: Any, scope: Any) -> tuple[Any, Any]:
        return kernel_tools()(ctx, scope)

    use_case = ReassessManagerCase(
        source=store,
        judge=GatewayManagerReassessmentJudge(
            gateway, kernel_tools_for, source_validator=store.validate_input
        ),
        results=store,
        max_reassessments=config._bounded_int_env(
            "MANAGER_REASSESSMENT_MAX", DEFAULT_MAX_REASSESSMENTS, minimum=1, maximum=50
        ),
    )
    stage = ConsumeManagerWakeups(
        claims=PostgresManagerWakeupClaims(app_factory, purpose=CASE_REASSESSMENT),
        targets=PostgresManagerRecheckTargets(app_factory),
        runs=PostgresManagerReassessRuns(runs, salt_version=salt_version),
        handover=PostgresManagerRecheckHandover(
            app_factory, cases, record=record_reassessment_handover
        ),
        owner=f"{worker_id}:reassessments:{uuid.uuid4().hex[:12]}",
        lease_seconds=config._bounded_int_env(
            "MANAGER_WAKEUP_LEASE_SECONDS", 60, minimum=1, maximum=300
        ),
        limit=config._bounded_int_env("MANAGER_WAKEUPS_PER_TENANT", 5, minimum=1, maximum=100),
        max_attempts=config._bounded_int_env(
            "MANAGER_WAKEUP_MAX_ATTEMPTS", 3, minimum=1, maximum=20
        ),
    )
    return ManagerReassessConsumer(store=store, reassess=use_case), stage.run


def _build_manager_responsibility_rounds(
    app_factory: Callable[[], Any],
    *,
    runs: Any,
    decisions: Any,
    salt_version: str,
    worker_id: str,
) -> tuple[Callable[[Any, Any, Any], Any] | None, Callable[[str], ManagerWakeupPassReport] | None]:
    """PLAN68 반복 책임 회차의 claim 단계와 회차 consumer 를 조립한다.

    🔒 `MANAGER_RESPONSIBILITIES_ENABLED` 가 꺼져 있으면 둘 다 만들지 않는다. 그러면 부모의 due
       약속은 원장에 남고, 자식 업무는 생기지 않는다.
    """
    if not parts._flag_enabled("MANAGER_RESPONSIBILITIES_ENABLED"):
        return None, None
    from src.application.use_cases.consume_manager_wakeups import ConsumeManagerWakeups
    from src.domain.entities.wakeup_commitment import RESPONSIBILITY_ROUND
    from src.infrastructure.persistence.manager_case_repository import (
        PostgresManagerCaseRepository,
    )
    from src.infrastructure.persistence.manager_responsibility_round_store import (
        PostgresResponsibilityRoundHandover,
        PostgresResponsibilityRounds,
        PostgresResponsibilityRoundTargets,
    )
    from src.infrastructure.persistence.manager_wakeup_store import PostgresManagerWakeupClaims
    from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
    from src.infrastructure.runtime.manager_round_consumer import ManagerRoundConsumer
    from src.infrastructure.runtime.manager_round_runs import PostgresManagerRoundRuns

    stage = ConsumeManagerWakeups(
        claims=PostgresManagerWakeupClaims(app_factory, purpose=RESPONSIBILITY_ROUND),
        targets=PostgresResponsibilityRoundTargets(app_factory),
        runs=PostgresManagerRoundRuns(runs, salt_version=salt_version),
        handover=PostgresResponsibilityRoundHandover(app_factory),
        owner=f"{worker_id}:rounds:{uuid.uuid4().hex[:12]}",
        lease_seconds=config._bounded_int_env(
            "MANAGER_WAKEUP_LEASE_SECONDS", 60, minimum=1, maximum=300
        ),
        limit=config._bounded_int_env("MANAGER_WAKEUPS_PER_TENANT", 5, minimum=1, maximum=100),
        max_attempts=config._bounded_int_env(
            "MANAGER_WAKEUP_MAX_ATTEMPTS", 3, minimum=1, maximum=20
        ),
    )
    rounds = PostgresResponsibilityRounds(
        app_factory,
        cases=PostgresManagerCaseRepository(app_factory),
        ledger=PostgresWakeupLedger(app_factory),
        decisions=decisions,
    )
    return ManagerRoundConsumer(rounds=rounds), stage.run


def _build_manager_source_events(
    app_factory: Callable[[], Any], *, worker_id: str
) -> Callable[[str], ManagerSourceEventPassReport] | None:
    """PLAN68 K07 원천 사건 inbox 단계를 조립한다.

    🔒 `MANAGER_SOURCE_EVENTS_ENABLED` 가 꺼져 있거나 K06 단계가 없으면 만들지 않는다. 앞당긴
       재확인을 소비할 단계가 없으면 이동이 의미가 없기 때문이다. 이 경우 영수증은 pending 으로
       남고, 단계를 켠 뒤의 tick 이 처리한다. 사건 보존 정책(`MANAGER_RETENTION_*`)이 없을 때도
       만들지 않는다.
    """
    if not parts._flag_enabled("MANAGER_SOURCE_EVENTS_ENABLED"):
        return None
    settings = parts._manager_metadata_settings()
    if settings is None:
        _log.warning("manager source events unavailable: event retention is not configured")
        return None
    _, policy, duration = settings
    from src.application.use_cases.consume_manager_source_events import (
        ConsumeManagerSourceEvents,
    )
    from src.infrastructure.persistence.manager_case_repository import (
        PostgresManagerCaseRepository,
    )
    from src.infrastructure.persistence.manager_event_repository import (
        PostgresManagerEventRepository,
    )
    from src.infrastructure.persistence.manager_repository_access import (
        PostgresManagerRepositoryAccess,
    )
    from src.infrastructure.persistence.manager_source_event_store import (
        PostgresSourceDataCases,
        PostgresSourceEventPublisher,
        PostgresSourceEventTargets,
        PostgresSourceReceiptInbox,
    )
    from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

    access = PostgresManagerRepositoryAccess(app_factory)
    stage = ConsumeManagerSourceEvents(
        inbox=PostgresSourceReceiptInbox(app_factory),
        targets=PostgresSourceEventTargets(app_factory),
        publisher=PostgresSourceEventPublisher(
            access,
            PostgresManagerEventRepository(
                access, retention_policy_ref=policy, retention_seconds=duration
            ),
        ),
        cases=PostgresSourceDataCases(
            app_factory,
            PostgresManagerCaseRepository(app_factory),
            PostgresWakeupLedger(app_factory),
        ),
        # 인스턴스마다 다른 owner 다(메시지 pass 와 같은 이유).
        owner=f"{worker_id}:source-events:{uuid.uuid4().hex[:12]}",
        lease_seconds=config._bounded_int_env(
            "MANAGER_SOURCE_EVENT_LEASE_SECONDS", 60, minimum=1, maximum=300
        ),
        limit=config._bounded_int_env(
            "MANAGER_SOURCE_EVENTS_PER_TENANT", 20, minimum=1, maximum=100
        ),
        max_attempts=config._bounded_int_env(
            "MANAGER_SOURCE_EVENT_MAX_ATTEMPTS", 3, minimum=1, maximum=20
        ),
        retry_seconds=config._bounded_int_env(
            "MANAGER_SOURCE_EVENT_RETRY_SECONDS", 30, minimum=1, maximum=3600
        ),
    )
    return stage.run


def build_default_manager_intents_service(
    app_factory: Callable[[], Any] | None = None,
    *,
    artifacts: RuntimeArtifactResolver | None = None,
) -> ManagerIntents | None:
    """Review/confirm owners for drafts the tick published; no model run is admitted.

    Closed unless the tick is configured to publish drafts at all: a draft's review
    proof is checked against the same claim and decision owners the worker publishes
    with, so the API builds them the same way. Missing accepted-intent retention then
    fails startup loudly instead of silently disabling review.
    """
    if not parts.manager_message_worker_configured():
        return None
    if parts._flag_enabled("MANAGER_AGENT_ENABLED"):
        from src.infrastructure.composition import manager_agent

        if app_factory is None:
            dsn = config.state_db_dsn()
            if not dsn:
                return None
            app_factory = config._conn_factory(dsn)
        services = manager_agent.build_manager_agent_services(
            app_factory, artifacts=artifacts or parts.build_runtime_artifact_resolver()
        )
        return services.intents if services is not None else None
    processing = parts.build_manager_message_processing_repository()
    if processing is None:
        return None
    if app_factory is None:
        dsn = config.state_db_dsn()
        if not dsn:
            return None
        app_factory = config._conn_factory(dsn)
    artifacts = artifacts or parts.build_runtime_artifact_resolver()
    sources = parts.build_manager_work_sources(conn_factory=app_factory)
    if artifacts is None or sources is None:
        return None
    registry = parts.build_runtime_tool_registry(None, manager_sources=sources)
    decisions = parts.build_manager_decision_repository(
        runtime_artifacts=artifacts, registry=registry
    )
    if decisions is None:
        return None
    intents = parts.build_manager_intent_repository(
        processing=cast("PostgresManagerMessageProcessingRepository", processing),
        decisions=cast("PostgresManagerDecisionRepository", decisions),
    )
    if intents is None:
        return None
    from src.infrastructure.persistence.manager_case_repository import (
        PostgresManagerCaseRepository,
    )

    acceptance = parts.build_manager_intent_acceptance_repository(
        intents=cast("PostgresManagerIntentRepository", intents),
        cases=PostgresManagerCaseRepository(app_factory),
        manager_sources=sources,
    )
    if acceptance is None:
        return None
    families = parts.build_manager_intent_family_repository(
        intents=cast("PostgresManagerIntentRepository", intents), acceptance=acceptance
    )
    if families is not None:
        return parts.build_manager_intents_service(
            drafts=intents, acceptance=acceptance, families_repository=families
        )
    return parts.build_manager_intents_service(drafts=intents, acceptance=acceptance)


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
    approval_resume: Any | None = None,
    manager_intake_for: Callable[[Any, Any, Any], Any] | None = None,
    manager_plan_for: Callable[[Any, Any, Any], Any] | None = None,
    manager_recheck_for: Callable[[Any, Any, Any], Any] | None = None,
    manager_reassess_for: Callable[[Any, Any, Any], Any] | None = None,
    manager_round_for: Callable[[Any, Any, Any], Any] | None = None,
    manager_agent_for: Callable[[Any, Any, Any], Any] | None = None,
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
    build_graph = graph_factory or parts._default_agent_graph
    build_deps = container_factory or parts._default_agent_container

    def driver(claimed: Any, scope: Any) -> Any:
        from src.infrastructure.agents.context import require_store_scope
        from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
        from src.infrastructure.agents.middleware.runaway_brake import RunawayBrakeMiddleware
        from src.infrastructure.agents.model_seam import GatewayBoundModelFactory
        from src.infrastructure.agents.tick_driver import AgentGraphDriver, piece_recursion_limit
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
        if ctx.capability == "mgr01":
            manager_stage = ctx.identity.authority_context.get("manager_stage")
            if manager_stage == "agent":
                from src.infrastructure.runtime.manager_instructions import (
                    require_manager_agent_context,
                )

                if manager_agent_for is None:
                    raise InvalidValue("manager agent run requires its autonomous graph driver")
                require_manager_agent_context(ctx)
                return manager_agent_for(ctx, claimed, scope)
            if manager_stage == "recheck":
                from src.infrastructure.runtime.manager_instructions import (
                    require_private_recheck_context,
                )

                if manager_recheck_for is None:
                    raise InvalidValue("manager recheck run requires its actual recheck consumer")
                require_private_recheck_context(ctx)
                return manager_recheck_for(ctx, claimed, scope)
            if manager_stage == "reassess":
                from src.infrastructure.runtime.manager_instructions import (
                    require_private_reassess_context,
                )

                if manager_reassess_for is None:
                    raise InvalidValue(
                        "manager reassessment run requires its actual reassessment consumer"
                    )
                require_private_reassess_context(ctx)
                return manager_reassess_for(ctx, claimed, scope)
            if manager_stage == "round":
                from src.infrastructure.runtime.manager_instructions import (
                    require_private_round_context,
                )

                if manager_round_for is None:
                    raise InvalidValue("manager round run requires its actual round consumer")
                require_private_round_context(ctx)
                return manager_round_for(ctx, claimed, scope)
            if manager_stage == "plan":
                from src.infrastructure.runtime.manager_instructions import (
                    require_private_plan_context,
                )

                if manager_plan_for is None:
                    raise InvalidValue("manager run requires its actual typed plan consumer")
                require_private_plan_context(ctx)
                return manager_plan_for(ctx, claimed, scope)
            if manager_intake_for is None:
                raise InvalidValue("manager run requires its actual typed intake consumer")
            from src.infrastructure.runtime.manager_instructions import (
                require_private_interpretation_context,
            )

            require_private_interpretation_context(ctx)
            return manager_intake_for(ctx, claimed, scope)
        # 🔑 **지시 조회보다 먼저다.** preparation 에 얼려 둔 결정은 모델이 다시 판단할
        #    대상이 아니고, 그 대상인 peo01 에는 지시 매핑이 없어 아래 조회가 곧바로
        #    fail-closed 한다. 해당 없는 run 은 `None` 이 돌아와 그대로 아래로 흐른다 —
        #    권위 경계가 넓어지지 않는 것이 이 배치의 전제다.
        authority = ctx.identity.authority_context
        if authority.get("authority_kind") == "product_preparation":
            if ctx.capability != "peo01" or authority.get("preparation_kind") not in {
                "f03_schedule_approval",
                "f03_vacancy_contact",
            }:
                raise InvalidValue("prepared approval authority is inconsistent")
            if approval_resume is None:
                raise InvalidValue("prepared approval requires an acknowledgement bridge")
            binding = approval_resume.prepare(claimed, scope)
            if binding is not None:
                from src.infrastructure.runtime.tick import DriveOutcome

                if binding.decision != "yes":
                    raise InvalidValue("prepared resume requires an approved canonical decision")
                # F03 is a deterministic frozen preparation, so there is no model
                # node to resume. The durable human decision/outbox are its result;
                # the existing adapter fences the receipt and consumes its nonce.
                approval_resume.acknowledge(claimed, scope, binding)
                return DriveOutcome(
                    done=True,
                    event_name="agent.prepared_approved",
                    payload_ref=f"approval:{binding.approval_request_id}",
                    termination_reason="completed",
                )
            if claimed.status == "resuming":
                raise InvalidValue("prepared resume canonical decision is unavailable")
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
            return parts._drive_bound_run(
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
        # 🔒 매장 ID 없는 run 은 에이전트 그래프로 구동하지 않는다(PLAN_70 Phase 4 · 4.3, 4.8).
        #    조사 착수·추적 기록·체크포인터 연결·그래프 조립은 부수 효과라서 그보다 **앞에서**
        #    막는다. 이 검사를 변환 지점(`parts._agent_context`)에만 두면 `AgentGraphDriver` 가
        #    뒤늦게 부르는 시점에 그 부수 효과가 이미 끝나 있다. 변환 지점은 두 번째 방어다.
        #    위치 제약: 위 '명시 주입 필수' 검사들 **뒤**여야 한다. 앞에 두면 매장 없는 기본
        #    identity 로 그 검사를 시험하는 `test_agent_app_selection.py` 가 다른 메시지로 실패한다.
        require_store_scope(ctx.identity)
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

            # 🔒 실행 확인(PLAN_70 Phase 4 · 4.4, 4.9). 중지 요청과 run 버전을 **그래프 안에서**
            #    모델 호출 전과 도구 호출 전마다 다시 본다. 시작 시점 확인과 **같은 함수**
            #    (`resolve_context`)를 부르므로 두 확인이 갈라지지 않는다(중지를 버전보다
            #    먼저 본다). 던진 예외는 그대로 `graph.invoke` 밖으로 나가 `run_tick` 의 중지
            #    소비와 결정적 실패 분기로 들어간다.
            def assert_runnable() -> None:
                resolve_context(
                    claimed.run_id,
                    scope,
                    lease_owner=claimed.lease_owner or None,
                    run_version=claimed.run_version,
                )

            agent_container = build_deps(
                store=store_for(scope),
                notifier=notifier_for(ctx, scope),
                grounding=grounding_for(ctx),
                stale_sources=stale_sources_for,
                kernel_tools=kernel_tools,
                kernel_middleware=kernel_middleware,
                run_guard=RunAuthorityMiddleware(assert_runnable=assert_runnable),
                # 🔒 폭주 제동도 **run 스코프**다(PLAN_70 Phase 4 · 4.15). 값이 그 run 의 frozen
                #    정책(`ctx.control`)에서 온다. 값이 없으면(0) 여기서 `InvalidValue` 로 조립이
                #    실패한다. 제동 없이 구동하지 않는다.
                runaway_brake=RunawayBrakeMiddleware.from_control(ctx.control),
            )
            # 🔒 집행 권한은 **capability 매핑**이 정한다. 여기서 `executor_for` 유무로
            #    가르면 "주입했으니 집행한다" 가 되고, 그 결정이 조립 실수와 구별되지 않는다.
            executor = executor_for(ctx, scope) if executes(ctx.capability) else None
            if executes(ctx.capability) and not all(
                callable(getattr(approval_resume, method, None))
                for method in ("prepare", "acknowledge")
            ):
                raise InvalidValue(
                    "agent execution requires an approval resume acknowledgement bridge"
                )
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
                context_for=lambda _c, _s: parts._agent_context(ctx),
                initial_input=lambda _c, _s: {
                    "messages": [{"role": "user", "content": instruction}]
                },
                resume_for=lambda c, s: approvals.decision_for_run(c.run_id, s),
                approval_resume=approval_resume if executor is not None else None,
                # 🔒 `recursion_limit` 은 한 tick 의 **조각**이다(PLAN_70 Phase 4 · 4.10).
                #    조각 한도에 닿으면 실패가 아니라 다음 tick 이 체크포인트에서 이어 간다.
                #    run 전체의 끝은 `ModelCallBudget`(400)과 폭주 제동이 정한다.
                piece_limit=piece_recursion_limit(graph),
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
            parts._record_terminal_events(tracer, ctx, claimed.run_id, outcome)
            return outcome
        finally:
            # PostgresSaver는 전용 커넥션을 수명 동안 소유한다. run마다 새로 열면서 닫지
            # 않으면 tick이 돌수록 커넥션이 샌다 — 지운 driver도 close()를 갖고 있었다.
            parts._close_checkpointer(checkpointer)

    return driver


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

    prod = config._is_prod()
    if app_factory is None:
        app_dsn = config.state_db_dsn()
        if not app_dsn:
            if prod:
                raise RuntimeError("APP_ENV=prod requires a state DSN for the dossier worker")
            return None
        app_factory = config._conn_factory(app_dsn)
    if admin_factory is None:
        admin_factory = app_factory
    if storage is None:
        storage = parts.build_storage_adapter() or parts.build_local_file_storage()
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
        limit = config._bounded_int_env(
            "DOSSIER_JOBS_PER_TENANT", 1, minimum=1, maximum=MAX_JOBS_PER_TENANT
        )
    elif type(jobs_per_tenant) is not int or not 1 <= jobs_per_tenant <= MAX_JOBS_PER_TENANT:
        raise ValueError(f"jobs_per_tenant must be between 1 and {MAX_JOBS_PER_TENANT}")
    else:
        limit = jobs_per_tenant
    # 🔒 워커 id 는 리스 소유자다. 인스턴스마다 달라야 두 워커가 서로의 job 을 뺏지 않는다 —
    #    Cloud Run Job 은 `CLOUD_RUN_EXECUTION`/`CLOUD_RUN_TASK_INDEX` 를 주므로 그것을 쓴다.
    identity = worker_id or parts._dossier_worker_id()
    artifacts = parts.build_runtime_artifact_resolver()
    store = PostgresDeepAgentJobStore(app_factory)
    # 🔴 2026-09-05. `DEEP_AGENT_MAX_MODEL_CALLS` 도 읽는 곳이 없었다. 기본값은 **코드가
    #    쓰던 40** 을 그대로 둔다 - `.env.example` 은 12 라고 적었지만 그 숫자에는 근거가
    #    없고, 40 에는 있다(`dossier_graph_seam.DOSSIER_MAX_MODEL_CALLS` 머리말: 도구 없는
    #    에이전트가 40 을 넘기면 진행이 아니라 루프다). 문서 쪽 숫자를 코드에 맞춘다.
    #    ⚠️ 반대로 했다면 안전 상한이 조용히 40 에서 12 로 좁아졌을 것이다.
    dossier_max_model_calls = config._bounded_int_env(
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
        tenant_ids=lambda: config._list_tenant_ids(cast(Any, admin_factory)),
        scope_for=GucTenantScope,
        runner_for=runner_for,
        jobs_per_tenant=limit,
    )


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
    from src.infrastructure.api.schedules import PostgresScheduleService
    from src.infrastructure.kernel.approval_reader import PostgresApprovalStager
    from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway, StaticToolRegistry
    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.runtime.contact_prepared import PostgresContactPreparedDecisionResolver
    from src.infrastructure.runtime.schedule_approval import (
        PostgresSchedulePreparedDecisionResolver,
    )

    registry = StaticToolRegistry()
    # R3 still requires durable quota and audit before staging.
    # Missing suppliers deny it ([[hard-fail-default-needs-a-supplier]]).
    policy = StaticToolPolicyGateway(
        registry=registry,
        quota=PostgresToolQuotaEnforcer(app_factory),
        audit_sink=RepositoryToolAuditSink(PostgresStateRepository(app_factory)),
        receipt_key=parts._tool_receipt_key(),
    )
    owner = parts.build_manager_contact_preparations(
        conn_factory=app_factory,
        schedules=PostgresScheduleService(app_factory),
        registry=registry,
    )
    schedule = PostgresSchedulePreparedDecisionResolver(
        app_factory, tool_policy=policy, registry=registry
    )
    contact = PostgresContactPreparedDecisionResolver(
        app_factory, owner=owner, tool_policy=policy, registry=registry
    )

    def resolve(ctx: Any, scope: Any) -> Any:
        authority = ctx.identity.authority_context
        if (
            authority.get("authority_kind") == "product_preparation"
            and authority.get("preparation_kind") == "f03_vacancy_contact"
        ):
            return contact(ctx, scope)
        return schedule(ctx, scope)

    return PreparedDecisionDriver(
        resolve=resolve,
        stage_approval=PostgresApprovalStager(
            app_factory,
            manager_contact_owner=owner,
        ),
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

    prod = config._is_prod()
    worker = build_automation_event_worker(mcp_runtime=mcp_runtime)
    if worker is None:
        if prod:
            raise RuntimeError(
                "APP_ENV=prod requires an automation event worker "
                "(DSN · RUNTIME_CANARY_SALT_VERSION · artifact manifest)"
            )
        return None
    if app_factory is None:
        app_dsn = config.state_db_dsn()
        if not app_dsn:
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
        tenant_ids=lambda: config._list_tenant_ids(cast(Any, admin_factory)),
        scope_for=GucTenantScope,
        schedules_for=_schedules,
        handle=worker.handle,
        # 🔒 **서울 시각**으로 잰다. 배포 Scheduler 도 `--time-zone "Asia/Seoul"` 이고
        #    제품의 하루도 서울이다 — UTC 로 재면 KST 00~09시에만 하루가 밀려
        #    **낮에 확인하면 영원히 정상**으로 보인다([[timezone-boundary-defects]]).
        now=lambda: datetime.now(KST).replace(tzinfo=None),
    )


def build_agent_kernel_tools(
    app_factory: Callable[[], Any],
    *,
    mcp_runtime: Any = None,
    sandbox_runtime: Any = None,
    middleware_builder: Callable[..., Any] | None = None,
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
    manager_sources = parts.build_manager_work_sources(conn_factory=app_factory)
    tool_registry = parts.build_runtime_tool_registry(mcp_runtime, manager_sources=manager_sources)
    # 🔒 게이트웨이와 resolver 가 **같은 registry** 를 본다. 갈리면 스펙 불일치가 인자
    #    검증에서야 드러난다(`_build_prepared_decision_driver` 의 같은 주석 참조).
    gateway = StaticToolPolicyGateway(
        registry=tool_registry,
        quota=PostgresToolQuotaEnforcer(app_factory),
        audit_sink=RepositoryToolAuditSink(PostgresStateRepository(app_factory)),
        receipt_key=parts._tool_receipt_key(),
    )

    mcp_executor = None
    if mcp_runtime is not None:
        from src.infrastructure.mcp import MCPToolExecutor

        mcp_executor = MCPToolExecutor(mcp_runtime)
    sandbox_executor = (
        parts.build_sandbox_tool_executor_from_env(sandbox_runtime, gateway)
        if sandbox_runtime is not None
        else None
    )

    def _for(ctx: Any, scope: Any) -> tuple[Any, Any]:
        execution = ToolExecutionRegistry(
            PostgresStateRepository(app_factory),
            manager_sources=manager_sources,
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
        manager_allowed = None
        if capability == "mgr01":
            from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES

            feature = getattr(getattr(ctx, "identity", None), "authority_context", {}).get(
                "manager_feature_id"
            )
            route = MANAGER_WORKLOAD_ROUTES.get(str(feature))
            manager_allowed = {route.context_tool, route.compute_tool} if route else set()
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
            spec
            for name, spec in resolved.items()
            if name in allowed
            and spec is not None
            and (manager_allowed is None or name in manager_allowed)
        )
        if not specs:
            # 허용된 커널 도구가 하나도 없으면 **미들웨어도 주지 않는다** — 컨테이너가
            # 짝을 검사하므로 한쪽만 주면 조립이 죽는다.
            return (), None
        # PLAN68 K08-A: a reassessment run records its calls and reads their projections.
        middleware = (middleware_builder or build_kernel_tool_middleware)(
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

    공급자 다섯이 여기서 만난다: 센서(관측) · 계산 도구(산술) · 판정자(모델) · 승인된 outbox 조회
    · 집행 결속(등록된 도구). 🔒 `build_product_work_engine` 이 그 결속을 **등록부와
    대조한 뒤에만** 조립한다 — 등록 안 된 도구는 실패하지 않고 *"아무것도 안 한다"*.

    ## 🔴 여기서 채우지 못하는 두 칸이 있다 — 조용히 메우지 않았다

    - `violated` — 게이트 조건(`Gate.condition`)은 **자유 문장**이고 평가기가 없다.
      `None`과 `gate_evaluation_sha256=None`을 공급한다. 게이트가 있는 선언은
      실행 진입에서 `work.gate_evaluation_unavailable` + failed로 종료한다.
      빈 목록이나 과거 체크포인트를 평가 근거로 승격하지 않는다.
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
    from src.infrastructure.kernel.approval_reader import PostgresApprovalOutboxRef
    from src.infrastructure.kernel.capability_sensors import CapabilitySensorRegistry
    from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
    from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
    from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
    from src.infrastructure.observability.tracing_gateway import TracingModelGateway
    from src.infrastructure.persistence.grounding_repository import PostgresGroundingRepository
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

    registry = parts.build_runtime_tool_registry(mcp_runtime)
    repository = PostgresStateRepository(app_factory)
    policy_gateway = StaticToolPolicyGateway(
        registry=registry,
        quota=PostgresToolQuotaEnforcer(app_factory),
        audit_sink=RepositoryToolAuditSink(repository),
        receipt_key=parts._tool_receipt_key(),
    )
    sensors = CapabilitySensorRegistry(
        repository,
        tool_policy=policy_gateway,
        tool_registry=registry,
        policy_provider=build_runtime_policy_provider(app_factory, registry=registry),
    )
    # 🔒 엔진은 outbox 에 쓰지 않는다. 승인 트랜잭션이 만든 행의 id 를 읽기만 한다(4.14).
    approved_outbox = PostgresApprovalOutboxRef(app_factory)
    approvals = parts.PostgresRunApprovalRef(app_factory)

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
        reader = parts._service_conn_factory(service_factory)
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
            compute_tools={"observation": parts.observed_row_count},
            judges={
                ctx.capability: standard_check_judge(
                    binding=binding,
                    tenant_id=str(scope.tenant_id),
                    autonomy_level=parts._autonomy_for(ctx, default=AutonomyLevel.L3),
                    groundings=groundings,
                    # 🔒 게이트웨이는 **job 에서** 온다 — 엔진이 그것을 판정에만 싣는다.
                    model_for=lambda job: build_standard_judge_model(
                        ctx=ctx, gateway=job.model_gateway, budget=ctx.control.token_budget
                    ),
                )
            },
            approved_outbox=approved_outbox,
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
            "violated": None,
            "gate_evaluation_sha256": None,
            "confirmed_items": groundings.confirmed_items(
                declaration_ref=binding.declaration_ref, tenant_id=str(scope.tenant_id)
            ),
            "approval_ref": approvals.approved_ref_for(ctx.identity.run_id, scope),
        }
        return engine, context

    return supply


WORK_ENGINE_ACTION_TOOL = "notify_in_app"
"""엔진의 `act` 가 집행하는 도구. 🔒 등록부(`TOOL_SPECS`)에 있는 이름이어야 한다 —
없으면 정책이 언제나 DENY 하고 엔진은 *"집행이 없었다"* 로 조용히 지나간다."""


def _build_tick_model_gateway(app_factory: Callable[[], Any]) -> object:
    """`/tick` 에이전트 경로의 모델 게이트웨이 (PLAN_70 Phase 4 · 4.6).

    🔴 종전에는 인자 없는 `build_model_gateway()` 를 불렀다. 인자가 없으면 예산 원장이 프로세스
    메모리라서 세 가지가 빠졌다. worker 인스턴스가 바뀌면 같은 run 의 누적 사용량이 0부터 다시
    쌓이고, 테넌트 월 예산(`tenant_policies.monthly_model_budget_krw`)이 집행되지 않고, 모델 호출이
    `audit_log` 에 남지 않았다.

    고정된 모델로 라우팅하는 `build_runtime_model_gateway` 를 연결한다. 모델별 게이트웨이는 PG
    원장(`PostgresModelBudgetLedger`)과 감사 sink 를 가진다. 새 예산 단위나 상한 값은 만들지
    않는다.

    🔒 원장에 닿지 못하면 메모리 원장으로 대체하지 않는다. 대체 경로가 곧 이 함수가 막으려는
    결함이다. 앱 롤 연결 팩토리를 그대로 쓴다(dossier worker 와 같은 롤이다).

    ⚠️ 이 연결로 바뀌는 것: 감사 쓰기 실패가 운영에서 호출 실패가 된다(`audit_required`).
    고정 모델이 `DEEPSEEK_REVIEW_MODEL` 과 같은 run 은 모델별 게이트웨이의 review 슬롯이 비어
    근거 대조가 막힌다(자기검토로 조용히 되돌아가지 않는 방향이다).
    """
    return build_runtime_model_gateway(app_factory)


def _build_default_agent_driver(
    app_factory: Callable[[], Any],
    *,
    tracer: Any,
    mcp_runtime: Any = None,
    sandbox_runtime: Any = None,
    gateway: Any = None,
    manager: ManagerMessageRuntime | None = None,
) -> Any:
    """도너 에이전트를 `/tick` 기본 driver로 조립한다 (PLAN_45 Phase 3.3).

    조립 실패는 삼키지 않고 `None`으로 떨어뜨린다 — 그러면 호출 지점이
    `_unconfigured_agent_driver`로 fail-closed 하며 이유를 로그에 남긴다. 여기서 예외를
    올리면 에이전트와 무관한 `/tick` 책무(스위퍼·outbox·canary)까지 함께 죽는다.

    🔒 단 모델 게이트웨이 조립 실패는 운영에서 예외로 올린다(PLAN_70 Phase 4 · 4.16).
    `build_tick_runtime` 이 같은 규칙으로 먼저 거부하므로, 여기까지 오는 운영 호출은 게이트웨이를
    직접 만들어 쓰는 호출자뿐이다. 그 경로가 조용히 `None` 이 되면 같은 결함이 다시 열린다.
    """
    from src.application.run_context import RunContextResolver
    from src.infrastructure.agents.instructions import executes, instruction_for
    from src.infrastructure.agents.store_seam import PostgresTenantStore
    from src.infrastructure.kernel.approval_reader import PostgresApprovalDecisionReader
    from src.infrastructure.kernel.approval_resume import PostgresApprovalResumeAcknowledger
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

    checkpoint_dsn = config.state_db_dsn()
    if not checkpoint_dsn:
        _log.warning("agent driver unavailable: no state DSN for a durable checkpointer")
        return None
    if gateway is None:
        try:
            gateway = _build_tick_model_gateway(app_factory)
        except Exception as exc:  # noqa: BLE001 — 개발에서는 게이트웨이 부재가 tick 전체를 죽이지 않는다
            if config._is_prod():
                raise
            _log.warning("agent driver unavailable: model gateway (%s)", type(exc).__name__)
            return None
    return build_agent_tick_driver(
        # PLAN_68: mgr01 run 복원은 manager runtime 이 조립됐을 때(개발 허가)만 열린다.
        resolve_context=RunContextResolver(
            run_store=PostgresRunStateStore(app_factory),
            staged_admission=manager.staged_admission if manager else frozenset(),
        ).resolve,
        approvals=PostgresApprovalDecisionReader(app_factory),
        approval_resume=PostgresApprovalResumeAcknowledger(app_factory),
        gateway=gateway,
        instruction_for=instruction_for,
        prepared_decision_for=build_prepared_decision_driver(app_factory),
        checkpointer_for=lambda tenant_id: build_graph_checkpointer(
            checkpoint_dsn, tenant_id=tenant_id
        ),
        # 관측·원장·프로필·감사·검색캐시가 여기 담긴다. 격리는 RLS가 한다(0072).
        store_for=lambda scope: PostgresTenantStore(app_factory, scope=scope),
        # 인앱은 notification_deliveries로, 그 밖의 채널은 outbox로 (PLAN_46 Phase 2).
        notifier_for=lambda ctx, scope: parts.build_agent_notifier(
            ctx=ctx, scope=scope, app_factory=app_factory
        ),
        # 🔴 **A5/A6** — 커널 도구를 모델의 목록에 올린다. 여태 `retrieve_*` 5종 +
        #    `emit_signal` 뿐이라 `ToolExecutionRegistry` 가 실행할 줄 아는 6종이
        #    **자리를 못 찾고 있었다**(PLAN_60 P2.5). MCP·샌드박스는 런타임이 있을 때만.
        kernel_tools_for=build_agent_kernel_tools(
            app_factory, mcp_runtime=mcp_runtime, sandbox_runtime=sandbox_runtime
        ),
        # 근거 대조는 review 슬롯으로 간다 — 판정 모델이 자기 판정을 검토하지 않는다.
        grounding_for=lambda ctx: parts.build_agent_grounding(ctx=ctx, gateway=gateway),
        # 집행은 승인 경계 뒤에서만. 어느 capability 가 집행하는지는 매핑이 말한다
        # (PLAN_54 C3 Phase 3·4) — 지금 그 매핑은 비어 있고, 그 사실이 센서로 등재돼 있다.
        executes=executes,
        executor_for=parts.build_run_executor(app_factory),
        # 조사 착수는 tick 안의 결정론 코드 경로다 — 모델에게 "지금 조사할까"를 묻지 않는다.
        research_for=parts.build_dossier_research(app_factory),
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
        stale_sources_for=lambda: parts.run_source_health_check(conn_factory=app_factory),
        # analyst(판정)·searcher(외부 탐색). searcher는 Tavily 키가 있을 때만 붙는다.
        subagents_for=build_agent_subagents,
        # 🔴 **결속이 있는 run 은 여기로 간다** (PLAN_61 Phase 9.5). 없으면 위 도너 경로
        #    그대로다 — 전환이 `exe01`·`mon03` 을 건드리지 않는 것이 이 배치의 전부다.
        work_engine_for=build_work_engine_supplier(
            app_factory, gateway=gateway, tracer=tracer, mcp_runtime=mcp_runtime
        ),
        manager_intake_for=manager.intake_for if manager else None,
        manager_plan_for=manager.plan_for if manager else None,
        manager_recheck_for=manager.recheck_for if manager else None,
        manager_reassess_for=manager.reassess_for if manager else None,
        manager_round_for=manager.round_for if manager else None,
        manager_agent_for=manager.agent_for if manager else None,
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

    gateway = StaticToolPolicyGateway(receipt_key=parts._tool_receipt_key())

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
    from src.infrastructure.agents.apps import inherited_subagent_middleware
    from src.infrastructure.agents.config.settings import Settings
    from src.infrastructure.agents.external.tavily_searcher import TavilySearcher
    from src.infrastructure.agents.subagents.analyst import build_analyst
    from src.infrastructure.agents.subagents.searcher import build_searcher

    settings = Settings()
    # 🔒 `deepagents` 는 부모 `middleware=` 를 이름 있는 하위 에이전트에 상속하지 않는다. 매장 범위,
    #    실행 확인, 호출 상한, 폭주 제동을 spec 의 `middleware` 에 실어야 하고, 싣지 않은 spec 은
    #    `assemble_deep_agent` 가 조립을 거부한다(PLAN_70 Phase 4 · 4.12). 부모 목록에서 파생한다.
    inherited = inherited_subagent_middleware(container)
    subagents: list[Any] = [
        build_analyst(model=model, tools=list(container.retrieval_tools), middleware=inherited)
    ]
    if settings.use_tavily:
        assert settings.tavily_api_key is not None  # use_tavily가 키 유무로 결정한다
        tool, middleware = build_search_axis(
            ctx=ctx,
            scope=scope,
            container=container,
            searcher=TavilySearcher(settings.tavily_api_key),
            tracer=tracer,
        )
        subagents.append(
            build_searcher(model=model, tools=[tool], middleware=[*inherited, *middleware])
        )
    return subagents


def golden_eval_state(
    *, artifacts: object | None, runtime_factory: object | None
) -> tuple[bool, str | None]:
    """골든 평가를 이 `/tick` 이 돌릴 수 있는가와, 못 돌리면 그 사유 (PLAN_70 Phase 3 D-20).

    🔴 종전 식은 `artifacts is not None and (drive is None or factory is not None)` 였다.
    운영 worker 는 driver 도 factory 도 넘기지 않으므로 그 모양에서 **참**이 나왔고, 골든 분기가
    factory 없이 매 tenant 마다 예외를 내 `/tick` 이 1분마다 500 이었다. 실행할 수 없는 것을
    구성됐다고 보고하는 식이었다. 이제 실행기 팩토리가 있어야만 구성된 것이다.

    사유는 보고서 `golden_eval_skipped_reason` 으로 나간다. 구성돼 있으면 `None` 이다.
    """
    if artifacts is None:
        return False, "artifact_resolver_missing"
    if runtime_factory is None:
        return False, "golden_runtime_factory_missing"
    return True, None


def exception_origin(exc: BaseException) -> str:
    """예외 타입과 던진 자리(파일, 줄, 함수). **메시지는 싣지 않는다** (BUG-QA-002).

    타입만 남기면 같은 `RuntimeError` 가 어디서 났는지 로그로 알 수 없다. 메시지는 비밀이나
    개인정보를 담을 수 있어 로그에 옮기지 않는다.
    """
    name = type(exc).__name__
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames:
        return name
    last = frames[-1]
    return f"{name} at {os.path.basename(last.filename)}:{last.lineno} in {last.name}"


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
    runtime_tracer: Any | None = None,
    artifact_resolver: RuntimeArtifactResolver | None = None,
    memory_sweeper: Any | None = None,
    checkpoint_sweeper: Any | None = None,
    approval_sweeper: Any | None = None,
    aggregate_saga_worker: Any | None = None,
    incident_signal_worker: Any | None = None,
    grant_deadline_worker: Any | None = None,
    model_gateway: Any | None = None,
    manager_messages: ManagerMessageRuntime | None = None,
    manager_memory_retention: Callable[[str], int] | None = None,
) -> Callable[[], dict[str, object]] | None:
    """`/tick` 런타임 조립 (PLAN_34 §3.2 · IMPL_TRAJECTORY A4).

    테넌트별 GucTenantScope로 run_tick을 순회 구동한다(RLS — 각 run/checkpoint를 소속 테넌트로
    격리). app DSN 미설정(개발)이면 None → `/tick`은 503. production은 durable
    checkpointer, least-privilege tenant catalog, artifact manifest, real dispatcher,
    model/MCP/sandbox/deep-agent/golden-eval
    구성을 모두 검증하고 누락 시 시작 또는 readiness 단계에서 실패한다.
    """
    # 🔒 PLAN_68: 운영에 mgr01 개발 허가가 설정돼 있으면 다른 구성보다 먼저 기동이 실패한다.
    parts.manager_staged_admission()
    # 🔒 PLAN_70 D-33: 체크포인트 DDL 스위치가 켜진 채로는 기동하지 않는다. 서빙 체크포인터는
    # 전부 테넌트 결속이라 이 값이 켜지면 첫 run 에서 ValueError 가 나기 때문이다.
    from src.infrastructure.runtime.checkpointer import reject_setup_flag_in_serving_process

    reject_setup_flag_in_serving_process()
    prod = config._is_prod()
    if app_factory is None:
        app_dsn = config.state_db_dsn()
        if not app_dsn:
            return None
        app_factory = config._conn_factory(app_dsn)
    if admin_factory is None:
        admin_factory = app_factory
    outer_timing = parts._outer_run_timing_from_env()
    if dispatcher is None:
        try:
            dispatcher = parts.build_tick_outbox_dispatcher()
        except RuntimeError as exc:
            raise RuntimeError(f"/tick dispatcher configuration invalid: {exc}") from exc
    if dispatcher is None and prod:
        raise RuntimeError("APP_ENV=prod requires a real /tick dispatcher")
    artifacts = artifact_resolver or parts.build_runtime_artifact_resolver(required=prod)

    drive: Any = driver
    # PLAN_44 Phase 3: soft memory 보존 스위퍼는 에이전트 층과 함께 제거됐다.
    retention_sweeper = memory_sweeper
    if manager_memory_retention is None and drive is None:
        from src.infrastructure.persistence.manager_memory import PostgresManagerMemoryRepository

        memory_repository = PostgresManagerMemoryRepository(app_factory)

        def purge_manager_memory(tenant_id: str) -> int:
            return memory_repository.purge_expired_for_tenant(
                tenant_id=tenant_id, now=datetime.now(UTC)
            )

        manager_memory_retention = purge_manager_memory
    checkpoint_retention = checkpoint_sweeper
    if checkpoint_retention is None and drive is None:
        checkpoint_dsn = config.state_db_dsn()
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
                retention_days=config._bounded_int_env(
                    "CHECKPOINT_RETENTION_DAYS", 30, minimum=1, maximum=3650
                ),
                batch_size=config._bounded_int_env(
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
            batch_size=config._bounded_int_env(
                "HITL_APPROVAL_SWEEP_BATCH_SIZE", 100, minimum=1, maximum=1000
            ),
        )
    if prod and drive is None and hitl_expiry is None:
        raise RuntimeError("production /tick requires HITL approval expiry")
    if runtime_tracer is None:
        runtime_tracer = build_active_runtime_tracer(
            app_factory,
            trace_exporter=trace_exporter,
        )
    aggregate_runtime = (
        aggregate_saga_worker
        if aggregate_saga_worker is not None
        else parts.build_aggregate_saga_worker(app_factory)
    )
    signal_runtime = incident_signal_worker
    if signal_runtime is None and drive is None:
        from src.infrastructure.api.feature_flags import Plan40FeatureFlags

        if Plan40FeatureFlags.from_env(os.environ).enabled("F09_INCIDENTS"):
            from src.infrastructure.runtime.incident_signals import (
                PostgresIncidentSignalWorker,
            )

            signal_runtime = PostgresIncidentSignalWorker(app_factory)
    # PLAN_70 Phase 3 D-03: 주입된 driver 가 없는 운영 모양은 하루 1회 마감 점검기를 만든다.
    # 앱 안 알림만 만들고 외부 채널은 쓰지 않으므로 별도 환경 변수 스위치를 두지 않는다.
    deadline_runtime = grant_deadline_worker
    if deadline_runtime is None and drive is None:
        from src.infrastructure.runtime.grant_deadline_sweep import PostgresGrantDeadlineSweeper

        deadline_runtime = PostgresGrantDeadlineSweeper(app_factory)
    # `drive is None`은 "주입된 driver가 없다" = **실 production 배선을 여기서 만든다**는
    # 플래그다. 에이전트 driver를 `drive`에 바로 넣으면 아래 배선(dispatcher·스위퍼·prod
    # 게이트)이 통째로 건너뛰어진다 — 그래서 별도 변수에 담고 호출 지점에서만 고른다.
    agent_driver: Any = None
    if drive is None:
        if mcp_runtime is None:
            mcp_runtime = build_secure_mcp_runtime_from_env()
        if sandbox_runtime is None:
            sandbox_runtime = parts.build_remote_sandbox_from_env()
        dispatcher = build_authorized_tick_dispatcher(
            app_factory,
            fallback=dispatcher,
            sandbox_runtime=sandbox_runtime,
            mcp_runtime=mcp_runtime,
            artifact_resolver=artifacts,
        )
        gateway = model_gateway
        if gateway is None:
            try:
                gateway = _build_tick_model_gateway(app_factory)
            except Exception as exc:  # noqa: BLE001 — 개발에서는 아래 driver 조립이 같은 실패를 기록한다
                # 🔒 PLAN_70 Phase 4 · 4.16 (사용자 결정): 운영에서는 기동을 거부한다. 경고만
                #    남기고 `agent_driver=None` 으로 올라가면 `/tick` 이 `unconfigured` 로 돌고,
                #    claim 된 run 이 전부 실패한다. 환경 변수 오타 하나가 에이전트 전체를 조용히
                #    끈다. MON-03 dossier worker(`build_dossier_worker_runtime`)와 같은 규칙이다.
                if prod:
                    raise
                _log.warning("tick model gateway unavailable (%s)", type(exc).__name__)
        if manager_messages is None and gateway is not None:
            manager_messages = build_manager_message_runtime(
                app_factory,
                artifacts=artifacts,
                mcp_runtime=mcp_runtime,
                gateway=gateway,
                worker_id=worker_id,
                tracer=runtime_tracer,
            )
        # 트레이서는 위에서 이미 주입 exporter로 만들었다 — 하나만 존재해야 drain이 전부
        # 비운다(PLAN_51 Phase 2). 새로 만들면 버퍼가 둘이 된다.
        agent_driver = _build_default_agent_driver(
            app_factory,
            gateway=gateway,
            manager=manager_messages,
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
        golden_limit = config._bounded_int_env(
            "GOLDEN_EVAL_JOBS_PER_TENANT", 1, minimum=1, maximum=10
        )
    elif type(golden_eval_limit) is not int or not 1 <= golden_eval_limit <= 10:
        raise ValueError("golden_eval_limit must be an integer between one and ten")
    else:
        golden_limit = golden_eval_limit
    if golden_eval_global_limit is None:
        golden_global_limit = config._bounded_int_env(
            "GOLDEN_EVAL_JOBS_PER_TICK", 1, minimum=1, maximum=50
        )
    elif type(golden_eval_global_limit) is not int or not 1 <= golden_eval_global_limit <= 50:
        raise ValueError("golden_eval_global_limit must be an integer between one and fifty")
    else:
        golden_global_limit = golden_eval_global_limit
    if golden_eval_drain_seconds is None:
        golden_drain_seconds = config._bounded_int_env(
            "GOLDEN_EVAL_DRAIN_BUDGET_SECONDS", 300, minimum=30, maximum=1800
        )
    elif type(golden_eval_drain_seconds) is not int or not 30 <= golden_eval_drain_seconds <= 1800:
        raise ValueError("golden_eval_drain_seconds must be between 30 and 1800")
    else:
        golden_drain_seconds = golden_eval_drain_seconds
    golden_max_cases = config._bounded_int_env("GOLDEN_EVAL_MAX_CASES", 5, minimum=1, maximum=100)
    # 🔒 운영 기동을 막지 않는다 (PLAN_70 Phase 3 D-20, 사용자 결정). 실행기 팩토리가 없는 운영
    #    worker 는 정상 기동하고, 골든 평가를 건너뛴다는 사실을 보고서
    #    (`golden_eval_configured=False`, `golden_eval_skipped_reason`)로 말한다.
    golden_configured, golden_skipped_reason = golden_eval_state(
        artifacts=artifacts, runtime_factory=golden_eval_runtime_factory
    )
    if deep_agent_limit is None:
        deep_limit = config._bounded_int_env("DEEP_AGENT_JOBS_PER_TENANT", 1, minimum=1, maximum=10)
    elif type(deep_agent_limit) is not int or not 1 <= deep_agent_limit <= 10:
        raise ValueError("deep_agent_limit must be an integer between one and ten")
    else:
        deep_limit = deep_agent_limit
    if deep_agent_global_limit is None:
        deep_global_limit = config._bounded_int_env(
            "DEEP_AGENT_JOBS_PER_TICK", 1, minimum=1, maximum=50
        )
    elif type(deep_agent_global_limit) is not int or not 1 <= deep_agent_global_limit <= 50:
        raise ValueError("deep_agent_global_limit must be an integer between one and fifty")
    else:
        deep_global_limit = deep_agent_global_limit
    if deep_agent_drain_seconds is None:
        deep_drain_seconds = config._bounded_int_env(
            "DEEP_AGENT_DRAIN_BUDGET_SECONDS", 300, minimum=30, maximum=3600
        )
    elif type(deep_agent_drain_seconds) is not int or not 30 <= deep_agent_drain_seconds <= 3600:
        raise ValueError("deep_agent_drain_seconds must be between 30 and 3600")
    else:
        deep_drain_seconds = deep_agent_drain_seconds
    deep_job_timeout = config._bounded_int_env(
        "DEEP_AGENT_JOB_TIMEOUT_SECONDS", 240, minimum=30, maximum=240
    )
    deep_model_timeout = config._bounded_int_env(
        "DEEP_AGENT_MODEL_TIMEOUT_SECONDS", 60, minimum=10, maximum=120
    )
    deep_model_retries = config._bounded_int_env(
        "DEEP_AGENT_MODEL_MAX_RETRIES", 0, minimum=0, maximum=1
    )
    deep_lease_seconds = config._bounded_int_env(
        "DEEP_AGENT_LEASE_SECONDS", 120, minimum=30, maximum=240
    )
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
    model_configured = config.deepseek_api_key() is not None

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
            config._list_tenant_ids(admin_factory), now_epoch_seconds=time.time()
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
        outer_retry_scheduled: list[str] = []
        outer_failed: list[str] = []
        outer_failure_recording_errors: list[str] = []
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
        grant_deadline_swept = 0
        grant_deadline_alerts = 0
        grant_deadline_deduplicated = 0
        grant_deadline_errors: list[str] = []
        manager_message_outcomes: list[list[str]] = []
        manager_message_errors: list[list[str]] = []
        manager_wakeup_outcomes: list[list[str]] = []
        manager_wakeup_errors: list[list[str]] = []
        manager_source_event_outcomes: list[list[str]] = []
        manager_source_event_errors: list[list[str]] = []
        wakeup_pass = manager_messages.wakeup_pass if manager_messages is not None else None
        reassessment_pass = (
            manager_messages.reassessment_pass if manager_messages is not None else None
        )
        round_pass = manager_messages.round_pass if manager_messages is not None else None
        source_event_pass = (
            manager_messages.source_event_pass if manager_messages is not None else None
        )

        def _manager_pass(
            tid: str,
            run_pass: Callable[
                [str],
                ManagerMessagePassReport | ManagerWakeupPassReport | ManagerSourceEventPassReport,
            ],
            *,
            name: str,
            outcomes: list[list[str]],
            pass_errors: list[list[str]],
        ) -> None:
            # 메시지 pass 와 재개 약속 pass 가 공유하는 기록 규칙이다. 실패는 tenant 별
            # marker 1개로 `errors` 에 남기고 다른 tick 책무를 막지 않는다.
            marker = f"manager-{name}s:{tid}"
            if time.monotonic() >= tick_hard_deadline - safety_margin:
                pass_errors.append([tid, "", "DeadlineExhausted"])
                return
            try:
                result = run_pass(tid)
            except Exception as exc:  # noqa: BLE001 — 다른 tick 책무를 막지 않는다
                _log.warning("manager %s pass failed %s: %s", name, tid, type(exc).__name__)
                pass_errors.append([tid, "", type(exc).__name__])
                if marker not in errors:
                    errors.append(marker)
                return
            outcomes.extend([tid, item_id, status] for item_id, status in result.outcomes)
            if result.errors:
                pass_errors.extend([tid, item_id, code] for item_id, code in result.errors)
                if marker not in errors:
                    errors.append(marker)

        def _manager_wakeups(tid: str) -> None:
            # PLAN68 K06 재확인, K08-A 재판단, 반복 책임 회차는 같은 단계 규칙으로 due 회차를
            # claim 하고 run 을 만든다. 모델을 부르지 않으며, 같은 tick 의 run_tick 이 그 run 을
            # 구동해 결과를 반영한다.
            for name, stage_pass in (
                ("wakeup", wakeup_pass),
                ("reassessment", reassessment_pass),
                ("round", round_pass),
            ):
                if stage_pass is not None:
                    _manager_pass(
                        tid,
                        stage_pass,
                        name=name,
                        outcomes=manager_wakeup_outcomes,
                        pass_errors=manager_wakeup_errors,
                    )

        def _manager_source_events(tid: str) -> None:
            # PLAN68 K07: 저장과 같은 commit 에 남은 원천 영수증을 업무별 사건으로 기록하고,
            # 대상 업무의 재확인을 앞당긴다. 바로 다음 재개 약속 pass 가 그 회차를 소비한다.
            if source_event_pass is not None:
                _manager_pass(
                    tid,
                    source_event_pass,
                    name="source-event",
                    outcomes=manager_source_event_outcomes,
                    pass_errors=manager_source_event_errors,
                )

        def _manager_messages(tid: str) -> None:
            # PLAN_68 K04: 앞 pass 가 해석 run 을 만들면 같은 tick 의 run_tick 이 그 run 을
            # 구동할 수 있고, 뒤 pass 가 해석 결과로 계획 run 을 만든다. 계획 run 구동과
            # 게시는 다음 tick 부터다.
            if manager_messages is not None:
                _manager_pass(
                    tid,
                    manager_messages.run_pass,
                    name="message",
                    outcomes=manager_message_outcomes,
                    pass_errors=manager_message_errors,
                )

        tick_started = time.monotonic()
        deep_agent_drain_deadline = tick_started + deep_drain_seconds
        tick_hard_deadline = tick_started + tick_request_timeout
        golden_eval_drain_deadline: float | None = None

        def _run_one(tid: str) -> Any:
            nonlocal golden_eval_attempts, golden_eval_drain_deadline
            nonlocal outer_deadline_exhausted
            nonlocal incident_signals_scanned, incidents_created
            nonlocal incident_signals_deduplicated, incident_signal_observations
            nonlocal grant_deadline_swept, grant_deadline_alerts, grant_deadline_deduplicated
            # 유지보수 스윕 3종의 조율은 tick_maintenance가 소유한다(진단 #22).
            run_maintenance_sweeps(
                tid,
                hitl_expiry=hitl_expiry,
                checkpoint_retention=checkpoint_retention,
                retention_sweeper=retention_sweeper,
                manager_memory_retention=manager_memory_retention,
                totals=sweeps,
                error_sink=errors,
            )
            # PLAN_70 Phase 3 D-03: 하루 1회 마감 점검. run 구동 결과와 무관하게 돈다(알림은 run 이
            # 아니라 공고 마감일이 만든다). 한 테넌트의 실패가 나머지 테넌트를 막지 않는다.
            if deadline_runtime is not None:
                try:
                    deadline_result = deadline_runtime.sweep_tenant(tid)
                    if deadline_result.skipped_reason is None:
                        grant_deadline_swept += 1
                        grant_deadline_alerts += int(deadline_result.alerts)
                        grant_deadline_deduplicated += int(deadline_result.deduplicated)
                except Exception as exc:
                    _log.warning("grant deadline sweep failed %s: %s", tid, exception_origin(exc))
                    grant_deadline_errors.append(tid)
                    errors.append(f"grant-deadline:{tid}")
            # 미배선은 버그가 아니라 상태다 — `None`을 그대로 넘기면 claim된 run이
            # `TypeError: 'NoneType' object is not callable`로 넘어져 원인을 감춘다.
            tenant_driver = drive or agent_driver or parts._unconfigured_agent_driver
            _manager_messages(tid)
            _manager_source_events(tid)
            _manager_wakeups(tid)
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
                    on_drive_started=outer_driven.append,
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
                outer_lease_lost.extend(report.lease_lost)
                outer_retry_scheduled.extend(report.retry_scheduled)
                outer_failed.extend(report.failed)
                outer_failure_recording_errors.extend(report.failure_recording_errors)
                if report.failed or report.failure_recording_errors:
                    errors.append(tid)
                outer_deadline_exhausted = outer_deadline_exhausted or report.deadline_exhausted
                _manager_messages(tid)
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
                        # 이 분기는 `golden_configured` 가 참일 때만 들어오고, 그것은 팩토리가
                        # 있다는 뜻이다(`golden_eval_state`). 없는 팩토리를 여기서 부르지 않는다.
                        assert golden_eval_runtime_factory is not None
                        golden_runtime = golden_eval_runtime_factory(tid)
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
                        _log.warning(
                            "golden eval tenant failure %s: %s", tid, exception_origin(exc)
                        )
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

        advanced, completed, dispatched, tenant_errors = config._run_tenants(tenant_ids, _run_one)
        errors.extend(tenant_errors)
        manager_heartbeat: dict[str, Any] | None = None
        if manager_messages is not None and manager_messages.record_heartbeat is not None:
            # PLAN68 D68-17: a tick that met an error still records its attempt, but only a
            # clean manager tick moves the last success the intake screen reads.
            success = manager_tick_succeeded(
                tenants=len(tenant_ids),
                message_errors=len(manager_message_errors),
                wakeup_errors=len(manager_wakeup_errors),
                tenant_errors=len(tenant_errors),
            )
            try:
                beat = manager_messages.record_heartbeat(success)
                manager_heartbeat = {
                    "success": success,
                    "in_flight_leases": beat.in_flight_leases,
                    "oldest_due_wait_seconds": beat.oldest_due_wait_seconds,
                }
            except Exception as exc:  # noqa: BLE001 — liveness recording cannot fail the tick
                _log.warning("manager heartbeat failed: %s", type(exc).__name__)
                errors.append("manager-heartbeat")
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
            "outer_retry_scheduled": outer_retry_scheduled,
            "outer_failed": outer_failed,
            "outer_failure_recording_errors": outer_failure_recording_errors,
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
            "golden_eval_skipped_reason": golden_skipped_reason,
            "golden_eval_per_tenant_limit": golden_limit,
            "golden_eval_global_limit": golden_global_limit,
            "golden_eval_drain_seconds": golden_drain_seconds,
            "golden_eval_max_cases": golden_max_cases,
            "soft_memory_retention_configured": retention_sweeper is not None,
            "soft_memory_expired": sweeps.soft_memory_expired,
            "soft_memory_errors": sweeps.soft_memory_errors,
            "manager_memory_retention_configured": manager_memory_retention is not None,
            "manager_memory_expired": sweeps.manager_memory_expired,
            "manager_memory_errors": sweeps.manager_memory_errors,
            "checkpoint_retention_configured": checkpoint_retention is not None,
            "checkpoint_threads_pruned": sweeps.checkpoint_threads_pruned,
            "checkpoint_retention_errors": sweeps.checkpoint_retention_errors,
            "checkpoint_retention_backlog_tenants": sweeps.checkpoint_retention_backlog_tenants,
            "hitl_expiry_configured": hitl_expiry is not None,
            "hitl_approvals_timed_out": sweeps.hitl_approvals_timed_out,
            "hitl_expiry_invalid_policy_runs": sweeps.hitl_expiry_invalid_policy_runs,
            "hitl_orphan_runs_requeued": sweeps.hitl_orphan_runs_requeued,
            "hitl_expiry_errors": sweeps.hitl_expiry_errors,
            "hitl_expiry_backlog_tenants": sweeps.hitl_expiry_backlog_tenants,
            "incident_signal_worker_configured": signal_runtime is not None,
            "incident_signals_scanned": incident_signals_scanned,
            "incidents_created": incidents_created,
            "incident_signals_deduplicated": incident_signals_deduplicated,
            "incident_signal_observations": incident_signal_observations,
            "incident_signal_errors": incident_signal_errors,
            "grant_deadline_configured": deadline_runtime is not None,
            "grant_deadline_swept_tenants": grant_deadline_swept,
            "grant_deadline_alerts": grant_deadline_alerts,
            "grant_deadline_alerts_deduplicated": grant_deadline_deduplicated,
            "grant_deadline_errors": grant_deadline_errors,
            "manager_messages_configured": manager_messages is not None,
            "manager_message_outcomes": manager_message_outcomes,
            "manager_message_errors": manager_message_errors,
            "manager_wakeups_configured": wakeup_pass is not None,
            "manager_reassessments_configured": reassessment_pass is not None,
            "manager_rounds_configured": round_pass is not None,
            "manager_wakeup_outcomes": manager_wakeup_outcomes,
            "manager_wakeup_errors": manager_wakeup_errors,
            "manager_source_events_configured": source_event_pass is not None,
            "manager_source_event_outcomes": manager_source_event_outcomes,
            "manager_source_event_errors": manager_source_event_errors,
            "manager_heartbeat": manager_heartbeat,
            "canary_outcomes": canary_outcomes,
            "canary_errors": canary_errors,
            "canary_reconciliation_configured": canary_reconciler is not None,
            "errors": errors,
            "driver_kind": driver_kind,
            "model_configured": model_configured,
        }

    if manager_messages is not None and manager_messages.agent_for is not None:
        from src.infrastructure.runtime.manager_request_window import manager_request_window

        def native_request_runner() -> dict[str, object]:
            with manager_request_window(tick_request_timeout):
                return runner()

        return native_request_runner
    return runner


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
    deepseek_key = config.deepseek_api_key()
    if not deepseek_key and config._is_prod():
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
        provider = parts._degraded_provider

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
    openai_key = config.openai_api_key()
    embedding_route = parts._embedding_route(required=config._is_prod())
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
        gateway_kwargs["audit_required"] = config._is_prod()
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
        audit_required=config._is_prod(),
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
            if config._is_prod():
                raise RuntimeError("APP_ENV=prod requires KP_APP_DATABASE_URL for OKF reader")
            return None
        conn_factory = config._conn_factory(dsn)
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
    key = config.openai_api_key()
    if not key:
        if config._is_prod():
            raise RuntimeError("APP_ENV=prod requires OPENAI_API_KEY for OKF embedding")
        return None
    from src.infrastructure.okf.embedding import make_gateway_embedder

    route = parts._embedding_route(required=True)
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

    if embedder is not None and config._is_prod():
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
        usage_sink=parts._okf_embed_usage_sink,
        writer_conn_factory=writer_conn_factory,
        embedding_tenant_id=(run_context.identity.tenant_id if run_context is not None else None),
    )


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
    from dataclasses import replace

    from src.domain.interfaces.ports import RunContext, RuntimeControlKnobs, TokenBudget
    from src.infrastructure.model.deepseek_provider import DEFAULT_MODEL

    tenant_id = env_text(OKF_INGEST_TENANT_ENV, "").strip()
    if not tenant_id:
        if config._is_prod():
            raise RuntimeError(
                f"APP_ENV=prod requires {OKF_INGEST_TENANT_ENV} for OKF corpus ingestion"
            )
        _log.warning(
            "%s 미설정 — 코퍼스 인입 어댑터를 조립하지 않는다(임베딩 비용을 귀속시킬 "
            "테넌트가 없다). 적재를 돌리려면 플랫폼 테넌트 id를 지정한다.",
            OKF_INGEST_TENANT_ENV,
        )
        return None

    if parts._embedding_route(required=config._is_prod()) is None:
        return None

    # 🔒 **커넥션 팩토리를 여기서 확정한다 — 없다고 곧장 돌아가지 않는다.**
    #    한 번 `return None`으로 빠져나가게 썼다가 뒤쪽 조립 전체가 조용히 건너뛰어졌다
    #    (`test_the_default_ingest_path_actually_asks_for_a_run_context`가 정확히 그
    #    회귀를 잡았다). 없으면 DSN에서 만들고, 그때도 없을 때만 포기한다.
    if state_conn_factory is None:
        dsn = config.state_db_dsn()
        if not dsn:
            if config._is_prod():
                raise RuntimeError("APP_ENV=prod requires a state DSN for OKF ingest accounting")
            return None
        state_conn_factory = config._conn_factory(dsn)

    identity = replace(
        parts._ingest_identity(
            job_id or uuid.uuid4().hex,
            model_name=os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        ),
        tenant_id=tenant_id,
    )
    provider = build_runtime_policy_provider(
        state_conn_factory, registry=parts.build_runtime_tool_registry(None)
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
            if config._is_prod():
                raise RuntimeError("APP_ENV=prod requires KP_DATABASE_URL for OKF ingestion")
            return None
        conn_factory = config._conn_factory(dsn)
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
            state_dsn = config.state_db_dsn()
            if state_dsn:
                state_conn_factory = config._conn_factory(state_dsn)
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
        ledger = parts._build_platform_corpus_ledger()
    return _build_okf_adapter(
        conn_factory=conn_factory,
        embedder=embedder,
        writer_conn_factory=conn_factory,
        run_context=run_context,
        state_conn_factory=state_conn_factory,
        budget_ledger=ledger,
    )


def build_okf_ingest_callbacks(
    *,
    job_id: str | None = None,
    state_conn_factory: Callable[[], Any] | None = None,
) -> parts.OkfIngestCallbacks | None:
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
    ledger = parts._build_platform_corpus_ledger()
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
    return parts.OkfIngestCallbacks(
        embedding_func=as_lightrag_embedding_func(embedder),
        llm_model_func=build_okf_text_llm_func(
            cast(Any, gateway),
            run_context.policy,
            budget,
            identity=run_context.identity,
        ),
        vision_model_func=parts.build_okf_ingest_vision(
            gateway=gateway,
            policy=run_context.policy,
            budget=budget,
            identity=run_context.identity,
        ),
        embedding_dim=EMBED_DIM,
    )


"""전역 코퍼스 인입의 **누적 지출 상한**(원). runaway backstop 이지 예산 편성이 아니다."""
"""원본 업로드 암호화 보관(D9/A10)의 대칭 키. `pgp_sym_encrypt` 에 그대로 쓴다."""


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
        otel_exporter=(
            trace_exporter if trace_exporter is not None else parts.build_trace_exporter()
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


"""self-host Langfuse의 OTLP 수신 경로(공식 docs, context7 확인 2026-08-15)."""


def trace_sink_ready(counts: Any | None = None) -> bool:
    """readiness 판정(공개 표면) — `create_app` 이 실 카운터를 실어 부른다(D-9).

    `counts` 없이 부르면 `configured_unverified` 까지만 본다(= 예전 동작). 규칙은 하나다.
    """
    return parts._trace_sink_configured(counts)


def build_readiness_probe(
    *,
    reachable: Callable[[str], bool] = parts._postgres_reachable,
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
        dsn = config.state_db_dsn()
        if dsn:
            deps.append(DependencyStatus("state_db", reachable(dsn)))
        elif config._is_prod():
            deps.append(DependencyStatus("state_db", False))
        if config._is_prod():
            deps.append(
                DependencyStatus(
                    "checkpointer",
                    parts._checkpointer_ready(dsn)
                    if checkpointer_ready is None
                    else checkpointer_ready(),
                )
            )
            tenant_catalog_ready = (
                parts._tenant_catalog_ready()
                if admin_tenant_listing_ready is None
                else admin_tenant_listing_ready()
            )
            deps.append(DependencyStatus("tenant_catalog", tenant_catalog_ready))
            dispatcher_ready = (
                False
                if outbox_dispatcher_configured is None
                else parts._readiness_check("outbox_dispatcher", outbox_dispatcher_configured)
            )
            deps.append(DependencyStatus("outbox_dispatcher", dispatcher_ready))
            model_ready = (
                config.deepseek_api_key() is not None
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
                embedding_ready = parts._embedding_route(required=True) is not None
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
                    parts._trace_sink_configured()
                    if trace_sink_configured is None
                    else trace_sink_configured(),
                )
            )
            deps.append(
                DependencyStatus(
                    "mcp_runtime",
                    False
                    if mcp_runtime_configured is None
                    else parts._readiness_check("mcp_runtime", mcp_runtime_configured),
                )
            )
            deps.append(
                DependencyStatus(
                    "sandbox_runtime",
                    False
                    if sandbox_runtime_configured is None
                    else parts._readiness_check("sandbox_runtime", sandbox_runtime_configured),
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
