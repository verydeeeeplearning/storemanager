"""composition root 의 소스를 **한 곳에서** 판정한다 (2026-09-05, ARCH-5).

## 🔴 왜 공유 모듈인가

`src/infrastructure/composition.py` 는 6,148줄이었고, 2026-09-05 에 호출 계층을 따라
`src/infrastructure/composition/` 패키지 셋으로 갈렸다(`config` · `parts` · `runtime`).

그 전에는 센서 14개가 각자 `_ROOT / "src" / "infrastructure" / "composition.py"` 를 적고
있었다. 분할 뒤 그 리터럴은 **없는 파일**을 가리키므로 대부분 빨개진다. 하지만 그중 몇은
`.rglob` 이나 존재 검사로 감싸여 있어 **조용히 0건**이 된다 - 그것이 이 감사가 세 번 만난
부류다([[refactor-blinds-the-sensor]]).

그래서 "composition root 가 어느 파일들인가" 를 한 곳에서 정하고 센서들이 그것을 읽는다.
다음에 조각이 하나 더 늘어도 고칠 자리는 여기 하나다.

🔒 이 모듈 자신에 개체수 대조를 둔다. 목록이 비면 그것을 읽는 센서가 전부 공허해진다.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

#: composition root 패키지. `src/infrastructure/composition/`.
PACKAGE = ROOT / "src" / "infrastructure" / "composition"

#: 레포 상대 경로 접두어. 문자열로 비교하는 센서가 쓴다.
PACKAGE_PREFIX = "src/infrastructure/composition/"


def composition_files() -> tuple[Path, ...]:
    """composition root 를 이루는 파이썬 파일 전부.

    🔒 판정을 함수로 뽑아 둔다. 센서와 그 대조가 **같은 목록**을 보게 하기 위해서다.
    """
    found = tuple(sorted(p for p in PACKAGE.rglob("*.py") if "__pycache__" not in p.parts))
    if len(found) < 3:
        raise AssertionError(
            f"composition root 에서 파일을 {len(found)}개만 찾았다(최소 3). "
            f"패키지가 옮겨 갔다면 `{__name__}` 을 고쳐라 - 이 목록을 읽는 센서가 "
            "전부 공허하게 통과한다."
        )
    return found


def composition_relative_paths() -> tuple[str, ...]:
    """레포 루트 기준 posix 경로. 경로 문자열로 비교하는 센서가 쓴다."""
    return tuple(path.relative_to(ROOT).as_posix() for path in composition_files())


def composition_source() -> str:
    """조각 전부를 이어 붙인 소스. **문자열로 훑는** 센서가 쓴다.

    ⚠️ 줄 번호는 원본과 다르다. 줄 번호가 필요한 센서는 `composition_files()` 로
       파일마다 따로 읽어야 한다.

    🔴 **이 문자열은 파싱할 수 없다.** 조각마다 `from __future__ import annotations` 가
       있고 그 문장은 파일 첫머리에만 올 수 있다. AST 가 필요하면 `composition_trees()` 를
       쓴다.
    """
    return "\n".join(path.read_text(encoding="utf-8") for path in composition_files())


def composition_trees() -> tuple[tuple[Path, str, ast.Module], ...]:
    """(경로, 소스, 구문 트리). **AST 로 읽는** 센서가 쓴다."""
    parsed = []
    for path in composition_files():
        source = path.read_text(encoding="utf-8")
        parsed.append((path, source, ast.parse(source, filename=str(path))))
    return tuple(parsed)


def composition_definition(name: str) -> str | None:
    """조각 어디에 있든 그 최상위 정의의 소스 조각. 없으면 `None`."""
    for _path, source, tree in composition_trees():
        for node in tree.body:
            if (
                isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
                and node.name == name
            ):
                return ast.get_source_segment(source, node)
    return None


def called_name(node: ast.AST) -> str | None:
    """호출 노드가 부르는 함수 이름. `f(...)` 와 `mod.f(...)` 를 **같게** 본다.

    🔴 조각끼리 모듈 객체로 참조하기로 하면서(ARCH-5) 조각을 가로지르는 호출이
       `ast.Name` 에서 `ast.Attribute` 로 바뀌었다. `func.id` 만 보는 스캐너는 그 호출을
       **못 보고**, 못 보는 것은 *"호출이 없다"* 와 같은 초록이다.
    """
    if not isinstance(node, ast.Call):
        return None
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None
