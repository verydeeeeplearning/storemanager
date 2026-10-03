"""점검 기준에는 **제품 writer 가 없다** — 그 공백을 등재한다 (PLAN_58 Phase 5).

## 무엇이 사실인가

`ObservationProjector` 가 받는 네 가지 사실 중 셋(`StoreFact`·`ManualCheckFact`·
`NoticeFact`)은 제품 표에서 읽는다(`observation_source`). **`CriterionFact` 만 아니다** —
점검 기준을 담는 표도, 그것을 만드는 설정 화면도 아직 없다.

그래서 지금 기준의 정본은 시연 시드(`DEMO_CRITERIA`)다.

## 🔒 왜 이것이 결함이 아니라 **등재된 공백**인가

비즈 문서가 기준을 *"개발 없이 값만 넣으면 되는 것"* — 파일럿 준비 기간의 **설정
항목** — 으로 분류해 뒀다(`01_미팅운영_브리핑` §설정, `04_파일럿_협의_워크시트`. 두 문서는
2026-09-15 에 삭제했고, 원문은 커밋 `4a171237` 에 있다).
즉 표를 먼저 만드는 것이 아니라 고객사와 항목을 확정한 뒤 넣는 순서다.

⚠️ 문제는 그 순서가 **아무 데도 기록되지 않으면** 조용히 영구가 된다는 것이다. 기준이
없으면 에이전트는 지시문대로 *"기준을 못 찾으면 요청하지 말고 그대로 두십시오"* 를
택하고, 그것은 예외도 빈 목록 배지도 아닌 **정상 갈래**다 — 아무도 말하지 않는다.

## 이 테스트가 빨개지면

설정 화면·표가 생겼다는 뜻이다. 그때 할 일:
  1. `observation_source` 에 `read_criteria_facts` 를 더한다
  2. 시드의 `DEMO_CRITERIA` 를 지우고 그 표에 넣는다
  3. 이 파일을 지운다 — 공백이 닫혔으므로 등재할 것이 없다
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_SRC = _ROOT / "src"
_SEED = _ROOT / "scripts" / "seed" / "seed_franchise_demo.py"

_FACT_TYPES = ("StoreFact", "ManualCheckFact", "NoticeFact", "CriterionFact")


def _construction_sites(root: Path) -> dict[str, set[str]]:
    """`<Fact>(...)` 를 **호출로** 만드는 파일들. 타입 이름 → 상대경로 집합.

    🥇 `grep` 이 아니라 AST 다. 이 레포의 주석 밀도에서 문자열 검색은 설명문에 헛맞는다
       ([[grep-shaped-conclusions]] 다섯 번째) — 이 파일의 머리말만 해도 네 이름을 전부
       언급한다.
    """
    sites: dict[str, set[str]] = {name: set() for name in _FACT_TYPES}
    for path in root.rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):  # pragma: no cover - 방어
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in sites:
                    sites[node.func.id].add(path.relative_to(_ROOT).as_posix())
    return sites


def test_the_other_three_facts_do_have_a_product_reader() -> None:
    """🔒 **양성 대조** — 이 스캔이 실제로 무언가를 찾는지 먼저 확인한다.

    0건이면 아래 단언은 전부 공허하게 통과한다([[register-gaps-as-sensors]]).
    """
    sites = _construction_sites(_SRC)
    for name in ("StoreFact", "ManualCheckFact", "NoticeFact"):
        assert sites[name], (
            f"{name} 을 만드는 곳을 `src/` 에서 하나도 못 찾았다 — 스캐너가 고장났다"
        )
        assert any("observation_source" in path for path in sites[name]), (
            f"{name} 이 제품 표에서 읽히지 않는다: {sorted(sites[name])}"
        )


def test_criteria_still_have_no_product_reader() -> None:
    """⚠️ **의도된 부재.** 채워지면 여기가 빨개지고 머리말의 3단계가 다음 작업이다."""
    sites = _construction_sites(_SRC)
    assert sites["CriterionFact"] == set(), (
        "`src/` 에서 기준을 만드는 곳이 생겼다: "
        f"{sorted(sites['CriterionFact'])}. 공백이 닫혔다면 이 파일을 지우고 "
        "시드의 `DEMO_CRITERIA` 도 함께 걷어라 — 두 정본이 남으면 화면과 에이전트가 "
        "서로 다른 기준으로 판정한다."
    )


def test_the_demo_seed_is_currently_the_only_source_of_criteria() -> None:
    """🔒 정본이 **하나**임을 고정한다.

    둘이 되면 어느 쪽이 사실인지 아무도 모르게 되고, 어긋난 날 증상은 *"에이전트가
    이상한 기준으로 판정한다"* 뿐이라 출처를 되짚을 수 없다.
    """
    seed_criteria = _construction_sites(_SEED.parent)["CriterionFact"]
    assert seed_criteria == {_SEED.relative_to(_ROOT).as_posix()}, (
        f"기준을 만드는 스크립트가 {sorted(seed_criteria)} 다 — 하나여야 한다"
    )
