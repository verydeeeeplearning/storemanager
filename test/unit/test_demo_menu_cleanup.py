"""시연 DB 에 **메뉴를 심는 spec 은 전부 리셋이 걷어야 한다** (PLAN_58 Phase A0).

## 🔴 무엇이 있었나 (2026-08-26 실측)

시연 시드는 12개 매장을 전부 `67.3%` 공헌이익률로 만든다 — 칠곡점 `63.1%` 하나만 낮게
두는 것이 시연의 이야기다(*"제일 걸리는 건 칠곡점 마진"*). 그런데 실 DB 를 재 보니:

    수성점    62.5%   ← 가장 낮다
    칠곡점    63.1%   ← 시나리오가 "제일 걸린다" 고 말하는 매장
    나머지 10곳 67.3%

**순위가 뒤집혀 있었다.** 원인은 `capture/screens.spec.ts` 가 `DEMO-LATTE`(원가 5,200 ·
판매가 4,500 — 팔수록 손해인 메뉴)를 수성점에 심고 **아무도 치우지 않는 것**이었다.
`menu_costs` 26행이 쌓여 있었다(08-25 에 21행, 08-26 에 5행 — 캡처를 돌릴 때마다 는다).

## 🔒 왜 리터럴을 하나 더 넣는 것으로 끝내지 않나

치우는 장치는 **이미 있었다** — `reset_rehearsal_menus()` 가 `REHEARSAL-%` 를 지운다.
2026-08-25 에 같은 병을 릴레이 spec 에서 한 번 고쳤고, 그때 목록이 *"리허설 접두사"* 라는
이름으로 굳었다. 캡처 spec 은 그 이름에 안 맞는 접두사를 썼고, 목록은 **자기가 몇 개를
세야 하는지 몰랐다**([[sync-list-cannot-count-itself]]).

그래서 이 센서는 목록을 검사하지 않고 **생산자에서 역추적한다** — `e2e/` 에서 마진 폼의
`메뉴 코드` 칸을 채우는 곳을 전부 찾아, 그 값이 리셋 접두사에 걸리는지 묻는다.
세 번째 spec 이 생기면 그때 빨개진다.

⚠️ **경계를 넘는 센서다** — 목록은 Python(`scripts/e2e/reset_live_e2e.py`), 생산자는
   TypeScript(`e2e/**/*.spec.ts`). Python 이 양쪽에 닿으므로 여기 둔다
   ([[sensor-cannot-reach-across-the-boundary]]).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from scripts.e2e.reset_live_e2e import SPEC_MENU_PREFIXES

_REPO_ROOT = Path(__file__).resolve().parents[2]
_E2E_ROOT = _REPO_ROOT / "e2e"

#: 🔒 **시연 DB(`storeos_dev`)에 쓰는 스위트만 본다.**
#:
#: `e2e/live/` 는 `storeos_live` 에 쓰고(AGENTS.md §E), 그쪽 리셋은 정반대 결정을
#: **의도적으로** 내려 두었다 — `reset_live_e2e.py:109` 가 *"매출·원가 입력은 지우지
#: 않는다. 수기 입력은 멱등이라 재실행이 같은 결과를 낸다"* 고 적는다. 그 판단의 옳고
#: 그름은 여기서 다투지 않는다(이 센서는 그 DB 를 본 적이 없다).
#:
#: ⚠️ **제외를 이름으로 적는 이유**: 조용히 걸러 내면, 나중에 시연 spec 하나가
#:    `e2e/live/` 로 옮겨졌을 때 검사에서 **소리 없이 빠진다**. 목록에 있으면 그 이동이
#:    최소한 이 줄을 건드리게 된다([[register-gaps-as-sensors]]).
_OUT_OF_SCOPE_DIRS = ("live",)

#: 마진 폼의 메뉴 코드 칸을 채우는 호출. 🔒 라벨 문자열이 정본이다 — 그것이 바뀌면
#: 제품이 바뀐 것이고, 그때 이 센서가 **0건**이 되어 아래 양성 대조가 터진다.
_FILL_MENU_CODE = re.compile(
    r"getByLabel\(\s*['\"]메뉴 코드['\"]\s*\)\s*\.fill\(\s*([^)]+?)\s*\)",
    re.MULTILINE,
)

#: `fill()` 인자에서 **접두사**를 뽑는다. 세 모양을 받는다:
#:   `'DEMO-LATTE'`            → DEMO-LATTE
#:   `` `REHEARSAL-${...}` ``  → REHEARSAL-   (템플릿은 보간 앞까지가 접두사다)
#:   `menuId`                  → 같은 파일의 `const menuId = …` 를 한 겹 푼다
#:
#: ⚠️ **세 번째가 없으면 이 센서는 아무것도 못 잡는다.** 실제 릴레이 spec 이 값을 변수에
#:    담아 넘긴다(`const menuId = ` + 백틱 템플릿 + `; …fill(menuId)`) — 첫 판본은 그것을
#:    *식별불가* 로 떨어뜨렸고, 그러면 릴레이가 **접두사를 안 쓰는 것처럼** 보였다.
_LITERAL = re.compile(r"^['\"]([^'\"]+)['\"]$")
_TEMPLATE_HEAD = re.compile(r"^`([^`$]*)")
_IDENTIFIER = re.compile(r"^[A-Za-z_$][\w$]*$")


def _prefix_of(argument: str) -> str | None:
    """리터럴/템플릿에서 접두사를 뽑는다. 둘 다 아니면 `None`."""
    literal = _LITERAL.match(argument)
    if literal:
        return literal.group(1)
    template = _TEMPLATE_HEAD.match(argument)
    if template and template.group(1):
        return template.group(1)
    return None


def _menu_code_writers() -> list[tuple[Path, str]]:
    """`e2e/` 에서 메뉴 코드를 심는 (파일, 코드접두사) 목록."""
    found: list[tuple[Path, str]] = []
    for path in sorted(_E2E_ROOT.rglob("*.spec.ts")):
        if path.relative_to(_E2E_ROOT).parts[0] in _OUT_OF_SCOPE_DIRS:
            continue
        source = path.read_text(encoding="utf-8")
        for raw in _FILL_MENU_CODE.findall(source):
            argument = raw.strip()
            direct = _prefix_of(argument)
            if direct:
                found.append((path, direct))
                continue
            if _IDENTIFIER.match(argument):
                # 한 겹만 푼다. 두 겹 이상 얽히면 아래 *식별불가* 로 떨어져 빨개진다 —
                # 그 경우 spec 쪽을 단순하게 만드는 것이 옳지 파서를 키울 일이 아니다.
                binding = re.search(
                    rf"(?:const|let|var)\s+{re.escape(argument)}\s*=\s*([^;\n]+)",
                    source,
                )
                resolved = _prefix_of(binding.group(1).strip()) if binding else None
                if resolved:
                    found.append((path, resolved))
                    continue
            # 🔒 못 풀면 **여기서 멈춘다.** 조용히 넘기면 그 spec 은 영원히 검사 밖이고,
            #    그것이 이 센서가 막으려던 바로 그 상태다.
            found.append((path, f"<식별불가: {argument[:40]}>"))
    return found


def test_the_probe_actually_finds_the_writers() -> None:
    """🔒 **양성 대조.** 0건이면 아래 검사는 전부 공허하게 통과한다.

    실측 기준 둘이다 — 캡처(`DEMO-LATTE`)와 릴레이(`REHEARSAL-`).
    """
    writers = _menu_code_writers()
    assert len(writers) >= 2, (
        f"마진 폼에 메뉴 코드를 심는 spec 을 {len(writers)}건밖에 못 찾았다 — "
        "라벨('메뉴 코드')이 바뀌었다면 `_FILL_MENU_CODE` 를 함께 고쳐라. "
        "탐침이 0건이면 이 파일의 나머지 단언은 아무것도 검사하지 않는다."
    )


def test_every_seeded_menu_is_swept_by_the_reset() -> None:
    """spec 이 심는 메뉴는 전부 리셋 접두사에 걸린다.

    🔴 안 걸리면 그 메뉴는 **누적된다** — 캡처를 한 번 더 돌릴 때마다 수성점 마진이
       내려가고, 어느 순간 시나리오가 지목하는 칠곡점보다 낮아진다. 화면은 정상으로
       렌더되고 숫자만 틀리므로 어떤 렌더 센서도 못 잡는다.
    """
    uncovered = [
        (path.relative_to(_REPO_ROOT).as_posix(), code)
        for path, code in _menu_code_writers()
        if not any(code.startswith(prefix) for prefix in SPEC_MENU_PREFIXES)
    ]
    assert not uncovered, (
        "리셋이 걷지 않는 메뉴를 심는 spec 이 있다: "
        + ", ".join(f"{p} → {c!r}" for p, c in uncovered)
        + f". `scripts/reset_live_e2e.SPEC_MENU_PREFIXES`({SPEC_MENU_PREFIXES}) 에 "
        "접두사를 더하거나, spec 이 기존 접두사를 쓰게 하라."
    )


@pytest.mark.parametrize("prefix", SPEC_MENU_PREFIXES)
def test_no_prefix_is_dead_weight(prefix: str) -> None:
    """🔒 **거꾸로도 센다.** 아무 spec 도 안 쓰는 접두사가 목록에 남아 있으면, 다음 사람은
    그것을 보고 *"이미 처리됐다"* 고 읽는다 — 목록이 사실이 아닌 채로 커진다.
    """
    codes = [code for _path, code in _menu_code_writers()]
    assert any(code.startswith(prefix) for code in codes), (
        f"{prefix!r} 로 시작하는 메뉴를 심는 spec 이 하나도 없다 — "
        "spec 이 지워졌거나 접두사가 바뀌었다. 목록에서 빼라."
    )
