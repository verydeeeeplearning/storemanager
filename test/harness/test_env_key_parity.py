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
    """`os.getenv`·`getenv`(alias)·`os.environ.get`·`environ.get` 호출 대상인지."""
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


def _wrapper_key_params(tree: ast.Module) -> dict[str, tuple[int, str]]:
    """env를 자기 파라미터로 읽는 래퍼 함수를 자동발견 — {함수명: (키 파라미터 위치, 이름)}.

    예: `def _bounded_int_env(name, ...): os.environ.get(name, ...)` → `(0, "name")`.
    래퍼를 새로 만들어도 등록 없이 잡힌다(사각지대 차단 — 이전엔 래퍼 경유 키가 미탐지였다).
    """
    wrappers: dict[str, tuple[int, str]] = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        params = [a.arg for a in fn.args.args]
        for node in ast.walk(fn):
            key_name: str | None = None
            if isinstance(node, ast.Call) and node.args and _is_env_getter(node.func):
                if isinstance(node.args[0], ast.Name):
                    key_name = node.args[0].id
            elif isinstance(node, ast.Subscript) and _is_os_environ(node.value):
                if isinstance(node.slice, ast.Name):
                    key_name = node.slice.id
            if key_name is not None and key_name in params:
                wrappers[fn.name] = (params.index(key_name), key_name)
    return wrappers


def _wrapper_call_reads(tree: ast.Module, wrappers: dict[str, tuple[int, str]]) -> set[str]:
    """발견된 래퍼의 호출부에서 literal 키를 READ로 수집(위치 인자·키워드 인자 모두)."""
    reads: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        fn_name = (
            func.id
            if isinstance(func, ast.Name)
            else (func.attr if isinstance(func, ast.Attribute) else None)
        )
        if fn_name not in wrappers:
            continue
        idx, param_name = wrappers[fn_name]
        key = _str_const(node.args[idx]) if len(node.args) > idx else None
        if key is None:
            key = next(
                (_str_const(kw.value) for kw in node.keywords if kw.arg == param_name),
                None,
            )
        if key:
            reads.add(key)
    return reads


def _src_env_reads() -> set[str]:
    reads: set[str] = set()
    trees = [ast.parse(py.read_text(encoding="utf-8")) for py in _SRC.rglob("*.py")]
    wrappers: dict[str, tuple[int, str]] = {}
    for tree in trees:  # 1차: 래퍼 자동발견(모듈 경계 무관 — 이름 기준)
        wrappers.update(_wrapper_key_params(tree))
    for tree in trees:  # 2차: 직접 READ + 래퍼 호출 READ
        visitor = _EnvReadVisitor()
        visitor.visit(tree)
        reads |= visitor.reads
        reads |= _wrapper_call_reads(tree, wrappers)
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


def test_wrapper_reads_detected():
    # 회귀: 래퍼 헬퍼(_bounded_int_env 등) 경유 키도 READ로 잡는다 — 이전 사각지대.
    src = (
        "import os\n"
        "def _bounded_int_env(name, default, *, minimum, maximum):\n"
        "    return int(os.environ.get(name, str(default)))\n"
        "a = _bounded_int_env('WRAPPED_POS', 1, minimum=0, maximum=9)\n"
        "b = _bounded_int_env(name='WRAPPED_KW', default=1, minimum=0, maximum=9)\n"
        "c = _bounded_int_env(dynamic_key, 1, minimum=0, maximum=9)\n"  # 비-literal은 제외
    )
    tree = ast.parse(src)
    wrappers = _wrapper_key_params(tree)
    assert wrappers == {"_bounded_int_env": (0, "name")}
    reads = _wrapper_call_reads(tree, wrappers)
    assert reads == {"WRAPPED_POS", "WRAPPED_KW"}


def test_known_wrapper_keys_present_in_src_reads():
    # 실 코드 고정: composition.py의 _bounded_int_env 경유 키가 수집돼야 한다.
    assert "DEEP_AGENT_JOB_TIMEOUT_SECONDS" in _src_env_reads()


def test_documented_keys_accepts_export_prefix(tmp_path):
    # `export KEY=` 형태도 문서 키로 인식(파서 robustness).
    fake = tmp_path / ".env.example"
    fake.write_text("export FOO_BAR=1\nBAZ=2\n# comment\n", encoding="utf-8")
    assert _documented_keys(fake) == {"FOO_BAR", "BAZ"}
