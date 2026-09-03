"""main 머지를 자동 배포로 볼 수 있는지 판정한다 (PLAN_62 Phase 6 · `.infra` §12.6·W10).

## 🔴 이 판정기의 기본값은 "수동" 이다

⚠️ 분류표에 없는 경로는 자동이 아니라 **수동**이다. 그 방향이 중요한 이유는 이 레포의
배포에 **forward-only 경계**가 있기 때문이다: digest 없는 리비전을 지운 뒤에는 자동 롤백이
의도적으로 꺼진다. 즉 잘못 자동으로 분류한 변경은 *"되돌리면 된다"* 가 성립하지 않는다.

🔒 그래서 규칙을 더할 때 기억할 것은 하나다. **새 경로는 아무것도 안 해도 수동이다.**
자동 목록에 이름을 올리는 것이 언제나 명시적 행위여야 한다.

## 🔴 접두사 비교가 아니라 경로 조각 비교다

`path.startswith("deploy/")` 는 맞지만 `path.startswith("deploy")` 는 `deployment/` 를
함께 잡는다. 반대 방향의 실수도 있다: `src/infrastructure/persistence/migrations` 를
접두사로 비교하면 `src/infrastructure/persistence/migrations_old/` 가 새 나간다.
그래서 조각 단위(`PurePosixPath.parts`)로만 비교한다.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath

from src.domain.ops.repo_paths import TreePrefix, is_under_any, normalize_repo_path

#: 하나라도 걸리면 전체가 수동이 되는 디렉터리(조각 단위 접두사).
_MANUAL_TREES: tuple[TreePrefix, ...] = (
    # 스키마 변경. forward-only 경계에서 자동 롤백이 불가능하다.
    ("src", "infrastructure", "persistence", "migrations"),
    # 배포 자체의 형태가 바뀐다.
    ("deploy",),
)

#: 배포 파이프라인의 자기수정. 이름이 정확히 같을 때만이다.
_MANUAL_FILES: frozenset[str] = frozenset(
    {
        ".github/workflows/backend-deploy.yml",
        # 런타임 의존이 바뀌면 이미지 표면이 바뀐다.
        "pyproject.toml",
        "uv.lock",
    }
)

#: 배포 잡이 실행하는 스크립트. **전체 경로가 아니라 파일명** 접두사로 잡는다.
#:
#: 🔴 `.infra` §12.6 의 표는 `scripts/migrate*.py` 라고 적었으나 그 뒤 스크립트 32개가
#: 용도별 7폴더로 재배치돼(`258cd250`) 실제 경로는 `scripts/db/migrate_storeos.py` 다.
#: 전체 경로로 비교했다면 배포 잡 스크립트 넷이 전부 규칙에서 빠졌을 것이다.
#:
#: ⚠️ `scripts/` 는 자동 목록에 없으므로 이 규칙이 없어도 결과는 수동이다. 그래서 죽은
#: 코드처럼 보이지만 아니다: 보고되는 **사유**가 달라지고(알려진 배포 잡 vs 분류 불가),
#: 나중에 `scripts/**` 를 자동 목록에 올려도 이 넷은 붙잡힌 채로 남는다.
_MANUAL_SCRIPT_PREFIXES: tuple[str, ...] = (
    "migrate",
    "setup_storeos_checkpointer",
    "bootstrap_storeos_runtime",
    "contract_runtime_executable_digest",
)

#: 리비전 롤백으로 복구 가능한 트리. **여기 없는 것은 전부 수동이다.**
_AUTOMATIC_TREES: tuple[TreePrefix, ...] = (
    ("src",),
    ("web",),
    ("test",),
    ("docs",),
)


class DeployMode(StrEnum):
    AUTOMATIC = "automatic"
    MANUAL = "manual"


@dataclass(frozen=True)
class DeployDecision:
    """판정 결과와 **그렇게 판정한 경로**.

    🔒 사유를 경로로 돌려주는 이유는, 사람이 *"왜 또 수동인가"* 를 물을 때 답이 있어야
    하기 때문이다. 사유 없는 fail-closed 는 곧 우회당한다.
    """

    mode: DeployMode
    manual_paths: tuple[str, ...] = ()
    unclassified_paths: tuple[str, ...] = ()

    @property
    def automatic(self) -> bool:
        return self.mode is DeployMode.AUTOMATIC


def _is_manual(candidate: PurePosixPath) -> bool:
    if candidate.as_posix() in _MANUAL_FILES:
        return True
    if is_under_any(candidate, _MANUAL_TREES):
        return True
    if candidate.parts[:1] == ("scripts",) and candidate.name.endswith(".py"):
        return candidate.name.startswith(_MANUAL_SCRIPT_PREFIXES)
    return False


def classify_changed_paths(paths: Iterable[str]) -> DeployDecision:
    """변경 경로 묶음을 자동/수동으로 가른다.

    🔴 **하나라도 수동이면 전체가 수동이다.** 부분 자동 배포라는 것은 없다. 한 커밋의
    일부만 나가면 배포된 코드가 어느 커밋에도 대응하지 않는다.
    """
    ordered: Sequence[str] = list(paths)
    if not ordered:
        # 변경이 없으면 배포할 것도 없다. 자동으로 부르면 빈 배포가 승격된다.
        return DeployDecision(DeployMode.MANUAL)

    manual: list[str] = []
    unclassified: list[str] = []
    for raw in ordered:
        candidate = normalize_repo_path(raw)
        if candidate is None:
            unclassified.append(raw)
            continue
        if _is_manual(candidate):
            manual.append(raw)
            continue
        if not is_under_any(candidate, _AUTOMATIC_TREES):
            unclassified.append(raw)

    if manual or unclassified:
        return DeployDecision(
            DeployMode.MANUAL,
            manual_paths=tuple(manual),
            unclassified_paths=tuple(unclassified),
        )
    return DeployDecision(DeployMode.AUTOMATIC)
