"""수신거부 메커니즘에는 **공급자가 있어야 한다** — AST 전수 (`E5e` · 2026-08-17).

## 🔴 무엇을 막는가

`InAppNotifyDriver.opt_out` 은 기본값이 `set()` 인 선택 인자다. 그래서 아무도 넘기지 않아도
**동작한다** — 다만 수신거부 분기(`notify.py:119`)가 한 번도 참이 되지 않을 뿐이다.
메커니즘은 코드에 있고 제품에는 없는 상태였고, 그건 *"수신거부가 된다"* 는 **거짓 안심**을
만든다. 동의 화면이 알림에 대해 *"언제든 철회 가능"* 이라고 적고 있어서 더 그렇다.

이것이 [[hard-fail-default-needs-a-supplier]] 의 정확한 모양이다: **옵션 인자를 안 넘기면
"미설정"이 아니라 하나의 동작이 된다.**

🔒 열거가 아니라 AST 로 센다 — 아래 양성 대조가 분석기 자체를 확인한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

from test.support.composition_source import composition_source

_SRC = Path(__file__).resolve().parents[3] / "src"
_TARGET = "InAppNotifyDriver"
_REQUIRED = "opt_out"


def _constructions(source: str) -> list[tuple[int, frozenset[str]]]:
    tree = ast.parse(source)
    found: list[tuple[int, frozenset[str]]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        name = (
            target.id
            if isinstance(target, ast.Name)
            else target.attr
            if isinstance(target, ast.Attribute)
            else None
        )
        if name != _TARGET:
            continue
        found.append((node.lineno, frozenset(kw.arg for kw in node.keywords if kw.arg is not None)))
    return found


def _sources() -> list[Path]:
    return [path for path in _SRC.rglob("*.py") if "__pycache__" not in path.parts]


def test_every_inapp_notifier_is_given_an_opt_out_set() -> None:
    sites: list[str] = []
    missing: list[str] = []
    for path in _sources():
        relative = path.relative_to(_SRC).as_posix()
        for lineno, keywords in _constructions(path.read_text(encoding="utf-8")):
            sites.append(f"{relative}:{lineno}")
            if _REQUIRED not in keywords:
                missing.append(f"{relative}:{lineno}")

    # 🔒 공허한 통과 방지 — 생성 지점이 0이면 아래 단언은 무엇이든 참이다.
    assert sites, "InAppNotifyDriver 생성 지점을 하나도 찾지 못했다 — 분석기 또는 배선 확인"
    assert not missing, (
        f"`opt_out` 없이 InAppNotifyDriver 를 만드는 곳: {missing}. "
        "빠뜨리면 수신거부가 코드로만 존재하고 제품에서는 영영 동작하지 않는다."
    )


def test_the_analyzer_detects_a_missing_supplier() -> None:
    """양성 대조 — 분석기가 실제로 누락을 잡는다."""
    injected = """
good = InAppNotifyDriver(deliver=d, opt_out=blocked)
bad = InAppNotifyDriver(deliver=d)
"""
    sites = _constructions(injected)
    assert len(sites) == 2
    assert [_REQUIRED in keywords for _, keywords in sites] == [True, False]


def test_the_supplier_fails_open_not_closed() -> None:
    """🔒 **조회 실패는 전원 수신이다.**

    수신거부를 못 읽었다고 알림을 전부 막으면 근무표가 나왔는데 아무도 모른다. 원치 않는
    알림은 다시 끄면 되지만 **안 온 알림은 되돌릴 수 없다** — 그래서 fail-open 이 맞고,
    그 선택이 실수로 뒤집히지 않도록 여기서 고정한다.
    """
    source = composition_source()
    body = source.split("def _inapp_opt_out(", 1)
    assert len(body) == 2, "`_inapp_opt_out` 공급자를 찾지 못했다"
    supplier = body[1].split("\ndef ", 1)[0]
    assert "return set()" in supplier, "실패 경로가 빈 집합(=전원 수신)을 돌려주지 않는다"
    assert "except Exception" in supplier
