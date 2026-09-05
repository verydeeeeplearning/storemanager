import re
from pathlib import Path

import pytest
from src.infrastructure.deploy.contracts import (
    ImageBuildContract,
    image_runs_as_non_root,
    secret_not_baked_in_image,
    service_role_path_isolated,
    uv_lock_is_frozen,
)

pytestmark = [pytest.mark.security]

_API_DOCKERFILE = Path("deploy/api/Dockerfile")
_BOOTSTRAP = Path("deploy/gcp/bootstrap-production.sh")


def _real_image_contract() -> ImageBuildContract:
    """실제 배포 산출물에서 계약을 만든다 (감사 §9, 2026-08-18).

    🔴 **예전에는 이 계약을 손으로 지어냈다** — `runtime_user="app"`, 시크릿 2개,
    `baked_environment={"APP_ENV": "prod"}`. 실물은 `USER 65532:65532` 에 시크릿 13개이고
    baked env 는 `UV_*`·`PATH` 다. 즉 *"시크릿이 이미지에 굽히지 않았다"* 는 이름의 release
    게이트가 **실제 이미지에 대해 아무것도 검증하지 않았다.**

    이제 Dockerfile 과 bootstrap 을 읽는다. 배포 산출물이 바뀌면 이 게이트가 그것을 본다.
    """
    dockerfile = _API_DOCKERFILE.read_text(encoding="utf-8")

    users = re.findall(r"^USER\s+(\S+)", dockerfile, re.MULTILINE)
    baked: dict[str, str] = {}
    for line in re.findall(r"^ENV\s+(.*)$", dockerfile, re.MULTILINE):
        for key, value in re.findall(r"([A-Z_][A-Z0-9_]*)=(\S+)", line):
            baked[key] = value

    return ImageBuildContract(
        runtime_user=users[-1] if users else "",
        uv_lock_frozen="uv sync --frozen" in dockerfile,
        baked_environment=baked,
        runtime_secret_refs=frozenset(_bootstrap_runtime_secret_keys()),
    )


def _bootstrap_runtime_secret_keys() -> set[str]:
    """`RUNTIME_SECRET_KEYS` 배열 — 배포가 런타임에 주입하는 시크릿 이름."""
    body = _BOOTSTRAP.read_text(encoding="utf-8")
    block = re.search(r"RUNTIME_SECRET_KEYS=\((.*?)\)", body, re.DOTALL)
    assert block, "bootstrap 에서 RUNTIME_SECRET_KEYS 를 못 찾았다 — 배포 스크립트가 바뀌었다"
    return set(re.findall(r"[A-Z][A-Z0-9_]+", block.group(1)))


@pytest.mark.readiness
def test_secret_runtime_injected_not_in_image():
    """🔒 **실제 이미지와 실제 배포 설정**을 본다(2026-08-18 전환).

    감사 §9: 이 게이트는 `blocking: true`·`release_claim_allowed: true` 인데 손으로 쓴
    dict 를 검사하고 있었다 — 이름은 배포 검증을 함의하는데 실체는 순수 함수 호출이었다.
    """
    contract = _real_image_contract()
    required = sorted(_bootstrap_runtime_secret_keys())

    # 양성 대조 — 파싱이 빗나가면 아래가 전부 공허하다(빈 집합끼리는 언제나 disjoint).
    assert len(required) >= 10, f"런타임 시크릿을 {len(required)}개만 읽었다 — 파싱이 빗나갔다"
    assert contract.baked_environment, "Dockerfile 에서 ENV 를 하나도 못 읽었다"
    assert contract.runtime_user, "Dockerfile 에서 USER 를 못 읽었다"

    assert secret_not_baked_in_image(contract, required), (
        f"런타임 시크릿이 이미지에 구워져 있다: "
        f"{sorted(set(contract.baked_environment) & set(required))}"
    )
    assert image_runs_as_non_root(contract), (
        f"런타임 USER 가 {contract.runtime_user!r} 다 — root 로 돌면 컨테이너 탈출 피해가 커진다"
    )
    assert uv_lock_is_frozen(contract), (
        "이미지 빌드가 `uv sync --frozen` 을 쓰지 않는다 — 락파일과 다른 의존성이 배포된다"
    )


# 🔒 service-role 크레덴셜을 만져도 되는 모듈. **RLS 를 우회하는 키**라 반경이 곧 위험이다.
_SERVICE_ROLE_HOLDERS = frozenset(
    {
        "src/infrastructure/auth/supabase_directory.py",  # 어댑터 본체
        "src/infrastructure/composition/parts.py",  # DI 는 composition root 에서만
    }
)


def _modules_touching_service_role() -> set[str]:
    """AST 로 `SUPABASE_SERVICE_ROLE_KEY`·`SupabaseAuthDirectory` 참조 모듈을 센다.

    ⚠️ 문자열 grep 이 아니다 — 주석·docstring 에 이름이 적힌 것을 사용으로 세면 없는
    결함이 나온다.
    """
    import ast

    found: set[str] = set()
    for path in Path("src").rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover - 방어
            continue
        for node in ast.walk(tree):
            # 🔴 **import 를 반드시 센다.** 처음엔 Name/Attribute/Constant 만 봤는데,
            #    `from ... import SupabaseAuthDirectory` 는 `ast.alias` 라 그 순회에 걸리지
            #    않는다 — 라우터가 어댑터를 import 하는 뮤테이션이 **통과했다**(2026-08-18).
            #    쥐는 방법을 하나라도 빠뜨리면 반경 검사는 그만큼 공허해진다.
            hit = (
                (isinstance(node, ast.Name) and node.id == "SupabaseAuthDirectory")
                or (isinstance(node, ast.Attribute) and node.attr == "SupabaseAuthDirectory")
                or (
                    isinstance(node, ast.alias)
                    and node.name.rsplit(".", 1)[-1] == "SupabaseAuthDirectory"
                )
                or (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and node.value == "SUPABASE_SERVICE_ROLE_KEY"
                )
            )
            if hit:
                found.add(path.as_posix())
    return found


@pytest.mark.readiness
def test_service_role_path_isolated():
    """🔴 **이 게이트는 이 앱에 없는 라우팅을 검사하고 있었다** (감사 §9, 2026-08-18).

    계약 함수는 *"service_role 경로는 `/internal/`·`/system/` 접두사 아래 있어야 한다"* 를
    묻는다. 그런데 실측하면 이 앱의 176개 path 중 그 접두사는 **0개**다 — 모델이 맞지 않아
    어떤 실 데이터를 넣어도 공허하게 통과한다. 그래서 손으로 쓴 dict 를 넣고 있었다.

    🔒 **이 앱에서 service-role 이 실제로 위험한 방식은 다르다**: 그 키는 caller 크레덴셜이
    아니라 핸들러가 서버 쪽에서 쓰는 Supabase admin 키이고, **RLS 를 우회한다.** 그러므로
    지켜야 할 것은 접두사가 아니라 **반경**이다 — 요청 핸들러가 그 클라이언트를 손에 쥐면
    테넌트가 준 파라미터로 남의 행을 읽을 수 있다.

    계약 함수는 회귀 방지로 계속 부르되(부호가 뒤집히면 잡힌다), 게이트의 실체는
    아래 반경 검사다.
    """
    # 계약 함수 자체의 부호 — 뒤집히면 여기서 잡힌다.
    assert service_role_path_isolated({"/internal/outbox-relay": "service_role"})
    assert not service_role_path_isolated({"/v1/stores": "service_role"})

    # 🔒 전제 재확인 — 이 앱에 그 접두사가 생기면 위 계약이 비로소 의미를 갖는다.
    from src.infrastructure.api.main import create_app

    paths = create_app(readiness_probe=lambda: []).openapi()["paths"]
    assert len(paths) >= 150, f"라우트를 {len(paths)}개만 읽었다 — 열거가 고장 났다"
    assert not [p for p in paths if p.startswith(("/internal/", "/system/"))], (
        "이 앱에 `/internal/`·`/system/` 라우트가 생겼다. 그렇다면 그 경로들의 크레덴셜을 "
        "실제로 수집해 `service_role_path_isolated` 에 먹여라 — 지금은 그 접두사가 없어서 "
        "접두사 검사가 공허하고, 대신 아래 반경 검사가 게이트의 실체다."
    )

    # 🚨 게이트의 실체 — RLS 우회 키의 반경.
    touching = _modules_touching_service_role()
    assert touching, "service-role 참조를 하나도 못 찾았다 — AST 스캔이 고장 났다"
    assert touching <= _SERVICE_ROLE_HOLDERS, (
        f"RLS 를 우회하는 service-role 크레덴셜이 새 모듈에 닿았다: "
        f"{sorted(touching - _SERVICE_ROLE_HOLDERS)}. 요청 핸들러가 이 클라이언트를 쥐면 "
        "테넌트가 준 파라미터로 남의 행을 읽을 수 있다. 정말 필요하면 "
        "`_SERVICE_ROLE_HOLDERS` 에 **이유와 함께** 올리고, 그 경로가 tenant scope 를 "
        "스스로 강제하는지 확인하라."
    )
