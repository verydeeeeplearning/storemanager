"""`create_deep_agent` 는 `src` 에서 단일 조립 함수 한 곳에서만 부른다. PLAN_70 Phase 4 (4.7).

## 왜 단일 지점이어야 하는가

general-purpose 하위 에이전트를 끄는 조치(하네스 프로필 등록과 조립 직후 검사)와
프레임워크 내장 `execute` 도구 제외는 `create_deep_agent` 를 **부르는 자리**에서만 효력이
있다. Phase 5 의 매니저 에이전트가 이 함수를 거치지 않고 `create_deep_agent` 를 직접
부르면, 같은 틈이 그 에이전트에서 다시 열린다. 호출 자리를 하나로 고정해 두면 새 호출이
생기는 순간 이 센서가 빨개지고, 새 조립은 단일 조립 함수로 모아야 한다.

## 이 센서가 재는 것

`src` 전체에서 `create_deep_agent` 이름의 import 와 호출이 `ASSEMBLY_FILE` 의
`assemble_deep_agent` 함수 안에 호출 1회뿐인지 본다. 별칭 import, 속성 접근
(`deepagents.create_deep_agent`), 다른 모듈에서의 import 모두 위반이다. 센서가 눈먼 채
초록이 되지 않도록, 위반 소스를 일부러 만들어 발화하는지도 함께 확인한다.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

import pytest

pytestmark = pytest.mark.security

_ROOT: Final = Path(__file__).resolve().parents[2]
_SRC: Final = _ROOT / "src"
ASSEMBLY_FILE: Final = "src/infrastructure/agents/deep_agent_assembly.py"
ASSEMBLY_FUNCTION: Final = "assemble_deep_agent"
_NAME: Final = "create_deep_agent"


def _sites(source: str) -> list[tuple[str, int, str | None]]:
    """`create_deep_agent` 의 import 와 호출 자리: (종류, 줄, 감싸는 함수 이름)."""
    tree = ast.parse(source)
    found: list[tuple[str, int, str | None]] = []

    def visit(node: ast.AST, enclosing: str | None) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            enclosing = node.name
        if isinstance(node, ast.ImportFrom):
            if any(alias.name == _NAME for alias in node.names):
                found.append(("import", node.lineno, enclosing))
        elif isinstance(node, ast.Import):
            pass  # `import deepagents` 자체는 호출이 아니다. 속성 호출은 아래에서 잡는다.
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name == _NAME:
                found.append(("call", node.lineno, enclosing))
        for child in ast.iter_child_nodes(node):
            visit(child, enclosing)

    visit(tree, None)
    return found


def _violations(relative_path: str, source: str) -> list[str]:
    sites = _sites(source)
    if relative_path != ASSEMBLY_FILE:
        return [f"{relative_path}:{line} {kind}" for kind, line, _ in sites]
    problems = [
        f"{relative_path}:{line} {kind} 가 {ASSEMBLY_FUNCTION} 밖에 있다 ({enclosing})"
        for kind, line, enclosing in sites
        if kind == "call" and enclosing != ASSEMBLY_FUNCTION
    ]
    calls = [site for site in sites if site[0] == "call"]
    if len(calls) != 1:
        problems.append(f"{relative_path}: 호출이 {len(calls)}개다 (1개여야 한다)")
    return problems


def test_create_deep_agent_is_called_only_from_the_single_assembly_function() -> None:
    violations: list[str] = []
    seen_assembly = False
    for path in sorted(_SRC.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        relative = path.relative_to(_ROOT).as_posix()
        seen_assembly = seen_assembly or relative == ASSEMBLY_FILE
        violations.extend(_violations(relative, path.read_text(encoding="utf-8")))

    assert seen_assembly, f"단일 조립 파일이 없다: {ASSEMBLY_FILE}"
    assert not violations, (
        "create_deep_agent 를 단일 조립 함수 밖에서 부르거나 import 한다. "
        f"{ASSEMBLY_FILE} 의 {ASSEMBLY_FUNCTION} 으로 모은다:\n  " + "\n  ".join(violations)
    )


# ---------------------------------------------------------------------------
# 양성 대조군: 센서가 실제로 발화하는가
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [
        "from deepagents import create_deep_agent\nagent = create_deep_agent(model='m')\n",
        "import deepagents\nagent = deepagents.create_deep_agent(model='m')\n",
        "from deepagents import create_deep_agent as build\nagent = build(model='m')\n",
        "from deepagents.graph import create_deep_agent\n",
    ],
    ids=["from-import-call", "attribute-call", "aliased-import", "graph-module-import"],
)
def test_a_stray_use_outside_the_assembly_file_is_flagged(source: str) -> None:
    assert _violations("src/infrastructure/agents/other.py", source)


def test_a_call_outside_the_assembly_function_is_flagged_even_in_the_assembly_file() -> None:
    source = (
        "from deepagents import create_deep_agent\n"
        "def build_other():\n"
        "    return create_deep_agent(model='m')\n"
        "def assemble_deep_agent():\n"
        "    return create_deep_agent(model='m')\n"
    )

    assert _violations(ASSEMBLY_FILE, source)


def test_the_assembly_file_with_exactly_one_call_inside_the_function_passes() -> None:
    source = (
        "from deepagents import create_deep_agent\n"
        "def assemble_deep_agent():\n"
        "    return create_deep_agent(model='m')\n"
    )

    assert _violations(ASSEMBLY_FILE, source) == []
