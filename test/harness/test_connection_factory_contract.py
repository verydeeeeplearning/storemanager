"""커넥션 팩토리 결과는 **`with` 안에서만** 쓴다 (PLAN_51 Phase 2).

## 왜 센서가 필요한가

팩토리는 이제 풀의 컨텍스트 매니저를 돌려준다. 결과를 변수에 담아 손으로 `close()` 하면
두 가지가 틀어진다:

1. `_GeneratorContextManager` 에는 `close()` 가 없다 → `AttributeError`
2 . 설령 있어도 **닫는 것과 반납하는 것은 다르다** — 손으로 닫으면 커넥션이 풀로 돌아가지 않고
    풀은 그것을 모른다

⚠️ **이 센서는 실패 이력에서 나왔다.** 풀 전환 전 감사에서 *"`with` 없이 쓰는 소비자 0건"*
이라고 결론했는데 **틀렸다** — grep 제외 조건에 `= ` 를 넣어 정확히 그 패턴(`conn = factory()`)
을 걸러냈다. 실재하는 1건을 전체 스위트가 잡았다. 사람 눈이 같은 실수를 반복하지 않도록
문법 모양이 아니라 **AST** 로 고정한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"

#: 팩토리 호출로 보는 이름. 인자 없는 호출만 본다 — `_conn_factory(dsn)`(빌더)는 대상이 아니다.
_FACTORY_NAMES = ("conn_factory", "app_factory", "_connect", "factory", "_conn")


def _is_factory_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call) or node.args or node.keywords:
        return False
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    return any(name == candidate or name.endswith(candidate) for candidate in _FACTORY_NAMES)


def _with_item_calls(tree: ast.AST) -> set[int]:
    """`with X() as y:` 의 `X()` 노드 id 집합."""
    inside: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.With | ast.AsyncWith):
            for item in node.items:
                inside.add(id(item.context_expr))
    return inside


def test_factory_results_are_only_used_as_context_managers() -> None:
    offenders: list[str] = []
    scanned = 0
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        allowed = _with_item_calls(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign | ast.AnnAssign | ast.Return):
                continue
            value = node.value
            if value is None or id(value) in allowed:
                continue
            if _is_factory_call(value):
                offenders.append(f"{path.relative_to(SRC).as_posix()}:{node.lineno}")
        scanned += 1

    assert scanned > 100, f"센서가 대상을 못 찾았다(스캔 {scanned}) — 경로가 바뀌었으면 먼저 고쳐라"
    assert offenders == [], (
        "커넥션 팩토리 결과를 `with` 밖에서 붙잡았다 — 풀에 반납되지 않는다: "
        + ", ".join(offenders)
    )


def test_the_sensor_actually_detects_the_shape() -> None:
    """양성 대조 — 파서가 고장 나면 위 테스트는 **아무것도 못 찾고 통과**한다."""
    tree = ast.parse("conn = conn_factory()\nwith conn_factory() as ok:\n    pass\n")
    allowed = _with_item_calls(tree)
    assignments = [n for n in ast.walk(tree) if isinstance(n, ast.Assign)]

    caught = [n for n in assignments if id(n.value) not in allowed and _is_factory_call(n.value)]

    assert len(caught) == 1, "센서가 `conn = conn_factory()` 를 잡지 못한다"
    assert len(_with_item_calls(tree)) == 1, "센서가 `with` 안쪽을 면제하지 못한다"


def test_builder_calls_are_not_flagged() -> None:
    """`_conn_factory(dsn)` 은 팩토리를 **만드는** 호출이다 — 과탐하면 센서가 버려진다."""
    tree = ast.parse("factory = _conn_factory(dsn)\n")
    assignment = next(n for n in ast.walk(tree) if isinstance(n, ast.Assign))

    assert not _is_factory_call(assignment.value)
