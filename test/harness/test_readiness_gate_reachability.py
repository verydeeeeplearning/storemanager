"""운영 `/readyz`가 **원리상 통과 가능한가**.

## 왜 이 센서가 생겼나 (실측 2026-08-16, PLAN_47 B4)

`build_readiness_probe`의 일부 의존은 **하드 실패 기본값**을 쓴다:

    DependencyStatus("mcp_runtime", False if mcp_runtime_configured is None else ...)

인자를 안 주면 그 의존은 *확인 불가*가 아니라 **불건강**이다. 의도된 fail-closed다 —
넘겨주는 쪽이 있는 한.

`soft_memory_retention`은 넘겨주는 쪽이 **없었다**. `create_app`은 `outbox`·`mcp`·`sandbox`
셋만 넘기고 넷째를 빠뜨렸고, 그 블록은 `if _is_prod():` 안에 있다. 결과:

    APP_ENV=prod → /readyz가 무슨 짓을 해도 503 → Cloud Run 헬스 프로브 영구 실패
    → **배포가 성립하지 않는다.**

유입 경로: PLAN_44가 soft memory 층을 지우면서 **게이트만 남겼다**. 하위체계는 없는데
문지기가 서 있었다.

## 왜 기존 테스트가 못 잡았나 — 이게 이 센서의 존재 이유다

| 테스트 | 검사하는 것 | 못 본 것 |
|---|---|---|
| `test_composition.py` | 빌더 단독 — 콜러블을 **전부 넘기고** 부른다 | 호출자가 안 넘긴다는 것 |
| `test_app.py::test_readyz_uses_...` | 빌더를 **스텁으로 대체** | 스텁이 모르는 인자의 누락 |

양쪽 다 green인데 **그 사이 이음매**가 무검증이었다. 대역이 실물보다 관대하면 대역이
결함을 **가린다**(`[[seam-verification-both-sides]]`).

대조 실험으로 확인했다(M57c). 의존을 새로 넣고 공급자를 빠뜨린 뒤 위 두 테스트의 기대
dict만 맞춰 주면 — 개발자가 자연히 하는 일이다 — **둘 다 green이 되고 결함이 나간다.**
`soft_memory_retention`이 정확히 그 경로로 들어왔다.

## 판정 규칙

빌더 본문에서 `False if <name> is None else ...` 꼴을 AST로 모아 **하드 실패 기본값을 쓰는
파라미터**를 얻고, `create_app`이 `build_readiness_probe`에 넘기는 키워드와 대조한다.
빠진 것이 하나라도 있으면 운영 `/readyz`는 통과 불가이므로 실패시킨다.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from test.support.composition_source import composition_trees

ROOT = Path(__file__).resolve().parents[2]
API_MAIN = ROOT / "src" / "infrastructure" / "api" / "main.py"

_BUILDER = "build_readiness_probe"
_CONSUMER = "create_app"


def _function(path: Path | None, name: str) -> ast.FunctionDef:
    """`path` 가 `None` 이면 composition root 패키지 전체에서 찾는다."""
    trees = (
        [(source_path, tree) for source_path, _source, tree in composition_trees()]
        if path is None
        else [(path, ast.parse(path.read_text(encoding="utf-8")))]
    )
    for _source_path, tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                return node
    where = "composition root" if path is None else path.name
    raise AssertionError(f"{where}에서 `{name}`을 찾지 못했다 - 이름이 바뀌었나?")


def _hard_failing_params() -> set[str]:
    """`False if <name> is None else ...` — 안 넘기면 불건강이 되는 파라미터들."""

    builder = _function(None, _BUILDER)
    declared = {arg.arg for arg in builder.args.kwonlyargs} | {arg.arg for arg in builder.args.args}
    found: set[str] = set()
    for node in ast.walk(builder):
        if not isinstance(node, ast.IfExp):
            continue
        if not (isinstance(node.body, ast.Constant) and node.body.value is False):
            continue
        test = node.test
        if not (
            isinstance(test, ast.Compare)
            and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Is)
            and isinstance(test.left, ast.Name)
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value is None
        ):
            continue
        if test.left.id in declared:
            found.add(test.left.id)
    return found


def _supplied_by_consumer() -> set[str]:
    consumer = _function(API_MAIN, _CONSUMER)
    supplied: set[str] = set()
    calls = 0
    for node in ast.walk(consumer):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
            continue
        if node.func.id != _BUILDER:
            continue
        calls += 1
        supplied |= {kw.arg for kw in node.keywords if kw.arg is not None}
    assert calls, f"`{_CONSUMER}`가 `{_BUILDER}`를 부르지 않는다 — 배선이 바뀌었나?"
    return supplied


def test_the_inventory_is_not_empty() -> None:
    """하드 실패 기본값을 하나도 못 찾으면 아래가 **공허하게** 통과한다.

    코드 형태가 바뀌어 AST 패턴이 안 맞으면 여기서 먼저 죽는다.
    """
    params = _hard_failing_params()
    assert len(params) >= 3, (
        "`False if <param> is None` 패턴을 3개 미만 찾았다. "
        f"실제로 줄었거나 AST 패턴이 코드와 어긋났다: {sorted(params)}"
    )


def test_every_hard_failing_dependency_has_a_supplier() -> None:
    hard = _hard_failing_params()
    supplied = _supplied_by_consumer()
    missing = sorted(hard - supplied)

    assert not missing, (
        f"`{_BUILDER}`가 인자 없이는 **불건강**으로 못박는 의존인데 "
        f"`{_CONSUMER}`가 넘기지 않는다: {missing}\n"
        "운영(APP_ENV=prod)에서 `/readyz`가 영원히 503이 되고 배포가 성립하지 않는다.\n"
        f"`{_CONSUMER}`에서 해당 인자를 넘기거나, 하위체계가 사라진 것이면 "
        "의존 자체를 제거해라(PLAN_47 B4가 후자였다)."
    )


@pytest.mark.parametrize("name", ["outbox_dispatcher_configured", "mcp_runtime_configured"])
def test_known_hard_failing_dependencies_are_still_detected(name: str) -> None:
    """탐지기가 실제로 무언가를 본다는 증거 — 이름이 사라지면 위 대조가 헐거워진다."""
    assert name in _hard_failing_params(), (
        f"`{name}`이 하드 실패 기본값 목록에서 사라졌다. "
        "fail-closed가 풀렸거나 탐지 패턴이 어긋났다 — 둘 다 확인이 필요하다."
    )
