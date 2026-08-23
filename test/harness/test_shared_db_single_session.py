"""공유 테스트 DB 를 **한 세션만** 쓰는지가 문장이 아니라 자물쇠로 강제되는가.

## 왜 이 센서인가 (실측 2026-08-23)

`test/conftest.py` 머리말에는 2026-07-18 부터 *"두 pytest 세션을 동시에 돌리면
truncate/pg_migrated가 서로를 파괴한다 — 동시 실행 금지"* 라고 적혀 있었다. 그 문장은
**아무것도 강제하지 않았고**, 같은 레포에서 두 세션이 겹치자 이렇게 나왔다:

    .EFEFF.....FFFEEEFEEFEFEFE.....FFFFFFFF...F.F.....E....  [ 14%]

🔒 **이 그림은 코드 결함과 구별되지 않는다.** 한쪽의 `pg_migrated` 가
`DROP SCHEMA public CASCADE` 를 실행하면 다른 쪽이 만든 표가 통째로 사라지고, 그 실패는
무관한 테스트에서 무관한 모양으로 나타난다. 사람은 개별 실패를 읽기 시작하고, 15분을
쓴 뒤에야 환경을 의심한다. 그래서 판정을 advisory lock 에 맡겼다.

## 이 파일이 지키는 세 가지

1. **순서** — 자물쇠를 `DROP SCHEMA` **앞**에서 잡는가. 뒤로 내려가면 이미 부순 뒤에
   걸리므로 아무것도 막지 못하는데, 그 상태도 "가드가 있다" 로 읽힌다.
2. **보유** — `pg_migrated` 가 generator 인가. `return` 으로 되돌리면 연결이 회수되며
   PostgreSQL 이 자물쇠를 **자동으로 푼다** — 잡자마자 놓는 가드가 된다.
3. **거부** — 못 잡았을 때 `pytest.fail` 로 **즉시** 멈추는가. 경고만 찍고 진행하면
   앞의 둘이 무의미하다.

⚠️ 문자열 검색이 아니라 **AST** 로 본다. 이 계약을 설명하는 주석·docstring·실패 메시지가
   전부 같은 낱말(`DROP SCHEMA`)을 쓰고 있어서, 문자열로 세면 설명이 대상 행세를 한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"
_CLAIM = "_claim_db_or_fail"


def _tree() -> ast.Module:
    return ast.parse(_CONFTEST.read_text(encoding="utf-8"))


def _function(name: str) -> ast.FunctionDef:
    for node in ast.walk(_tree()):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    pytest.fail(f"`test/conftest.py` 에 `{name}` 이 없다 — 가드가 통째로 사라졌다")


def _executed_sql(fn: ast.AST) -> tuple[tuple[int, str], ...]:
    """실제로 **실행되는** SQL 문자열만 뽑는다 (호출 인자에 실린 상수).

    🔒 주석·docstring 은 `ast.Call` 인자가 아니므로 자동으로 걸러진다 — 이 레포가 등재한
       *"설명은 대상 안에 산다"* 를 구조로 회피한다.
    """

    found: list[tuple[int, str]] = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        for arg in node.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                found.append((arg.lineno, arg.value))
    return tuple(found)


def _calls_named(fn: ast.AST, name: str) -> tuple[int, ...]:
    lines: list[int] = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        label = (
            target.id
            if isinstance(target, ast.Name)
            else target.attr
            if isinstance(target, ast.Attribute)
            else ""
        )
        if label == name:
            lines.append(node.lineno)
    return tuple(sorted(lines))


def test_the_destructive_statement_is_still_there() -> None:
    """🔒 양성 대조 — 파서가 대상을 실제로 찾아내는가.

    `DROP SCHEMA` 를 못 찾는 파서는 아래 순서 단언을 **공허하게** 통과시킨다. 마이그레이션
    방식이 바뀌어 이 문장이 사라졌다면 그때는 이 파일 전체를 다시 생각해야 한다.
    """

    fn = _function("pg_migrated")
    drops = [line for line, sql in _executed_sql(fn) if "DROP SCHEMA" in sql]
    assert drops, (
        "`pg_migrated` 안에서 실행되는 DROP SCHEMA 를 못 찾았다 — 파서가 고장 났거나 "
        "스키마 재생성 방식이 바뀌었다. 어느 쪽이든 이 센서의 전제가 무너졌다."
    )


def test_the_lock_is_taken_before_anything_is_destroyed() -> None:
    fn = _function("pg_migrated")
    claims = _calls_named(fn, _CLAIM)
    assert claims, (
        f"`pg_migrated` 가 `{_CLAIM}` 을 부르지 않는다 — 공유 DB 를 혼자 쓰는지 "
        "확인하지 않고 스키마를 지운다."
    )
    drops = [line for line, sql in _executed_sql(fn) if "DROP SCHEMA" in sql]
    assert min(claims) < min(drops), (
        f"자물쇠({min(claims)}행)가 DROP SCHEMA({min(drops)}행) **뒤**에 있다. "
        "이미 부순 뒤에 잡는 가드는 아무것도 막지 못하면서 있는 것처럼 보인다."
    )


def test_the_lock_is_held_for_the_whole_session() -> None:
    """`return` 으로 되돌리면 연결이 회수되고 자물쇠가 **자동으로** 풀린다."""

    fn = _function("pg_migrated")
    yields = [n for n in ast.walk(fn) if isinstance(n, ast.Yield)]
    assert yields, (
        "`pg_migrated` 가 generator 가 아니다 — 값을 `return` 하면 자물쇠를 쥔 연결이 "
        "곧바로 회수되어 PostgreSQL 이 lock 을 푼다. 잡자마자 놓는 가드가 된다."
    )


def test_the_claim_actually_locks_and_actually_stops() -> None:
    fn = _function(_CLAIM)
    sql = " ".join(text for _, text in _executed_sql(fn))
    assert "pg_try_advisory_lock" in sql, (
        f"`{_CLAIM}` 이 advisory lock 을 쓰지 않는다. 연결 수 세기 같은 어림짐작으로 "
        "바뀌면 경합을 놓치고(테스트 사이 빈 순간) 유령 연결에 영원히 막힌다 — "
        "advisory lock 은 세션이 끊기면 스스로 풀린다."
    )
    assert _calls_named(fn, "fail"), (
        f"`{_CLAIM}` 이 `pytest.fail` 로 멈추지 않는다 — 경고만 찍고 진행하면 "
        "겹친 세션이 그대로 서로를 부순다."
    )
