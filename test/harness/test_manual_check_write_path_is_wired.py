"""점검 사진의 **쓰는 쪽**이 배선돼 있다 — PLAN_57 Phase 3.

## 🔴 이 레포가 반복하는 결함

완성된 코드가 **호출자 0건**으로 남는다. 그러면 `pytest` 도 `mypy` 도 초록이고,
그 모듈의 자체 테스트까지 초록이다 — 자기가 자기를 부르기 때문이다. 유일한 증상은
**제품 화면이 조용히 비는 것**이고, 빈 화면은 오류가 아니라 정상 갈래로 보인다.

여기서는 실제로 그랬다:

| 조각 | 상태 | 그때 호출자 |
|---|---|---|
| `infrastructure/drivers/web_upload.py` | 완성 | **0건** |
| `application/use_cases/receive_manual_photo.py` | 완성 | **0건** |

⇒ `manual_checks` 는 읽는 곳만 있고 **쓰는 곳이 없었다**([[readers-without-a-writer]]).

## 🥇 왜 grep 이 아니라 AST 인가

이 레포는 *"호출자 0건"* 을 여러 번 오진했다 — 열거 도구의 성질이었지 사실이 아니었다
([[grep-shaped-conclusions]]). 그리고 주석·docstring 이 같은 이름을 말하면 문자열 검사가
헛맞는다. `ast` 로 **import 와 호출**을 세면 그 두 함정이 동시에 사라진다.

⚠️ 이 파일이 빨개지는 정상적인 이유는 하나다: 누가 배선을 **되돌렸다**. 그때 화면은
   다시 조용히 빈다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"

#: 배선돼 있어야 하는 이름 → 그것이 없으면 무엇이 조용해지는가.
_MUST_BE_CALLED = {
    "receive_manual_photo": "점검 사진이 `manual_checks` 에 적히지 않는다",
    "judge_manual_check_evidence": "점주가 판정해도 아무것도 남지 않는다",
    "UploadDriver": "사진이 스토리지에 올라가지 않는다",
    "available_manual_check_judgments": "화면이 판정 버튼을 짐작하게 된다",
    "effective_manual_check_status": "봉투가 제출 상태만 보여 준다(판정이 반영되지 않는다)",
}

#: 자기 자신은 호출자가 아니다 — 정의부를 세면 언제나 1건이라 검사가 공허해진다.
_DEFINITION_FILES = {
    "receive_manual_photo": "application/use_cases/receive_manual_photo.py",
    "judge_manual_check_evidence": "application/use_cases/judge_manual_check.py",
    "UploadDriver": "infrastructure/drivers/web_upload.py",
    "available_manual_check_judgments": "domain/value_objects/manual_check.py",
    "effective_manual_check_status": "application/use_cases/judge_manual_check.py",
}


def _callers(name: str) -> list[str]:
    """`name` 을 **부르는** production 파일들 (정의부 제외)."""
    definition = (_SRC / _DEFINITION_FILES[name]).resolve()
    found: list[str] = []
    for path in _SRC.rglob("*.py"):
        if path.resolve() == definition:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover - 문법이 깨지면 다른 센서가 먼저 잡는다
            continue
        for node in ast.walk(tree):
            called = isinstance(node, ast.Call) and (
                (isinstance(node.func, ast.Name) and node.func.id == name)
                or (isinstance(node.func, ast.Attribute) and node.func.attr == name)
            )
            if called:
                found.append(str(path.relative_to(_REPO_ROOT)))
                break
    return sorted(set(found))


def test_the_write_path_has_real_callers() -> None:
    orphans = {name: why for name, why in _MUST_BE_CALLED.items() if not _callers(name)}
    assert orphans == {}, "완성돼 있는데 **부르는 곳이 없는** 것: " + " · ".join(
        f"{name}({why})" for name, why in orphans.items()
    )


def test_the_caller_probe_can_actually_find_nothing() -> None:
    """🥇 **양성 대조.** 이 탐침이 무엇이든 찾아 주는 것이라면 위 단언은 공허하다.

    존재하지 않는 이름에 대해 빈 목록이 나오는지, 그리고 실재하는 이름에 대해서는
    나오는지를 함께 본다 — 한쪽만 보면 *"항상 빈다"* 와 *"항상 찬다"* 를 구별 못 한다.
    """
    _DEFINITION_FILES["__no_such_symbol__"] = "domain/value_objects/manual_check.py"
    try:
        assert _callers("__no_such_symbol__") == []
    finally:
        del _DEFINITION_FILES["__no_such_symbol__"]
    assert _callers("receive_manual_photo"), "실재하는 배선을 탐침이 못 찾는다"


def test_the_route_surface_exists_for_both_halves() -> None:
    """🔒 use case 를 부르는 것과 **문이 열려 있는 것**은 다른 사실이다.

    ⚠️ 경로 문자열을 조각으로 조립하면 이 검사가 빗나간다 — 그래서 소스에 **완성된
       경로**가 그대로 있어야 한다([[assembled-paths-erase-the-caller]]).
    """
    source = (_SRC / "infrastructure/api/operations.py").read_text(encoding="utf-8")
    for path in (
        '"/v1/operations/manual-checks"',
        '"/v1/operations/manual-checks/{check_id}/judge"',
    ):
        assert source.count(path) == 1, f"라우트가 없거나 둘이다: {path}"
