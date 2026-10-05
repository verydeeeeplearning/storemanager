"""로컬 개발 전용 API 진입점 — 실 DB 데이터로 마이파이소 웹을 띄우기 위한 것.

## 왜 별도 진입점인가

프로덕션이 import 하는 것은 `src.infrastructure.api.main:app` **하나**이고, 그 모듈 레벨
조립은 `product_identity_resolver` 를 넘기지 않는다(`main.py` 끝). 그래서 여기서
`create_app(product_identity_resolver=...)` 를 호출해도 프로덕션 경로는 이 파일의 존재조차
모른다. 같은 배선을 `test/integration/test_next_bff_fastapi_pg.py` 가 실 uvicorn + 실
Postgres 로 이미 관통시키고 있다 — 새로 발명한 구조가 아니다.

## 이 파일이 인증을 우회한다 — 그래서 3겹으로 막는다

1. **배포 이미지에 실리지 않는다.** `deploy/api/Dockerfile` 은 `scripts/` 를 통째로
   복사하지 않고 **파일 단위 허용목록**으로 5개만 복사한다. 이 파일은 그 목록에 없다.
2. **`APP_ENV=prod` 면 조립 자체가 죽는다.** 호출 시점이 아니라 **생성 시점**에 거부한다 —
   `onboarding_mock.py` 의 `_refuse_in_prod` 와 같은 이유다. 조립이 성공해 버리면 그
   프로세스는 이미 "아무나 점주가 되는 서버"로 기동한 뒤다.
3. **토큰은 상수 하나만 통과한다.** 나머지는 `jwt.InvalidTokenError` 로 던져 기존 401
   경로를 그대로 탄다. "아무 토큰이나 통과"가 아니다.

`test/unit/test_local_dev_api_guard.py` 가 1·2를 코드로 고정한다.

## 사용

    STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=<admin dsn> \
        uv run python scripts/db/migrate_storeos.py
    DATABASE_URL=postgresql://app:app@127.0.0.1:5433/storeos_dev \
        uv run python scripts/dev/run_local_dev_api.py

웹은 `web/.env.local` 에 `STOREOS_API_URL=http://127.0.0.1:8080` 과 `E2E_MOCK=1` 을 둔다.
⚠️ `storeos_e2e_branch` 쿠키는 **심지 않는다** — 심으면 고정 fixture 로 단락해 실 DB 를
타지 않는다(그러면 이 스크립트를 띄운 의미가 없다).
"""

from __future__ import annotations

import os
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# E402: 위 `sys.path` 삽입 뒤에 와야 한다 — 이 스크립트는 레포 루트 밖에서도 실행된다.
import jwt  # noqa: E402
from src.application.use_cases.product_actions import ProductIdentity  # noqa: E402
from src.infrastructure.api.feature_flags import (  # noqa: E402
    PLAN40_FEATURE_FLAGS,
    Plan40FeatureFlags,
)
from src.infrastructure.app_env import is_prod  # noqa: E402

# 웹의 `/api/test/session` 이 발급하는 더미 accessToken 과 같은 값이어야 한다.
# 다르면 웹은 로그인된 것처럼 보이는데 백엔드는 401 을 준다 — 지금까지가 정확히 그 상태였다.
DEV_BEARER_TOKEN = "e2e-mock-access-token"

DEV_TENANT_ID = "11111111-1111-1111-1111-111111111111"
# 🔴 **UUID 여야 한다** (2026-08-21 실측). 예전 값 `"local-dev-owner"` 는 사람이 읽기
#    좋았지만, `approval_requests.requester_actor_id` 가 **uuid 컬럼**이라
#    `WHERE requester_actor_id <> %s` 에서 Postgres 가 문자열을 uuid 로 캐스팅하다 죽었다
#    (`GET /v1/approvals` 500 · `invalid input syntax for type uuid`).
#    운영에서는 actor_id 가 Supabase 사용자 UUID 라 이 경로가 멀쩡하다 — 즉 **로컬 상수만
#    운영과 모양이 달라서 생긴 결함**이었고, 그래서 pytest 도 CI 도 잡지 못했다.
DEV_ACTOR_ID = "00000000-0000-4000-8000-0000000000a1"

LOCAL_DEV_DATABASES = frozenset(
    {"storeos_dev", "storeos_live", "storeos_qa", "storeos_dev_plan68_e2e"}
)
"""파괴적 스크립트(시드·리셋)가 손대도 되는 DB 이름 — **정확히 이 집합**.

`storeos_qa` 는 QA 라운드 전용이다(2026-08-24). 데모 시드(`storeos_dev`)와 등록 flow
하네스(`storeos_live`)가 서로를 파괴한 전례가 있어, QA 는 **자기 DB 를 따로 쓴다**.
`storeos_dev_plan68_e2e`는 PLAN68 매니저 E2E 전용이며 pytest DB와 분리한다.

🔒 `storeos` 는 pytest 공유 DB 다. 다른 세션의 `pg_migrated` 가 `DROP SCHEMA public
   CASCADE` 를 실행하므로 절대 섞지 않는다.
🔒 접두사(`startswith`)로 검사하지 않는다 — `storeos_dev_backup` 같은 이름이 조용히
   통과한다. 정확한 이름 집합이 정본이다.
🔴 `storeos_live` 는 **라이브 E2E 전용**이다. 라이브 리셋이 구독·F05 근거를 테넌트 단위로
   지우므로 데모(`storeos_dev`)와 같은 DB 에 둘 수 없다(실측 2026-08-22, 두 번 파괴).
"""

DEV_INVITEE_TOKEN = "e2e-mock-invitee-token"
"""초대받는 사람의 더미 토큰 (PLAN_54 C4 Phase 2).

🔒 **점주 토큰과 반드시 달라야 한다.** 같으면 수락이 점주 계정으로 들어가
   `already_in_another_tenant` 로 막히고, `users.tenant_id` 는 NOT NULL 단일값이라
   **되돌릴 수 없다**(`[[auto-provisioning-door-conflict]]`).
"""

DEV_STAFF_B_TOKEN = "e2e-mock-staff-b-token"
"""HQ04 only: the second store's distinct staff principal, never a production JWT."""

DEV_STAFF_B_ACTOR_ID = "00000000-0000-4000-8000-0000000000d2"
DEV_STAFF_B_STORE_ID = "66666666-6666-4666-8666-666666666622"

DEV_MANAGER_TOKEN = "e2e-mock-manager-token"
"""HQ02 browser E2E 전용 store_manager 더미 토큰. 실 JWT 정책에는 쓰지 않는다."""

DEV_INVITEE_ACTOR_ID = "00000000-0000-4000-8000-0000000000b1"
"""아직 어느 테넌트에도 없는 사람. 수락이 `users` 행을 **처음** 만든다."""

DEV_MANAGER_ACTOR_ID = "00000000-0000-4000-8000-0000000000c1"
"""HQ02 browser E2E 전용 매장 관리자 actor. staff actor 와 달라야 한다."""

DEV_STORE_ID = "22222222-2222-4222-8222-222222222222"
"""시드가 쓰는 **첫 매장 id**. 🔴 신원에는 싣지 않는다 — 아래를 보라."""


class LocalDevResolverInProduction(RuntimeError):
    """prod 에서 로컬 개발용 신원 해석기를 조립하려 했다."""


def build_local_dev_identity_resolver(env: Mapping[str, str] | None = None):
    """더미 토큰 하나를 고정 점주 신원으로 바꾸는 해석기.

    🔒 **생성 시점에 prod 를 거부한다.** 반환된 함수를 부를 때 검사하면, 이미 조립을 마친
       프로세스가 살아 있는 채로 요청마다 실패하게 된다 — 그건 기동을 막은 것이 아니다.
    """
    if is_prod(env):
        raise LocalDevResolverInProduction(
            "run_local_dev_api is a development-only entrypoint and must never assemble in prod"
        )

    # 🔴 **`store_id` 는 `None` 이다** (2026-08-21 실측으로 되돌림). 예전에는 여기에
    #    `DEV_STORE_ID` 를 실었는데, 그러면 로컬 점주가 **매장 하나에 묶인 신원**이 된다.
    #    `finance`·`grants`·`growth`·`operation_sessions` 의 `_require_access` 가
    #    `identity.store_id != store_id` 로 막으므로, 12개 매장 중 **11개가 403** 이었다.
    #
    #    증상은 원인과 닮지 않았다: `/store` 허브는 *"사용 가능"* 이라 적어 놓고(그 판정은
    #    `entitlements()` 가 하는데 이 필드를 보지 않는다) 눌러 들어가면
    #    *"이 기능을 사용할 수 없습니다"* 가 떴다 — 두 화면이 서로를 반박했다.
    #
    # 🔒 **운영과 모양을 맞춘 것이다.** `supabase_jwt.verify` 는 `app_metadata.store_id` 가
    #    없으면 `None` 을 넣고, 점주 가입 경로는 그 값을 싣지 않는다
    #    (`ports/onboarding.py`: *"가입 경로(owner)는 아직 매장이 없어 `None` 을 넘긴다"*).
    #    `authz.TENANT_WIDE_ROLES_DEFAULT` 의 결정도 같다 — **점주는 테넌트 전 매장을 본다.**
    #    즉 이건 로컬 상수만 운영과 달라서 생긴 결함이었고, 그래서 pytest 도 CI 도
    #    잡지 못했다(`DEV_ACTOR_ID` 가 uuid 가 아니어서 생겼던 결함과 같은 모양이다).
    #
    # ⚠️ 매장 검사를 끈 것이 아니다. `require_store_in_scope` 는 스코프 판정을 건너뛴
    #    뒤에도 `require_store_exists` 로 **테넌트 경계를 그대로 확인**한다.
    # 🔴 **합류한 직원도 신원을 받아야 한다** (PLAN_54 C6 Phase 7, 실측 2026-08-23).
    #
    #    여기가 점주 하나만 알던 동안 **직원 화면 전체가 로컬에서 걸을 수 없었다.**
    #    `/work/schedule` 은 `/api/stores` → `/api/schedules/me` 순으로 부르는데 첫 호출이
    #    401 로 죽어 화면에는 *"근무표를 불러오지 못했습니다"* 만 떴다. 즉 증상이 인증이
    #    아니라 **장애**처럼 보였고, C6 Phase 3 이 연 직원 입력 창은 만들어진 뒤 한 번도
    #    브라우저에서 열린 적이 없었다.
    #
    # 🔒 **운영과 모양을 맞춘 것이다** — user-scope 해석기가 두 토큰을 받는 것과 같은 이유.
    #    합류가 끝나면 그 사람은 `tenant_memberships` 를 가진 진짜 구성원이고, 운영에서는
    #    테넌트·`role=staff` 가 실린 JWT 를 받아 **같은 문을 지난다.** 로컬만 그 문을 닫아
    #    두면 로컬에서만 나는 결함이 생기고, pytest·CI 는 그것을 영원히 보지 못한다.
    #
    # ⚠️ 권한을 넓힌 것이 아니다 — 역할이 `staff` 라 RBAC 게이트는 그대로 걸린다.
    #
    # 🔴 **직원은 점주와 반대로 `store_id` 를 싣는다.** 위에서 점주가 `None` 인 것과
    #    모순처럼 보이지만 둘 다 운영 모양이다: 점주는 tenant-wide 라 매장에 묶이지
    #    않고(`TENANT_WIDE_ROLES_DEFAULT`), 직원은 **자기 매장 범위**다. 실제로
    #    `schedules._self_access` 는 `identity.store_id != store_id` 를 직접 비교하므로,
    #    `None` 을 실으면 직원 창은 열리는 즉시 403 이 된다 — 그리고 그 403 은 화면에
    #    *"이 매장의 근무표를 볼 권한이 없습니다"* 로 보여 **초대가 잘못된 것처럼** 읽힌다
    #    (실측 2026-08-23 — `08` 이 이 자리에서 빨개졌다).
    identities = {
        DEV_BEARER_TOKEN: ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", None),
        DEV_INVITEE_TOKEN: ProductIdentity(
            DEV_TENANT_ID, DEV_INVITEE_ACTOR_ID, "staff", DEV_STORE_ID
        ),
        DEV_MANAGER_TOKEN: ProductIdentity(
            DEV_TENANT_ID, DEV_MANAGER_ACTOR_ID, "store_manager", DEV_STORE_ID
        ),
        DEV_STAFF_B_TOKEN: ProductIdentity(
            DEV_TENANT_ID, DEV_STAFF_B_ACTOR_ID, "staff", DEV_STAFF_B_STORE_ID
        ),
    }

    def resolve(token: str) -> ProductIdentity:
        identity = identities.get(token)
        if identity is None:
            # 기존 401 경로를 그대로 쓴다 — 여기서 새 실패 형태를 만들지 않는다.
            raise jwt.InvalidTokenError("local dev resolver accepts only the fixed dev tokens")
        return identity

    return resolve


def build_local_dev_user_scope_resolver(env: Mapping[str, str] | None = None):
    """초대 수락(user-scope) 신원 해석기 (PLAN_54 C4 Phase 2).

    🔴 **이것이 없으면 로컬에서 초대를 수락할 수 없다.** 수락 라우트는 `invitee(request)`
       로 user-scope 신원을 요구한다 — 수락자는 아직 테넌트가 없어서 tenant-scope 문을
       지날 수 없기 때문이다(그것이 초대의 정의다). `create_app` 은 인자가 없으면
       **조용히** 실 Supabase 해석기로 채우므로, 로컬 수락 요청은 인증에서 죽는다.

    🔒 **운영과 같은 모양이다.** 운영에서는 하나의 `SupabaseJWTVerifier` 가 두 스코프를
       모두 검증한다(`verify` / `verify_user_scope`). 그래서 여기서도 점주 토큰을 함께
       받는다 — 한쪽만 받게 만들면 로컬만 운영과 달라지고, 그 차이는 로컬에서만 나는
       결함이 되어 pytest·CI 가 영원히 못 본다.
    """
    if is_prod(env):
        raise LocalDevResolverInProduction(
            "run_local_dev_api is a development-only entrypoint and must never assemble in prod"
        )

    from src.application.use_cases.workspace_provisioning import UserScopeIdentity

    actors = {
        DEV_BEARER_TOKEN: DEV_ACTOR_ID,
        DEV_INVITEE_TOKEN: DEV_INVITEE_ACTOR_ID,
    }

    def resolve(token: str) -> UserScopeIdentity:
        actor_id = actors.get(token)
        if actor_id is None:
            # 기존 401 경로를 그대로 쓴다 — 여기서 새 실패 형태를 만들지 않는다.
            raise jwt.InvalidTokenError("local dev resolver accepts only the fixed dev tokens")
        # 🔒 로컬 개발에는 공급자가 없다. 두 값이 같은 것이 그 사실의 정확한 표현이며,
        #    Supabase 어댑터도 같은 이유로 같은 값을 넣는다(그쪽 사용자 id 가 UUID 다).
        return UserScopeIdentity(actor_id=actor_id, subject=actor_id)

    return resolve


class LocalDevAuthDirectory:
    """인증 디렉터리 대역 — Supabase 대신 **받은 값을 남긴다** (PLAN_54 C4 Phase 2).

    🔴 운영에서 이 포트는 `app_metadata` 에 소속을 적는다. 적지 못하면 DB 에는 직원인데
       토큰은 영원히 그 사실을 모르는 계정이 남으므로, 실물은 실패 시 **예외를 올려
       트랜잭션을 되돌린다**(`AuthDirectoryPort` docstring).

    🔒 로컬에는 Supabase 가 없다. 그런데 **아무 말 없이 성공만 하면 대역이 실물보다
       관대해진다.** 그래서 받은 값을 기록한다 — 로컬 신원은 `build_local_dev_*_resolver`
       가 고정 매핑으로 만들므로 그 기록이 실제로 소비되지는 않지만, 무엇이 적혔어야
       하는지가 남는다.

    ⚠️ 그래서 이 대역이 도는 경로는 실물의 **롤백 갈래를 증명하지 못한다.** 그 갈래는
       `test_staff_invitations_pg.py::test_a_directory_failure_rolls_back_the_membership`
       가 실패를 주입해 따로 지킨다.
    """

    def __init__(self) -> None:
        self.assignments: list[tuple[str, str, str, str | None]] = []

    def assign_tenant(
        self, *, subject: str, tenant_id: str, role: str, store_id: str | None = None
    ) -> None:
        # 🔴 인자 이름이 `subject` 인 것은 계약이다(D63-02). 대역이 옛 이름으로 남으면
        #    로컬에서만 `TypeError` 가 나고, 그것은 가입 트랜잭션 안에서 나므로 화면에는
        #    "가입 실패" 로만 보인다.
        self.assignments.append((subject, tenant_id, role, store_id))


def build_local_dev_invitation_acceptance(env: Mapping[str, str] | None = None):
    """초대 미리보기·수락 서비스 (PLAN_54 C4 Phase 2).

    🔴 **이것이 없으면 초대 화면 전체가 503 이다.** `composition` 의 빌더는 서비스 DSN 에
       더해 `SUPABASE_URL` 과 서비스 롤 키를 요구하고, 로컬에는 그것이 없다. `create_app`
       은 인자가 없으면 **조용히** 그 빌더로 채우므로 미리보기조차 열리지 않는다 —
       화면에는 *"초대장을 확인하지 못했습니다"* 만 뜬다(라이브 E2E 로 발견).
    """
    if is_prod(env):
        raise LocalDevResolverInProduction(
            "run_local_dev_api is a development-only entrypoint and must never assemble in prod"
        )

    from src.infrastructure.api.invitations import PostgresInvitationAcceptanceService
    from src.infrastructure.composition import ServiceConnFactory, resolve_service_dsn

    service_dsn = resolve_service_dsn()
    if not service_dsn:
        # 🔒 조용히 None 을 돌려주지 않는다 — 그러면 다시 503 이고, 원인이 화면에 드러나지
        #    않는다. 로컬 진입점은 무엇이 없는지 말하고 죽는 편이 낫다.
        raise SystemExit(
            "STOREOS_SERVICE_DSN 이 필요하다 — 초대 수락은 아직 테넌트가 없는 사람의 "
            "`users` 행을 만들어야 해서 service role 로 돈다"
        )
    return PostgresInvitationAcceptanceService(
        ServiceConnFactory(service_dsn),
        auth_directory=LocalDevAuthDirectory(),
    )


def build_local_dev_feature_flags() -> Plan40FeatureFlags:
    """제품 플래그만 켠다.

    🔒 **커넥터 플래그는 끈 채로 둔다.** 그쪽은 카카오 발송·발주 전송 같은 **외부 쓰기**의
       관문이다. 로컬에서 화면을 보려고 켠 스위치가 바깥으로 나가는 문까지 여는 일은
       없어야 한다. 화면을 막고 있는 것은 제품 플래그 쪽이다.
    """
    return Plan40FeatureFlags({name: True for name in PLAN40_FEATURE_FLAGS})


LOCAL_DEPLOYMENT_ID = "local-dev"
"""로컬 manifest 의 `deployment_id` = `SERVICE_VERSION`. 파서가 둘의 일치를 요구한다."""

LOCAL_ARTIFACT_REF = "local-v1"

LOCAL_MODEL_NAME = "deepseek-v4-flash"
"""manifest 아티팩트와 `model_versions.model_name` 이 **같아야** 라우트가 해석된다."""


def _nonblank(value: str | None) -> str | None:
    """빈 문자열을 **미설정으로 본다.**

    🔴 `.env` 는 `KEY=` 형태로 키만 두고 값을 비워 둘 수 있고, 그 상태는 `setdefault` 를
       무력화한다. 여기서 한 번 정규화해 두면 아래 세 갈래가 같은 규칙을 쓴다.
    """
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def local_runtime_artifacts(*, include_manager: bool = False) -> list[dict[str, str]]:
    """로컬에서 띄우는 아티팩트 목록 — 운영과 같은 5개 capability.

    🔒 `executable_digest` 를 넣지 않는다. 그것은 조립이 이 트리에서 **계산**한다.

    `include_manager=True` 는 PLAN68 M1 로컬 시연(`run_manager_demo.py`)만 쓴다. mgr01 은
    카탈로그에서 staged 이므로 기본 목록에 넣지 않고, 시연이 개발 한정 허가와 함께 연다.
    """
    from src.domain.services.capability_catalog import (
        AGENT_RUN_CAPABILITY_IDS,
        STAGED_ADMISSION_CANDIDATES,
    )

    capabilities = set(AGENT_RUN_CAPABILITY_IDS)
    if include_manager:
        capabilities |= STAGED_ADMISSION_CANDIDATES
    return [
        {
            "artifact_ref": LOCAL_ARTIFACT_REF,
            "capability": capability,
            "graph_version": "graph-v1",
            "prompt_version": "prompt-v1",
            "agent_version": "agent-v1",
            "model_name": LOCAL_MODEL_NAME,
            "tool_registry_version": "tools-v1",
            "model_policy_version": "model-policy-v1",
            "policy_version": "policy-v1",
            "okf_commit_sha": "okf-v1",
            "ruleset_version": "rules-v1",
        }
        for capability in sorted(capabilities)
    ]


def refresh_runtime_routes(cur: Any) -> int:
    """로컬 라우트의 `executable_digest` 를 **지금 트리**에 맞춘다.

    ## 🔴 소스를 한 줄만 고쳐도 제품이 죽는다

    `model_versions.version_bundle.executable_digest` 는 시드할 때의 트리 해시다. 그런데
    `current_executable_digest()` 는 **소스에서 계산**되므로, 코드를 한 줄 고치는 순간
    라우트와 manifest 가 갈라진다. 그러면 run 을 만드는 모든 제품 동작이 죽는다 —
    확정 승인 요청이 `500 internal_error` 를 냈고(2026-08-23), 리허설 R5 는
    *"집행 연결이 열리지 않았습니다 — 실행 연결 없음"* 으로 빨개졌다(2026-08-25).
    **둘 다 제품 결함처럼 생겼다.**

    ⚠️ **다시 시드해도 낫지 않는다.** `seed_local_dev.py` 의 INSERT 는
       `WHERE NOT EXISTS (… version=artifact_ref)` 라 이미 있는 행을 건드리지 않는다.
       그래서 갱신은 **리셋**(출발 상태를 만드는 자리)에서 한다.

    🔒 **여기가 임자다.** 처음엔 `reset_live_e2e.py` 안에만 있었고, 그래서
       `storeos_live` 만 지켜졌다 — 데모·리허설이 쓰는 `storeos_dev` 는 무방비였다.
       사본을 하나 더 만들면 다음에 한쪽만 고쳐지고 **둘 다 맞아 보인다.**

    🔒 운영에서 이 핀은 **안전 장치**다(배포에 없는 아티팩트로 run 을 만들지 않는다).
       여기서 하는 일은 그것을 끄는 것이 아니라, 배포가 하는 일 — 새 빌드에 맞춰 라우트를
       갱신하는 것 — 을 dev DB 에서 대신하는 것이다.
    """
    from src.infrastructure.runtime.executable_digest import current_executable_digest

    digest = current_executable_digest()
    cur.execute(
        "UPDATE model_versions SET version_bundle="
        "jsonb_set(version_bundle,'{executable_digest}',to_jsonb(%s::text)) "
        "WHERE tenant_id=%s AND version_bundle->>'executable_digest' IS DISTINCT FROM %s",
        (digest, DEV_TENANT_ID, digest),
    )
    return cur.rowcount


def enable_local_run_producer(
    env: dict[str, str] | None = None, *, include_manager: bool = False
) -> str:
    """`graph_runs` 생산자를 로컬에서 **켠다** (PLAN_54 C3 Phase 5).

    🔴 이것이 없으면 `build_product_workflow_gateway()` 가 dev 에서 조용히 `None` 이고,
       `/tick` 이 claim 할 run 이 하나도 생기지 않는다. 브리핑의 *"자동 처리 중 0"* 은
       그때 "에이전트가 보고 없었다" 가 아니라 **"한 번도 돌지 않았다"** 를 뜻한다 —
       화면은 그 둘을 구별해 보여 주지 못한다(`test_agent_run_producer_wiring.py`).

    ⚠️ manifest 만으로는 부족하다. `model_versions` 라우트와 `tenant_policies` 예산이
       DB 에 없으면 생산자는 **서고 나서 첫 사용에 죽는다** — `seed_local_dev.py` 가
       같은 아티팩트 목록으로 그 행들을 심는다(두 곳이 같은 함수를 부른다).

    🔴 **`setdefault` 로는 안 된다** (실측 2026-08-25, PLAN_56 Phase 0). `.env:135` 는
       `RUNTIME_ARTIFACT_MANIFEST_JSON=` 으로 **키는 있고 값이 없다**. `setdefault` 는 키의
       존재만 보므로 빈 값을 그대로 두고, 그러면 아티팩트 resolver 가 `None` 이 되어
       `build_product_workflow_gateway()` 가 **조용히 사라진다.** 오류는 없고 큐만 빈다.
       모델 키를 얻으려고 `uv run --env-file .env` 를 붙이는 순간 이 경로로 들어간다.

    🔒 **manifest 는 실효 `SERVICE_VERSION` 에 맞춰 만든다.** 빈 값만 고치고 deployment_id 를
       상수로 두면 다음 실패로 옮겨 갈 뿐이다 — `.env` 의 `SERVICE_VERSION=dev` 와 manifest 의
       `local-dev` 가 어긋나면 파서가 거부한다(파서는 둘의 일치를 요구한다).
    """
    target = os.environ if env is None else env
    deployment_id = _nonblank(target.get("SERVICE_VERSION")) or LOCAL_DEPLOYMENT_ID

    # 설정된 값은 손대지 않는다 — 실 manifest 로 로컬을 돌려 보는 경로를 뺏지 않는다.
    if _nonblank(target.get("RUNTIME_ARTIFACT_MANIFEST_JSON")) is None:
        from src.infrastructure.runtime.artifact_manifest import compose_runtime_artifact_manifest
        from src.infrastructure.runtime.executable_digest import current_executable_digest

        target["RUNTIME_ARTIFACT_MANIFEST_JSON"] = compose_runtime_artifact_manifest(
            local_runtime_artifacts(include_manager=include_manager),
            deployment_id=deployment_id,
            executable_digest=current_executable_digest(),
        )
    if _nonblank(target.get("SERVICE_VERSION")) is None:
        target["SERVICE_VERSION"] = deployment_id
    if _nonblank(target.get("RUNTIME_CANARY_SALT_VERSION")) is None:
        target["RUNTIME_CANARY_SALT_VERSION"] = deployment_id
    return target["RUNTIME_ARTIFACT_MANIFEST_JSON"]


def enable_local_photo_storage(env: dict[str, str] | None = None) -> str:
    """직원 사진 제출을 로컬에서 **실제로 되게** 한다 (PLAN_57 Phase 6).

    🔴 이것이 없으면 `POST /v1/operations/manual-checks` 가 **항상 503** 이다.
       `submit_manual_check` 는 스토리지가 없으면 fail-closed 이고(사진 없는 증빙은 증빙이
       아니다), Supabase 자격증명은 로컬에 없다. 그러면 시연에서 직원 업로드 화면을 열 수
       없고, 점주의 판정 표는 시드가 만든 것만 보여 준다.

    🔒 이 스위치는 **prod 에서 조립 자체가 거부된다**(`build_local_file_storage`). 여기서
       다시 판정하지 않는다 — 두 곳에서 판정하면 언젠가 갈리고, 갈린 쪽이 맞는지 알 방법이
       없다.

    ⚠️ `setdefault` 를 쓰지 않는다. `.env` 에 `KEY=` 로 **키만 있고 값이 없는** 경우가 이
       레포에 실재하고, `setdefault` 는 그 빈 값을 그대로 둔다(같은 함정을 manifest 에서
       이미 겪었다).
    """
    target = os.environ if env is None else env
    if _nonblank(target.get("STOREOS_LOCAL_UPLOAD_DIR")) is None:
        default = Path(tempfile.gettempdir()) / "storeos-demo-uploads"
        target["STOREOS_LOCAL_UPLOAD_DIR"] = str(default)
    return target["STOREOS_LOCAL_UPLOAD_DIR"]


def build_local_dev_app():
    from src.infrastructure.api.main import create_app

    enable_local_run_producer()
    enable_local_photo_storage()
    return create_app(
        product_identity_resolver=build_local_dev_identity_resolver(),
        user_scope_resolver=build_local_dev_user_scope_resolver(),
        invitation_acceptance=build_local_dev_invitation_acceptance(),
        plan40_feature_flags=build_local_dev_feature_flags(),
    )


def main() -> int:
    import uvicorn

    # 🔒 Windows 콘솔 기본 코덱은 cp949 라 한글·em dash 가 `UnicodeEncodeError` 로 죽는다.
    #    안내 문구 하나 때문에 서버가 기동조차 못 하는 것이 실제로 벌어졌다.
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    if not os.environ.get("DATABASE_URL") and not os.environ.get("STOREOS_APP_DSN"):
        print(
            "DATABASE_URL (또는 STOREOS_APP_DSN) 이 필요하다 — 로컬 dev DB 를 가리켜라",
            file=sys.stderr,
        )
        return 2

    port = int(os.environ.get("LOCAL_DEV_API_PORT", "8080"))
    print(f"로컬 개발 API — http://127.0.0.1:{port}  (토큰 1개만 통과, prod 조립 불가)")
    uvicorn.run(build_local_dev_app(), host="127.0.0.1", port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
