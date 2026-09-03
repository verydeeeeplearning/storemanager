"""레포 경로를 조각 단위로 비교한다 (PLAN_62 Phase 6).

## 🔴 왜 공용 모듈인가

이 비교를 쓰는 곳이 둘이고 **둘 다 보안 판정**이다.

| 쓰는 곳 | 묻는 것 |
|---|---|
| `src/infrastructure/deploy/auto_deploy.py` | 이 변경을 자동 배포해도 되는가 |
| `src/domain/ops/remediation.py` | 자동 대응이 이 파일을 고쳐도 되는가 |

⚠️ 같은 정규화를 두 벌로 두면 한쪽만 고쳐졌을 때 **두 판정이 갈린다.** 그리고 그 갈림은
조용하다: 각자의 테스트는 각자 통과한다.

## 🔴 접두사 비교가 아니라 조각 비교다

`path.startswith("deploy/")` 는 맞지만 `path.startswith("deploy")` 는 `deployment/` 를
함께 잡는다. 반대 방향의 실수도 있다: `.../migrations` 를 문자열 접두사로 비교하면
`.../migrations_old/` 가 규칙에서 **새 나간다.**
"""

from __future__ import annotations

from pathlib import PurePosixPath

#: 조각 단위 트리 접두사. 예: `("src", "domain")`.
TreePrefix = tuple[str, ...]


def normalize_repo_path(path: str) -> PurePosixPath | None:
    """비교 가능한 형태로 고른다. 고를 수 없으면 None.

    🔒 **None 은 "괜찮다" 가 아니라 "판정 불가" 다.** 호출자는 그것을 거부로 다뤄야 한다.
    두 호출자 모두 fail-closed 이므로 판정 불가는 각각 수동 배포와 쓰기 거부가 된다.
    """
    cleaned = path.strip().replace("\\", "/").strip("/")
    if not cleaned:
        return None
    candidate = PurePosixPath(cleaned)
    # ⚠️ `..` 가 섞인 경로는 접지 않는다. 접으면 트리 밖을 가리키던 경로가 트리 안으로
    #    들어오고, 그 이동이 허용 판정을 만들어 낼 수 있다.
    # 🔒 `.` 는 검사하지 않는다. `PurePosixPath` 가 이미 버린다(실측:
    #    `PurePosixPath("./src/x").parts == ("src", "x")`). 검사에 넣으면 무언가를 막는
    #    것처럼 읽히지만 실제로는 한 번도 참이 되지 않는다.
    if ".." in candidate.parts:
        return None
    return candidate


def is_under(candidate: PurePosixPath, tree: TreePrefix) -> bool:
    """`candidate` 가 `tree` 아래에 있는지 **조각 단위**로 본다."""
    return candidate.parts[: len(tree)] == tree


def is_under_any(candidate: PurePosixPath, trees: tuple[TreePrefix, ...]) -> bool:
    return any(is_under(candidate, tree) for tree in trees)
