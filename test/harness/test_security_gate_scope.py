"""`pytest -m security` 의 **범위**를 고정한다 (진단 A14, 2026-08-29).

## 진단이 지적한 것

> A14 `pytest -m security` 마커 커버리지 공백 — **무엇이 보안 게이트인지 범위 불명**

## 🔴 먼저 두 가지를 재고, 하나는 하지 않기로 했다

**① 조용한 skip 은 없다.** `test/security/` 82파일이 **전부** 마커를 달고 있다(실측).
즉 `pytest -m security` 가 그 디렉터리를 통째로 건너뛰는 일은 지금 없다. 본문에 직접
`pytest.skip(` 을 넣는 우회는 `test_security_skip_guard.py` 가 따로 막는다.

**② 범위는 마커 하나로 정의할 수 없다.** *"보안 불변식을 단언하는데 마커가 없는 테스트"*
를 이름 휴리스틱으로 세어 봤더니 373건이 나왔고, 그중 상당수가 오탐이었다 —
신호 `rls` 가 **u`rls`** 에 걸렸다([[grep-shaped-conclusions]], 같은 세션에서 두 번째).
🔒 그리고 오탐을 걷어내도 *"이것이 출시 보안 게이트인가"* 는 **제품·보안 판단**이지
스캐너가 정할 일이 아니다. 그래서 **마킹을 대신하지 않는다.**

## 🥇 대신 무엇을 지키나 — 줄어드는 것을 막는다

범위를 정의하는 것과 **범위가 조용히 줄어드는 것을 막는 것**은 다른 일이고, 뒤쪽은
지금 할 수 있다. 실제 위험은 이 모양이다:

- 보안 테스트가 삭제되거나 마커를 잃는다 → `-m security` 가 **더 적게** 돌고
- 그래도 **초록**이다. 사라진 테스트는 실패하지 않는다.

그래서 *"지금 기여하는 파일"* 목록을 고정한다. 파일이 기여를 **멈추면** 빨개진다.
⚠️ 개수를 고정하지 않는다 — 그러면 테스트를 더할 때마다 무관하게 빨개진다.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

_ROOT: Final = Path(__file__).resolve().parents[1]


def _pytest_marks(node: ast.AST) -> set[str]:
    """`pytest.mark.X` 이름들 — 데코레이터와 `pytestmark` 양쪽에서."""
    found: set[str] = set()
    for item in ast.walk(node):
        if (
            isinstance(item, ast.Attribute)
            and isinstance(item.value, ast.Attribute)
            and item.value.attr == "mark"
            and getattr(item.value.value, "id", "") == "pytest"
        ):
            found.add(item.attr)
    return found


def _security_test_count(path: Path) -> int:
    """이 파일이 `-m security` 에 **실제로 내놓는** 테스트 수."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    module_level = any(
        isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "pytestmark" for target in node.targets
        )
        and "security" in _pytest_marks(node.value)
        for node in tree.body
    )
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        if not node.name.startswith("test_"):
            continue
        if module_level or any("security" in _pytest_marks(dec) for dec in node.decorator_list):
            count += 1
    return count


def _contributors() -> dict[str, int]:
    """보안 게이트에 기여하는 파일 → 테스트 수."""
    result: dict[str, int] = {}
    for path in sorted(_ROOT.rglob("test_*.py")):
        if "__pycache__" in path.parts:
            continue
        count = _security_test_count(path)
        if count:
            result[path.relative_to(_ROOT).as_posix()] = count
    return result


#: 2026-08-29 **실측**(이 파일의 `_contributors()` 를 직접 돌려서 얻었다).
#:
#: 🔒 하한이지 등식이 아니다 — 늘어나는 것은 환영, 사라지는 것만 막는다.
_BASELINE_FILE_COUNT: Final = 144
_BASELINE_TEST_COUNT: Final = 534


def test_the_security_directory_is_fully_reachable_by_the_marker() -> None:
    """🚨 `test/security/` 에 마커 없는 파일이 있으면 그 파일은 **게이트 밖**이다.

    🔴 그 상태는 조용하다 — 파일은 있고, 상시 `pytest` 에서는 돌고, 출시 게이트
    (`pytest -m security`)에서만 빠진다. 실패가 아니라 **부재**라 아무도 못 본다.
    """
    unmarked = [
        path.name
        for path in sorted((_ROOT / "security").glob("test_*.py"))
        if _security_test_count(path) == 0
    ]
    assert unmarked == [], (
        f"`test/security/` 인데 `-m security` 로 안 잡히는 파일: {unmarked}\n"
        "모듈 상단에 `pytestmark = pytest.mark.security` 를 두거나, 보안 테스트가 아니라면 "
        "다른 디렉터리로 옮겨라 — 디렉터리와 마커가 어긋나면 다음 사람이 둘 다 못 믿는다."
    )


def test_no_file_silently_stops_contributing_to_the_security_gate() -> None:
    """🥇 **줄어드는 것을 막는다.** 사라진 테스트는 실패하지 않는다.

    🔴 빨개지는 경우와 할 일:

    | 무슨 일 | 해야 할 일 |
    |---|---|
    | 파일이 사라짐 | 의도된 삭제면 아래 상수를 함께 줄인다 |
    | 마커를 잃음 | 되돌리거나, 보안 게이트가 아닌 이유를 적고 상수를 줄인다 |

    ⚠️ **개수를 못박지 않는다** — 정확히 같기를 요구하면 보안 테스트를 **더할 때마다**
    빨개져서, 사람들이 그 실패를 반사적으로 숫자만 고쳐 넘기게 된다. 그러면 진짜
    감소도 같은 손짓으로 지나간다.
    """
    contributors = _contributors()
    files = len(contributors)
    tests = sum(contributors.values())

    assert files >= _BASELINE_FILE_COUNT, (
        f"보안 게이트에 기여하는 파일이 {files}개로 줄었다(기준 {_BASELINE_FILE_COUNT}). "
        "테스트가 사라지거나 마커를 잃으면 `-m security` 는 **더 적게 돌면서 초록**이다."
    )
    assert tests >= _BASELINE_TEST_COUNT, (
        f"보안 게이트 테스트가 {tests}개로 줄었다(기준 {_BASELINE_TEST_COUNT})."
    )


def test_the_scanner_actually_sees_a_known_security_test() -> None:
    """🔒 양성 대조 — 파서가 빗나가면 위 두 검사가 **저절로** 통과한다.

    ⚠️ 데코레이터형과 모듈형 **둘 다** 확인한다. 하나만 보면 다른 쪽 파싱이 깨져도
    조용하다 — 이 레포의 보안 테스트는 두 형태를 섞어 쓴다.
    """
    module_form = _ROOT / "security" / "test_no_secret_files_tracked.py"
    assert module_form.exists(), "대조군 파일이 사라졌다 — 이 테스트의 전제를 다시 세워라"
    assert _security_test_count(module_form) > 0, "모듈형 `pytestmark` 를 못 읽는다"

    decorator_form = _ROOT / "integration" / "test_review_webhook_pg.py"
    assert decorator_form.exists()
    assert _security_test_count(decorator_form) == 2, (
        "데코레이터형 `@pytest.mark.security` 를 못 읽는다"
    )
