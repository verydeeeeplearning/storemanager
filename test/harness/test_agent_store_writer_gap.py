"""`agent_store` 관측 저장소 — **production 쓰는 쪽이 없다** (PLAN_60 P2.2 · A7).

## 무엇이 등재돼 있나

에이전트가 매장을 아는 경로는 `agent_store` 다. 읽는 쪽은 배선까지 끝나 있다 —
`StoreObservations` · `StoreProfiles` 가 `config/container.py` 와 `mcp/server.py` 에서
조립된다. 투영기(`observation_projection.project`)도 **실재한다.**

🔴 **그런데 그것을 부르는 production 코드가 0건이다.** AST 로 재면(2026-08-29):

| 어디 | 투영기를 import 하는 모듈 |
|---|---|
| `src/` (production) | **0** |
| `scripts/` | 1 — `seed_cheongsolro9_demo.py` |
| `test/` | **0** |

## ⚠️ 이 공백이 왜 특히 나쁜가 — 데모에서는 **동작한다**

유일한 호출자가 **시연 시드 스크립트**다. 즉 데모 환경에서는 표가 차 있고 에이전트가
매장을 안다. 프로덕션에서는 표가 비어 있고, 도구는 `absent` 를 돌려주며, 지시문은
그때 *"확인 불가 → 알리지 않음"* 을 택한다.

🔴 **결과가 예외가 아니라 침묵이다.** 설계대로 동작한 결과가 빈 화면이라
([[readers-without-a-writer]]), 데모를 본 사람과 프로덕션을 쓰는 사람이 **같은 코드에서
다른 제품**을 본다. 부재보다 나쁘다 — 부재는 최소한 일관되게 없다.

⚠️ `test/` 가 0 인 것도 함께 읽어라. 투영기가 깨져도 **아무도 말하지 않는다.**

## 이 파일이 하는 일

공백을 **문서가 아니라 센서로** 등재한다([[register-gaps-as-sensors]]). 누가 production
호출자를 만들면 여기가 빨개지고, 그때 **무엇을 함께 확인해야 하는지**를 지목한다.

🔒 그리고 `_case_projector.project(...)` 와 혼동하지 않는다. 그것은 **다른 `project`**
(케이스 투영기)이고 `api/` 열 곳에서 불린다 — 이름만 보고 세면 *"호출자 10건"* 이라는
정반대 결론이 나온다([[grep-shaped-conclusions]]). 그래서 이름이 아니라 **import 그래프**
로 잰다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_PROJECTOR_MODULES = ("observation_projection", "observation_source")
"""투영기와 그 수집원. 이 둘 중 하나라도 import 하면 '쓰는 쪽' 후보다."""

_SELF = ("observation_projection.py", "observation_source.py")

#: 🔒 시연 시드는 **production 이 아니다.** 여기 한 줄 더하는 것은 *"이 경로는 제품이
#: 아니다"* 라는 선언이므로, 늘릴 때는 왜인지 적어라.
_NOT_PRODUCTION = {"scripts/seed_cheongsolro9_demo.py"}


def _importers(root: str) -> list[str]:
    """`root` 아래에서 투영기를 import 하는 모듈 (정의 파일 자신은 제외)."""
    found: list[str] = []
    for path in sorted(Path(root).rglob("*.py")):
        if "__pycache__" in path.parts or path.name in _SELF:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:  # pragma: no cover - 방어
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                blob = (node.module or "") + " " + " ".join(a.name for a in node.names)
            elif isinstance(node, ast.Import):
                blob = " ".join(a.name for a in node.names)
            else:
                continue
            if any(module in blob for module in _PROJECTOR_MODULES):
                found.append(path.as_posix())
                break
    return found


def test_the_scanner_actually_walks_the_tree() -> None:
    """🔒 양성 대조 — 스캐너가 0파일을 훑으면 아래 단언이 **저절로** 통과한다.

    ⚠️ `assert x == []` 형태의 고질적 실패 모양이다. 파일을 세는 것으로 먼저 막는다.
    """
    modules = [p for p in Path("src").rglob("*.py") if "__pycache__" not in p.parts]
    assert len(modules) >= 200, f"`src/` 에서 {len(modules)}개만 봤다 — 스캐너를 확인하라"

    # 그리고 스캐너가 **실제로 무언가를 찾을 수 있다**는 것도 보인다 — 시연 시드가 그 증거다.
    seeds = _importers("scripts")
    assert seeds, (
        "시연 시드조차 투영기를 import 하지 않는다 — 스캐너가 아무것도 못 찾고 있다는 뜻이다"
    )


def test_no_production_module_writes_the_agent_store() -> None:
    """🚨 **A7 공백 등재** — 읽는 쪽은 배선됐는데 쓰는 쪽이 production 에 없다.

    🥇 **이것이 빨개지면 좋은 소식이다.** 다만 자동으로 끝난 것은 아니다. 그때 확인할 것:

      1. 투영이 **전량**인가 — `project()` 는 구획마다 문서를 통째로 덮어쓴다.
         일부만 넘겨 부르면 나머지가 **지워지고**, 에이전트가 폐기된 기준으로 판정한다.
      2. **되돌려 쓰는 경로를 만들지 않았는가** — 스토어는 사본이지 정본이 아니다.
         양방향이 되면 제품 표와 에이전트 저장소 중 어느 쪽이 사실인지 아무도 모른다.
      3. 테넌트 스코프가 붙었는가 — `agent_store` 는 `tenant_id` 로 갈린다.
      4. 이 파일의 등재를 **지우고** 대신 그 호출자를 지키는 테스트를 남겨라.
    """
    writers = [p for p in _importers("src") if p not in _NOT_PRODUCTION]
    assert writers == [], (
        "production 코드가 관측 투영기를 부르기 시작했다:\n  " + "\n  ".join(writers) + "\n"
        "위 docstring 의 4가지를 확인하고 이 등재를 갱신하라."
    )


def test_the_only_caller_today_is_the_demo_seed() -> None:
    """🔴 **공백의 정확한 모양** — 아무도 안 부르는 것이 아니라 **데모만 부른다.**

    ⚠️ 이 구별이 중요하다. *"호출자 0건"* 이면 그냥 미구현이지만, *"데모만 호출"* 이면
    **데모와 프로덕션이 다른 제품**이다. 시연을 본 사람은 에이전트가 매장을 안다고
    믿고, 실제 점주는 빈 화면을 본다.

    🔒 시연 시드가 이것을 **그만** 부르게 되면 여기가 빨개진다 — 그때는 데모조차
    비어 있다는 뜻이므로, 공백이 좁아진 게 아니라 **넓어진** 것이다.
    """
    seeds = _importers("scripts")
    assert seeds == sorted(_NOT_PRODUCTION), (
        f"시연 시드의 투영기 호출 상태가 바뀌었다: {seeds}\n"
        f"기대: {sorted(_NOT_PRODUCTION)}\n"
        "늘었다면 새 스크립트가 production 인지 데모인지 판단해 `_NOT_PRODUCTION` 을 "
        "갱신하라. 줄었다면 데모조차 비어 간다는 뜻이다."
    )


def test_the_readers_are_still_wired() -> None:
    """🔒 공백이 *"읽는 쪽마저 사라져서"* 닫히지 않도록.

    🔴 이게 없으면 누가 `StoreObservations` 배선을 걷어내도 위 두 테스트는 초록이다 —
    그리고 그건 공백이 해결된 것이 아니라 **기능이 사라진 것**이다.
    """
    wired = [
        path.as_posix()
        for path in Path("src").rglob("*.py")
        if "__pycache__" not in path.parts
        and "StoreObservations(" in path.read_text(encoding="utf-8", errors="replace")
    ]
    assert len(wired) >= 2, (
        f"`StoreObservations` 를 조립하는 곳이 {len(wired)}곳뿐이다: {wired}\n"
        "읽는 쪽이 사라지면 이 파일의 공백 등재는 의미를 잃는다 — 무엇이 없어졌는지 확인하라."
    )
