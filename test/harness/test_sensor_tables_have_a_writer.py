"""센서와 도구가 읽는 표에는 쓰는 코드가 있어야 한다 (PLAN_70 D-45, 2026-10-08).

## 🔴 무엇이 어긋나 있었나

lab01 센서(`kernel/capability_sensors.py` 의 `_SPECS["lab01"]`)와 도구
`review_labor_calculation`(`runtime/tool_execution.py`)은 `labor_calcs` 표를 읽는다.
이 표에 **쓰는 코드는 `src`·`scripts` 어디에도 없다**(측정 2026-10-08). 실제 급여 계산은
`payslips` 에 쓴다(`run_payroll.py`). 그래서 이 센서는 *"볼 것이 없었다"* 와 *"한 번도
쓰인 적 없는 표를 읽었다"* 를 구별하지 못한다. 행이 0개인 관측은 정상 한가함과 같은
모양이다.

지금 운영 결과는 달라지지 않는다. lab01 은 노무사 Ed25519 검수 게이트(D1) 때문에 기본
자동 실행에서 의도적으로 빠져 있다(`default_automations.py`). 따라서 이 파일은
**고치지 않고 사실을 고정한다.**

## 🔒 왜 고치지 않나 - 선택지 D (사용자 결정 2026-10-08)

센서를 `payslips` 로 옮기는 일은 이름 수정이 아니라 *lab01 이 무엇을 검토하는가* 를
정하는 일이다. 모양이 다르고(근무 1건의 계산 대 직원 월 명세서), 노출 범위가 달라지고
(`contains_pii=False` 표시), 인용 참조(`state:labor_calcs:{id}`)가 시험 여러 곳에 고정돼
있고, lab01 은 노무사 독립 검수 대상이다. 그래서 lab01 을 **켜거나 접는 결정**과 같은
시점에 해결한다.

  · 켠다 -> 센서와 도구를 `payslips` 로 옮긴다(노무사 검수 범위 확인 포함)
  · 접는다 -> 표와 의존을 폐기한다(`0177_plan70_drop_unused_db_objects.sql` 이 이 표를
    D-45 로 남겼다)

## 이 센서가 하는 일

  1. 센서·도구가 읽는 표를 AST 로 모은다. `_SPECS` 의 첫 원소와 `tool_execution.py` 의
     `<x>.query("<표>", ...)` 호출이다.
  2. 각 표에 쓰는 코드가 `src`·`scripts` 에 있는지 AST 로 센다. `insert/upsert/update`
     호출의 첫 인자, 코드 안의 `INSERT INTO <표>`·`UPDATE <표>` 문자열(docstring·주석
     제외), 마이그레이션 밖의 `.sql` 이다.
  3. 읽기만 하는 표는 `_TABLES_READ_WITHOUT_A_WRITER` 에 사유와 함께 등재해야 한다.
     등재 없이 새로 생기면 실패하고, 쓰는 코드가 생기면 등재가 낡았다고 실패한다.
"""

from __future__ import annotations

import ast
import re
from functools import cache
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SENSORS = "src/infrastructure/kernel/capability_sensors.py"
_TOOLS = "src/infrastructure/runtime/tool_execution.py"
_WRITE_CALLS = frozenset({"insert", "upsert", "update"})

_TABLES_READ_WITHOUT_A_WRITER: dict[str, str] = {
    "labor_calcs": (
        "D-45: lab01 센서(capability_sensors.py `_SPECS['lab01']`)와 도구 "
        "`review_labor_calculation`(tool_execution.py)이 읽지만 `src`·`scripts` 에 이 표에 "
        "쓰는 코드가 0건이다. 실제 급여 계산은 `payslips` 에 쓴다(run_payroll.py). lab01 은 "
        "기본 자동 실행에서 의도적으로 빠져 있어(default_automations.py) 지금 운영 결과는 "
        "달라지지 않는다. lab01 을 켜거나 접을 때 해결한다. 켜면 센서와 도구를 `payslips` 로 "
        "옮기고(노무사 검수 범위 확인 포함), 접으면 표와 의존을 폐기한다."
    ),
}
"""읽는 코드는 있는데 쓰는 코드가 없는 표 -> **왜 지금 그대로 두는가** (실측 2026-10-08).

🔒 면제가 아니라 현재값 고정이다. 늘리려면 이 사전을 직접 고쳐야 하므로 diff 에 드러난다.
   측정된 사실만 적는다. 센서·도구가 읽는 12개 표 중 이 표 하나만 쓰는 코드가 없다.
"""

#: `labor_calcs` 를 읽는 곳. 🔒 보고서(D-45)가 센 두 곳이다.
#: 세 번째 읽는 곳이 생기면 다시 판단한다.
_LABOR_CALCS_READERS = frozenset(
    {"capability_sensors._SPECS", "tool_execution._review_labor_calculation"}
)
#: 코드 어디에서든 이 표 이름이 단어로 나오는 파일. 읽기·쓰기가 아닌 허용 표 목록
#: (`supabase_repo.py`)을 포함한다.
_LABOR_CALCS_MENTIONING_FILES = frozenset(
    {
        "src/infrastructure/kernel/capability_sensors.py",
        "src/infrastructure/persistence/supabase_repo.py",
        "src/infrastructure/runtime/tool_execution.py",
    }
)


# ── 측정 ──────────────────────────────────────────────────────────────────────


@cache
def _code_files() -> dict[str, str]:
    """`src`·`scripts` 의 `.py` 와 마이그레이션 밖 `.sql` -> 본문. 경로는 `/` 구분이다."""
    found: dict[str, str] = {}
    for top in ("src", "scripts"):
        for path in sorted((_ROOT / top).rglob("*")):
            if "__pycache__" in path.parts or not path.is_file():
                continue
            rel = path.relative_to(_ROOT).as_posix()
            if path.suffix == ".py" or (path.suffix == ".sql" and "/migrations/" not in rel):
                found[rel] = path.read_text(encoding="utf-8")
    return found


def _read_tables_from_specs(source: str) -> set[str]:
    """`_SPECS = {capability: (table, filter, projector), ...}` 의 표 이름들."""
    tables: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Assign | ast.AnnAssign):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if not any(isinstance(t, ast.Name) and t.id == "_SPECS" for t in targets):
            continue
        if isinstance(node.value, ast.Dict):
            for value in node.value.values:
                if (
                    isinstance(value, ast.Tuple)
                    and value.elts
                    and isinstance(value.elts[0], ast.Constant)
                    and isinstance(value.elts[0].value, str)
                ):
                    tables.add(value.elts[0].value)
    return tables


def _tool_reads(source: str) -> dict[str, set[str]]:
    """`<x>.query("<표>", ...)` 호출 -> 표 이름과 그 호출을 감싼 함수 이름들."""
    reads: dict[str, set[str]] = {}

    def visit(node: ast.AST, enclosing: str) -> None:
        for child in ast.iter_child_nodes(node):
            name = child.name if isinstance(child, ast.FunctionDef) else enclosing
            if (
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Attribute)
                and child.func.attr == "query"
                and child.args
                and isinstance(child.args[0], ast.Constant)
                and isinstance(child.args[0].value, str)
            ):
                reads.setdefault(child.args[0].value, set()).add(name)
            visit(child, name)

    visit(ast.parse(source), "<module>")
    return reads


@cache
def _reads() -> dict[str, frozenset[str]]:
    """센서·도구가 읽는 표 -> 읽는 곳(`모듈.함수`)."""
    files = _code_files()
    reads: dict[str, set[str]] = {}
    for table in _read_tables_from_specs(files[_SENSORS]):
        reads.setdefault(table, set()).add("capability_sensors._SPECS")
    for table, functions in _tool_reads(files[_TOOLS]).items():
        reads.setdefault(table, set()).update(f"tool_execution.{name}" for name in functions)
    return {table: frozenset(places) for table, places in reads.items()}


def _docstring_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            first = node.body[0] if node.body else None
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                ids.add(id(first.value))
    return ids


def _sql_write(table: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:INSERT\s+INTO|UPDATE)\s+{re.escape(table)}\b", re.IGNORECASE)


def _py_writes(source: str, table: str) -> bool:
    """이 `.py` 소스가 `table` 에 쓰는가.

    `insert/upsert/update("<표>", ...)` 호출이거나, docstring 이 아닌 문자열이 SQL 쓰기
    문장이다. 주석은 AST 에 없으므로 저절로 빠진다.
    """
    tree = ast.parse(source)
    docstrings = _docstring_ids(tree)
    sql = _sql_write(table)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in _WRITE_CALLS
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == table
        ):
            return True
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and sql.search(node.value)
        ):
            return True
    return False


def _writers(table: str) -> list[str]:
    sql = _sql_write(table)
    writers: list[str] = []
    for rel, text in _code_files().items():
        if table not in text:  # 이름이 없으면 쓸 수 없다. 대부분의 파일을 파싱 없이 거른다.
            continue
        if (rel.endswith(".py") and _py_writes(text, table)) or (
            rel.endswith(".sql") and sql.search(text)
        ):
            writers.append(rel)
    return writers


# ── 스캔이 맞는지 (양성·음성 대조) ───────────────────────────────────────────────


def test_the_scan_reads_the_sensor_and_tool_tables() -> None:
    """🔒 양성 대조. 읽는 표를 못 모으면 아래 규칙이 공허하게 통과한다."""
    reads = _reads()

    sensor_tables = {"grants_catalog", "manual_checks", "shifts", "attendance_records"}
    assert (sensor_tables | {"labor_calcs"}) <= set(reads), (
        "센서 `_SPECS` 의 표를 못 읽는다 - 스캔이 깨졌다"
    )
    assert "tool_execution._review_labor_calculation" in reads["labor_calcs"], (
        "도구 `review_labor_calculation` 의 읽기를 못 찾는다 - 스캔이 깨졌다"
    )
    assert len(reads) >= 8, f"도구 쪽 읽기를 {len(reads)}개 표만 모았다"


def test_the_writer_scan_finds_real_writers() -> None:
    """🔒 양성 대조. 쓰는 코드를 못 찾으면 모든 표가 '쓰는 곳 없음' 으로 잡힌다."""
    assert any("receive_manual_photo" in rel for rel in _writers("manual_checks"))
    assert any("confirm_schedule" in rel for rel in _writers("shifts"))
    assert any("record_attendance" in rel for rel in _writers("attendance_records"))


@pytest.mark.parametrize(
    ("source", "writes"),
    [
        ('repo.insert("t", row, scope)\n', True),
        ('repo.update("t", row, scope)\n', True),
        ('repo.upsert("t", row, scope)\n', True),
        ('cur.execute("INSERT INTO t (a) VALUES (%s)", (1,))\n', True),
        ('cur.execute("update t set a = 1")\n', True),
        ('cur.execute("""\n  INSERT INTO t\n  (a) VALUES (1)\n""")\n', True),
        # 읽기는 쓰기가 아니다.
        ('repo.query("t", {}, scope)\n', False),
        ('cur.execute("SELECT * FROM t")\n', False),
        # docstring·주석은 코드가 아니다.
        ('"""INSERT INTO t 는 이 모듈이 하지 않는다."""\n', False),
        ('def f():\n    """INSERT INTO t"""\n    return 1\n', False),
        ("# repo.insert('t', row)\nx = 1\n", False),
        # 이름이 비슷한 다른 표에 걸리면 안 된다.
        ('repo.insert("t2", row, scope)\n', False),
        ('cur.execute("INSERT INTO t_archive (a) VALUES (1)")\n', False),
    ],
    ids=[
        "insert_call",
        "update_call",
        "upsert_call",
        "insert_sql",
        "update_sql_lowercase",
        "multiline_sql",
        "query_call",
        "select_sql",
        "module_docstring",
        "function_docstring",
        "comment",
        "other_table_call",
        "other_table_sql",
    ],
)
def test_the_writer_scan_counts_only_writes_in_code(source: str, writes: bool) -> None:
    assert _py_writes(source, "t") is writes


# ── 규칙 ──────────────────────────────────────────────────────────────────────


def test_no_new_table_is_read_without_a_writer() -> None:
    """🚨 **정본 RED**: 쓰는 코드가 없는 표를 센서·도구가 새로 읽지 않는다.

    행이 0개인 관측은 한가함과 같은 모양이라, 한 번도 쓰인 적 없는 표를 읽는 센서는
    아무 데서도 티가 나지 않는다. 새 센서나 도구가 표를 읽게 되면 그 표에 쓰는 코드가
    있는지 먼저 확인한다.
    """
    unwritten = sorted(
        table
        for table in _reads()
        if table not in _TABLES_READ_WITHOUT_A_WRITER and not _writers(table)
    )
    assert not unwritten, (
        f"쓰는 코드가 없는 표를 읽는다: {unwritten}. 쓰는 코드를 먼저 두거나, 왜 지금 "
        "그대로 두는지 측정된 사실과 함께 `_TABLES_READ_WITHOUT_A_WRITER` 에 등재하라."
    )


def test_the_register_does_not_outlive_the_problem() -> None:
    """🔒 해소된 표가 등재에 남으면, 다음에 같은 표가 다시 비어도 조용히 면제된다."""
    reads = _reads()
    stale = sorted(
        table for table in _TABLES_READ_WITHOUT_A_WRITER if table not in reads or _writers(table)
    )
    assert not stale, (
        f"등재된 표가 이미 해소됐다: {stale}. 쓰는 코드가 생겼거나 더는 읽지 않는다. "
        "`_TABLES_READ_WITHOUT_A_WRITER` 에서 지워라 - 그것이 진척의 기록이다."
    )


def test_every_register_reason_names_files_that_exist() -> None:
    """🔒 사유가 지목한 파일이 실재해야 한다. 길이만 재면 거짓 사유도 초록이다."""
    known = {Path(rel).name for rel in _code_files()}
    cited = re.compile(r"\b(\w+)\.py\b")
    problems = []
    for table, why in _TABLES_READ_WITHOUT_A_WRITER.items():
        names = cited.findall(why)
        if not names:
            problems.append(f"{table}: 사유가 파일을 지목하지 않는다")
        problems.extend(f"{table}: `{n}.py` 가 없다" for n in names if f"{n}.py" not in known)
    assert not problems, f"사유가 근거를 잃었다: {problems}. 다시 판단하라."


# ── 사실 고정 (D-45) ───────────────────────────────────────────────────────────


def test_labor_calcs_has_two_readers_and_no_writer() -> None:
    """🥇 D-45 의 사실을 그대로 고정한다. 하나라도 달라지면 lab01 의 처분을 다시 판단한다.

      · 쓰는 코드 0건 (`src`·`scripts`)
      · 읽는 곳 정확히 둘 - lab01 센서와 도구 `review_labor_calculation`
      · 코드에서 이 이름이 나오는 파일은 위 둘과 허용 표 목록(`supabase_repo.py`)뿐

    읽는 곳이 늘면 새 소비자가 빈 표를 읽는다. 줄면(lab01 을 접는 중) 등재를 지울 때다.
    """
    assert _writers("labor_calcs") == []
    assert _reads()["labor_calcs"] == _LABOR_CALCS_READERS

    word = re.compile(r"\blabor_calcs\b")
    mentioning = {rel for rel, text in _code_files().items() if word.search(text)}
    added = sorted(mentioning - _LABOR_CALCS_MENTIONING_FILES)
    gone = sorted(_LABOR_CALCS_MENTIONING_FILES - mentioning)
    assert not added and not gone, (
        f"`labor_calcs` 가 나오는 파일이 달라졌다: 추가 {added}, 사라짐 {gone}. "
        "lab01 의 처분이 바뀌었는지 확인하라."
    )
