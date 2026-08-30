"""점검 세션 서비스의 능력이 **문 없이 남아 있지 않은가** (PLAN_54 C5 Phase 1).

## 🔴 무엇이 있었나 (실측 2026-08-23)

`PostgresOperationSessionService` 는 세션 수명주기를 전부 갖고 있었다 —
`schedule_session`·`open_session`·`close_session`. 그런데 라우터는 **읽기와 항목 조작만**
노출했다. 그래서:

  · `schedule_session` 의 production 호출자는 **0건**이었다.
  · 점검 세션을 만드는 문이 없으니 F02 는 제품에서 **시작될 수 없었다.**
  · 그런데도 스위트는 초록이었다 — 통합 테스트가 서비스를 **직접 조립**해 부르기 때문이다.
    이음매(HTTP)만 무검증이었다([[seam-verification-both-sides]]).

증상이 "실패" 가 아니라 "없음" 이라 어떤 테스트도 울리지 않는다. 그래서 **구조를 검사한다.**

🔒 **이 센서는 이 모듈에만 건다.** 레포 전역으로 넓히면 다른 라우터의 정당한 비-HTTP
   메서드가 대량으로 걸려 허용목록이 커지고, 커진 목록은 곧 아무도 안 읽는 목록이 된다
   ([[register-gaps-as-sensors]] — 크기를 맞춰라). 전역 판정은 파일 단위 grep 으로는
   애초에 옳게 낼 수 없다(다른 파일의 호출자를 못 본다).
"""

from __future__ import annotations

import ast
from pathlib import Path

_MODULE = (
    Path(__file__).resolve().parents[2] / "src" / "infrastructure" / "api" / "operation_sessions.py"
)

#: 의도적으로 HTTP 로 열지 않는 메서드. **비어 있다.**
#: 여기에 이름을 넣는 것은 *"이 능력은 제품에서 쓸 수 없다"* 는 선언이므로, 넣을 때는
#: 무엇이 대신 그것을 부르는지(스케줄러·워커·다른 라우터)를 함께 적는다.
_DELIBERATELY_UNEXPOSED: frozenset[str] = frozenset()


def _tree() -> ast.Module:
    return ast.parse(_MODULE.read_text(encoding="utf-8"))


def _service_methods(tree: ast.Module) -> set[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "PostgresOperationSessionService":
            return {
                child.name
                for child in node.body
                if isinstance(child, ast.FunctionDef) and not child.name.startswith("_")
            }
    raise AssertionError("PostgresOperationSessionService 를 찾지 못했다 — 센서가 대상을 잃었다")


def _methods_called_by_routes(tree: ast.Module) -> set[str]:
    """`configured().<name>(...)` — 라우트 핸들러가 실제로 부르는 것.

    🔒 라우트 **핸들러 이름**이 아니라 호출 대상을 센다. 이름으로 맞추면 핸들러와 메서드가
       우연히 같은 이름인 것에 기대게 되고, 이름을 바꾸는 순간 조용히 빗나간다.
    """

    called: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        inner = node.func.value
        if (
            isinstance(inner, ast.Call)
            and isinstance(inner.func, ast.Name)
            and inner.func.id == "configured"
        ):
            called.add(node.func.attr)
    return called


def test_every_session_capability_has_a_door() -> None:
    tree = _tree()
    methods = _service_methods(tree)
    routed = _methods_called_by_routes(tree)

    # 🔒 공허하지 않다 — 열거가 0건이면 아래 차집합은 무엇이든 통과한다.
    assert len(methods) >= 8, f"서비스 메서드 열거가 {sorted(methods)} 로 줄었다"
    assert len(routed) >= 8, f"라우트가 부르는 메서드 열거가 {sorted(routed)} 로 줄었다"

    unexposed = methods - routed - _DELIBERATELY_UNEXPOSED
    assert unexposed == set(), (
        f"서비스에는 있는데 문이 없는 능력: {sorted(unexposed)}. 제품에서 쓸 수 없다는 뜻이고, "
        f"통합 테스트가 서비스를 직접 부르면 그 사실이 초록 뒤에 숨는다. 라우트를 열거나 "
        f"`_DELIBERATELY_UNEXPOSED` 에 이유와 함께 등재해라."
    )


def test_the_three_lifecycle_doors_exist_by_name() -> None:
    """🔒 위 검사가 **무엇을 지키는지** 못박는다.

    차집합 검사는 서비스 메서드가 사라져도 통과한다(양쪽에서 함께 빠지므로). 수명주기 셋은
    F02 가 존재하기 위한 최소 집합이라 이름으로 직접 고정한다.
    """

    routed = _methods_called_by_routes(_tree())

    assert {"schedule_session", "open_session", "close_session"} <= routed, (
        f"세션 수명주기 문이 사라졌다: {sorted(routed)}"
    )


def test_nothing_is_quietly_parked_outside_http() -> None:
    """⬜ **등재된 공백** — 허용목록이 비어 있음을 단언한다.

    비어 있는 동안은 *"이 서비스의 모든 능력이 제품에서 도달 가능하다"* 가 참이다.
    누군가 이름을 넣으면 이 검사가 빨개져서 **그 선언을 의식적으로** 하게 만든다.
    """

    assert _DELIBERATELY_UNEXPOSED == frozenset(), (
        f"HTTP 밖에 세워 둔 능력이 생겼다: {sorted(_DELIBERATELY_UNEXPOSED)}. 무엇이 대신 "
        f"부르는지(스케줄러·워커·다른 라우터)를 주석에 적었는지 확인해라."
    )
