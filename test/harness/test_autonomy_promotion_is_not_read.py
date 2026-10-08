"""승급 승인(`autonomy_state`)이 판정에 쓰이지 않는다는 현재 사실을 고정한다.

PLAN_70 Phase 3 D-42 (사용자 결정 2026-10-08, 센서 부분).

## 🔴 무엇이 어긋나 있나

점주가 '에이전트에게 맡기기' 화면(`/promotions`)에서 승급을 승인하면
`api/eval_promotion.py` 가 `autonomy_state(tenant, capability, level)` 에 레벨을 쓴다. 그런데

  1. **이 표를 읽는 코드가 `src` 어디에도 없다.**
  2. 판정의 자율도는 `parts._autonomy_for(ctx, default=L3)` 가 정한다. 이 함수는
     `ctx.policy.autonomy_level` 을 읽는데 `PolicySnapshot` 에는 **그 필드가 없다**
     (숫자 한도인 `autonomy_limits` 만 있고 레벨과는 다른 값이다). 그래서 언제나 기본값
     L3 를 돌려준다. 승급을 한 번도 받지 않은 테넌트도 처음부터 L3 로 판정한다.

즉 승급 승인은 지금 **기록일 뿐 판단 범위를 바꾸지 않는다.** 화면 문구가 반대로 말하는 문제는
웹 쪽에서 따로 고친다. 이 파일은 코드 쪽 사실을 고정한다.

## 🔒 왜 지금 통과하는 시험인가

선택지 1(읽기를 만든다)과 2(화면 문구를 고치고 보류한다) 어느 쪽이든 쓸모가 있다. 읽기를
연결하는 날 이 시험들이 빨개지므로, 그때 *"기존 승인 행을 비우거나 재승인을 받는다"*,
*"행이 없을 때 기본값을 L3 에서 L2 로 바꾼다"*, *"`escalated` 를 소비하는 하류 처리를 만든다"*
(D-42 선택지 1 의 조건)를 확인하라는 신호가 된다.
"""

from __future__ import annotations

import ast
import dataclasses
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from src.domain.interfaces.ports import PolicySnapshot
from src.domain.value_objects.enums import AutonomyLevel
from src.infrastructure.composition import parts
from test.builders import make_policy
from test.support.composition_source import composition_trees

_ROOT = Path(__file__).resolve().parents[2]
_STATE = "autonomy_state"
_WORD = re.compile(rf"\b{_STATE}\b")
_READ_SQL = re.compile(rf"\b(?:FROM|JOIN)\s+{_STATE}\b", re.IGNORECASE)
_WRITE_SQL = re.compile(rf"\b(?:INSERT\s+INTO|UPDATE)\s+{_STATE}\b", re.IGNORECASE)
_READ_CALLS = frozenset({"query", "select", "get", "fetch"})
_WRITE_CALLS = frozenset({"insert", "upsert", "update"})

#: `src` 에서 `autonomy_state` 를 쓰는 모양 전부 (실측 2026-10-08).
#: 읽기는 한 건도 없다. 쓰기는 승급 승인과 롤백 두 곳이고, `name` 은 허용 표 목록의 항목이다.
_KNOWN_USES = {
    "src/infrastructure/api/eval_promotion.py": {"write": 2},
    "src/infrastructure/persistence/supabase_repo.py": {"name": 1},
}


# ── 판정 쪽: 자율도는 언제나 기본값이다 ───────────────────────────────────────────


def test_a_policy_snapshot_has_no_autonomy_level_field() -> None:
    """레벨을 담는 칸이 없다. 숫자 한도 `autonomy_limits` 는 레벨이 아니다."""
    names = {f.name for f in dataclasses.fields(PolicySnapshot)}

    assert "autonomy_level" not in names, (
        "정책 스냅샷에 `autonomy_level` 이 생겼다. 승급이 판정에 반영되기 시작했을 수 있다. "
        "D-42 선택지 1 의 조건(기존 승인 행 처리, 기본값 L3 -> L2, `escalated` 소비자)을 "
        "확인하고 이 시험을 '승인한 레벨이 판정에 쓰인다'는 인수 시험으로 바꿔라"
    )
    assert sorted(n for n in names if "autonomy" in n or "level" in n) == ["autonomy_limits"]


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"autonomy_limits": {"exe01": 0}},
        {"autonomy_limits": {"exe01": 99, "lab01": 1}},
        {"approval_thresholds": {"hitl_approval_timeout_ms": "1"}},
    ],
    ids=["default", "limit_zero", "limit_many", "other_policy_field"],
)
def test_autonomy_for_returns_the_default_for_every_snapshot(overrides: dict[str, object]) -> None:
    """어떤 스냅샷을 넣어도 기본값 L3 가 나온다. 정책이 레벨을 말해 줄 방법이 없기 때문이다."""
    ctx = SimpleNamespace(policy=make_policy(**overrides))

    assert parts._autonomy_for(ctx, default=AutonomyLevel.L3) is AutonomyLevel.L3
    # 기본값을 바꾸면 그대로 따라간다. 입력이 아니라 기본값이 결과를 정한다는 증거다.
    assert parts._autonomy_for(ctx, default=AutonomyLevel.L2) is AutonomyLevel.L2


def test_autonomy_for_does_read_a_level_when_the_policy_carries_one() -> None:
    """🥇 양성 대조. 함수가 입력을 무시하는 것이 아니라 **채우는 쪽이 없는 것**이다.

    이 대조가 없으면 위 시험은 `_autonomy_for` 가 입력을 아예 안 읽어도 같은 모양으로 초록이다.
    """
    ctx = SimpleNamespace(policy=SimpleNamespace(autonomy_level="L1"))

    assert parts._autonomy_for(ctx, default=AutonomyLevel.L3) is AutonomyLevel.L1


def test_the_runtime_asks_for_autonomy_with_the_l3_default_in_one_place() -> None:
    """운영 조립이 `_autonomy_for(ctx, default=AutonomyLevel.L3)` 를 정확히 한 곳에서 부른다."""
    calls: list[str] = []
    for path, _source, tree in composition_trees():
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "_autonomy_for"
            ):
                keywords = {k.arg: ast.unparse(k.value) for k in node.keywords}
                calls.append(f"{path.name}:{keywords}")

    assert len(calls) == 1, f"`_autonomy_for` 호출이 {len(calls)}곳이다: {calls}"
    assert calls[0].endswith("{'default': 'AutonomyLevel.L3'}"), calls


# ── 저장 쪽: 표를 읽는 코드가 없다 ───────────────────────────────────────────────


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


def _uses_in_python(source: str) -> Counter[str]:
    """`.py` 소스에서 이 표를 쓰는 모양을 센다. docstring 과 주석은 코드가 아니라 뺀다.

    read  - `<x>.query/select/get/fetch("autonomy_state", ...)` 또는
            `FROM|JOIN autonomy_state`
    write - `<x>.insert/upsert/update("autonomy_state", ...)` 또는
            `INSERT INTO|UPDATE autonomy_state`
    name  - 문자열 `"autonomy_state"` 그 자체(허용 표 목록의 항목 등)
    other - 위에 안 들어가는 그 밖의 문자열 언급
    """
    kinds: Counter[str] = Counter()
    tree = ast.parse(source)
    skipped = _docstring_ids(tree)  # 호출의 첫 인자로 이미 센 상수도 아래에서 다시 세지 않는다.
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == _STATE
        ):
            if node.func.attr in _READ_CALLS:
                kinds["read"] += 1
                skipped.add(id(node.args[0]))
            elif node.func.attr in _WRITE_CALLS:
                kinds["write"] += 1
                skipped.add(id(node.args[0]))
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in skipped
            and _WORD.search(node.value)
        ):
            text = node.value
            if text == _STATE:
                kinds["name"] += 1
            elif _READ_SQL.search(text) or _WRITE_SQL.search(text):
                if _READ_SQL.search(text):
                    kinds["read"] += 1
                if _WRITE_SQL.search(text):
                    kinds["write"] += 1
            else:
                kinds["other"] += 1
    return kinds


def _uses_in_sql(source: str) -> Counter[str]:
    kinds: Counter[str] = Counter()
    if reads := len(_READ_SQL.findall(source)):
        kinds["read"] = reads
    if writes := len(_WRITE_SQL.findall(source)):
        kinds["write"] = writes
    return kinds


def _src_uses() -> dict[str, dict[str, int]]:
    """`src` 의 `.py` 와 마이그레이션 밖 `.sql` 에서 이 표를 쓰는 모양 -> 파일별 집계."""
    found: dict[str, dict[str, int]] = {}
    for path in sorted((_ROOT / "src").rglob("*")):
        if "__pycache__" in path.parts or not path.is_file():
            continue
        rel = path.relative_to(_ROOT).as_posix()
        if path.suffix == ".sql" and "/migrations/" in rel:
            continue
        if path.suffix not in {".py", ".sql"}:
            continue
        text = path.read_text(encoding="utf-8")
        if not _WORD.search(text):
            continue
        kinds = _uses_in_python(text) if path.suffix == ".py" else _uses_in_sql(text)
        # 문자열이 아닌 곳(주석, docstring)에만 이름이 있으면 집계가 비어도 파일은 남긴다.
        found[rel] = dict(kinds)
    return found


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('repo.query("autonomy_state", {}, scope)\n', {"read": 1}),
        ('cur.execute("SELECT level FROM autonomy_state WHERE tenant_id = %s")\n', {"read": 1}),
        (
            'cur.execute("SELECT 1 FROM x JOIN autonomy_state a ON a.tenant_id = x.t")\n',
            {"read": 1},
        ),
        ('repo.insert("autonomy_state", row, scope)\n', {"write": 1}),
        ('cur.execute("INSERT INTO autonomy_state(tenant_id) VALUES (%s)")\n', {"write": 1}),
        ('cur.execute("UPDATE autonomy_state SET level = %s")\n', {"write": 1}),
        # 같은 문장이 읽고 쓰면 둘 다 센다.
        (
            'cur.execute("INSERT INTO autonomy_state(t) SELECT t FROM autonomy_state")\n',
            {"read": 1, "write": 1},
        ),
        ('ALLOWED = {"autonomy_state", "other"}\n', {"name": 1}),
        ('x = "see autonomy_state docs"\n', {"other": 1}),
        # docstring·주석·다른 표는 코드가 아니다.
        ('"""FROM autonomy_state 를 읽지 않는다."""\n', {}),
        ('def f():\n    """SELECT * FROM autonomy_state"""\n', {}),
        ("# repo.query('autonomy_state')\nx = 1\n", {}),
        ('cur.execute("SELECT * FROM autonomy_states")\n', {}),
    ],
    ids=[
        "query_call",
        "select_sql",
        "join_sql",
        "insert_call",
        "insert_sql",
        "update_sql",
        "read_and_write",
        "allowlist_name",
        "other_mention",
        "module_docstring",
        "function_docstring",
        "comment",
        "similar_table_name",
    ],
)
def test_the_use_scan_classifies_reads_and_writes(source: str, expected: dict[str, int]) -> None:
    assert dict(_uses_in_python(source)) == expected


def test_nothing_in_src_reads_autonomy_state() -> None:
    """🚨 승급 승인이 판정에 반영되기 시작하면 이 시험이 빨개진다.

    그날 확인할 것(D-42 선택지 1 의 조건):

      1. 기존 `autonomy_state` 행을 비우거나 재승인을 받는다 - 읽기를 붙이는 순간 이미 있는
         승인이 한꺼번에 효력을 얻는다.
      2. 행이 없을 때의 기본값을 L3 에서 L2 로 바꾸는 결정 - L3 는 사람 확인이 빠지는 경계다.
      3. `escalated`(`work_engine_judges.py`)를 점주 확인 요청으로 바꾸는 하류 처리 - 지금은
         소비자가 없다.
      4. 이 파일의 센서를 '승인한 레벨이 판정에 쓰인다'는 인수 시험으로 바꾼다.
    """
    readers = {rel: kinds["read"] for rel, kinds in _src_uses().items() if kinds.get("read")}

    assert readers == {}, f"`autonomy_state` 를 읽는 코드가 생겼다: {readers}"


def test_the_two_promotion_writes_are_still_the_only_writers() -> None:
    """🥇 양성 대조 겸 변경 감지. 쓰기 두 곳(승급 승인, 롤백)이 보여야 스캔이 눈을 뜬 것이다.

    쓰기가 사라졌다면 스캔이 깨졌거나(위 시험이 공허하게 통과한다) 기능이 빠졌다. 늘었다면
    승급 경로가 하나 더 생긴 것이다. 어느 쪽이든 승급의 처분(D-42)을 다시 판단한다.
    """
    uses = _src_uses()

    assert uses == _KNOWN_USES, (
        f"`autonomy_state` 를 쓰는 모양이 달라졌다. 실측 {uses}, 기대 {_KNOWN_USES}"
    )
