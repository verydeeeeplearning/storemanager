"""배포하기로 한 컨테이너에 **실제로 배포 경로가 있는가** (PLAN_47 B2).

## 왜 이 센서인가

PLAN_34 §3.1은 Cloud Run 서비스 **2종**(`api`·`web`)을 전제한다. 그런데 2026-08-16까지
`web`에는 Dockerfile도 배포 워크플로도 **하나도 없었다.** 계획서는 배포한다고 적혀 있고,
백엔드는 배포되고, 제품 표면만 배포할 방법이 없는 상태였다.

이런 종류의 공백은 조용하다. "빌드가 깨졌다"면 빨간불이 뜨지만 **"빌드가 아예 없다"는
아무 신호도 내지 않는다.** 없는 것은 실패하지 않는다.

## 판정 규칙

선언된 서비스마다 (1) Dockerfile이 존재하고 (2) 어떤 워크플로가 그 Dockerfile로 이미지를
빌드하는지 확인한다. 서비스가 늘면 이 목록에 추가하고 — 추가하지 않으면 이 센서가
지켜주지 못한다는 뜻이므로, 목록 자체가 계약이다.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_WORKFLOWS = _ROOT / ".github" / "workflows"

#: PLAN_34 §3.1이 전제하는 Cloud Run 서비스 → 이미지 정의 파일.
_SERVICES: dict[str, str] = {
    "api": "deploy/api/Dockerfile",
    "web": "deploy/web/Dockerfile",
}


def _workflow_text() -> str:
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(_WORKFLOWS.iterdir())
        if path.suffix in {".yml", ".yaml"}
    )


def test_the_service_list_is_not_empty() -> None:
    """목록이 비면 아래가 **공허하게** 통과한다."""

    assert len(_SERVICES) >= 2, "PLAN_34는 최소 api·web 두 서비스를 전제한다"


@pytest.mark.parametrize("service,dockerfile", sorted(_SERVICES.items()))
def test_every_declared_service_has_an_image_definition(service: str, dockerfile: str) -> None:
    assert (_ROOT / dockerfile).is_file(), (
        f"`{service}` 서비스를 배포한다고 했는데 `{dockerfile}`이 없다.\n"
        "이미지 정의가 없으면 배포할 대상 자체가 없다."
    )


@pytest.mark.parametrize("service,dockerfile", sorted(_SERVICES.items()))
def test_every_image_definition_is_built_by_a_workflow(service: str, dockerfile: str) -> None:
    assert dockerfile in _workflow_text(), (
        f"`{dockerfile}`이 존재하지만 **어떤 워크플로도 빌드하지 않는다**.\n"
        f"`{service}` 이미지를 만들 방법이 레포에 없으므로 배포 경로가 끊겨 있다."
    )


def test_the_web_image_never_bakes_a_service_role_credential() -> None:
    """🔒 web 이미지의 build arg는 브라우저로 나가는 값이다.

    `NEXT_PUBLIC_*`는 번들에 인라인되므로 여기에 RLS 우회 키가 들어오면 **공개된다**.
    """

    text = (_ROOT / _SERVICES["web"]).read_text(encoding="utf-8")
    build_args = [
        line.split()[1].split("=")[0]
        for line in text.splitlines()
        if line.strip().startswith("ARG ")
    ]
    forbidden = sorted(arg for arg in build_args if "SERVICE_ROLE" in arg.upper())
    assert not forbidden, f"web 이미지 build arg에 있으면 안 되는 값: {forbidden}"
