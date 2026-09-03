"""실행 digest 를 만드는 입력이 이미지들 사이에서 갈라지지 않는다 (PLAN_62 D62-03).

## 무엇이 걸려 있나

`compute_executable_digest` 가 `src/` 트리 전체와 이름 붙은 파일 9개를 해시해 run 을 만들
때 그것이 등록된 실행 아티팩트와 같은지 대조한다. 다르면 run 생성이 **거부된다.**

⚠️ 그 거부의 증상은 원인을 닮지 않는다. 화면에는 *"집행 연결이 열리지 않았습니다"* 나
500 이 뜨고, 그것을 본 사람은 대개 배선이나 권한을 의심한다. 실제 원인은 해시 입력이
갈라진 것이다([[executable-digest-pin-breaks-local]]).

## 두 가지를 본다

**첫째, api 와 worker 는 한 이미지에서 파생된다.** 둘 다 `var.image` 를 쓴다. Terraform
정의가 이미지를 둘로 나누는 순간 실패한다.

**둘째, 별도 이미지를 쓰는 Job 은 digest 번들을 전부 들고 있다.** OKF 인입·파기 Job 둘은
임베딩 모델을 구워 넣은 다른 이미지를 쓰는데, 그 Dockerfile 이 번들 파일을 하나라도 빠뜨리면
digest 가 갈라진다. 지금은 전부 복사하고 있고 이 센서가 그 상태를 고정한다.

🔒 둘째가 없으면 첫째만으로는 부족하다. "이미지가 다르면 안 된다" 는 규칙은 이미 예외를
갖고 있으므로, 지켜야 할 진짜 불변식은 이미지의 동일성이 아니라 **해시 입력의 동일성**이다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.infrastructure.runtime.executable_digest import (
    EXECUTABLE_BUNDLE_FILES,
    EXECUTABLE_BUNDLE_TREES,
)

RUNTIME_TF = Path("infra/terraform/modules/runtime/main.tf")
API_DOCKERFILE = Path("deploy/api/Dockerfile")
OKF_DOCKERFILE = Path("deploy/local/ingest-worker/Dockerfile")

# 별도 이미지를 쓰는 것이 허용된 Job. 늘어나면 이 목록도 함께 늘어나야 한다.
_SEPARATE_IMAGE_JOBS = {"okf-ingest", "okf-purge"}


def _copy_sources(dockerfile: Path) -> list[str]:
    """`COPY <src>... <dest>` 에서 빌드 컨텍스트 쪽 경로만 뽑는다.

    ⚠️ `COPY --from=...` 은 다단계 빌드의 단계 간 복사라 컨텍스트에서 오지 않는다. 그것을
    세면 `/app` 같은 경로가 소스로 잡혀 검사가 헐거워진다.
    """
    sources: list[str] = []
    for raw in dockerfile.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line.upper().startswith("COPY "):
            continue
        parts = line.split()[1:]
        parts = [part for part in parts if not part.startswith("--")]
        if len(parts) < 2:
            continue
        sources.extend(part.replace("\\", "/") for part in parts[:-1])
    return sources


def _covers(sources: list[str], wanted: str) -> bool:
    """복사 목록이 `wanted` 를 덮는가.

    디렉터리 통째 복사(`COPY docs/release/lab01 ...`)가 그 아래 파일을 덮는 것을 인정한다.
    """
    return any(wanted == src or wanted.startswith(f"{src}/") for src in sources)


@pytest.fixture(scope="module")
def runtime_tf() -> str:
    return RUNTIME_TF.read_text(encoding="utf-8")


def test_the_api_and_worker_containers_derive_from_one_image(runtime_tf: str) -> None:
    """공유 이미지 서비스의 컨테이너가 `var.image` 하나만 참조하는가."""
    block = _resource_block(runtime_tf, "google_cloud_run_v2_service", "shared_image")
    image_lines = [line.strip() for line in block.splitlines() if re.match(r"^\s*image\s*=", line)]
    assert image_lines == ["image   = var.image"], (
        f"api·worker 컨테이너의 이미지 참조가 하나가 아니다: {image_lines}\n"
        "둘로 갈라지면 실행 digest 가 갈라지고 run 생성이 거부된다. 그 증상은 원인을 "
        "닮지 않는다(500 또는 '집행 연결 없음')."
    )


def test_only_the_registered_jobs_use_a_separate_image(runtime_tf: str) -> None:
    """`var.okf_image` 를 쓰는 Job 이 등록된 둘뿐인가.

    🔒 목록을 늘리는 것 자체는 막지 않는다. 다만 늘릴 때 이 파일이 함께 빨개져서,
    아래 번들 검사를 그 이미지에도 적용했는지 묻게 된다.
    """
    jobs_block = _local_block(runtime_tf, "jobs")
    pattern = r'"([a-z0-9-]+)"\s*=\s*\{[^}]*?var\.okf_image'
    using_separate = set(re.findall(pattern, jobs_block, re.S))
    assert using_separate == _SEPARATE_IMAGE_JOBS, (
        f"별도 이미지를 쓰는 Job 집합이 바뀌었다: {sorted(using_separate)}\n"
        f"등록된 것: {sorted(_SEPARATE_IMAGE_JOBS)}\n"
        "새 이미지를 들이려면 그 Dockerfile 도 digest 번들을 전부 복사해야 한다."
    )


@pytest.mark.parametrize("dockerfile", [API_DOCKERFILE, OKF_DOCKERFILE], ids=lambda p: p.name)
def test_every_image_carries_the_whole_digest_bundle(dockerfile: Path) -> None:
    """🔴 두 이미지가 digest 입력 전부를 들고 있는가.

    하나라도 빠지면 그 이미지에서 계산한 digest 가 다른 이미지의 것과 달라지고, 그 Job 이
    만드는 run 이 거부된다. 파일이 없을 때 digest 계산이 어떻게 되는지에 기대지 않고,
    **복사 목록 자체**를 본다.
    """
    sources = _copy_sources(dockerfile)
    wanted = [*EXECUTABLE_BUNDLE_TREES, *EXECUTABLE_BUNDLE_FILES]
    missing = [item for item in wanted if not _covers(sources, item)]
    assert not missing, (
        f"{dockerfile} 가 실행 digest 번들을 다 복사하지 않는다: {missing}\n"
        f"복사하는 것: {sorted(set(sources))}\n"
        "이미지마다 digest 입력이 달라지면 run 생성이 거부된다(D62-03)."
    )


def _resource_block(source: str, kind: str, name: str) -> str:
    marker = f'resource "{kind}" "{name}" {{'
    start = source.index(marker)
    tail = source[start:]
    nxt = tail.find("\nresource ", 1)
    return tail if nxt == -1 else tail[:nxt]


def _local_block(source: str, name: str) -> str:
    """`locals` 안의 한 항목을 중괄호 균형으로 잘라 낸다.

    ⚠️ 정규식으로 `\\{...\\}` 를 잡으면 안 된다. 값 안에 중괄호가 중첩돼 있어서 첫 닫는
    괄호에서 멈추면 블록의 앞부분만 보게 되고, 그 상태에서도 검사는 통과한다.
    """
    marker = f"\n  {name} = {{"
    start = source.index(marker) + len(marker) - 1
    depth = 0
    for index in range(start, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[start : index + 1]
    raise AssertionError(f"locals 블록 {name} 의 끝을 찾지 못했다")
