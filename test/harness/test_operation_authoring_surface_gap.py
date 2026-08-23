"""점검을 **만드는** 화면이 없다 — 등재된 공백 (PLAN_54 C5 Phase 7).

## 🔴 무엇이 있나 (실측 2026-08-23)

C5 는 점검 세션의 목록·상세·면제·재배정·증빙을 다 열었다. 그런데 그 앞의 두 걸음에는
화면이 **0장**이다:

    POST /v1/operations/templates   BFF `operation-template` 있음 · 화면 0장
    POST /v1/operations/sessions    BFF `operation-session`  있음 · 화면 0장

그래서 점주는 오늘 점검을 만들 수 없다. Phase 5 의 빈 상태 문구가 그 사실을 정확히
설명하면서도 갈 곳을 주지 못한다 — *"점검은 템플릿을 만든 뒤 영업일마다 생성됩니다."*

## 🔒 왜 만들지 않고 등재하는가

`SPEC_화면_배선` 의 F02 인벤토리는 **조회 2장**(`E3c`·`F2`)뿐이다. PLAN_54 §0 이 그것을
구현 결함이 아니라 **설계 범위**로 규정하고(*"설계가 조회까지만 그려져 있었다"*), §6-4 가
문구·화면 결정을 황동건(기획·UIUX)의 배치 선행 작업이자 직렬 병목으로 못박는다.
코딩 에이전트가 대신 정할 자리가 아니다.

⇒ 그래서 **공백을 문서가 아니라 단언으로 적는다.** 주의로는 재발을 못 막고, 문서는
   상태가 바뀔 때 갱신이 강제되지 않는다. 이 파일은 authoring 화면이 생기는 순간
   빨개져서, 그때 이 등재를 지우는 것이 그 작업의 일부가 되게 한다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_APP = _ROOT / "web" / "app"
_COMPONENTS = _ROOT / "web" / "components"

_LINE_COMMENT = re.compile(r"//[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)

#: 화면이 이 경로를 부르면 authoring 표면이 생긴 것이다.
#:
#: 🔒 **끝을 고정한다**(`(?![\w/])`). 그냥 `/api/operations/sessions` 로 찾으면
#:    `…/sessions/${id}/waive`(면제, C5 Phase 3)와 `…/sessions?storeId=`(목록, Phase 5)가
#:    함께 걸려 **이미 있는 화면 때문에 영원히 빨간** 센서가 된다.
_AUTHORING = {
    "점검 템플릿 작성": re.compile(r"/api/operations/templates(?![\w/])"),
    "점검 세션 생성": re.compile(r"/api/operations/sessions(?![\w/?])"),
}


def _screen_sources() -> dict[str, str]:
    """화면·컴포넌트 본문(주석 제거) — 파일별.

    ⚠️ 주석을 먼저 걷는다. 이 레포의 주석에는 **설명으로 인용된 경로**가 많아서, 안 걷으면
       내가 방금 쓴 설명문에 센서가 헛맞는다(이미 여러 번 겪었다).
    """

    sources: dict[str, str] = {}
    for path in [*_APP.rglob("*.tsx"), *_COMPONENTS.rglob("*.tsx")]:
        if path.name.endswith(".test.tsx"):
            continue
        raw = path.read_text(encoding="utf-8")
        sources[path.relative_to(_ROOT).as_posix()] = _LINE_COMMENT.sub(
            "", _BLOCK_COMMENT.sub("", raw)
        )
    return sources


def test_the_search_actually_finds_things() -> None:
    """🔒 **양성 대조.** 아래 검사는 열거가 0건이어도 통과한다 — 경로 오타 하나로 이 파일
    전체가 무의미해진다. 이미 있는 화면→BFF 경로가 같은 방법으로 잡히는지 먼저 본다.
    """

    sources = _screen_sources()
    assert len(sources) >= 30, f"화면 열거가 {len(sources)}장으로 줄었다"

    body = "\n".join(sources.values())
    # C5 Phase 5 가 만든 목록 · Phase 3 이 만든 상세. 둘 다 실재한다.
    assert "/api/operations/sessions?storeId=" in body
    assert "/api/operations/sessions/" in body


def test_no_screen_creates_a_template_or_a_session_yet() -> None:
    """⬜ **등재된 공백** — 점검을 *만드는* 화면은 아직 없다.

    이것이 빨개지면 누군가 authoring 표면을 만든 것이다. 그때 할 일:
      ① 이 등재를 지운다
      ② `e2e/live/tests/07-operations-and-tasks.spec.ts` 의 `beforeAll` 이 API 로 심던
         두 걸음을 **화면으로** 옮긴다 — 그래야 관통이 진짜 관통이 된다
      ③ `SPEC_화면_배선` 의 F02 인벤토리에 그 화면을 등재한다
    """

    found: dict[str, list[str]] = {}
    for name, pattern in _AUTHORING.items():
        hits = [path for path, body in _screen_sources().items() if pattern.search(body)]
        if hits:
            found[name] = sorted(hits)

    assert found == {}, (
        f"점검 authoring 화면이 생겼다: {found}. 계획대로라면 반가운 일이다 — "
        f"이 등재를 지우고, live 관통 spec 의 API 시드를 화면 조작으로 바꾸고, "
        f"`SPEC_화면_배선` F02 인벤토리를 갱신해라."
    )


def test_the_backend_side_is_ready_so_the_gap_is_only_the_screen() -> None:
    """🔒 **공백의 위치를 못박는다.** *"백엔드가 없어서 못 만든다"* 와 *"화면만 없다"* 는
    다음 작업이 완전히 다르다. 상류와 BFF 는 둘 다 실재한다 — 남은 것은 화면뿐이다.

    ⚠️ 이 단언이 없으면 위 등재가 *"F02 는 아직 아무것도 없다"* 로 잘못 읽힌다.
    """

    generated = (_ROOT / "web" / "lib" / "api" / "generated.ts").read_text(encoding="utf-8")
    assert '"/v1/operations/templates": ["post"]' in generated
    assert '"/v1/operations/sessions": ["get","post"]' in generated

    allowlist = (_ROOT / "web" / "lib" / "operation-routes.ts").read_text(encoding="utf-8")
    assert "'operation-template'" in allowlist
    assert "'operation-session'" in allowlist
