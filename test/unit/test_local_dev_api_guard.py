"""로컬 개발 전용 API 진입점의 안전장치 (`scripts/dev/run_local_dev_api.py`).

이 스크립트는 **인증을 우회한다** — 더미 토큰 하나를 고정 점주 신원으로 바꾼다. 그래서
"prod 에서는 안 쓰겠지"가 아니라 **prod 에서는 불가능하다**가 코드로 성립해야 한다.

여기서 고정하는 것 3가지:
1. 배포 이미지에 실리지 않는다 (Dockerfile 이 `scripts/` 를 파일 단위로만 복사한다)
2. `APP_ENV=prod` 면 **조립 시점에** 죽는다
3. 지정된 토큰 하나 외에는 통과하지 않는다
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import jwt
import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO_ROOT / "scripts" / "dev" / "run_local_dev_api.py"


def _load():
    spec = importlib.util.spec_from_file_location("run_local_dev_api", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_local_dev_api"] = module
    spec.loader.exec_module(module)
    return module


def test_the_dev_entrypoint_is_not_shipped_in_the_api_image() -> None:
    """🔒 1겹 — 이미지에 없으면 prod 에서 실행될 방법 자체가 없다.

    Dockerfile 이 `COPY scripts/<파일>` 형태로 **허용목록**을 쓰는 것이 이 방어의 전제다.
    누군가 `COPY scripts /app/scripts` 로 바꾸면 이 파일이 통째로 따라 들어간다 —
    그 변경을 여기서 막는다.
    """
    dockerfile = (_REPO_ROOT / "deploy" / "api" / "Dockerfile").read_text(encoding="utf-8")
    copied = [
        line.split()[1]
        for line in dockerfile.splitlines()
        if line.startswith("COPY ") and "scripts" in line and len(line.split()) > 1
    ]

    assert copied, "Dockerfile 에서 scripts COPY 를 못 찾았다 — 검사가 공허해졌다"
    assert "scripts" not in copied, "scripts/ 를 통째로 복사하면 dev 진입점이 이미지에 실린다"
    assert "scripts/dev/run_local_dev_api.py" not in copied


def test_it_refuses_to_assemble_in_production() -> None:
    """🔒 2겹 — 호출 시점이 아니라 **조립 시점**에 거부한다.

    호출 시점에 막으면 프로세스는 이미 "아무나 점주가 되는 서버"로 기동을 마친 상태다.
    """
    module = _load()

    with pytest.raises(module.LocalDevResolverInProduction):
        module.build_local_dev_identity_resolver({"APP_ENV": "prod"})

    # 별칭도 같은 판정이어야 한다 — `app_env` 정본이 정규화한다.
    with pytest.raises(module.LocalDevResolverInProduction):
        module.build_local_dev_identity_resolver({"APP_ENV": "production"})


def test_it_assembles_in_development() -> None:
    """공허한 통과 방지 — 위 테스트가 "항상 던진다"로 통과하면 안 된다."""
    module = _load()

    resolve = module.build_local_dev_identity_resolver({"APP_ENV": "dev"})

    identity = resolve(module.DEV_BEARER_TOKEN)
    assert identity.tenant_id == module.DEV_TENANT_ID
    assert identity.role == "owner"


def test_the_dev_owner_is_not_pinned_to_a_single_store() -> None:
    """🔴 로컬 점주는 **매장에 묶이지 않는다** — 운영 점주와 같은 모양이어야 한다.

    예전에는 `store_id=DEV_STORE_ID` 를 실었고, 그래서 시연 매장 12곳 중 **11곳이 403**
    이었다(`finance`·`grants`·`growth`·`operation_sessions` 의
    `identity.store_id != store_id` 검사). 증상은 *"허브는 사용 가능이라는데 눌러 들어가면
    사용할 수 없다"* 였다 — 두 화면이 서로를 반박하는 형태라 원인을 가리키지 않았다.

    🔒 **운영이 정본이다**: `supabase_jwt.verify` 는 `app_metadata.store_id` 가 없으면
    `None` 을 넣고, 점주 가입 경로는 그것을 싣지 않는다. 로컬 상수만 운영과 모양이 다르면
    그 차이는 **로컬에서만 나는 결함**이 되어 pytest·CI 가 영원히 못 본다.
    """
    from src.infrastructure.api.authz import is_tenant_wide

    module = _load()
    identity = module.build_local_dev_identity_resolver({"APP_ENV": "dev"})(module.DEV_BEARER_TOKEN)

    assert identity.store_id is None, (
        "로컬 점주가 매장 하나에 묶였다 — 다른 매장 화면이 전부 403 이 된다"
    )
    # 🔒 양성 대조: `None` 이 "권한 없음"이 아니라 **전 매장**이라는 뜻임을 판정자에게 묻는다.
    #    이 단언이 없으면 위 한 줄은 필드가 사라져도(=항상 None) 통과한다.
    assert is_tenant_wide(identity), "점주가 tenant-wide 가 아니다 — 전 매장 접근 결정과 어긋난다"

    # 🔒 시드는 여전히 이 상수를 쓴다(첫 매장 id). 신원에서 뺀 것이지 지운 것이 아니다.
    assert module.DEV_STORE_ID, "시드가 참조하는 첫 매장 id 가 사라졌다"


def test_only_the_fixed_tokens_pass() -> None:
    """🔒 3겹 — "아무 토큰이나 통과"가 아니다. 나머지는 기존 401 경로를 탄다."""
    module = _load()
    resolve = module.build_local_dev_identity_resolver({"APP_ENV": "dev"})

    for rejected in [
        "",
        "not-the-token",
        module.DEV_BEARER_TOKEN + "x",
        "Bearer " + module.DEV_BEARER_TOKEN,
        module.DEV_INVITEE_TOKEN + "x",
        module.DEV_MANAGER_TOKEN + "x",
    ]:
        with pytest.raises(jwt.InvalidTokenError):
            resolve(rejected)


def test_the_store_manager_gets_a_distinct_store_scoped_identity() -> None:
    module = _load()
    resolve = module.build_local_dev_identity_resolver({"APP_ENV": "dev"})

    manager = resolve(module.DEV_MANAGER_TOKEN)
    assert manager.actor_id == module.DEV_MANAGER_ACTOR_ID
    assert manager.tenant_id == module.DEV_TENANT_ID
    assert manager.role == "store_manager"
    assert manager.store_id == module.DEV_STORE_ID
    assert manager.actor_id != resolve(module.DEV_BEARER_TOKEN).actor_id
    assert manager.actor_id != resolve(module.DEV_INVITEE_TOKEN).actor_id


def test_the_joined_staff_gets_a_tenant_scoped_identity() -> None:
    """🔴 **직원 화면은 이것 없이 로컬에서 열리지 않는다** (PLAN_54 C6 Phase 7).

    `/work/schedule` 은 `/api/stores` → `/api/schedules/me` 순으로 부르는데, 초대 토큰이
    product 신원을 못 받으면 첫 호출이 401 로 죽고 화면에는 *"근무표를 불러오지
    못했습니다"* 만 뜬다 — 인증 실패가 **장애**처럼 보인다. 그 상태에서 C6 Phase 3 이 연
    직원 입력 창은 만들어진 뒤 한 번도 브라우저에서 열린 적이 없었다.

    🔒 운영과 같은 모양이다 — 합류가 끝나면 그 사람은 테넌트·`role=staff` 가 실린 JWT 로
       같은 문을 지난다. user-scope 해석기가 두 토큰을 받는 것과 같은 이유다.
    """

    module = _load()
    resolve = module.build_local_dev_identity_resolver({"APP_ENV": "dev"})

    staff = resolve(module.DEV_INVITEE_TOKEN)
    assert staff.actor_id == module.DEV_INVITEE_ACTOR_ID
    assert staff.tenant_id == module.DEV_TENANT_ID
    # 🔒 **권한을 넓힌 것이 아니다.** 역할이 `owner` 로 새면 직원 토큰이 점주 문을 지난다.
    assert staff.role == "staff", "합류자가 점주 권한을 받았다 — RBAC 게이트가 무의미해진다"
    # 🔒 두 신원이 **다른 사람**이어야 한다. 같으면 직원 화면이 점주 데이터를 본다.
    assert staff.actor_id != resolve(module.DEV_BEARER_TOKEN).actor_id
    # 🔴 **직원은 매장 범위다** — 점주가 `None` 인 것과 반대이고, 둘 다 운영 모양이다.
    #    `schedules._self_access` 가 `identity.store_id != store_id` 를 직접 비교하므로
    #    `None` 이면 직원 창이 열리는 즉시 403 이 되고, 화면에는 그것이 *"이 매장의
    #    근무표를 볼 권한이 없습니다"* 로 보여 초대가 잘못된 것처럼 읽힌다.
    assert staff.store_id == module.DEV_STORE_ID, (
        "직원이 매장 범위가 아니다 — 자기 창이 403 이 된다"
    )


def test_connector_flags_stay_off() -> None:
    """🔒 외부 쓰기의 관문은 로컬에서도 열지 않는다.

    화면을 막고 있는 것은 제품 플래그다. 커넥터 플래그(카카오 발송·발주 전송 등)까지
    켜면 "화면 보려고 켠 스위치"가 바깥으로 나가는 문을 함께 연다.
    """
    from src.infrastructure.api.feature_flags import PLAN40_CONNECTOR_FLAGS, PLAN40_FEATURE_FLAGS

    module = _load()
    flags = module.build_local_dev_feature_flags()

    assert PLAN40_CONNECTOR_FLAGS, "커넥터 플래그 목록이 비었다 — 검사가 공허해졌다"
    for name in PLAN40_CONNECTOR_FLAGS:
        assert flags.enabled(name) is False, f"{name} 이 켜져 있다"
    for name in PLAN40_FEATURE_FLAGS:
        assert flags.enabled(name) is True, f"{name} 이 꺼져 있어 화면이 준비 중으로 뜬다"


# ─────────────────────────────────────────────────────────────────────────────
# 초대받는 사람 — user-scope 신원 (PLAN_54 C4 Phase 2)
# ─────────────────────────────────────────────────────────────────────────────
def test_the_dev_entrypoint_can_supply_an_invitee_who_has_no_tenant_yet() -> None:
    """🔴 로컬에는 **초대받을 사람이 존재할 수 없었다** (실측 2026-08-22).

    수락 라우트는 `invitee(request)` 로 **user-scope** 신원을 요구한다 — 수락자는 아직
    테넌트가 없어서 tenant-scope 문을 지날 수 없기 때문이다(그것이 초대의 정의다).
    그런데 `run_local_dev_api` 는 product(tenant-scope) 해석기 **하나만** 넘겼고,
    `create_app` 은 나머지를 실 Supabase 해석기로 채운다. 즉 로컬에서는 수락 요청이
    반드시 인증에서 죽는다.

    그래서 초대→수락 사슬이 **브라우저로 한 번도 걸어진 적이 없다.** 백엔드 HTTP 테스트
    21개가 초록인 채로 그랬다 — 그 테스트들은 해석기를 직접 주입하기 때문이다.
    """
    module = _load()

    resolve = module.build_local_dev_user_scope_resolver({"APP_ENV": "dev"})
    invitee = resolve(module.DEV_INVITEE_TOKEN)

    assert invitee.actor_id == module.DEV_INVITEE_ACTOR_ID
    # 🔒 **점주와 다른 사람이어야 한다.** 같으면 수락이 `already_in_another_tenant` 로
    #    막히고, `users.tenant_id` 는 NOT NULL 단일값이라 **되돌릴 수 없다.**
    assert module.DEV_INVITEE_ACTOR_ID != module.DEV_ACTOR_ID
    assert module.DEV_INVITEE_TOKEN != module.DEV_BEARER_TOKEN
    # 🔒 담을 자리가 없어야 한다 — `UserScopeIdentity` 는 `actor_id` 뿐이다.
    assert not hasattr(invitee, "tenant_id")


def test_the_owner_is_also_a_valid_user_scope_caller() -> None:
    """🔒 운영과 **같은 모양**이다 — 하나의 verifier 가 두 스코프를 모두 검증한다.

    점주 토큰이 user-scope 에서 거부되면 로컬만 운영과 다른 모양이 되고, 그 차이는
    로컬에서만 나는 결함이 된다(`DEV_ACTOR_ID` 가 uuid 가 아니어서 생겼던 결함과 같다).
    """
    module = _load()

    resolve = module.build_local_dev_user_scope_resolver({"APP_ENV": "dev"})

    assert resolve(module.DEV_BEARER_TOKEN).actor_id == module.DEV_ACTOR_ID


def test_the_invitee_resolver_refuses_to_assemble_in_production() -> None:
    """🔒 우회 문이 하나 늘었으면 가드도 같이 늘어야 한다."""
    module = _load()

    for env in ({"APP_ENV": "prod"}, {"APP_ENV": "production"}):
        with pytest.raises(module.LocalDevResolverInProduction):
            module.build_local_dev_user_scope_resolver(env)


def test_only_the_two_fixed_tokens_pass_user_scope() -> None:
    """🔒 "아무 토큰이나 통과" 가 아니다 — 나머지는 기존 401 경로를 탄다."""
    module = _load()
    resolve = module.build_local_dev_user_scope_resolver({"APP_ENV": "dev"})

    for rejected in [
        "",
        "not-the-token",
        module.DEV_INVITEE_TOKEN + "x",
        module.DEV_MANAGER_TOKEN,
        "Bearer x",
    ]:
        with pytest.raises(jwt.InvalidTokenError):
            resolve(rejected)


def test_the_app_actually_injects_the_invitee_resolver() -> None:
    """🔴 빌더만 있고 주입이 없으면 로컬 수락은 여전히 죽는다.

    이 레포가 세 번 겪은 *"배선이 있다 ≠ 배선이 돈다"* 의 자리다 — `create_app` 은
    인자가 없으면 **조용히** 실 Supabase 해석기로 채운다(없으면 `None`).
    """
    import ast

    source = _SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(source)
    builder = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "build_local_dev_app"
    )
    body = ast.get_source_segment(source, builder) or ""
    assert "user_scope_resolver=build_local_dev_user_scope_resolver()" in body, (
        "로컬 조립이 초대 수락 해석기를 주입하지 않는다 — 수락 요청이 인증에서 죽고, "
        "화면에는 '초대를 수락할 수 없습니다' 로만 보인다."
    )


def test_the_invitation_surface_is_reachable_without_supabase() -> None:
    """🔴 **초대 화면 전체가 로컬에서 503 이었다** (실측 2026-08-22, 라이브 E2E 로 발견).

    `build_invitation_acceptance_service()` 는 서비스 DSN 뿐 아니라 `SUPABASE_URL` 과
    서비스 롤 키를 요구한다 — 수락이 인증 디렉터리에 `app_metadata` 를 적어야 하기
    때문이고, 그 요구 자체는 옳다(적지 않으면 DB 에는 직원인데 토큰은 영원히 그 사실을
    모르는 계정이 남는다).

    그런데 로컬에는 Supabase 가 없다. 그래서 조립이 `None` 이고 라우트가 503 을 주며,
    화면에는 *"초대장을 확인하지 못했습니다"* 만 뜬다 — **미리보기조차** 열리지 않는다.

    ⚠️ 이 결함은 유닛·통합 테스트가 볼 수 없다. 그것들은 서비스를 직접 주입하기 때문이다.
       브라우저로 한 번 걸어 보고서야 나왔다.
    """
    module = _load()

    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setenv(
            "STOREOS_SERVICE_DSN", "postgresql://postgres@127.0.0.1:5433/storeos_dev"
        )
        service = module.build_local_dev_invitation_acceptance({"APP_ENV": "dev"})
    finally:
        monkeypatch.undo()
    assert service is not None, "로컬 초대 수락 서비스가 조립되지 않는다"


def test_a_missing_service_dsn_fails_loudly_instead_of_becoming_a_503() -> None:
    """🔒 조용히 `None` 을 돌려주면 화면에는 다시 *"확인하지 못했습니다"* 만 뜬다.

    무엇이 없는지 **기동 시점에** 말하는 편이 낫다 — 그 문구를 보고 고칠 수 있다.
    """
    module = _load()

    monkeypatch = pytest.MonkeyPatch()
    try:
        for name in ("STOREOS_SERVICE_DSN", "SUPABASE_SERVICE_DSN"):
            monkeypatch.delenv(name, raising=False)
        with pytest.raises(SystemExit, match="STOREOS_SERVICE_DSN"):
            module.build_local_dev_invitation_acceptance({"APP_ENV": "dev"})
    finally:
        monkeypatch.undo()


def test_the_local_directory_records_instead_of_calling_a_vendor() -> None:
    """🔒 **대역은 실물과 같은 봉쇄 의미를 가져야 한다.**

    로컬 디렉터리는 Supabase 를 부르지 않는다. 그렇다고 아무 말 없이 성공만 하면, 실물이
    막는 것을 대역이 통과시켜 테스트가 실물보다 관대해진다. 여기서는 **받은 값을 남기고**,
    그 값이 그대로 토큰 신원이 되는지를 위 해석기 테스트가 따로 확인한다.
    """
    module = _load()

    directory = module.LocalDevAuthDirectory()
    directory.assign_tenant(
        subject=module.DEV_INVITEE_ACTOR_ID,
        tenant_id=module.DEV_TENANT_ID,
        role="staff",
        store_id=module.DEV_STORE_ID,
    )

    assert directory.assignments == [
        (module.DEV_INVITEE_ACTOR_ID, module.DEV_TENANT_ID, "staff", module.DEV_STORE_ID)
    ]


def test_the_local_invitation_service_refuses_to_assemble_in_production() -> None:
    """🔒 이것도 인증 우회 문이다 — 같은 3겹 가드를 받는다."""
    module = _load()

    for env in ({"APP_ENV": "prod"}, {"APP_ENV": "production"}):
        with pytest.raises(module.LocalDevResolverInProduction):
            module.build_local_dev_invitation_acceptance(env)


def test_the_app_injects_the_local_invitation_service() -> None:
    """🔴 `create_app` 은 인자가 없으면 **조용히** 실 Supabase 빌더로 채운다(→ None → 503)."""
    import ast

    source = _SCRIPT.read_text(encoding="utf-8")
    builder = next(
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef) and node.name == "build_local_dev_app"
    )
    body = ast.get_source_segment(source, builder) or ""
    assert "invitation_acceptance=build_local_dev_invitation_acceptance()" in body, (
        "로컬 조립이 초대 수락 서비스를 주입하지 않는다 — 초대 미리보기·수락이 503 이다."
    )


def test_staff_b_is_a_distinct_product_identity_fixed_to_store_b() -> None:
    module = _load()
    resolve = module.build_local_dev_identity_resolver({"APP_ENV": "dev"})
    identity = resolve(module.DEV_STAFF_B_TOKEN)
    assert identity.actor_id == module.DEV_STAFF_B_ACTOR_ID
    assert identity.role == "staff"
    assert identity.tenant_id == module.DEV_TENANT_ID
    assert identity.store_id == module.DEV_STAFF_B_STORE_ID
    assert identity.store_id == "66666666-6666-4666-8666-666666666622"
    assert identity.store_id != module.DEV_STORE_ID
    assert (
        len(
            {
                identity.actor_id,
                module.DEV_ACTOR_ID,
                module.DEV_INVITEE_ACTOR_ID,
                module.DEV_MANAGER_ACTOR_ID,
            }
        )
        == 4
    )
    for unknown in (module.DEV_STAFF_B_TOKEN + "x", "Bearer " + module.DEV_STAFF_B_TOKEN):
        with pytest.raises(jwt.InvalidTokenError):
            resolve(unknown)


def test_staff_b_does_not_expand_invitation_user_scope() -> None:
    module = _load()
    resolve = module.build_local_dev_user_scope_resolver({"APP_ENV": "dev"})
    with pytest.raises(jwt.InvalidTokenError):
        resolve(module.DEV_STAFF_B_TOKEN)
