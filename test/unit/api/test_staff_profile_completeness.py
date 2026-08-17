"""`StaffProfile` 은 **입사일을 싣고** 만들어져야 한다 — AST 전수 (2026-08-17).

## 🔴 무엇을 막는가

`StaffProfile.hire_date` 는 *"계속근로기간 산정용(LAB-01 §9-7). None=미상 → 판정
fail-closed"* 라고 스스로 적혀 있다. 그런데 DB 에서 프로필을 만드는 **세 곳 전부**가 그
필드를 싣지 않아 항상 `None` 이었고, 결과적으로 `run_labor_eligibility` 가 연차·퇴직금
자격을 **전원 언제나** 거부했다.

🔒 **그 실패는 오류로 보이지 않는다.** fail-closed 는 안전한 실패라 예외도 경고도 없고,
사용자에게는 "해당 없음"으로 보인다. 그래서 사람 눈으로는 영원히 안 잡힌다 — 기본값이
있는 선택 인자는 **빠뜨려도 동작**하기 때문이다([[hard-fail-default-needs-a-supplier]]).

🔒 **열거가 아니라 AST 로 센다.** "호출처 3곳"은 grep 의 성질이지 사실이 아닐 수 있다
([[grep-shaped-conclusions]]). 아래 양성 대조가 분석기 자체를 확인한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[3] / "src"
_TARGET = "StaffProfile"
_REQUIRED_KEYWORD = "hire_date"


def _construction_sites(source: str) -> list[tuple[int, frozenset[str]]]:
    """`StaffProfile(...)` 호출마다 (줄번호, 키워드 인자 이름 집합)."""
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


def _python_sources() -> list[Path]:
    return [path for path in _SRC.rglob("*.py") if "__pycache__" not in path.parts]


def test_every_staff_profile_construction_supplies_a_hire_date() -> None:
    sites: list[str] = []
    missing: list[str] = []
    for path in _python_sources():
        relative = path.relative_to(_SRC).as_posix()
        for lineno, keywords in _construction_sites(path.read_text(encoding="utf-8")):
            sites.append(f"{relative}:{lineno}")
            if _REQUIRED_KEYWORD not in keywords:
                missing.append(f"{relative}:{lineno}")

    # 🔒 공허한 통과 방지 — 하나도 못 찾았다면 분석기가 고장난 것이지 "안전"한 것이 아니다.
    assert sites, "StaffProfile 생성 지점을 하나도 찾지 못했다 — 분석기 또는 배선 확인"
    assert not missing, (
        f"`hire_date` 없이 StaffProfile 을 만드는 곳: {missing}. "
        "빠뜨리면 LAB-01 자격 판정이 조용히 전원 fail-closed 한다."
    )


def test_the_analyzer_detects_a_missing_hire_date() -> None:
    """양성 대조 — 분석기가 실제로 누락을 잡아낸다는 증거."""
    injected = """
good = StaffProfile(staff_id=x, is_minor=False, hire_date=d)
bad = StaffProfile(staff_id=x, is_minor=False)
positional_then_kw = StaffProfile(x, is_minor=False, hire_date=d)
"""
    sites = _construction_sites(injected)
    assert len(sites) == 3
    assert [_REQUIRED_KEYWORD in keywords for _, keywords in sites] == [True, False, True]


def test_the_analyzer_ignores_unrelated_calls() -> None:
    assert _construction_sites("x = SomethingElse(staff_id=1)\n") == []
