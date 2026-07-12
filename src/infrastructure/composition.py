"""Composition root — env 기반으로 실 어댑터를 조립한다 (Clean Arch: DI는 여기서만).

도메인/애플리케이션은 포트(`ports.py`)에만 의존하고, 실제 구현 선택·배선은 이 모듈이 한다.
미설정(개발 초기)이면 fake/no-op로 degrade하고, env가 설정되면 실 어댑터로 동작한다.
실 adapter가 더 생기면(ModelGateway·LangGraph 등) 여기에 빌더를 추가한다.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, cast

from src.infrastructure.deploy.contracts import DependencyStatus

if TYPE_CHECKING:
    from src.infrastructure.api.automation import PostgresAutomationService
    from src.infrastructure.api.control_plane import PostgresControlPlaneService
    from src.infrastructure.api.dashboard import PostgresDashboardService
    from src.infrastructure.api.eval_promotion import PostgresEvalPromotionService
    from src.infrastructure.api.growth import PostgresGrowthService
    from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
    from src.infrastructure.api.operations import PostgresOperationsService
    from src.infrastructure.api.pos_webhooks import PostgresPosWebhookService

_log = logging.getLogger(__name__)


def state_db_dsn() -> str | None:
    """운영 State Plane(Postgres RLS) 연결 문자열. 미설정이면 None."""
    return os.environ.get("DATABASE_URL") or os.environ.get("STOREOS_APP_DSN")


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


def build_eval_promotion_service() -> PostgresEvalPromotionService | None:
    """PLAN_11 eval/promotion control plane; DB 미설정 시 API는 fail-closed한다."""
    dsn = state_db_dsn()
    if not dsn:
        return None
    import psycopg

    from src.infrastructure.api.eval_promotion import PostgresEvalPromotionService

    return PostgresEvalPromotionService(lambda: psycopg.connect(dsn))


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


def openai_api_key() -> str | None:
    """OpenAI 키(env 전용). 미설정이면 None → ModelGateway degrade."""
    return os.environ.get("OPENAI_API_KEY")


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


def _ingest_identity(job_id: str) -> Any:
    """인입 워커용 최소 RuntimeIdentity. vision/모델 호출 메타용.

    trace_id/run_id 등 잡-스코프 필드는 호출자 주입 `job_id`로 유일화한다(감사 infra-mod-okf-10:
    상수면 동시 인입 잡의 trace가 뭉친다). 내부에서 시각/난수를 만들지 않아 결정적·테스트가능하다 —
    실 워커는 composition에서 잡당 고유 id를 주입한다.
    """
    from src.domain.interfaces.ports import RuntimeIdentity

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
        prompt_version="p1",
        agent_version="a1",
        model_name="gpt-4o",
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

        identity = _ingest_identity(job_id or uuid.uuid4().hex)
    gateway = StaticModelGateway(provider=make_openai_vision_provider(api_key=key, model=model))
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


class _NoOpSensor:
    """Phase 7 sensor 레지스트리 전까지의 기본 sensor — tool 의도 없는 read no-op (F-D-3 6.4).

    capability별 실 sensor(mon03/exe01/peo01/peo02→use case)는 Phase 7(F-D-4)에서 레지스트리로
    교체한다. 그 전까지 기본 /tick은 정책·budget·게이트는 구동하되 외부효과 없는 no-op로 완료한다.
    """

    def observe(self, identity: Any, scope: Any) -> Any:
        from src.domain.interfaces.ports import Observation

        return Observation(capability="", summary_ref="noop:default", signals={})


def _default_graph_driver(conn_factory: Callable[[], Any]) -> Any:
    """`/tick` 기본 driver — capability HITL 그래프(sense→decide→stage→gate→consume_resume→act).

    F-D-4: 실 driver 조립 — `build_model_gateway()`(OPENAI 키 있으면 실 provider, 없으면 degraded,
    어느 쪽이든 privacy/budget/정책 게이트는 실제 구동) + capability sensor 레지스트리(mon03/exe01/
    peo01/peo02, 미매핑은 no-op fallback) + StaticToolPolicyGateway + StaticPolicyProvider(deny-all=
    안전 기본). read는 즉시 done, write(propose)는 park(durable HITL). PG 어댑터(approval stage·
    nonce 단일소비·outbox·tri-state resume_resolver)는 `build_capability_driver`가 조립.
    """
    from src.application.capability_tick import CapabilityTickService
    from src.application.run_context import RunContextResolver
    from src.infrastructure.kernel.capability_sensors import CapabilitySensorRegistry
    from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider
    from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
    from src.infrastructure.runtime.graph_driver import build_capability_driver

    service = CapabilityTickService(
        sensor=_NoOpSensor(),  # capability 미매핑(레지스트리 resolve None) 시 fallback
        model_gateway=cast(Any, build_model_gateway()),  # 키 유무와 무관히 게이트·budget 구동
        tool_policy=StaticToolPolicyGateway(),
    )
    ctx_resolver = RunContextResolver(
        run_store=PostgresRunStateStore(conn_factory), policy_provider=StaticPolicyProvider()
    )
    return build_capability_driver(
        service=service,
        ctx_resolver=ctx_resolver,
        conn_factory=conn_factory,
        checkpointer=build_graph_checkpointer(state_db_dsn()),
        sensor_resolver=CapabilitySensorRegistry().resolve,
    )


def _list_tenant_ids(admin_factory: Callable[[], Any]) -> list[str]:
    conn = admin_factory()
    try:
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute("SELECT id FROM tenants")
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


def _admin_tenant_listing_ready() -> bool:
    admin_dsn = os.environ.get("STOREOS_ADMIN_DSN")
    if not admin_dsn:
        return False
    try:
        return bool(_list_tenant_ids(_conn_factory(admin_dsn)))
    except Exception as exc:  # noqa: BLE001 -- readiness reports unhealthy, not traceback.
        _log.warning("admin tenant listing readiness failed: %s", exc)
        return False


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
    return os.environ.get("APP_ENV", "dev")


def _is_prod() -> bool:
    return _app_env() == "prod"


def build_tick_auth_secret() -> str | None:
    """POST /tick app-level 인증 시크릿(TICK_SHARED_SECRET) — composition root에서만 env 조회.

    미설정이면 None(dev open). prod인데 미설정이면 fail-closed로 시작을 막는다.
    """
    secret = os.environ.get("TICK_SHARED_SECRET") or None
    if secret is None and _is_prod():
        raise RuntimeError("APP_ENV=prod requires TICK_SHARED_SECRET for /tick")
    return secret


def build_tick_runtime(
    *,
    app_factory: Callable[[], Any] | None = None,
    admin_factory: Callable[[], Any] | None = None,
    driver: Callable[..., Any] | None = None,
    dispatcher: Callable[[str], str] | None = None,
    worker_id: str = "tick-local",
) -> Callable[[], dict[str, object]] | None:
    """`/tick` 런타임 조립 (PLAN_34 §3.2 · IMPL_TRAJECTORY A4).

    테넌트별 GucTenantScope로 run_tick을 순회 구동한다(RLS — 각 run/checkpoint를 소속 테넌트로
    격리). app DSN 미설정(개발)이면 None → `/tick`은 503. admin DSN 미설정 시 app factory로 대체.
    driver/dispatcher 미주입 시 Phase A seam(완료-1스텝)·no-op dispatcher. service-role 전역 워커·
    DSN pooler/직결 분리는 실 배포(PLAN_34 §3.6)에서 확정.
    """
    prod = _is_prod()
    if app_factory is None:
        app_dsn = state_db_dsn()
        if not app_dsn:
            return None
        app_factory = _conn_factory(app_dsn)
    if admin_factory is None:
        admin_dsn = os.environ.get("STOREOS_ADMIN_DSN")
        if admin_dsn:
            admin_factory = _conn_factory(admin_dsn)
        elif prod:
            raise RuntimeError("APP_ENV=prod requires STOREOS_ADMIN_DSN for /tick")
        else:
            admin_factory = app_factory
    if dispatcher is None and prod:
        raise RuntimeError("APP_ENV=prod requires a real /tick dispatcher")

    drive: Any = driver or _default_graph_driver(app_factory)
    relay: Any = dispatcher or (lambda ref: "ok")
    # 관측(F-D-4): /tick 응답에 driver 종류·모델 구성 여부 노출(거짓 GREEN 진단·운영 가시성).
    # driver 주입=injected, 미주입=실 capability 그래프. model_configured=실 provider 키 유무.
    driver_kind = "injected" if driver is not None else "capability"
    model_configured = openai_api_key() is not None

    def runner() -> dict[str, object]:
        from src.infrastructure.kernel.run_queue import PostgresRunQueue
        from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
        from src.infrastructure.outbox.worker import OutboxService
        from src.infrastructure.persistence.tenant_scope import GucTenantScope
        from src.infrastructure.runtime.tenant_quota import PostgresTenantRunQuota
        from src.infrastructure.runtime.tick import run_tick

        queue = PostgresRunQueue(app_factory)
        run_store = PostgresRunStateStore(app_factory)
        outbox = OutboxService(app_factory)
        quota = PostgresTenantRunQuota(app_factory)
        tenant_ids = _list_tenant_ids(admin_factory)
        errors: list[str] = []
        if not tenant_ids:
            # F-H: admin DSN 미설정 시 app role(RLS)이 0행을 반환해 자율 루프가 조용히 무효화될 수
            # 있다. 0개를 경보로 표면화(정상적으로 0일 수도 있으나 silent skip은 금지).
            _log.warning(
                "tick: 처리할 테넌트 0개 — admin DSN(STOREOS_ADMIN_DSN) 미설정으로 RLS가 "
                "tenants를 마스킹했는지 확인 필요(또는 미등록)"
            )
        if not tenant_ids and prod:
            errors.append("__tenant_enumeration_empty__")
        quota_denied: list[str] = []

        def _run_one(tid: str) -> Any:
            report = run_tick(
                queue=queue,
                run_store=run_store,
                outbox=outbox,
                quota=quota,
                driver=drive,
                dispatcher=relay,
                scope=GucTenantScope(tid),
                worker_id=worker_id,
            )
            quota_denied.extend(report.quota_denied)
            return report

        advanced, completed, dispatched, tenant_errors = _run_tenants(tenant_ids, _run_one)
        errors.extend(tenant_errors)
        return {
            "tenants": len(tenant_ids),
            "advanced": advanced,
            "completed": completed,
            "dispatched": dispatched,
            "quota_denied": quota_denied,
            "errors": errors,
            "driver_kind": driver_kind,
            "model_configured": model_configured,
        }

    return runner


def _degraded_provider(_payload: object) -> str:
    """키 미설정(개발) 시 no-op provider — 외부 호출 없음."""
    return ""


def build_model_gateway() -> object:
    """ModelGateway 조립. OPENAI_API_KEY 있으면 OpenAI provider 주입, 없으면 degrade.

    privacy/redaction/allowlist 강제는 StaticModelGateway가 담당하고, provider는 전송만 한다
    (Clean Arch: DI는 여기 composition root에서만). 실 provider는 make_resilient_provider로 감싸
    transient(429/5xx/timeout) 재시도 + 선택 fallback을 적용한다(감사 R1·F-F).
    모델/폴백은 env로 조정: OPENAI_MODEL(기본 gpt-4o-mini), OPENAI_FALLBACK_MODEL(설정 시만 폴백).
    """
    from src.infrastructure.model.gateway import StaticModelGateway

    key = openai_api_key()
    if not key:
        if _is_prod():
            raise RuntimeError("APP_ENV=prod requires OPENAI_API_KEY for ModelGateway")
        return StaticModelGateway(provider=_degraded_provider)
    from src.infrastructure.model.openai_provider import make_openai_provider
    from src.infrastructure.model.resilient_provider import make_resilient_provider
    from src.infrastructure.okf.embedding import make_openai_embedder

    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    primary = make_openai_provider(api_key=key, model=model)
    fallback_model = os.environ.get("OPENAI_FALLBACK_MODEL")
    fallback = make_openai_provider(api_key=key, model=fallback_model) if fallback_model else None
    embedding_model = os.environ.get("KP_EMBEDDING_MODEL", "text-embedding-3-small")
    embed_text = make_openai_embedder(api_key=key, model=embedding_model)
    return StaticModelGateway(
        provider=make_resilient_provider(primary, fallback=fallback),
        embedding_provider=lambda payload: embed_text(str(payload.get("text", ""))),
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
    writer_conn_factory: Callable[[], Any] | None = None,
) -> object | None:
    """OKF Knowledge Plane 어댑터 조립 (PLAN_32 · TRAJECTORY C3 · PLAN_38 9B).

    kp-db(AGE+pgvector) + OpenAI 임베딩으로 AgeOKFAdapter를 배선한다. reader=KP_APP_DATABASE_URL
    (kp_app, NOBYPASSRLS — read마다 GUC로 self+global 격리), writer=KP_DATABASE_URL(service-role,
    전역/corpus 쓰기 RLS 우회). KP_APP 미설정 시 writer DSN fallback(로컬). KP_DATABASE_URL 또는
    OPENAI_API_KEY 미설정이면 None(degrade). embedder/conn_factory 주입 가능(테스트).
    """
    from src.infrastructure.okf.age_adapter import AgeOKFAdapter

    if conn_factory is None:
        kp_writer_dsn = os.environ.get("KP_DATABASE_URL")
        if not kp_writer_dsn:
            return None
        kp_reader_dsn = os.environ.get("KP_APP_DATABASE_URL")
        if not kp_reader_dsn:
            if _is_prod():
                raise RuntimeError("APP_ENV=prod requires KP_APP_DATABASE_URL for OKF reader")
            kp_reader_dsn = kp_writer_dsn
        conn_factory = _conn_factory(kp_reader_dsn)
        if writer_conn_factory is None:
            writer_conn_factory = _conn_factory(kp_writer_dsn)
    if embedder is None:
        key = openai_api_key()
        if not key:
            return None
        from src.domain.interfaces.ports import PolicySnapshot, TokenBudget
        from src.infrastructure.okf.embedding import make_gateway_embedder

        policy = PolicySnapshot(
            tenant_id="",
            snapshot_hash="okf-embedding",
            policy_version="pv1",
            tool_registry_version="tr1",
            model_policy_version="mp1",
            tool_policy_version="tp1",
            budget_policy_version="bp1",
            approval_policy_version="ap1",
            data_classification_policy_ref="dc1",
            redaction_policy_ref="rd1",
            trace_policy_ref="trp1",
            provider_allowlist=("openai",),
        )
        budget = TokenBudget(max_input_tokens=8192, max_output_tokens=0, max_cost_krw=10000)
        embedder = make_gateway_embedder(
            gateway=cast(Any, build_model_gateway()),
            policy=policy,
            budget=budget,
            identity=_ingest_identity("okf-embedding"),
            data_class="internal",
            allowed_provider_transfer=True,
        )
    return AgeOKFAdapter(
        conn_factory,
        embedder=embedder,
        usage_sink=_okf_embed_usage_sink,
        writer_conn_factory=writer_conn_factory,
    )


def build_knowledge_retrieval(
    *, okf_adapter: Any = None, conn_factory: Callable[[], Any] | None = None
) -> object | None:
    """capability 검색 라우팅 use case 조립 (PLAN_38 9B sec-okf-corpus).

    노드는 adapter.search를 직접 호출하지 말고 이 use case에 위임한다 — 검색측 injection 게이트
    (quarantine/block 제외)를 단일 경로로 강제. OKF 어댑터 미가용(KP/키 미설정)이면 None.
    """
    from src.application.use_cases.okf_retrieval import RetrieveKnowledgeUseCase
    from src.domain.interfaces.ports import OKFPort

    adapter = (
        okf_adapter if okf_adapter is not None else build_okf_adapter(conn_factory=conn_factory)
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
            admin_ready = (
                _admin_tenant_listing_ready()
                if admin_tenant_listing_ready is None
                else admin_tenant_listing_ready()
            )
            deps.append(DependencyStatus("admin_tenant_listing", admin_ready))
            dispatcher_ready = (
                os.environ.get("TICK_OUTBOX_DISPATCHER", "").lower()
                in {"http", "kakao", "discord", "real"}
                if outbox_dispatcher_configured is None
                else outbox_dispatcher_configured()
            )
            deps.append(DependencyStatus("outbox_dispatcher", dispatcher_ready))
            model_ready = (
                openai_api_key() is not None
                if model_gateway_configured is None
                else model_gateway_configured()
            )
            deps.append(DependencyStatus("model_gateway", model_ready))
        return deps

    return probe
