"""컴포넌트 렌더 테스트가 **실제로 수집되는지** 고정한다 (PLAN_54 x4).

🔴 **왜 필요한가** (2026-08-21). `web/vitest.config.ts` 는 오랫동안
   `include: ['**/*.test.ts']` 하나였다. `.tsx` 가 없으므로 컴포넌트 테스트는 파일을
   만들어도 **수집되지 않는다** — 그리고 수집되지 않은 테스트는 실패하지 않는다.
   `web/components` 39개의 유닛 검증이 0건이었던 이유가 그것이다.

🔒 **이 실패 모양은 스위트가 스스로 못 알린다.** 누군가 include 를 되돌리거나 프로젝트
   갈래를 지우면 6개 테스트가 조용히 사라지고 `pnpm test:unit` 은 그대로 초록이다.
   유일한 흔적은 개수 줄(`684 passed` → `678 passed`)인데, 그걸 매번 세는 사람은 없다.
   이 레포는 *"리팩터가 센서를 실명시킨다"* 와 *"내가 지운 테스트는 나를 부르지 않는다"* 를
   이미 두 번 겪었다.

⚠️ 여기서 검사하는 것은 **배선**이지 내용이 아니다. 렌더 결과의 옳고 그름은
   `web/components/*.test.tsx` 가 본다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_VITEST_CONFIG = _ROOT / "web" / "vitest.config.ts"
_WEB_PACKAGE_JSON = _ROOT / "web" / "package.json"
_COMPONENTS = _ROOT / "web" / "components"
_DOM_SETUP = _ROOT / "web" / "test" / "setup-dom.ts"

# 🔒 몫별 하한. 합계(`.test.ts` + `.test.tsx`)로 세면 lib 테스트가 늘어난 것이
#    컴포넌트 테스트가 사라진 것을 가려 준다.
#
# 🔴 2026-08-24 정정: 이 값이 **1** 이었다 — M1 Exit ④(PLAN_54 §2)가 요구하는 "6장 이상"과
#    다른 숫자였고, 실제로는 20장이 있어 하한이 19장을 지워도 침묵했다. 6으로 올린다.
#    실측치(20)로 맞추지 않는다 — 그러면 화면 하나 늘 때마다 이 파일이 머지 소음이 된다.
_MIN_COMPONENT_TEST_FILES = 6


def test_vitest_collects_tsx_tests() -> None:
    source = _VITEST_CONFIG.read_text(encoding="utf-8")
    assert "'**/*.test.tsx'" in source, (
        "`web/vitest.config.ts` 가 `.test.tsx` 를 수집하지 않는다. 컴포넌트 테스트는 "
        "파일이 있어도 실행되지 않고, 실행되지 않은 테스트는 실패하지 않는다."
    )
    assert "jsdom" in source, "컴포넌트 갈래에 DOM 환경이 없다 — 렌더가 즉시 죽는다"
    # 🔒 lib 갈래를 함께 jsdom 으로 옮기면 `typeof window` 분기가 프로덕션과 반대로
    #    떨어져 테스트가 실물보다 관대해진다.
    assert re.search(r"name:\s*'lib'[\s\S]{0,200}environment:\s*'node'", source), (
        "lib 갈래가 더 이상 `node` 환경이 아니다 — BFF·서버 어댑터가 브라우저 전역을 "
        "보게 되어 실물과 다른 분기를 탄다."
    )


def test_dom_setup_cleans_up_between_tests() -> None:
    """치우지 않으면 앞 테스트의 DOM 이 남아 조회가 엉뚱한 노드를 집거나 조용히 통과한다."""
    assert _DOM_SETUP.exists(), f"{_DOM_SETUP} 가 없다 — setupFiles 가 가리키는 파일이다"
    source = _DOM_SETUP.read_text(encoding="utf-8")
    assert "cleanup" in source and "afterEach" in source


def test_component_tests_actually_exist() -> None:
    """🔒 배선만 있고 파일이 0개면 위 검사는 전부 공허하게 통과한다."""
    found = sorted(path.name for path in _COMPONENTS.glob("*.test.tsx"))
    assert len(found) >= _MIN_COMPONENT_TEST_FILES, (
        f"`web/components` 에 렌더 테스트가 {len(found)}개다. 하한은 "
        f"{_MIN_COMPONENT_TEST_FILES}개 — 화면을 새로 만들면 이 숫자를 함께 올린다."
    )


def test_render_dependencies_are_declared() -> None:
    """설치본에만 있고 선언이 없으면 다른 기계·CI 에서 수집 자체가 죽는다."""
    manifest = json.loads(_WEB_PACKAGE_JSON.read_text(encoding="utf-8"))
    dev = manifest.get("devDependencies", {})
    for package in ("@testing-library/react", "jsdom"):
        assert package in dev, f"`{package}` 가 web/package.json 에 선언돼 있지 않다"
