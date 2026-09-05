"""주입 clock 클래스의 wall-clock 혼용 금지 — AST 센서 (회귀가드).

2026-07 세션에서 같은 뿌리의 버그가 5건 확인됐다: clock 주입을 받는 서비스가
내부 일부 경로에서 `datetime.now(UTC)`를 직접 호출해, 같은 요청 안에서 두 시계가
어긋나고(schedules created_at CHECK 위반) 고정 clock 테스트가 시한폭탄이 됐다
(schedule_approval expiry, internal_operations 3곳).

규칙: `__init__`에서 `self._clock`/`self._now`를 설정하는 클래스는 `__init__` 밖에서
`datetime.now()`/`datetime.utcnow()`/`date.today()`/`datetime.today()`를 직접 호출하지
않는다. 앱 시각이 필요하면 주입된 clock(`self._now()`/`self._clock()`)을 쓴다.
`__init__`의 fallback 관용구 `clock or (lambda: datetime.now(UTC))`는 주입 지점
자체이므로 허용한다.

이 규칙은 앱 시각에만 적용된다. DB 시계(`clock_timestamp()`) 기반 승인 마감 같은
안전 제어는 SQL에 있어 이 센서와 무관하며, 앱 clock으로 주입 가능하게 바꾸면 안 된다.

실행: pytest test/harness/test_clock_injection_hygiene.py
"""

from __future__ import annotations

import ast
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"

_CLOCK_ATTRS = {"_clock", "_now"}
_WALL_CLOCK_CALLS = {
    ("datetime", "now"),
    ("datetime", "utcnow"),
    ("datetime", "today"),
    ("date", "today"),
}

# 의도적 wall-clock 예외는 "파일경로::클래스명" 으로 등록하고 사유를 주석으로 남긴다.
_ALLOWLIST: frozenset[str] = frozenset()


def _is_wall_clock_call(node: ast.Call) -> bool:
    func = node.func
    if not isinstance(func, ast.Attribute):
        return False
    base = func.value
    # `datetime.now(...)` (from-import) 와 `datetime.datetime.now(...)` (module import) 모두 매칭
    if isinstance(base, ast.Attribute):
        base_name = base.attr
    elif isinstance(base, ast.Name):
        base_name = base.id
    else:
        return False
    return (base_name, func.attr) in _WALL_CLOCK_CALLS


def _has_injected_clock(init: ast.FunctionDef) -> bool:
    for node in ast.walk(init):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        for target in targets:
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == "self"
                and target.attr in _CLOCK_ATTRS
            ):
                return True
    return False


def _class_violations(tree: ast.Module, rel_path: str) -> list[str]:
    out: list[str] = []
    for cls in ast.walk(tree):
        if not isinstance(cls, ast.ClassDef):
            continue
        methods = [
            node for node in cls.body if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        ]
        init = next((m for m in methods if m.name == "__init__"), None)
        if init is None or not _has_injected_clock(init):
            continue
        if f"{rel_path}::{cls.name}" in _ALLOWLIST:
            continue
        for method in methods:
            if method.name == "__init__":
                continue  # fallback 관용구 `clock or (lambda: datetime.now(UTC))` 허용
            for node in ast.walk(method):
                if isinstance(node, ast.Call) and _is_wall_clock_call(node):
                    out.append(
                        f"{rel_path}:{node.lineno}  {cls.name}.{method.name}  "
                        "→ 주입 clock 클래스에서 wall clock 직접 호출"
                    )
    return out


def _scan(root: Path) -> list[str]:
    violations: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(_REPO_ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        violations.extend(_class_violations(tree, rel))
    return violations


def test_injected_clock_classes_do_not_call_wall_clock():
    """주입 clock 클래스는 __init__ 밖에서 wall clock 을 직접 호출하지 않는다."""
    violations = _scan(_SRC)
    assert not violations, (
        "주입 clock 클래스의 wall-clock 혼용 (self._now()/self._clock() 을 사용하라):\n  "
        + "\n  ".join(violations)
    )


def test_sensor_detects_mixing_and_allows_init_fallback():
    """센서 자체 검증: 혼용은 잡고, __init__ fallback 관용구·비주입 클래스는 허용한다."""
    flagged = ast.parse(
        "class Svc:\n"
        "    def __init__(self, clock=None):\n"
        "        self._clock = clock or (lambda: datetime.now(UTC))\n"
        "    def act(self):\n"
        "        return datetime.now(UTC)\n"
    )
    violations = _class_violations(flagged, "synthetic.py")
    assert len(violations) == 1
    assert "Svc.act" in violations[0]

    clean = ast.parse(
        "class Svc:\n"
        "    def __init__(self, clock=None):\n"
        "        self._clock = clock or (lambda: datetime.now(UTC))\n"
        "    def act(self):\n"
        "        return self._clock()\n"
        "class NoInjection:\n"
        "    def act(self):\n"
        "        return datetime.now(UTC)\n"
    )
    assert _class_violations(clean, "synthetic.py") == []


# ---------------------------------------------------------------------------
# 탐지 대상이 0으로 줄어도 조용히 통과하는 문제 (2026-09-05, SENSOR-8)
# ---------------------------------------------------------------------------

#: 🔒 실측 2026-09-05: `src/` 안의 주입 clock 클래스 23개(파일 22개).
#:    하한이지 등식이 아니다. 늘어나는 것은 환영하고 사라지는 것만 막는다.
_BASELINE_INJECTED_CLOCK_CLASSES = 23


def _injected_clock_classes(root: Path) -> list[str]:
    """`src/` 안에서 `__init__` 이 clock 을 주입받는 클래스.

    🔒 판정을 함수로 뽑아 위 규칙과 **같은 함수**(`_has_injected_clock`)를 부르게 한다.
       여기서 따로 세면 규칙이 아무것도 못 봐도 이 대조는 자기 계산으로 통과한다.
    """
    found: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for cls in ast.walk(tree):
            if not isinstance(cls, ast.ClassDef):
                continue
            init = next(
                (
                    node
                    for node in cls.body
                    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
                    and node.name == "__init__"
                ),
                None,
            )
            if init is not None and _has_injected_clock(init):
                found.append(f"{path.relative_to(_REPO_ROOT).as_posix()}::{cls.name}")
    return found


def test_the_scan_still_has_something_to_look_at():
    """🚨 **정본 RED**: 탐지 대상이 사라지면 위 규칙은 위반 0 이 아니라 **아무것도 안 본다**.

    🔴 실측 2026-09-05(SENSOR-8). 위 `test_injected_clock_classes_do_not_call_wall_clock`
       은 `_scan(_SRC)` 가 빈 목록이면 그대로 통과한다. 그리고 옆에 있는 합성 대조는
       자기가 만든 AST 를 보므로 **그 상태에서도 초록**이다. 즉 둘 다 초록인데 실제로는
       아무것도 검사되지 않는 상태가 존재할 수 있었다.

    대상이 사라지는 경로는 실재한다. `_CLOCK_ATTRS`(`_clock`·`_now`) 밖의 이름으로 리팩터
    하거나 주입을 인자 전달로 바꾸면 이 센서의 시야에서 통째로 빠진다.
    """
    classes = _injected_clock_classes(_SRC)
    assert len(classes) >= _BASELINE_INJECTED_CLOCK_CLASSES, (
        f"주입 clock 클래스가 {len(classes)}개로 줄었다(기준 {_BASELINE_INJECTED_CLOCK_CLASSES}). "
        "clock 주입이 실제로 줄었다면 이 상수를 함께 줄여라. 그게 아니라면 "
        f"`_CLOCK_ATTRS`({sorted(_CLOCK_ATTRS)}) 밖의 이름으로 리팩터돼 센서 시야에서 "
        "빠진 것이므로, 규칙이 보는 이름을 넓혀라."
    )


def test_the_population_counter_calls_the_same_predicate_as_the_rule():
    """🔒 음성 대조. 위 대조가 규칙과 **다른 판정**을 쓰면 둘의 합의는 옳음이 아니다.

    `_has_injected_clock` 을 죽이면 규칙도 이 대조도 함께 빨개져야 한다. 한쪽만 빨개지면
    두 코드가 갈라진 것이다.
    """
    injected = ast.parse(
        "class Svc:\n    def __init__(self, clock=None):\n        self._clock = clock\n"
    )
    plain = ast.parse("class Svc:\n    def __init__(self, x):\n        self._x = x\n")
    init_of = lambda tree: tree.body[0].body[0]  # noqa: E731 - 두 줄짜리 지역 도우미다

    assert _has_injected_clock(init_of(injected)), "주입을 못 알아본다"
    assert not _has_injected_clock(init_of(plain)), "주입이 아닌 것을 주입으로 본다"
