"""env-key parity 센서 — src/가 읽는 env 키가 .env.example에 문서화됐는지 강제 (PLAN_38 R7 §6#7).

always-green 하네스 센서(마커 없이 상시 실행). AST로 `os.getenv`·`os.environ.get`·`os.environ[...]`
**READ**를 수집하고(WRITE `os.environ[k]=v` 제외 — 내부 파생 키는 운영자 설정 대상 아님),
.env.example 문서 키와 비교한다. 미문서 READ 키가 있으면 실패 — 운영자 설정 키가 템플릿에서
누락되거나 코드↔문서 키 drift(예: LAW_OC↔LAW_REF_OC)가 머지되는 것을 차단한다. 단방향
(code_reads ⊆ documented): 문서 초과 키(deploy/future)는 허용한다.
"""

from __future__ import annotations

import ast
import re
import subprocess
import textwrap
from pathlib import Path

import pytest
from test.support.deployed_code import shipped_scripts_outside_src

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_ENV_EXAMPLE = _ROOT / ".env.example"
_SELF = Path(__file__).resolve().relative_to(_ROOT).as_posix()


def _runtime_python() -> list[Path]:
    """운영자의 환경에서 실제로 도는 파이썬. `src/` 와 **이미지에 실린 스크립트**다.

    🔴 예전에는 `src/` 만 봤다. 그런데 Cloud Run Job 은 `scripts/workers/` 의 파일을
       직접 실행하고, 그 파일도 env 를 읽는다. 실측(2026-09-04)으로
       `BIZINFO_INGEST_ROWS`·`BIZINFO_INGEST_MAX_PAGES` 둘이 문서 밖에 있었다.

    🔒 `scripts/` **전체**는 아니다. 시드·E2E·CI 보조 스크립트는 운영자가 설정하지 않는
       키(`GITHUB_OUTPUT`·`GITHUB_REPOSITORY`)를 읽으므로, 전체를 세면 `.env.example` 이
       운영자와 무관한 키로 오염된다(실측 13건 중 2건이 그렇다). 무엇이 실리는지는
       Dockerfile 의 COPY 목록이 정하고, 그 판정은 `test/support/deployed_code.py` 가 소유한다.
    """
    return sorted(_SRC.rglob("*.py")) + shipped_scripts_outside_src()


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


#: 우리 헬퍼도 **env 읽기**다. 등록하지 않으면 헬퍼로 옮긴 키가 문서 대조에서
#: 통째로 사라진다 — 실제로 그렇게 됐다(2026-08-16, `_bounded_int_env`가 `env_text`로
#: 바뀌자 `DEEP_AGENT_JOB_TIMEOUT_SECONDS`를 비롯한 29곳이 센서 사각지대로 떨어졌다).
_HELPER_GETTERS = frozenset({"env_text", "env_int", "env_float"})


def _is_env_getter(func: ast.expr) -> bool:
    """`os.getenv`·`getenv`(alias)·`os.environ.get`·`environ.get`·우리 헬퍼 호출 대상인지."""
    if isinstance(func, ast.Name):  # from os import getenv → bare getenv(...)
        return func.id == "getenv" or func.id in _HELPER_GETTERS
    if isinstance(func, ast.Attribute) and func.attr in _HELPER_GETTERS:
        return True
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


def _module_string_constants(tree: ast.Module) -> dict[str, str]:
    """모듈 최상단의 `NAME = "LITERAL"` 을 모은다 (주석 붙은 `NAME: Final = "..."` 포함)."""
    consts: dict[str, str] = {}
    for node in tree.body:
        value = getattr(node, "value", None)
        if not (isinstance(value, ast.Constant) and isinstance(value.value, str)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        for target in targets:
            if isinstance(target, ast.Name):
                consts[target.id] = value.value
    return consts


def _constant_env_reads(tree: ast.Module) -> set[str]:
    """🔴 **모듈 상수 경유 읽기.** `values.get(PAYMENT_VENDOR_ENV)` 같은 모양이다.

    ⚠️ 이 사각지대는 실제로 뚫렸다(2026-08-29, PLAN_60 P1.4). `build_map_search_adapter`
    는 리터럴을 써서 잡혔는데, 같은 구조를 상수로 쓴 결제 어댑터는 **조용히 통과**했다 —
    센서의 목적이 정확히 *"코드↔문서 drift 방지"* 인데 그 drift 를 만드는 방법이 하나 열려
    있었다.

    🔒 값이 대문자 env 키 모양일 때만 센다. 상수라고 전부 env 키는 아니다.
    """
    consts = _module_string_constants(tree)
    if not consts:
        return set()
    reads: set[str] = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and node.args):
            continue
        first = node.args[0]
        if not isinstance(first, ast.Name) or first.id not in consts:
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        # `.get(...)`·`getenv(...)` 와 **우리 헬퍼**만 본다 — 임의 함수의 첫 인자까지
        # 세면 오탐이 는다.
        #
        # 🔴 **헬퍼를 더한 이유** (2026-09-06 실측). 처음에는 이름 집합 둘만 봤는데, 같은
        #    파일이 바로 위에서 `_HELPER_GETTERS` 로 `env_text`·`env_int`·`env_float` 도
        #    env 읽기라고 **이미 선언하고 있었다.** 그래서 상수를 그 헬퍼에 넘기는 형태가
        #    조용히 빠졌다. 즉 사각지대를 한 번 막으면서 그 확장이 **자기 파일의 판정을
        #    부르지 않아** 바로 옆에 같은 모양의 구멍을 남겼다
        #    ([[control-must-call-the-real-predicate]]).
        #
        # 🔴 대가가 실제로 발생해 있었다. `env_text(OKF_INGEST_TENANT_ENV, "")` 로 읽는
        #    `OKF_INGEST_TENANT_ID` 가 `.env.example` 에 없었고, 그 키는 `APP_ENV=prod`
        #    에서 비면 인입 조립이 `RuntimeError` 로 죽는다. 즉 okf-ingest Cloud Run Job
        #    이 10분마다 예외로 끝나는데, 파리티 센서는 초록이었다. 확장으로 드러난 미문서
        #    키는 넷이다(`OKF_INGEST_TENANT_ID`·`OKF_INGEST_CEILING_KRW`·
        #    `KNOWLEDGE_UPLOAD_MAX_BYTES`·`KNOWLEDGE_TENANT_MAX_UPLOADS_PER_HOUR`).
        #
        # 🔒 이름 집합을 **지우지 않고 합집합으로** 넓힌다. `_is_env_getter` 는
        #    `values.get(...)` 처럼 `os.environ` 을 지역 이름에 담아 부르는 형태를 거부하는데,
        #    결제 어댑터가 정확히 그 형태다. 판정을 갈아 끼우면 그 셋을 잃는다.
        if name not in {"get", "getenv"} and not _is_env_getter(func):
            continue
        key = consts[first.id]
        if key and key == key.upper() and key.replace("_", "").isalnum():
            reads.add(key)
    return reads


#: 🔴 **운영체제가 주는 값이지 운영자가 설정하는 값이 아니다.**
#:
#: 이 센서의 판정은 *"코드가 읽는 키는 `.env.example` 에 있어야 한다"* 인데, 그 규칙의
#: 목적은 **운영자가 설정해야 할 키가 템플릿에서 빠지는 것**을 막는 것이다. 프로세스
#: 환경이 이미 들고 있는 값은 그 목적 밖에 있고, 오히려 **문서화하면 해롭다**:
#: `.env.example` 을 복사해 `.env` 로 쓰는 것이 이 레포의 규약이고
#: (`uv run --env-file .env`), 거기 `PATH=` 가 빈 값으로 들어가면 그 프로세스가 실행하는
#: 모든 하위 명령이 실행 파일을 찾지 못한다. 즉 이 목록에 이름을 더하는 것은 예외를
#: 봐주는 것이 아니라 **다른 종류의 값**이라고 말하는 것이다.
#:
#: ⚠️ 좁게 유지한다. 아래 `test_process_env_names_are_not_operator_keys` 가 이 목록의
#:    이름들이 `.env.example` 에 **없다는 것**을 강제하므로, 운영자 설정 키를 여기 넣어
#:    센서를 조용히 통과시키려 하면 그 시도 자체가 빨개진다.
_PROCESS_ENV_NAMES = frozenset({"PATH"})


def _src_env_reads() -> set[str]:
    reads: set[str] = set()
    trees = [ast.parse(py.read_text(encoding="utf-8")) for py in _runtime_python()]
    wrappers: dict[str, tuple[int, str]] = {}
    for tree in trees:  # 1차: 래퍼 자동발견(모듈 경계 무관 — 이름 기준)
        wrappers.update(_wrapper_key_params(tree))
    for tree in trees:  # 2차: 직접 READ + 래퍼 호출 READ + 모듈 상수 경유 READ
        visitor = _EnvReadVisitor()
        visitor.visit(tree)
        reads |= visitor.reads
        reads |= _wrapper_call_reads(tree, wrappers)
        reads |= _constant_env_reads(tree)
    return reads - _PROCESS_ENV_NAMES


def test_src_env_reads_are_documented_in_env_example():
    documented = _documented_keys()
    undocumented = sorted(_src_env_reads() - documented)
    assert not undocumented, (
        f"src/가 읽지만 .env.example에 미문서된 env 키: {undocumented} — "
        ".env.example에 추가하라(운영자 설정 키 누락·코드↔문서 drift 방지)"
    )


def test_process_env_names_are_not_operator_keys():
    """🚨 제외 목록은 **반증 가능해야 한다.**

    🔴 `_PROCESS_ENV_NAMES` 는 파리티 판정에서 이름을 빼는 장치다. 그 장치에 운영자
       설정 키를 넣으면 센서가 조용해지고, 조용해진 센서는 초록과 구별되지 않는다. 그래서
       반대 방향을 강제한다 - 여기 적힌 이름은 `.env.example` 에 **있으면 안 된다.**
       운영자가 설정하는 키라면 문서에 있어야 하고, 문서에 있다면 제외할 이유가 없다.
    """
    documented = _documented_keys()
    leaked = sorted(_PROCESS_ENV_NAMES & documented)
    assert not leaked, (
        f"프로세스 환경 이름이 .env.example 에 문서화됐다: {leaked} — "
        "둘 중 하나가 틀렸다. 운영자 설정 키면 _PROCESS_ENV_NAMES 에서 빼고, "
        "운영체제가 주는 값이면 .env.example 에서 빼라"
    )


def test_the_exclusion_does_not_swallow_a_real_key():
    """🔒 양성 대조. 제외를 넣은 뒤에도 미문서 키가 여전히 잡히는지 본다.

    ⚠️ 이것이 없으면 위 제외가 *"아무것도 안 잡는다"* 로 넓어져도 스위트가 초록이다.
    """
    source = textwrap.dedent(
        """
        import os

        x = os.environ.get("PATH")
        y = os.environ.get("SO_FAKE")
        """
    )
    visitor = _EnvReadVisitor()
    visitor.visit(ast.parse(source))
    assert {"PATH", "SO_FAKE"} <= visitor.reads, "수집 단계는 두 이름을 모두 봐야 한다"
    assert (visitor.reads - _PROCESS_ENV_NAMES) == {"SO_FAKE"}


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


# ---------------------------------------------------------------------------
# 빈 env 값은 default가 아니다 (2026-08-16 실측 — import가 깨졌다)
# ---------------------------------------------------------------------------


def _numeric_env_reads_without_helper() -> list[str]:
    """`int(os.environ.get(NAME, default))` 형태를 찾는다 — 빈 값이면 터진다."""
    offenders: list[str] = []
    for path in _runtime_python():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in {"int", "float"}
                and node.args
            ):
                continue
            inner = node.args[0]
            # 대상은 **env 읽기**뿐이다. 평범한 dict `.get(k, default)`는 무관하다.
            if not (
                isinstance(inner, ast.Call) and len(inner.args) >= 2 and _is_env_getter(inner.func)
            ):
                continue
            key = inner.args[0].value if isinstance(inner.args[0], ast.Constant) else "<dyn>"
            rel = path.relative_to(_ROOT).as_posix()
            offenders.append(f"{rel}:{node.lineno}  {key}")
    return offenders


def test_numeric_env_reads_go_through_the_empty_safe_helper():
    """🔒 `int(os.environ.get(K, d))`를 쓰지 않는다 — `app_env.env_int`를 쓴다.

    `os.environ.get(name, default)`는 키가 **있고 비어 있으면** default가 아니라 `''`를
    준다. default는 키가 *없을* 때만 쓰인다. 그런데 `.env`는 "아직 안 채운 항목"을
    `KEY=`로 적는다 — 사람에겐 미설정, 프로세스엔 **설정된 빈 값**이다.

    실측(2026-08-16): `uv run --env-file .env pytest`가 이것 하나로 **수집 단계에서
    중단**됐다.

        _MAX_UPLOAD_BYTES = int(os.environ.get("UPLOAD_MAX_BYTES", str(10 * 1024 * 1024)))
        → ValueError: invalid literal for int() with base 10: ''

    모듈 수준이라 **import가 깨졌다**. 전수 조사로 같은 형태가 15곳 나왔고 2곳이
    모듈 수준이었다. 하나의 오해가 반복된 것이라 방어도 **한 곳**에 둔다.

    ⚠️ 빈 값을 관대하게 보는 것과 **잘못된 값**을 관대하게 보는 것은 다르다.
    `env_int`는 `KEY=abc`에 대해서는 여전히 fail-fast다.
    """
    offenders = _numeric_env_reads_without_helper()
    assert offenders == [], (
        "빈 env 값에 취약한 숫자 변환이 있습니다 — `app_env.env_int`/`env_float`를 쓰세요:\n"
        + "\n".join(f"  {item}" for item in offenders)
        + "\n\n`os.environ.get(K, default)`의 default는 키가 **없을 때만** 쓰입니다.\n"
        "`K=`(빈 값)이면 `''`가 넘어와 int()가 터지고, 모듈 수준이면 import가 깨집니다."
    )


# ---------------------------------------------------------------------------
# 빈 값 + 꼬리주석 = 파서가 갈리는 유일한 형태 (2026-08-15 실측)
# ---------------------------------------------------------------------------

_EMPTY_WITH_TRAILING_COMMENT = re.compile(r"^(?:export[ \t]+)?([A-Z0-9_]+)=[ \t]*#")
"""`KEY=  # 설명` — 사람에겐 '미기입'이지만 파서 절반은 주석을 **값으로** 읽는다."""


def test_no_key_is_documented_as_an_empty_value_with_a_trailing_comment():
    """🔒 이 형태를 템플릿에 두지 않는다 — 파서마다 다르게 읽힌다.

    실측(2026-08-15)으로 확인한 분기:

    | `.env` 줄 | `python-dotenv` / `pydantic-settings` | `uv run --env-file` |
    |---|---|---|
    | `KEY=  # 설명` | **`'# 설명'`** (truthy!) | `''` |
    | `KEY=` | `''` | `''` |
    | `KEY=real # 설명` | `'real'` | `'real'` |

    값이 있을 때만 꼬리주석이 떨어진다. 비어 있으면 주석이 통째로 값이 된다.

    이 템플릿은 **개발자가 그대로 복사하는 파일**이라 파급이 크다. 예전엔 47줄이
    이 형태였고 거기에 `DEEPSEEK_API_KEY`·`TAVILY_API_KEY`를 비롯한 크레덴셜 5개가
    있었다 — `cp .env.example .env`만으로 `Settings.use_tavily`가 `True`가 되고
    `os.environ["DEEPSEEK_API_KEY"]`가 설명 문구가 됐다. 크레덴셜 부재가
    fail-closed가 아니라 **먼 곳의 인증 실패**로 늦게 드러나는 형태다.

    소비자마다 방어하는 대신 **표기를 한 가지로 통일**한다 — 주석은 키 윗줄에 둔다.
    """
    offenders = [
        f"{lineno}: {match.group(1)}"
        for lineno, raw in enumerate(_ENV_EXAMPLE.read_text(encoding="utf-8").splitlines(), 1)
        if (match := _EMPTY_WITH_TRAILING_COMMENT.match(raw.strip()))
    ]
    assert offenders == [], (
        "`.env.example`에 빈 값 + 꼬리주석 형태가 있습니다 — 파서마다 다르게 읽힙니다:\n"
        + "\n".join(f"  {item}" for item in offenders)
        + "\n\n주석을 키 **윗줄**로 옮기세요:\n"
        "    # 설명\n"
        "    KEY=\n"
        "값이 실제로 있는 줄(`KEY=value  # 설명`)은 이 규칙과 무관합니다."
    )


def test_module_constant_env_reads_are_detected() -> None:
    """🔴 **내가 걸어 들어간 사각지대의 회귀 센서** (PLAN_60 P1.4, 2026-08-29).

    `PAYMENT_GATEWAY_*` 셋을 모듈 상수로 두고 `values.get(CONST)` 로 읽었더니 파리티
    센서가 조용했다. 리터럴을 쓰는 `NAVER_CLIENT_ID` 는 잡히는데 같은 구조가 상수면
    통과하는 상태였다 — 우회로가 **문법 하나** 차이였다.

    🔒 여기서 양성 대조를 고정한다. 이 셋이 빠지면 확장이 되돌려진 것이다.
    """
    reads = _src_env_reads()
    for key in ("PAYMENT_GATEWAY_VENDOR", "PAYMENT_GATEWAY_API_KEY", "STOREOS_PHONE_HASH_PEPPER"):
        assert key in reads, f"{key} 가 상수 경유라 미탐지다 — 센서 확장이 되돌려졌다"


def test_arbitrary_first_arguments_are_not_counted_as_env_reads() -> None:
    """음성 대조 — 확장이 *무엇이든* 세는 것이 아님을 보인다.

    ⚠️ 상수의 첫 인자를 전부 env 키로 세면 오탐이 늘고, 그러면 `.env.example` 이
    운영자가 설정하지 않는 값으로 오염된다.
    """
    tree = ast.parse(
        'SOME_LABEL = "NOT_AN_ENV_KEY"\ndef f(registry):\n    return registry.lookup(SOME_LABEL)\n'
    )
    assert _constant_env_reads(tree) == set()


def test_helper_getters_also_resolve_module_constants() -> None:
    """🔴 **바로 옆에 남아 있던 같은 모양의 구멍** (2026-09-06 실측).

    상수 경유 읽기를 잡도록 한 번 넓혔는데, 그 확장이 `{"get", "getenv"}` 라는 손으로 적은
    이름 집합을 썼다. 그런데 같은 파일이 `_HELPER_GETTERS` 로 `env_text`·`env_int`·
    `env_float` 도 env 읽기라고 이미 선언하고 있었으므로, **헬퍼 + 상수** 조합이 그대로
    빠져 있었다.

    🔒 양성 대조를 여기 고정한다. 셋 다 우리 헬퍼이고 셋 다 실제로 쓰인다.
    """
    tree = ast.parse(
        'KEY_A = "HELPER_CONST_TEXT"\n'
        'KEY_B = "HELPER_CONST_INT"\n'
        'KEY_C = "HELPER_CONST_FLOAT"\n'
        'a = env_text(KEY_A, "")\n'
        "b = env_int(KEY_B, 1)\n"
        "c = env_float(KEY_C, 1.0)\n"
    )
    assert _constant_env_reads(tree) == {
        "HELPER_CONST_TEXT",
        "HELPER_CONST_INT",
        "HELPER_CONST_FLOAT",
    }


def test_the_environ_alias_constant_path_is_not_lost() -> None:
    """🔒 음성 대조의 짝. 확장이 **기존 경로를 갈아 끼우지 않았다**는 것을 고정한다.

    `_is_env_getter` 는 `values.get(...)` 을 거부한다 — `values` 는 `os.environ` 이 아니라
    지역 이름이기 때문이다. 그런데 결제 어댑터가 정확히 그 형태다. 그래서 판정을
    갈아 끼우지 않고 **합집합으로** 넓혔고, 이 대조가 그 합집합을 지킨다.
    """
    tree = ast.parse(
        'VENDOR = "ALIASED_CONST_VENDOR"\n'
        "def f(env=None):\n"
        "    values = os.environ if env is None else env\n"
        "    return values.get(VENDOR)\n"
    )
    assert _constant_env_reads(tree) == {"ALIASED_CONST_VENDOR"}


def test_the_prod_fail_closed_ingest_key_is_seen() -> None:
    """🚨 **정본 RED 의 회귀 고정.** 이 키가 문서 밖에 있어도 센서가 초록이었다.

    `OKF_INGEST_TENANT_ID` 는 `env_text(OKF_INGEST_TENANT_ENV, "")` 로 읽히고,
    `APP_ENV=prod` 에서 비면 인입 조립이 `RuntimeError` 로 죽는다. 즉 okf-ingest
    Cloud Run Job 이 10분마다 예외로 끝나는데, **증상이 배포 시점에 나타나지 않는다** —
    조립이 잡 안에서 죽으므로 배포는 성공으로 보인다.
    """
    assert "OKF_INGEST_TENANT_ID" in _src_env_reads(), (
        "헬퍼 + 상수 경유 읽기가 다시 미탐지다 — `_constant_env_reads` 의 확장이 되돌려졌다."
    )


# ---------------------------------------------------------------------------
# 역방향. 문서에만 있고 아무도 읽지 않는 키 (2026-09-04)
# ---------------------------------------------------------------------------

_DEAD_DOCUMENTED_KEYS_AWAITING_HUMAN_DECISION = {
    # 🔴 잴 대상이 없다. dossier specialist 는 `tools=[]` 로 만들어지므로(도너 원본도
    #    `tool_names=()` 였다) 도구 호출이 **구조적으로 0** 이다. 즉 이 상한은 구현이 안 온
    #    것이 아니라 상한을 걸 행위 자체가 없다. MON-03 이 도구를 여는 날 이 등재를 푼다.
    "DEEP_AGENT_MAX_TOOL_CALLS",
    # 🔴 파이썬 밖에서 정해진다. KP 구성은 컨테이너 쪽(MinerU·AGE·임베딩 엔드포인트)이
    #    소유하고, `src/` 는 `KP_EMBEDDING_PROVIDER` 만 읽는다. 실측 2026-09-05: 이 넷은
    #    레포의 어떤 텍스트 파일에도 이름이 없다 - compose 파일에도 워크플로에도 없다.
    #    즉 문서만 있고 그 값을 받는 곳이 이 레포 밖에도 아직 없다.
    "KP_EMBEDDING_ENDPOINT",
    "KP_GRAPH_STORAGE",
    "KP_PARSER_BACKEND",
    "KP_RERANK_ENDPOINT",
}
"""읽는 곳이 **레포 어디에도 없는** 문서 키 (2026-09-04 실측 10개 → 2026-09-05 실측 5개).

🔒 면제가 아니라 **미해소 선언**이다. 각 키는 둘 중 하나다. 구현이 아직 안 온 노브이거나,
   폐기됐는데 문서만 남은 것이다. 어느 쪽인지는 소유 계획이 정하므로 여기서 지우지 않는다.
   대신 **8번째가 생기는 것을 막는다.**

⚠️ 지우는 것도 사람의 결정이다. `.env.example` 은 운영자가 복사하는 파일이라, 키를 지우면
   그 노브가 존재하지 않는다는 신호가 된다.

✅ **2026-09-05 에 셋이 빠졌다(사용자 결정 5번: 구현).**

`DEEP_AGENT_MAX_ATTEMPTS` 는 `DossierResearchProducer` 가 `enqueue` 로 넘기게 했다. 전에는
넘기지 않아 store 기본값 3 이 job 행에 얼려졌고, 운영자가 값을 바꿔도 도달하지 않았다.

`DEEP_AGENT_MAX_MODEL_CALLS` 는 dossier 워커 조립에서 읽어 `FrozenPinDossierGraphs` 로
넘긴다. 🔴 기본값은 **코드가 쓰던 40** 을 그대로 뒀다. `.env.example` 은 12 라고 적고
있었는데 그 숫자에는 근거가 없고 40 에는 있다. 문서 숫자를 그대로 기본값으로 삼았다면
안전 상한이 조용히 40 에서 12 로 좁아졌을 것이다.

`GOLDEN_EVAL_EVALUATOR_VERSION` 은 `_golden_evaluator_version()` 이 읽어 두 조립 자리
(`build_eval_promotion_service`·canary reconciler)로 넘긴다. 전에는 둘 다
`PostgresGoldenEvalJobStore` 기본값을 써서 채점 결과의 `evaluator_version` 열이 옛 값이었다.
"""


def _keys_mentioned_anywhere(keys: set[str]) -> set[str]:
    """추적·신규 파일(ignored·문서·`.env*` 제외) 어딘가에 이름이 등장하는 키.

    🔴 `src/` 의 env 읽기만으로 역방향을 세면 안 된다. 실측(2026-09-04)으로 그렇게 세면
       59건이 나오는데, 그중 대부분이 오탐이다. 예를 들어 `NEXT_PUBLIC_*` 은 웹 TS 가 읽고,
       `F09_INCIDENTS` 같은 기능 플래그 이름은 `feature_flags.py` 의 집합에 있으며,
       `GCP_REGION` 은 워크플로가 쓴다. `.env.example` 은 파이썬 env 키만 적는 파일이 아니다.

    🔒 그래서 "읽는가" 가 아니라 "레포가 이 이름을 아는가" 를 묻는다. 이름조차 없는 키는
       어떤 표면에서도 소비되지 않는다.
    """
    if not keys:
        return set()
    result = subprocess.run(
        [
            "git",
            "grep",
            # Newly implemented consumers must be visible before staging. Git's
            # ignore rules still exclude local environments and build artifacts.
            "--untracked",
            "--exclude-standard",
            "--no-color",
            "-h",
            "-o",
            "-F",
            "-f",
            "-",
            "--",
            ":(exclude).env*",
            # 🔴 **산문은 소비자가 아니다** (2026-09-05). `docs/` 가 *"이 키는 왜 아직
            #    죽어 있는가"* 를 설명하면 그 설명이 키 이름을 적게 되고, 이 탐침은 그것을
            #    "레포가 이 이름을 안다" 로 읽는다. 즉 **죽은 이유를 적는 행위가 그 키를
            #    살아 있는 것으로 만든다.** 실측: `PLAN_64` 에 사유를 적자마자
            #    `DEEP_AGENT_MAX_TOOL_CALLS` 가 해소된 것으로 잡혔다.
            # 🔒 아래 `_SELF` 를 빼는 것과 같은 이유이고, 방향도 같다 - 제외하면 죽은 키가
            #    **더 많이** 잡히므로 규칙이 느슨해지지 않는다. env 값을 실제로 받는 자리는
            #    코드·설정·워크플로이지 문서가 아니다.
            ":(exclude)docs/",
            # 🔴 **이 파일 자신을 뺀다.** 아래 미해소 등재가 키 이름을 그대로 적고 있어서,
            #    빼지 않으면 등재하는 행위 자체가 그 키를 "언급됨" 으로 만든다. 그러면
            #    등재된 키가 전부 살아 있는 것으로 보이고, 규칙이 스스로를 무력화한다
            #    (음성 대조가 이 결함을 잡았다, 2026-09-04).
            f":(exclude){_SELF}",
        ],
        input="\n".join(sorted(keys)),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=_ROOT,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError("git grep failed while checking environment consumers")
    return {line.strip() for line in result.stdout.splitlines() if line.strip() in keys}


def test_the_repo_wide_mention_probe_is_not_blind() -> None:
    """🔒 양성·음성 대조. 탐침이 늘 빈 집합이면 아래 규칙이 모든 키를 죽었다고 부른다."""
    probe = _keys_mentioned_anywhere(
        {"LANGFUSE_HOST", "F09_INCIDENTS", "ZZ_NOT_AN_ENV_KEY_ANYWHERE"}
    )
    assert "LANGFUSE_HOST" in probe, (
        "`src/composition.py` 가 이름을 갖고 있는 키를 못 찾는다 - git grep 탐침이 깨졌다."
    )
    assert "F09_INCIDENTS" in probe, (
        "파이썬 env 읽기가 아니라 **이름 등장**을 봐야 한다. 기능 플래그 이름을 놓쳤다."
    )
    assert "ZZ_NOT_AN_ENV_KEY_ANYWHERE" not in probe, "없는 이름에 히트를 준다 - 탐침이 너무 넓다."


def test_mention_probe_includes_new_consumers_but_excludes_ignored_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
    (tmp_path / "new_worker.py").write_text('KEY = "NEW_WORKER_KEY"\n', encoding="utf-8")
    (tmp_path / "ignored.py").write_text('KEY = "IGNORED_KEY"\n', encoding="utf-8")
    (tmp_path / ".env.example").write_text("ENV_ONLY_KEY=\n", encoding="utf-8")
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "note.md").write_text("DOC_ONLY_KEY\n", encoding="utf-8")
    monkeypatch.setitem(globals(), "_ROOT", tmp_path)
    assert _keys_mentioned_anywhere(
        {"NEW_WORKER_KEY", "IGNORED_KEY", "ENV_ONLY_KEY", "DOC_ONLY_KEY"}
    ) == {"NEW_WORKER_KEY"}


def test_no_new_documented_key_goes_unread() -> None:
    """🚨 **정본 RED**: `.env.example` 에 아무도 읽지 않는 키를 새로 더하지 않는다.

    운영자는 이 파일을 복사해서 채운다. 소비되지 않는 키가 있으면 운영자는 그것을 채우고도
    아무 일이 일어나지 않는 이유를 알 수 없다. 그 실패는 *"설정이 틀렸다"* 가 아니라
    **"설정이 어디에도 도달하지 않았다"** 이고, 둘은 겉으로 구별되지 않는다.
    """
    documented = _documented_keys()
    dead = documented - _keys_mentioned_anywhere(documented)
    surprises = sorted(dead - _DEAD_DOCUMENTED_KEYS_AWAITING_HUMAN_DECISION)
    assert not surprises, (
        f"`.env.example` 에만 있고 레포 어디에서도 이름이 나오지 않는 키: {surprises}. "
        "읽는 코드를 붙이거나 문서에서 지워라. 지금 지울 수 없다면 이유와 함께 "
        "`_DEAD_DOCUMENTED_KEYS_AWAITING_HUMAN_DECISION` 에 등재하라."
    )


def test_the_dead_key_register_does_not_outlive_the_problem() -> None:
    """🔒 등재가 문제보다 오래 살아남지 않게 한다.

    키를 읽기 시작했는데 등재가 남으면, 다음에 같은 키가 다시 고아가 돼도 조용히 면제된다.
    """
    documented = _documented_keys()
    dead = documented - _keys_mentioned_anywhere(documented)
    stale = sorted(_DEAD_DOCUMENTED_KEYS_AWAITING_HUMAN_DECISION - dead)
    assert not stale, (
        f"등재된 미해소 키가 이미 해소됐다: {stale}. "
        "`_DEAD_DOCUMENTED_KEYS_AWAITING_HUMAN_DECISION` 에서 지워라."
    )
