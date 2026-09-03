"""E2E 스위트가 **표에서 빠지면 아무도 부르지 않는다** — 등재 센서 (PLAN_60 P6.6).

## 왜 표가 센서를 필요로 하나

`docs/agents/e2e-control.md` §B 에 *"공용 UI 를 바꾸면 스위트가 셋 다 낡는다"* 표가
있다(2026-09-03 에 `AGENTS.md` 에서 그 파일로 옮겼다 — 라우터는 얇게 두고 상세는
계층 2 로 내렸다). 그 표가 있는
이유는 정확히 하나다 — **CI 에 없는 스위트는 손으로 부르지 않으면 영원히 조용하기**
때문이다. 그런데 그 표 자신은 산문이라 아무것도 강제하지 않았고, 실제로 **스위트 둘이
빠져 있었다**(실측 2026-08-29: 루트 config 5개 vs 표 3행).

🔴 **그 공백이 곧바로 실현됐다.** 디자인 리뷰 리메디에이션(`4836764`)이 외부 링크의
접근 이름을 `{제목} — 공고 원문 보기 (새 창)` 로 바꿨고(리뷰 A-25 — 새 창으로 열린다는
사실을 이름에 담는 것은 옳은 개선이다), 그 이름이 제목을 **포함**하는 바람에
`e2e/live/tests/11-grants.spec.ts` 의 `getByRole('link', { name: 제목 })` 이 두 개를 잡아
strict mode 위반이 됐다. 제품은 옳고 spec 이 낡은 것인데, `e2e:live` 가 표에 없어
**엿새 동안 아무도 몰랐다.**

⚠️ 그리고 그 실패 뒤의 단계(동의 → 준비 시작 → 준비실 → 중단)는 *"통과 못 함"* 이
아니라 **"실행된 적 없음"** 이었다([[red-gate-hides-defects]]). 선택자 한 줄을 고치자
그 사슬이 처음으로 관통했다.

## 이 파일이 고정하는 것

루트의 `playwright*.config.ts` 는 **전부** 그 표에 이름이 있어야 한다 — npm 스크립트가
있으면 스크립트 이름으로, 없으면 파일명으로. 새 스위트를 만들면 표가 함께 자라거나
빨개진다.

🔒 **config 를 단위로 센다.** 스크립트 이름이나 표 자신을 기준으로 세면 목록끼리의
합의를 확인할 뿐이다([[list-agreement-is-not-correctness]]). config 파일은 *실제로
존재하는 스위트* 이므로 표 바깥의 근거가 된다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

#: 🔒 표의 위치. `AGENTS.md` 가 라우터로 얇아지면서 §A~§E 상세가 이 파일로 옮겨졌다
#: (2026-09-03). 다시 옮기면 아래 `_table()` 의 단언이 먼저 걸린다.
_E2E_DOC = Path("docs/agents/e2e-control.md")
_PACKAGE = Path("package.json")

#: 그 표를 여는 헤더. 표를 옮기거나 이름을 바꾸면 여기서 먼저 걸린다.
_TABLE_HEADER = "| 스위트 | 무엇을 지키나 | 그때 상태 |"

#: 🔴 **아직 열려 있는 공백** — npm 스크립트가 없어 손으로만 도는 config (진단 P18).
#: 스크립트가 생기면 이 단언이 빨개진다. 그때 이 등재를 지우고 표의 행을
#: `pnpm run <script>` 로 고쳐라([[register-gaps-as-sensors]]).
#:
#: ✅ **2026-08-30 에 비었다.** `playwright.qa.config.ts` 가 마지막이었고, 그 등재가
#: 예고한 대로 이 단언이 빨개지며 갱신을 강제했다 — 표의 행도 `pnpm run e2e:qa` 로
#: 함께 고쳤다. ⚠️ 비어 있다고 이 검사가 공허해지지는 않는다: 새 수동 스위트가
#: 생기면 곧바로 빨개진다(그때는 여기 등재하고 표에도 넣어라).
_NO_SCRIPT_YET: set[str] = set()


def _configs() -> list[str]:
    return sorted(p.name for p in Path(".").glob("playwright*.config.ts"))


def _scripts() -> dict[str, str]:
    return json.loads(_PACKAGE.read_text(encoding="utf-8"))["scripts"]


def _owning_scripts(config: str) -> list[str]:
    scripts = _scripts()
    if config == "playwright.config.ts":
        # 기본 config 는 `--config` 없이 불린다 — 이름으로는 못 찾는다.
        return sorted(
            name
            for name, cmd in scripts.items()
            if cmd.startswith("playwright test") and "--config" not in cmd
        )
    return sorted(name for name, cmd in scripts.items() if config in cmd)


def _table() -> str:
    text = _E2E_DOC.read_text(encoding="utf-8")
    match = re.search(rf"{re.escape(_TABLE_HEADER)}\n(?:\|[^\n]*\n)+", text)
    assert match, (
        f"{_E2E_DOC} 에서 스위트 표를 못 찾았다 (헤더: {_TABLE_HEADER!r}).\n"
        "표를 옮겼다면 이 센서의 `_TABLE_HEADER` 를 함께 고쳐라 — 그러지 않으면 이 파일이 "
        "**아무것도 검사하지 않으면서 초록**이 된다."
    )
    return match.group(0)


def test_the_scanner_actually_sees_the_suites() -> None:
    """🔒 양성 대조 — 아래 단언들이 *"config 를 하나도 못 찾았다"* 로 공허해지지 않게.

    ⚠️ `assert missing == []` 은 스캐너가 0개를 훑어도 통과한다. 실제 개수를 먼저 본다.
    """
    configs = _configs()
    assert len(configs) >= 4, (
        f"루트 playwright config 를 {len(configs)}개밖에 못 찾았다: {configs}\n"
        "config 를 하위 디렉터리로 옮겼다면 이 센서의 glob 을 함께 고쳐라."
    )
    assert "playwright.live.config.ts" in configs
    assert "playwright.config.ts" in configs


def _suites_missing_from(table: str, configs: list[str]) -> list[str]:
    """표에서 빠진 스위트를 고른다.

    🔒 **검사 본문을 함수로 뺀 이유**: 대조군이 이 로직을 *복제*하면 그것은 대조가
    아니라 두 번째 구현이다 — 둘이 같이 틀려도 둘 다 초록이다. 대조군은 **이 함수**에
    스위트가 빠진 표를 먹여 실제로 잡아내는지 본다.
    """
    missing: list[str] = []
    for config in configs:
        owners = _owning_scripts(config)
        # 스크립트가 있으면 스크립트 이름으로, 없으면 파일명으로 표에 있어야 한다.
        names = owners or [config]
        if not any(name in table for name in names):
            missing.append(f"{config} (표에서 찾을 이름: {names})")
    return missing


def test_every_playwright_config_is_named_in_the_staleness_table() -> None:
    """🚨 **본문** — CI 에 없는 스위트가 표에서 빠지면 영원히 조용하다.

    🥇 이것이 빨개졌다면 새 스위트를 만든 것이다. 표에 한 줄 더하라 — *무엇을 지키는가* 와
    *마지막으로 돌렸을 때 상태* 를 함께 적는다. 지우는 것으로 초록을 만들지 마라.
    """
    table = _table()
    missing = _suites_missing_from(table, _configs())

    assert missing == [], (
        f"{_E2E_DOC} 스위트 표에 없는 E2E 스위트가 있다:\n  " + "\n  ".join(missing) + "\n\n"
        "🔴 표에 없는 스위트는 **CI 에도 없고 손으로도 안 불려** 영원히 조용하다 — "
        "공용 UI 를 고칠 때 낡아도 아무도 모른다(2026-08-29 `e2e:live` 가 정확히 그랬다).\n"
        f"표 본문:\n{table}"
    )


def test_a_suite_dropped_from_the_table_is_actually_reported() -> None:
    """🔒 음성 대조 — 본문이 *"무엇이든 통과"* 가 아님을 **같은 로직으로** 보인다.

    실제 표에서 `e2e:live` 행을 지운 사본을 만들어 먹인다. 그것이 2026-08-29 에 벌어진
    바로 그 상태다 — 스위트는 있는데 표에 없어서 아무도 부르지 않았다.

    ⚠️ 파일을 건드리지 않는다. 문자열 사본으로만 검사한다.
    """
    table = _table()
    live_row = [line for line in table.splitlines() if "e2e:live" in line]
    assert len(live_row) == 1, f"표의 `e2e:live` 행을 못 찾았다: {table}"

    without_live = table.replace(live_row[0] + chr(10), "")
    assert without_live != table, "사본이 원본과 같다 — 대조가 성립하지 않는다"

    caught = _suites_missing_from(without_live, ["playwright.live.config.ts"])
    assert caught, (
        "표에서 `e2e:live` 를 지웠는데 검사가 잡아내지 못했다 — 본문 단언이 공허하다."
        + chr(10)
        + f"먹인 표:{chr(10)}{without_live}"
    )


def test_the_scriptless_suite_gap_is_still_open() -> None:
    """🔴 **아직 없는 것을 등재한다** — npm 스크립트가 없는 수동 스위트 (진단 P18).

    🥇 이것이 빨개지면 누군가 스크립트를 붙였다는 뜻이다. 그때 할 일: 이 등재에서 빼고,
    표의 그 행을 파일명 대신 `pnpm run <script>` 로 고쳐라.

    ⚠️ 스크립트가 없는 스위트는 *"돌리는 법을 아는 사람만 돈다"* 는 뜻이고, 그 사람이
    바뀌면 **아무도 돌리지 않는 스위트**가 된다.
    """
    still_scriptless = {c for c in _configs() if not _owning_scripts(c)}
    assert still_scriptless == _NO_SCRIPT_YET, (
        f"스크립트 없는 config 집합이 바뀌었다: {sorted(still_scriptless)}\n"
        f"등재된 것: {sorted(_NO_SCRIPT_YET)}\n"
        "늘었다면 새 수동 스위트가 생긴 것이고(표에도 넣어라), 줄었다면 스크립트가 붙은 "
        "것이다 — 등재에서 빼고 표의 행을 `pnpm run <script>` 로 고쳐라."
    )
