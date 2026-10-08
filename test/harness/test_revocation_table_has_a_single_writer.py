"""PLAN_70 Phase 3 D-44: `delegation_policy_revocations` 는 운영자만 쓰고 src 는 쓰지 않는다.

## 무엇을 지키는가

이 표는 운영자 긴급 정지 장치다. 표 설명(`0064_delegation_policy_versions.sql`)은
'Operator-controlled immediate deny overlay;
never written by product or soft memory' 라고 적는다. 읽는 곳 두 군데
(`delegation_policy_repository.py`, `aggregate_dispatch.py`)는 실제 발송 경로다. 그런데 이 문장은
산문일 뿐이어서, 제품 코드가 이 표에 쓰는 줄이 생겨도 빨개지는 시험이 없었다. 이 파일은 그 문장을
시험으로 올린다.

1. `src` 안의 `.py` 와 `.sql` 에 이 표를 쓰는 문장(INSERT INTO, UPDATE, DELETE FROM, TRUNCATE)이
   0건이다.
2. `scripts` 안에서 이 표에 쓰는 파일은 운영자 도구(`scripts/ops/emergency_stop.py`) 하나뿐이다.
3. 스캐너가 실제로 발화한다(양성 대조). 스캔 대상이 0개이거나 표 이름이 바뀌어 아무것도 못 보는
   경우에도 초록이 되지 않게, 읽는 두 파일이 표 이름을 아직 언급하는지도 확인한다.

시험 코드(`test/`)는 이 센서의 대상이 아니다. 시험은 관리자 연결로 행을 넣어 발송 차단을 확인한다.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_TABLE = "delegation_policy_revocations"

_WRITE_PATTERNS = (
    re.compile(rf"\bINSERT\s+INTO\s+(?:\w+\.)?{_TABLE}\b", re.IGNORECASE),
    re.compile(rf"\bUPDATE\s+(?:ONLY\s+)?(?:\w+\.)?{_TABLE}\b", re.IGNORECASE),
    re.compile(rf"\bDELETE\s+FROM\s+(?:ONLY\s+)?(?:\w+\.)?{_TABLE}\b", re.IGNORECASE),
    re.compile(rf"\bTRUNCATE\s+(?:TABLE\s+)?(?:ONLY\s+)?(?:\w+\.)?{_TABLE}\b", re.IGNORECASE),
)

_THE_ONLY_SCRIPT_WRITER = "scripts/ops/emergency_stop.py"

_READERS = (
    "src/infrastructure/persistence/delegation_policy_repository.py",
    "src/infrastructure/outbox/aggregate_dispatch.py",
)


def _writes_in_text(text: str) -> list[str]:
    return [m.group(0) for pattern in _WRITE_PATTERNS for m in pattern.finditer(text)]


def _string_values(source: str) -> Iterator[str]:
    """소스의 문자열 상수. 붙여 쓴 리터럴은 파서가 하나로 합치고, f-string 은 자리표시자로 둔다."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value
        elif isinstance(node, ast.JoinedStr):
            yield "".join(
                part.value
                if isinstance(part, ast.Constant) and isinstance(part.value, str)
                else "{}"
                for part in node.values
            )


def _writes_in_python(source: str) -> list[str]:
    return [hit for value in _string_values(source) for hit in _writes_in_text(value)]


def _files(base: str, suffixes: tuple[str, ...]) -> list[Path]:
    return [
        path
        for path in sorted((_ROOT / base).rglob("*"))
        if path.is_file() and path.suffix in suffixes and "__pycache__" not in path.parts
    ]


def _writers(base: str, suffixes: tuple[str, ...]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in _files(base, suffixes):
        text = path.read_text(encoding="utf-8")
        hits = _writes_in_python(text) if path.suffix == ".py" else _writes_in_text(text)
        if hits:
            found[path.relative_to(_ROOT).as_posix()] = hits
    return found


def test_the_scan_reads_a_real_tree() -> None:
    """스캔 대상이 비면 아래 단언은 아무것도 보지 않고 통과한다."""
    assert len(_files("src", (".py",))) > 500
    assert len(_files("src", (".sql",))) > 100
    for reader in _READERS:
        text = (_ROOT / reader).read_text(encoding="utf-8")
        assert _TABLE in text, (
            f"{reader} 가 더는 {_TABLE} 을 읽지 않는다 - 센서의 표 이름을 확인하라"
        )


def test_product_code_never_writes_the_revocation_table() -> None:
    offenders = {**_writers("src", (".py", ".sql"))}
    assert not offenders, (
        f"제품 코드가 {_TABLE} 에 쓴다: {offenders}. 이 표는 운영자 전용 긴급 정지 장치다."
        " 쓰기는 scripts/ops/emergency_stop.py 한 곳에만 둔다."
    )


def test_the_only_script_that_writes_the_table_is_the_operator_tool() -> None:
    writers = _writers("scripts", (".py", ".sql", ".sh"))
    assert sorted(writers) == [_THE_ONLY_SCRIPT_WRITER], (
        f"scripts 안에서 {_TABLE} 에 쓰는 파일: {sorted(writers)}. "
        f"운영자 도구 {_THE_ONLY_SCRIPT_WRITER} 하나여야 한다."
    )


def test_the_scanner_fires_on_every_kind_of_write() -> None:
    """🔒 양성 대조 - 센서가 실제로 발화한다."""
    cases = {
        "insert": f'cur.execute("INSERT INTO {_TABLE}(id) VALUES (1)")',
        "insert_lower": f'cur.execute("insert into public.{_TABLE} (id) values (1)")',
        "update": f'cur.execute("UPDATE {_TABLE} SET reason_ref = %s")',
        "delete": f'cur.execute("DELETE FROM {_TABLE}")',
        "truncate": f'cur.execute("TRUNCATE TABLE {_TABLE}")',
        "split_literals": f'cur.execute("INSERT INTO " "{_TABLE}" "(id) VALUES (1)")',
        "f_string": f'cur.execute(f"INSERT INTO {_TABLE} VALUES ({{value}})")',
    }
    for name, source in cases.items():
        assert _writes_in_python(source), f"{name}: 쓰기를 놓쳤다"


def test_the_scanner_ignores_reads_triggers_and_grants() -> None:
    """읽기, 트리거 정의, 권한 문장은 쓰기가 아니다 - 이 센서가 오탐으로 꺼지지 않게 한다."""
    quiet = [
        f'cur.execute("SELECT revocation_epoch FROM {_TABLE} WHERE tenant_id=%s")',
        f"CREATE TRIGGER t BEFORE INSERT ON {_TABLE} FOR EACH ROW EXECUTE FUNCTION f();",
        f"GRANT SELECT ON {_TABLE} TO app;",
        f"REVOKE UPDATE,DELETE,TRUNCATE ON {_TABLE} FROM app;",
        f"COMMENT ON TABLE {_TABLE} IS 'never written by product';",
    ]
    for text in quiet:
        assert _writes_in_text(text) == [], text
    assert _writes_in_python(quiet[0]) == []


def test_the_real_read_paths_are_not_mistaken_for_writers() -> None:
    for reader in _READERS:
        source = (_ROOT / reader).read_text(encoding="utf-8")
        assert _writes_in_python(source) == []
