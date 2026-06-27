"""env-key parity 센서 — src/가 읽는 env 키가 .env.example에 문서화됐는지 강제 (PLAN_38 R7 §6#7).

always-green 하네스 센서(마커 없이 상시 실행). AST로 `os.getenv`·`os.environ.get`·`os.environ[...]`
**READ**를 수집하고(WRITE `os.environ[k]=v` 제외 — 내부 파생 키는 운영자 설정 대상 아님),
.env.example 문서 키와 비교한다. 미문서 READ 키가 있으면 실패 — 운영자 설정 키가 템플릿에서
누락되거나 코드↔문서 키 drift(예: LAW_OC↔LAW_REF_OC)가 머지되는 것을 차단한다. 단방향
(code_reads ⊆ documented): 문서 초과 키(deploy/future)는 허용한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_ENV_EXAMPLE = _ROOT / ".env.example"


def _documented_keys(path: Path = _ENV_EXAMPLE) -> set[str]:
    """`.env.example`의 `KEY=...`(또는 `export KEY=...`) 라인에서 문서 키를 수집(주석·빈줄 제외)."""
    keys: set[str] = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key = line.split("=", 1)[0].strip()
        if key.startswith("export "):  # `export KEY=` 형태 허용
            key = key[len("export ") :].strip()
        if key and key == key.upper():  # ENV 키 형태(대문자/언더스코어)
            keys.add(key)
    return keys


def _str_const(node: ast.expr | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _is_os_environ(node: ast.expr) -> bool:
    """`os.environ` 또는 alias(`from os import environ` → bare `environ`) 표현식인지."""
    if (
        isinstance(node, ast.Attribute)
        and node.attr == "environ"
        and isinstance(node.value, ast.Name)
        and node.value.id == "os"
    ):
        return True
    return isinstance(node, ast.Name) and node.id == "environ"


def _is_env_getter(func: ast.expr) -> bool:
    """`os.getenv`·`getenv`(alias)·`os.environ.get`·`environ.get` 호출 대상인지.

    ⚠️ 한계: literal 키 직접 호출만 잡는다 — 래퍼 헬퍼(`def env(k): return os.getenv(k)`)나
    비-literal 키는 dataflow가 필요해 잡지 않는다. 그런 간접 패턴은 도입하지 않는다(직접 호출 규약).
    """
    if isinstance(func, ast.Name):  # from os import getenv → bare getenv(...)
        return func.id == "getenv"
    if isinstance(func, ast.Attribute):
        if func.attr == "getenv" and isinstance(func.value, ast.Name) and func.value.id == "os":
            return True
        return func.attr == "get" and _is_os_environ(func.value)
    return False


class _EnvReadVisitor(ast.NodeVisitor):
    """env READ 키만 수집 — `os.environ[k]=v`(WRITE target)는 제외."""

    def __init__(self) -> None:
        self.reads: set[str] = set()
        self._write_targets: set[int] = set()

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            self._write_targets.add(id(target))
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self._write_targets.add(id(node.target))
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if node.args and _is_env_getter(node.func):
            key = _str_const(node.args[0])
            if key:
                self.reads.add(key)
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if id(node) not in self._write_targets and _is_os_environ(node.value):
            key = _str_const(node.slice)
            if key:
                self.reads.add(key)
        self.generic_visit(node)


def _src_env_reads() -> set[str]:
    reads: set[str] = set()
    for py in _SRC.rglob("*.py"):
        visitor = _EnvReadVisitor()
        visitor.visit(ast.parse(py.read_text(encoding="utf-8")))
        reads |= visitor.reads
    return reads


def test_src_env_reads_are_documented_in_env_example():
    documented = _documented_keys()
    undocumented = sorted(_src_env_reads() - documented)
    assert not undocumented, (
        f"src/가 읽지만 .env.example에 미문서된 env 키: {undocumented} — "
        ".env.example에 추가하라(운영자 설정 키 누락·코드↔문서 drift 방지)"
    )


def test_writes_are_not_treated_as_reads():
    # 회귀: os.environ[k]=v 파생 키(raganything_ingest의 POSTGRES_*)는 READ로 오인되지 않는다.
    reads = _src_env_reads()
    assert "POSTGRES_HOST" not in reads  # WRITE target → 운영자 설정 키 아님


def test_aliased_environ_and_getenv_reads_detected():
    # alias 형태(from os import environ, getenv)도 READ로 잡는다 — 미래 리팩터 우회 차단.
    src = (
        "from os import environ, getenv\n"
        "a = environ['ALIASED_SUB']\n"
        "b = environ.get('ALIASED_GET')\n"
        "c = getenv('ALIASED_FN')\n"
        "environ['ALIASED_WRITE'] = '1'\n"  # WRITE는 제외
    )
    visitor = _EnvReadVisitor()
    visitor.visit(ast.parse(src))
    assert {"ALIASED_SUB", "ALIASED_GET", "ALIASED_FN"} <= visitor.reads
    assert "ALIASED_WRITE" not in visitor.reads


def test_documented_keys_accepts_export_prefix(tmp_path):
    # `export KEY=` 형태도 문서 키로 인식(파서 robustness).
    fake = tmp_path / ".env.example"
    fake.write_text("export FOO_BAR=1\nBAZ=2\n# comment\n", encoding="utf-8")
    assert _documented_keys(fake) == {"FOO_BAR", "BAZ"}
