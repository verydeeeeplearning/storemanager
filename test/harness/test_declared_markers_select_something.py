"""선언된 pytest 마커가 **고르는 것이 있는가** (2026-09-05, TST-5).

## 🔴 무엇이 문제였나

`pyproject.toml` 이 마커 10종을 선언하는데 실측 2026-09-05 기준 `llm_judge` 는 **0회** 쓰인다.
그런데 그 사실이 어디에도 적혀 있지 않다. 즉 `pytest -m llm_judge` 는 *"판정 대상이 전부
통과했다"* 가 아니라 **"판정 대상이 없었다"** 인데, 둘의 출력은 초록으로 같다.

이 형태가 위험한 이유는 마커가 게이트 이름으로 쓰이기 때문이다. CI 나 문서가
*"`llm_judge` 게이트가 초록이다"* 라고 말하면 읽는 사람은 판정이 돌았다고 이해한다.
실제로는 아무 판정도 돌지 않았다.

## 🔒 이 센서가 보는 것

선언된 마커마다 그 마커를 다는 테스트가 하나라도 있는지 본다. 없으면 **등재**를 요구한다.
등재에는 왜 지금 비어 있는지를 적는다.

⚠️ 개수를 못박지 않는다. 마커별 하한을 두면 테스트를 옮길 때마다 빨개지고, 사람들이
   그 실패를 숫자로 넘기는 손짓을 익힌다. 여기서 묻는 것은 *"몇 개인가"* 가 아니라
   **"하나라도 있는가"** 다.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_PYPROJECT = _ROOT / "pyproject.toml"
_TEST = _ROOT / "test"
_SELF = Path(__file__).name

_EMPTY_MARKERS_UNRESOLVED = {
    "llm_judge": (
        "실측 2026-09-05: 표기 0회. `pyproject.toml` 은 'LLM-as-Judge go/no-go+사유 "
        "(preview/prod, PLAN_33 P1)' 라고 적는다. 즉 계획된 게이트이고 대상이 아직 없다. "
        "`cheap_grader`(5회)·`capability`(5회)·`regression`(1회)는 대상이 생겼는데 이것만 "
        "비어 있다. PLAN_33 P1 이 판정 대상을 만들 때 이 등재를 지운다."
    ),
}
"""선언은 됐는데 고르는 테스트가 **없는** 마커.

🔒 면제가 아니라 **미해소 선언**이다. 여기 넣으려면 왜 지금 비어 있는지 적어야 한다.
   비어 있는 마커로 게이트를 부르면, 그 게이트의 초록은 *"통과"* 가 아니라 *"대상 없음"* 인데
   출력이 같아서 구별되지 않는다.

⚠️ 이 목록을 비우는 것이 목표다. 늘면 마커가 게이트 이름으로서 신뢰를 잃는다.
"""


def _declared_markers() -> list[str]:
    """`pyproject.toml` 이 선언한 마커 이름. `name(args): 설명` 에서 이름만 뽑는다."""
    config = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))
    declared = config["tool"]["pytest"]["ini_options"]["markers"]
    return [line.split("(", 1)[0].split(":", 1)[0].strip() for line in declared]


def _marker_uses(marker: str) -> int:
    """`test/` 에서 이 마커를 다는 표기 수.

    🔒 판정을 함수로 뽑아 둔다. 아래 규칙과 대조가 **같은 함수**를 부르게 하기 위해서다.
       규칙 안에 정규식을 인라인으로 두면 대조는 자기가 적은 리터럴만 시험하게 되고,
       정본이 무력화돼도 초록이다.

    ⚠️ 이 파일 자신은 제외한다. 위 등재가 마커 이름을 그대로 적고 있어서, 빼지 않으면
       **등재하는 행위 자체가** 그 마커를 "쓰이는 것" 으로 만든다.
    """
    pattern = re.compile(rf"pytest\.mark\.{re.escape(marker)}\b")
    total = 0
    for path in sorted(_TEST.rglob("test_*.py")):
        if "__pycache__" in path.parts or path.name == _SELF:
            continue
        total += len(pattern.findall(path.read_text(encoding="utf-8")))
    return total


def test_the_marker_declaration_is_actually_read() -> None:
    """🔒 양성 대조. 선언을 못 읽으면 아래 규칙이 공허하게 통과한다."""
    markers = _declared_markers()
    assert len(markers) >= 8, f"마커 선언을 {len(markers)}개만 읽었다. 파서가 깨졌다"
    for expected in ("security", "readiness", "llm_judge"):
        assert expected in markers, f"{expected} 를 선언에서 못 찾는다: {markers}"


def test_the_use_counter_is_not_blind() -> None:
    """🔒 음성·양성 대조. **정본이 부르는 함수를 그대로 부른다.**

    세는 함수가 늘 0 을 주면 아래 규칙이 모든 마커를 비었다고 부르고, 늘 양수를 주면
    아무것도 잡지 못한다. 양쪽을 다 확인한다.
    """
    assert _marker_uses("security") >= 100, (
        f"`security` 를 {_marker_uses('security')}회로 센다. 실측은 200회를 넘는다"
    )
    assert _marker_uses("integration") >= 50, "`integration` 을 거의 못 센다"
    assert _marker_uses("zz_not_a_marker_anywhere") == 0, "없는 마커에 히트를 준다"


def test_every_declared_marker_selects_at_least_one_test() -> None:
    """🚨 **정본 RED**: 고르는 것이 없는 마커를 새로 선언하지 않는다.

    🔴 실측 2026-09-05(TST-5). 마커 10종 중 `llm_judge` 가 0회였다. `pytest -m llm_judge`
       는 초록인데 그 초록은 *"통과"* 가 아니라 *"대상 없음"* 이다. 마커는 게이트 이름으로
       쓰이므로, 그 구별이 사라지면 읽는 사람은 돌지 않은 판정을 돈 것으로 이해한다.
    """
    empty = sorted(
        marker
        for marker in _declared_markers()
        if _marker_uses(marker) == 0 and marker not in _EMPTY_MARKERS_UNRESOLVED
    )
    assert not empty, (
        f"선언은 됐는데 고르는 테스트가 없는 마커: {empty}. 대상을 만들거나 선언에서 "
        "빼라. 지금 둘 다 못 하면 왜 비어 있는지와 함께 "
        "`_EMPTY_MARKERS_UNRESOLVED` 에 등재하라."
    )


def test_the_empty_marker_register_does_not_outlive_the_problem() -> None:
    """🔒 대상이 생겼는데 등재가 남으면, 다음에 같은 마커가 다시 비어도 조용하다."""
    stale = sorted(marker for marker in _EMPTY_MARKERS_UNRESOLVED if _marker_uses(marker) > 0)
    assert not stale, (
        f"등재된 빈 마커에 이제 대상이 있다: {stale}. "
        "`_EMPTY_MARKERS_UNRESOLVED` 에서 지워라. 그것이 진척의 기록이다."
    )


def test_the_register_only_names_markers_that_are_declared() -> None:
    """🔒 선언에서 사라진 마커가 등재에 남으면, 그 등재는 아무것도 말하지 않는다."""
    unknown = sorted(set(_EMPTY_MARKERS_UNRESOLVED) - set(_declared_markers()))
    assert not unknown, (
        f"`pyproject.toml` 이 선언하지 않는 마커가 등재돼 있다: {unknown}. "
        "선언에서 뺐다면 등재도 함께 지워라."
    )
