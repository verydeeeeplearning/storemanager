"""composition 이름을 갈아 끼우는 테스트가 **정의가 사는 조각**을 지목하는가 (2026-09-05).

## 🔴 분할이 만든 조용한 실패 자리

`src/infrastructure/composition.py` 는 2026-09-05 에 호출 계층을 따라 패키지 셋으로 갈렸다
(`config` · `parts` · `runtime`, ARCH-5). 그런데 테스트 34곳이 그 모듈의 전역을 갈아 끼운다.

```python
monkeypatch.setattr(composition, "_conn_factory", lambda _dsn: lambda: None)
```

⚠️ 정의가 하위 조각으로 옮겨 가면 이 문장은 **패키지 객체의 속성**만 바꾼다. 그 이름을
실제로 읽는 것은 `composition.config` 의 전역이므로 **아무것도 갈리지 않는다.** 게다가 증상이
한결같지 않다. 실 구현이 죽으면 빨개지지만, 실 구현이 무해한 값을 돌려주면 그 테스트는
**초록인 채로 아무것도 검증하지 않는다.**

## 🔒 이 센서가 보는 것

`monkeypatch.setattr` 의 대상이 composition 의 이름을 가리키면, 그 이름을 **정의한 조각**을
지목하는지 본다. 두 표기를 모두 본다.

- 문자열: `"src.infrastructure.composition.config._conn_factory"`
- 객체: `monkeypatch.setattr(composition.config, "_conn_factory", ...)`

⚠️ 반대 방향은 잡지 않는다. 어떤 이름을 갈아 끼워야 하는지는 그 테스트의 판단이고, 이
   센서가 정할 일이 아니다. 여기서 묻는 것은 **그 지목이 실제로 닿는가**뿐이다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_TEST = _ROOT / "test"
_PACKAGE = _ROOT / "src" / "infrastructure" / "composition"

_PACKAGE_PATH = "src.infrastructure.composition"
_MODULES = ("config", "parts", "runtime")


def _defining_module() -> dict[str, str]:
    """composition 의 이름 → 그 이름을 정의한 조각.

    🔒 판정을 함수로 뽑아 둔다. 아래 규칙과 대조가 **같은 표**를 읽게 하기 위해서다.
    """
    home: dict[str, str] = {}
    for module in _MODULES:
        tree = ast.parse((_PACKAGE / f"{module}.py").read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                home[node.name] = module
            elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                home[node.targets[0].id] = module
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                home[node.target.id] = module
    return home


def _dotted(node: ast.expr) -> str | None:
    """`a.b.c` 모양을 문자열로. 그 외에는 `None`."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _aliases(tree: ast.Module) -> set[str]:
    """이 파일이 composition 패키지를 부르는 이름들.

    🔴 별칭을 풀지 않으면 이 센서가 절반만 본다. 실측 2026-09-05: 두 파일이
       `import src.infrastructure.composition as comp` 로 받아 `setattr(comp, ...)` 를
       쓰는데, `composition` 이라는 낱말로만 찾으면 그 둘이 통째로 안 보인다. 그리고
       안 보이는 것은 **위반이 없는 것과 같은 초록**이다.
    """
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == _PACKAGE_PATH and alias.asname:
                    found.add(alias.asname)
        if isinstance(node, ast.ImportFrom) and node.module == "src.infrastructure":
            for alias in node.names:
                if alias.name == "composition":
                    found.add(alias.asname or "composition")
    return found


def _patch_targets() -> list[tuple[str, str, str]]:
    """(파일, 지목한 경로, 이름). composition 의 이름을 가리키는 `setattr` 만 모은다."""
    home = _defining_module()
    found: list[tuple[str, str, str]] = []
    for path in sorted(_TEST.rglob("*.py")):
        if "__pycache__" in path.parts or path.name == Path(__file__).name:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        relative = path.relative_to(_ROOT).as_posix()
        names_for_package = _aliases(tree) | {"composition"}
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "setattr"
                and node.args
            ):
                continue
            first = node.args[0]
            # 문자열 표기: monkeypatch.setattr("a.b.c", value)
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                target = first.value
                if target.startswith(f"{_PACKAGE_PATH}."):
                    found.append((relative, target, target.rsplit(".", 1)[1]))
                continue
            # 객체 표기: monkeypatch.setattr(composition[.module], "name", value)
            holder = _dotted(first)
            if holder is None or len(node.args) < 2:
                continue
            name_node = node.args[1]
            if not (isinstance(name_node, ast.Constant) and isinstance(name_node.value, str)):
                continue
            name = name_node.value
            root = holder.split(".")[0]
            if root in names_for_package and name in home:
                found.append((relative, f"{holder}.{name}", name))
    return found


def test_the_scan_finds_the_patch_sites() -> None:
    """🔒 양성 대조. 지목을 못 읽으면 아래 규칙이 공허하게 통과한다."""
    home = _defining_module()
    assert len(home) >= 150, f"composition 의 이름을 {len(home)}개만 읽었다(실측 191)"
    assert home.get("_conn_factory") == "config", "설정 읽기 조각의 이름을 못 찾는다"
    assert home.get("build_tick_runtime") == "runtime", "런타임 조립 조각의 이름을 못 찾는다"

    targets = _patch_targets()
    assert len(targets) >= 20, (
        f"composition 을 갈아 끼우는 자리를 {len(targets)}곳만 찾았다(실측 2026-09-05: 34). "
        "AST 탐색이 깨졌다"
    )


def test_the_scan_does_not_catch_unrelated_setattr() -> None:
    """🔒 음성 대조. 아무 `setattr` 이나 세면 규칙이 오탐에 묻힌다."""
    home = _defining_module()
    for _relative, target, name in _patch_targets():
        assert name in home, f"composition 에 없는 이름을 잡았다: {target}"

    # 🔒 별칭을 실제로 푼다. 이 대조가 없으면 위 규칙이 `comp` 표기를 통째로 못 본다.
    probe = ast.parse(
        "import src.infrastructure.composition as comp"
        + chr(10)
        + "from src.infrastructure import composition"
    )
    assert _aliases(probe) == {"comp", "composition"}, (
        f"별칭 해석이 깨졌다: {_aliases(probe)}. 별칭을 못 풀면 그 파일의 지목이 "
        "전부 안 보이고, 안 보이는 것은 위반이 없는 것과 같은 초록이다."
    )
    assert _aliases(ast.parse("import os")) == set(), "무관한 import 에 별칭을 만든다"


def test_every_patch_target_names_the_module_that_defines_it() -> None:
    """🚨 **정본 RED**: 지목이 패키지에 머무르면 그 갈아 끼우기는 닿지 않는다.

    🔴 `monkeypatch.setattr(composition, "X", ...)` 는 패키지 객체의 속성만 바꾼다. `X` 를
       실제로 읽는 것은 정의가 사는 조각의 전역이므로 **아무것도 갈리지 않는다.** 증상이
       한결같지 않은 것이 더 나쁘다 - 실 구현이 죽으면 빨개지지만, 무해한 값을 돌려주면
       그 테스트는 초록인 채로 아무것도 검증하지 않는다.

    고치는 법은 정의가 사는 조각을 지목하는 것이다.
    `monkeypatch.setattr(composition.config, "_conn_factory", ...)`
    """
    home = _defining_module()
    offenders: list[str] = []
    for relative, target, name in _patch_targets():
        holder = target.rsplit(".", 1)[0]
        if not holder.endswith(f".{home[name]}") and holder.split(".")[-1] != home[name]:
            offenders.append(f"{relative}: {target} (정의는 `{home[name]}`)")

    assert not offenders, (
        "패키지에 머무르는 갈아 끼우기 - 이 지목은 아무 데도 닿지 않는다:\n  "
        + "\n  ".join(sorted(offenders))
        + "\n정의가 사는 조각을 지목하라(`composition.config` · `composition.parts` · "
        "`composition.runtime`)."
    )


def test_the_pieces_reference_each_other_through_the_module_object() -> None:
    """🚨 **정본 RED**: 조각끼리 `from .config import name` 으로 받으면 안 된다.

    🔴 이름으로 받으면 **받는 조각의 네임스페이스에 새 참조**가 생긴다. 그러면
       `comp.config.state_db_dsn` 을 갈아도 `runtime` 안의 코드는 옛 함수를 계속 부르고,
       위 규칙이 요구하는 *"정의한 조각을 지목하라"* 가 거짓이 된다. 실측 2026-09-05 에
       그 상태로 테스트 15개가 조용히 빗나갔다.

    🔒 `config.state_db_dsn()` 처럼 모듈 객체로 부르면 조회가 **호출 시점**에 일어나므로
       한 자리만 갈면 모든 읽는 쪽이 함께 바뀐다. 그래서 정답이 하나로 고정된다.
    """
    offenders: list[str] = []
    for module in _MODULES:
        tree = ast.parse((_PACKAGE / f"{module}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.module and node.module.startswith(f"{_PACKAGE_PATH}."):
                names = ", ".join(alias.name for alias in node.names)
                offenders.append(f"{module}.py:{node.lineno}: from {node.module} import {names}")

    assert not offenders, (
        "조각끼리 이름으로 import 하고 있다 - 그러면 갈아 끼우기가 읽는 쪽에 닿지 않는다:\n  "
        + "\n  ".join(offenders)
        + "\n`from src.infrastructure.composition import config` 로 받고 "
        "`config.state_db_dsn()` 처럼 모듈 객체로 불러라."
    )
