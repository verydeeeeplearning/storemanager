"""텍스트 읽기·쓰기는 인코딩을 이름으로 적는다 (PLAN_70 D-51).

## 🔴 무엇이 조용히 틀리는가

`Path.read_text()`, `Path.write_text(data)`, `open(path)` 는 인코딩을 안 적으면 **실행하는 PC의
로케일**로 해석한다. 이 레포의 개발 PC(Windows 한국어)는 cp949 이므로, UTF-8 로 저장한 한국어
fixture 를 읽는 순간 `UnicodeDecodeError` 가 난다. 반대로 CI(Linux, UTF-8)에서는 초록이다.
같은 커밋이 기계마다 다른 결과를 낸다([[ambient-state-makes-local-green-lie]]).

실측(2026-10-07, 보고서 `phase3-triage/p3-triage-ga2.md` D-51): 인코딩 없는 `read_text()` 5곳 중
cp949 에서 실제로 실패하는 곳은 1곳(비ASCII fixture)이었고, 나머지 4곳과 `write_text()` 2곳은
**지금은 ASCII 뿐이라 통과할 뿐** 같은 모양이다. 비시험 코드(`src/`·`scripts/`)는 이미 0건이다.

## 🔒 왜 ruff 규칙이 아니라 AST 센서인가

ruff 의 `PLW1514`(미리보기)는 `Path("a").read_text()` 는 잡지만 **`(Path(__file__).parent / "x")
.read_text()`** 처럼 `/` 연산의 결과를 받는 모양은 `pathlib.Path` 호출로 해석하지 못해 놓친다.
5곳이 모두 그 모양이었다. 그리고 미리보기 규칙 의존 없이 `pyproject.toml` 설정도 건드리지 않는다.

## 공백 등재 - subprocess `text=True`

`subprocess.run(..., text=True)` 도 인코딩을 안 적으면 로케일로 해석한다. 다만 자식이 Python 이면
Windows 에서 파이프로 쓰는 인코딩도 로케일이라 부모만 `encoding="utf-8"` 로 바꾸면
**오히려 어긋난다**. 고치려면 자식 환경에 `PYTHONUTF8=1` 을 함께 줘야 하므로 이 파일은 현재
호출 수를 파일 단위로 고정해 두고(늘면 실패, 줄면 등재가 낡았다고 실패) 이유를 적는다.
"""

from __future__ import annotations

import ast
import re
import subprocess
from collections import Counter
from functools import lru_cache
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SCANNED_ROOTS = ("test", "scripts", "src")

_MODE_LITERAL = re.compile(r"^[rwxabt+U]{1,5}$")
_TEMPORARY_FILE_NAMES = {"NamedTemporaryFile", "TemporaryFile", "SpooledTemporaryFile"}
_SUBPROCESS_CALLS = {"run", "Popen", "check_output", "check_call", "call"}

#: 🔒 공백 등재. 파일 -> 인코딩 없이 `text=True` 인 subprocess 호출 수.
#: 자식 프로세스의 출력 인코딩을 함께 맞출 때(`PYTHONUTF8=1`) 줄인다.
#: 새 위반이 늘면 실패하고, 고쳐서 줄면 등재가 낡았다고 실패한다. 값은
#: `test_the_subprocess_register_matches_the_measurement` 가 측정과 대조한다.
_SUBPROCESS_TEXT_WITHOUT_ENCODING: dict[str, int] = {
    "scripts/ops/propose_fix.py": 1,
    "scripts/ops/put_secrets.py": 1,
    "test/harness/test_scripts_are_runnable.py": 1,
    "test/integration/test_billing_http_acceptance_pg.py": 1,
    "test/integration/test_cost_evidence_cli_pg.py": 1,
    "test/integration/test_manager_attention_recovery_pg.py": 1,
    "test/integration/test_manager_message_recovery_pg.py": 1,
    "test/integration/test_manager_message_tick_e2e_pg.py": 1,
    "test/integration/test_manager_wakeup_hard_exit_pg.py": 1,
    "test/readiness/test_readiness_fresh_results.py": 1,
    "test/unit/deploy/test_backend_deploy_workflow.py": 1,
    "test/unit/deploy/test_discord_notify_workflow.py": 1,
    "test/unit/deploy/test_terraform_layout.py": 1,
    "test/unit/deploy/test_web_rollback_paths.py": 2,
    "test/unit/domain/test_runtime_contracts.py": 1,
    "test/unit/test_cost_evidence_cli.py": 1,
}


def _kw(call: ast.Call, name: str) -> ast.expr | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _has_encoding(call: ast.Call, positional_index: int) -> bool:
    """`encoding` 을 키워드나 위치 인자로 넘겼는가. `**kwargs` 풀기는 있다고 본다(알 수 없다)."""
    if _kw(call, "encoding") is not None:
        return True
    if any(keyword.arg is None for keyword in call.keywords):
        return True
    return len(call.args) > positional_index


def _literal_mode(call: ast.Call, positional_index: int) -> tuple[bool, str | None]:
    """(모드를 알 수 있는가, 모드 문자열). 모드가 없으면 알 수 있고 문자열은 None 이다."""
    node: ast.expr | None = None
    if len(call.args) > positional_index:
        node = call.args[positional_index]
    else:
        node = _kw(call, "mode")
    if node is None:
        return True, None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return True, node.value
    return False, None


def _is_text_mode(mode: str | None, *, default_text: bool) -> bool:
    if mode is None:
        return default_text
    return "b" not in mode


def _callee(call: ast.Call) -> tuple[str | None, str | None]:
    """(수신자 이름, 호출 이름). `a.b.c()` 는 ("b", "c") 로 마지막 두 마디만 본다."""
    func = call.func
    if isinstance(func, ast.Name):
        return None, func.id
    if isinstance(func, ast.Attribute):
        base = func.value
        if isinstance(base, ast.Name):
            return base.id, func.attr
        if isinstance(base, ast.Attribute):
            return base.attr, func.attr
        return None, func.attr
    return None, None


def _text_io_violations(source: str) -> list[tuple[str, int]]:
    """(규칙, 줄) 목록. R1 read_text, R2 write_text, R3 open, R4 .open, R5 기타 텍스트 열기."""
    found: list[tuple[str, int]] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        receiver, name = _callee(node)
        if name == "read_text":
            if isinstance(node.func, ast.Attribute) and not _has_encoding(node, 0):
                found.append(("R1", node.lineno))
        elif name == "write_text":
            if isinstance(node.func, ast.Attribute) and not _has_encoding(node, 1):
                found.append(("R2", node.lineno))
        elif name == "open" and (isinstance(node.func, ast.Name) or receiver == "io"):
            known, mode = _literal_mode(node, 1)
            if known and _is_text_mode(mode, default_text=True) and not _has_encoding(node, 3):
                found.append(("R3", node.lineno))
        elif name == "open" and isinstance(node.func, ast.Attribute):
            # `Path.open(mode, buffering, encoding)`. 수신자 타입을 모르므로 파일 열기처럼 보이는
            # 모양만 본다 - 인자가 없거나, 첫 인자/`mode=` 가 모드 문자 리터럴이다.
            # `ledger.open(record)`, `Image.open(buffer)`, `Session.open(a=1)` 은 해당하지 않는다.
            first = node.args[0] if node.args else _kw(node, "mode")
            bare = not node.args and not node.keywords
            is_mode = (
                isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and bool(_MODE_LITERAL.fullmatch(first.value))
            )
            if (bare or is_mode) and not _has_encoding(node, 2):
                mode_value = first.value if is_mode and isinstance(first, ast.Constant) else None
                if _is_text_mode(mode_value, default_text=True):
                    found.append(("R4", node.lineno))
        elif name == "fdopen" and receiver == "os":
            known, mode = _literal_mode(node, 1)
            if known and _is_text_mode(mode, default_text=True) and not _has_encoding(node, 3):
                found.append(("R5", node.lineno))
        elif name == "TextIOWrapper":
            if not _has_encoding(node, 1):
                found.append(("R5", node.lineno))
        elif name == "popen" and receiver == "os":
            # `os.popen` 에는 인코딩 인자가 없다. 텍스트로만 열린다.
            found.append(("R5", node.lineno))
        elif name in _TEMPORARY_FILE_NAMES:
            mode_index = 1 if name == "SpooledTemporaryFile" else 0
            known, mode = _literal_mode(node, mode_index)
            encoding_index = 3 if name == "SpooledTemporaryFile" else 2
            if (
                known
                and mode is not None
                and _is_text_mode(mode, default_text=False)
                and not _has_encoding(node, encoding_index)
            ):
                found.append(("R5", node.lineno))
    return found


def _subprocess_text_without_encoding(source: str) -> list[int]:
    """`text=True`(또는 `universal_newlines=True`)이면서 `encoding` 이 없는 subprocess 호출 줄."""
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        receiver, name = _callee(node)
        if receiver != "subprocess" or name not in _SUBPROCESS_CALLS:
            continue
        text = _kw(node, "text") or _kw(node, "universal_newlines")
        is_text = isinstance(text, ast.Constant) and text.value is True
        if is_text and _kw(node, "encoding") is None:
            lines.append(node.lineno)
    return lines


def _python_files() -> list[str]:
    """추적·신규 파일. `-z` 가 없으면 한글 경로가 escape 돼 통째로 빠진다(AGENTS.md 검색 규약)."""
    result = subprocess.run(
        [
            "git",
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            *_SCANNED_ROOTS,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=_ROOT,
        check=True,
    )
    return sorted({p for p in result.stdout.split("\0") if p.endswith(".py")})


@lru_cache(maxsize=1)
def _scan() -> tuple[list[str], dict[str, list[tuple[str, int]]], Counter[str]]:
    files = _python_files()
    text_io: dict[str, list[tuple[str, int]]] = {}
    subprocess_text: Counter[str] = Counter()
    for path in files:
        try:
            source = (_ROOT / path).read_text(encoding="utf-8")
            hits = _text_io_violations(source)
            sub_lines = _subprocess_text_without_encoding(source)
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        if hits:
            text_io[path] = hits
        if sub_lines:
            subprocess_text[path] = len(sub_lines)
    return files, text_io, subprocess_text


def test_the_probe_is_not_blind() -> None:
    """🔒 양성·음성 대조. 탐침이 늘 빈 결과를 내면 아래 규칙이 모두 공허하게 통과한다."""
    flagged = {
        '(Path(__file__).parent / "x").read_text()': "R1",
        'Path("x").read_text()': "R1",
        'Path("x").write_text(data)': "R2",
        'open("f")': "R3",
        'open("f", "w")': "R3",
        'io.open("f")': "R3",
        "p.open()": "R4",
        'p.open("r")': "R4",
        'os.fdopen(fd, "w")': "R5",
        "io.TextIOWrapper(raw)": "R5",
        'os.popen("ls")': "R5",
        'tempfile.NamedTemporaryFile("w")': "R5",
        'tempfile.NamedTemporaryFile(mode="w+")': "R5",
    }
    for code, rule in flagged.items():
        assert [r for r, _ in _text_io_violations(code)] == [rule], code

    clean = [
        'Path("x").read_text(encoding="utf-8")',
        'Path("x").read_text("utf-8")',
        'Path("x").write_text(data, encoding="utf-8")',
        'Path("x").write_text(data, "utf-8")',
        'open("f", "rb")',
        'open("f", encoding="utf-8")',
        'open("f", "w", -1, "utf-8")',
        'io.open("f", "wb")',
        'p.open("rb")',
        'p.open(encoding="utf-8")',
        "ledger.open(record)",
        "Image.open(io.BytesIO(raw))",
        "OperationSession.open(template_id=1)",
        "tempfile.NamedTemporaryFile()",
        'tempfile.NamedTemporaryFile("w", encoding="utf-8")',
        'tempfile.NamedTemporaryFile("wb")',
        'io.TextIOWrapper(raw, encoding="utf-8")',
        'os.fdopen(fd, "wb")',
        "value.read_bytes()",
    ]
    for code in clean:
        assert _text_io_violations(code) == [], code

    sub_text = 'subprocess.run(["git"], capture_output=True, text=True)'
    assert _subprocess_text_without_encoding(sub_text) == [1]
    assert (
        _subprocess_text_without_encoding('subprocess.run(["git"], text=True, encoding="utf-8")')
        == []
    )
    assert _subprocess_text_without_encoding('subprocess.run(["git"])') == []

    files = _python_files()
    assert len(files) > 1000, f"스캔 대상이 {len(files)}개뿐이다 - 경로 목록이 비었다"


def test_text_reads_and_writes_name_their_encoding() -> None:
    """`test/`·`scripts/`·`src/` 의 텍스트 읽기·쓰기는 전부 `encoding` 을 적는다."""
    _, text_io, _ = _scan()
    offenders = [
        f"{path}:{line} ({rule})" for path, hits in sorted(text_io.items()) for rule, line in hits
    ]
    assert offenders == [], (
        "인코딩을 적지 않은 텍스트 읽기·쓰기 - 실행하는 PC의 로케일(cp949)로 해석된다:\n  "
        + "\n  ".join(offenders)
        + '\n\n🔒 `encoding="utf-8"` 을 더한다. 예외 목록은 두지 않는다.'
    )


def test_the_subprocess_register_matches_the_measurement() -> None:
    """공백 등재: 새 위반이 늘면 실패하고, 고쳐서 줄어도 등재가 낡았다고 실패한다."""
    _, _, measured = _scan()
    assert dict(measured) == _SUBPROCESS_TEXT_WITHOUT_ENCODING, (
        "인코딩 없는 subprocess text=True 호출이 등재와 다르다.\n"
        + f"측정: {dict(sorted(measured.items()))}\n"
        + "자식 프로세스 출력도 UTF-8 로 맞출 때(`PYTHONUTF8=1`) 함께 고친다. 늘었으면 "
        + '`encoding="utf-8"` 을 더하고, 줄었으면 이 등재를 줄인다.'
    )
