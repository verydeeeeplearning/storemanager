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


@pytest.mark.readiness
def test_service_role_path_isolated():
    # service_role-키 경로는 /internal//system/ prefix로 격리돼야 한다(순수 계약 함수).
    # 실 POST /tick은 service-role-key가 아니라 IAM/OIDC + app-level shared-secret으로 보호되며
    # (PLAN_38 R7), 그 실검증은 test/security/test_tick_auth.py(실 route introspection)가 담당한다.
    # 과거 여기 있던 가짜 '/system/tick' 항목(실재 X)은 false-GREEN이라 제거했다.
    assert service_role_path_isolated(
        {
            "/api/stores": "anon_jwt",
            "/api/runs": "tenant_jwt",
            "/internal/outbox-relay": "service_role",
        }
    )
    assert not service_role_path_isolated({"/api/stores": "service_role"})
