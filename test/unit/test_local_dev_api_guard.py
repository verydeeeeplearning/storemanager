"""로컬 개발 전용 API 진입점의 안전장치 (`scripts/run_local_dev_api.py`).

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
_SCRIPT = _REPO_ROOT / "scripts" / "run_local_dev_api.py"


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
    assert "scripts/run_local_dev_api.py" not in copied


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


def test_only_the_fixed_token_passes() -> None:
    """🔒 3겹 — "아무 토큰이나 통과"가 아니다. 나머지는 기존 401 경로를 탄다."""
    module = _load()
    resolve = module.build_local_dev_identity_resolver({"APP_ENV": "dev"})

    for rejected in [
        "",
        "not-the-token",
        module.DEV_BEARER_TOKEN + "x",
        "Bearer " + module.DEV_BEARER_TOKEN,
    ]:
        with pytest.raises(jwt.InvalidTokenError):
            resolve(rejected)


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
