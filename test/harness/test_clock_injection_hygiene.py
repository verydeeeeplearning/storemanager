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
