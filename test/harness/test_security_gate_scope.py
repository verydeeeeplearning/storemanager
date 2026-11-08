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


#: 2026-09-05 **실측**(이 파일의 `_contributors()` 를 직접 돌려서 얻었다).
#:
#: 🔒 하한이지 등식이 아니다 - 늘어나는 것은 환영, 사라지는 것만 막는다.
#:
#: 🔴 **2026-09-05 재동결(TST-7).** 직전 값은 2026-08-29 의 144/534 였는데 그 사이 실측이
#:    155/612 로 올라 기준선이 **78건 뒤처져** 있었다. 하한이 실측보다 78 낮으면 그만큼의
#:    감소를 감지하지 못한다. 즉 보안 테스트 78건이 통째로 사라져도 이 센서는 초록이다.
#:    아래 `test_the_baseline_has_not_drifted_far_behind_reality` 가 그 표류를 막는다.
# 2026-10-04: `_contributors()` 재실측 171파일/682함수. 새 private intake 보안
# 회귀가 10% 표류 한계를 넘겨 하한을 올렸다. 매개변수 확장 case 수와 다르다.
# 측정 전체 목록: docs/release/plan68/evidence/manager-security-scope-refreeze.json
# 2026-10-05 통합 M3: exact scanner 3함수 AST로 재실측 201파일/769함수.
# pytest import/collect/실행 없이 측정했으며 10% 허용폭과 감소 감지는 그대로다.
# 전체 목록: task-4/evidence/integrated-metadata-sensor-repair/security-scope-measurement.json
# 2026-10-06: exact owning AST scanner measured 214files/846functions.
# Measurement under docs/release/plan68/evidence/contact-runtime-stage-20261006:
# metadata-repair/security-scope-measurement.json
# 2026-10-08 PLAN_70 Phase 2: `_contributors()` 재실측 228파일/956함수.
# Phase 1 시작(79001c46)의 실측은 233파일/978함수였다. 그 사이 대상 코드와 함께 지운
# 보안 표시 시험(사용자 결정 P2-Q1, 이름은 각 삭제 커밋 본문에 있다)과 새로 더한
# 보안 시험(C7a `RunContextResolver` 경로의 불변식 등)을 반영한 값이다.
# 2026-10-08 PLAN_70 Phase 3 D-14: 시험 전용 사본 함수만 검사하던 보안 표시 시험 5파일 7함수
# (`test_connector_credentials`, `test_consent_and_purpose`, `test_isolation_surfaces`,
# `test_pii_policy`, `test_trust_boundary` 전체와 `test_jwt_rls` 의 1함수)를 사용자 결정 P2-Q1
# 절차대로 지웠다. 지운 직후 HEAD 실측은 225파일/963함수다(지우기 전 230/970). 파일 하한은 지운
# 5개만큼 낮췄고(228 -> 223), 함수 하한은 실측 963이 956 이상이라 바꾸지 않았다.
# 2026-10-08 PLAN_70 Phase 4 4.12: `_contributors()` 재실측 237파일/1066함수. 직전 HEAD 실측은
# 1038함수였고, 하위 에이전트 상속·봉인 시험 28함수(`test_subagent_inheritance.py` 신설 24함수,
# `test_subagent_authority.py` +4함수)를 더해 10% 표류 한계를 넘겼다. 지운 시험은 없다.
# 2026-10-10 PLAN_71 P71-C03: `_contributors()` 재실측 274파일/1187함수. 직전 후보(W 복사본)의
# 실측은 1168함수로 이미 허용폭 10% 직전(9.6%)이었고, LangSmith 전송 보안 시험 19함수
# (`security/test_langsmith_egress.py` 신설)를 더해 한계를 넘겼다. 지운 시험은 없다.
# 2026-10-10 PLAN_70 Phase 8.4 묶음 C(P71-C09): 옛 매니저 단계(해석, 계획, 게시, 재확인, 재판단,
# 반복 회차, 원천 사건)와 옛 직원 문의 준비 경로의 보안 표시 시험을 그 코드와 함께 지웠다.
# 지운 뒤 `_contributors()` 실측은 250파일/1057함수다(지우기 전 274/1187). 지운 시험 목록과
# 이유는 흐름 p8c 보고서의 삭제 시험 표에 있다. 하한은 실측으로 낮췄다.
# 2026-10-11 PLAN_70 Phase 8.3 묶음 D(p8d, migration 0275~0279): 옛 재확인 소유자 조회 SQL 함수를
# 지우면서 그 함수만 시험하던 보안 표시 시험 1함수를 지웠다
# (`test_manager_wakeup_claims_pg.py`의 owner lookup 시험). 그 파일에는 보안 표시 시험이 이것
# 하나였으므로 파일 수도 하나 줄었다. 지운 뒤 실측은 249파일/1060함수다.
# 병렬 흐름이 같은 두 상수를 각자 바꾸므로 통합 때 한 번 더 재실측해 한 값으로 맞춘다.
# 2026-10-15 PLAN71 R1: 도구 거부 사유 코드 보안 시험 29함수
# (`security/test_tool_deny_reason_code.py` 신설)와 다른 흐름의 추가분으로 실측이
# 266파일/1174함수가 되어 허용폭(10%)을 넘었다.
# 줄어든 시험은 없다. 두 상수를 실측으로 다시 얼렸다.
_BASELINE_FILE_COUNT: Final = 280
_BASELINE_TEST_COUNT: Final = 1295

#: 기준선이 실측보다 이 비율 이상 뒤처지면 다시 얼리라고 요구한다.
#: 🔒 등식을 요구하지 않는 이유는 위 `test_no_file_silently_stops_contributing...` 의
#:    머리말과 같다. 더할 때마다 빨개지면 사람들이 숫자만 고쳐 넘기는 손짓을 익히고,
#:    그 손짓은 진짜 감소도 똑같이 지나친다. 그래서 여유를 두고 드물게 발화시킨다.
#:
#: 🔴 **값을 실측으로 정했다.** 처음에 25% 로 뒀는데, 이번에 잡은 실제 표류가
#:    78/534 = **14.6%** 라서 그 값이면 정작 이 결함을 못 잡는다. 상한을 정할 때는
#:    "넉넉해 보이는 수" 가 아니라 **잡아야 하는 실측**보다 낮은지 확인해야 한다.
#:    10% 는 보안 테스트 약 61건마다 재동결을 요구한다.
_MAX_BASELINE_DRIFT: Final = 0.10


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


def _baseline_drift() -> float:
    """실측이 기준선보다 얼마나 앞서 있는가. 판정을 함수로 뽑아 대조가 같은 것을 부르게 한다."""
    tests = sum(_contributors().values())
    return (tests - _BASELINE_TEST_COUNT) / _BASELINE_TEST_COUNT


def test_the_baseline_has_not_drifted_far_behind_reality() -> None:
    """🚨 **정본 RED**: 하한이 실측보다 크게 뒤처지면 그만큼의 감소를 못 본다.

    🔴 실측 2026-09-05(TST-7). 기준선 534 대 실측 612 로 **78건** 뒤처져 있었다. 이 상태의
       센서는 *"줄어드는 것을 막는다"* 고 적혀 있으면서 실제로는 78건이 사라질 때까지
       초록이다. 하한 규칙은 스스로 낡고, 낡은 만큼 조용히 약해진다.

    빨개지면 할 일은 하나다. `_contributors()` 를 돌려 나온 값으로 위 두 상수를 다시 얼린다.
    """
    drift = _baseline_drift()
    assert drift <= _MAX_BASELINE_DRIFT, (
        f"기준선이 실측보다 {drift:.0%} 뒤처졌다(허용 {_MAX_BASELINE_DRIFT:.0%}). "
        f"실측 {sum(_contributors().values())}건 대 기준 {_BASELINE_TEST_COUNT}건. "
        "이 파일의 `_contributors()` 를 돌려 나온 값으로 두 상수를 다시 얼려라."
    )


def test_the_drift_reader_is_not_blind() -> None:
    """🔒 양성·음성 대조. **정본이 부르는 함수를 그대로 부른다.**

    표류 계산이 늘 0 이나 음수를 돌려주면 위 규칙은 어떤 표류도 잡지 못한다.
    """
    drift = _baseline_drift()
    assert drift >= 0.0, (
        f"실측이 기준선보다 적다({drift:.0%}). 그건 감소이고 위쪽 하한 규칙이 먼저 잡아야 한다."
    )
    assert _MAX_BASELINE_DRIFT > 0.0, "허용 표류가 0 이면 테스트를 더할 때마다 빨개진다"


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
