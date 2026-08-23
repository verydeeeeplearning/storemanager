"""준비실에 **들어가는 문**이 생겼다 (PLAN_54 C9 Phase 5 → 6).

## 🔴 무엇이 있었나 (실측 2026-08-23)

준비실의 쓰기 표면은 **양쪽이 다 지어져 있었다.** 백엔드에 생성 1 + 변경 6, BFF 에
경로 허용목록(`manager-catchall-routes.ts`)과 본문 검증기 6종(`manager-bff.ts` 의
`dossier-*` kind), 심지어 `document:approved:%2f..%2f` 주입을 막는 정규화 검사까지.
**그런데 그 문을 부르는 코드가 0건이었다.** 그래서 아무도 `case_id` 를 알 수 없었고,
준비실은 주소를 직접 쳐야만 열렸다.

## 🔒 이 파일의 이력이 곧 이 파일의 값이다

Phase 5 에서 이 파일은 반대를 단언했다 — *"아직 링크도 생성 호출도 없다"*. Phase 6 이
문을 만들자 그 두 단언이 **정확히 빨개졌고**, `test_deep_screens_are_reachable` 의 면제도
함께 지웠다. 등재된 공백이 스스로 만료를 알린 자리다.

⚠️ 이제 반대 방향을 지킨다: 문이 **사라지면** 빨개진다. 컴포넌트를 페이지에서 떼어 내도
   잡아야 하므로 "그 문자열이 소스 어딘가에 있는가" 가 아니라 **화면에서 닿는가**를 묻는다.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "test"))

from web_reachability import (  # noqa: E402
    code,
    mounted,
    reachable_from_screens,
    strip_imports,
    web_sources,
)

_DOSSIER_SCREEN = "/store/grants/dossiers"
_CREATE_DOOR = "}/dossiers"
_EXEMPTION = _ROOT / "test" / "harness" / "test_deep_screens_are_reachable.py"


def test_the_sources_are_actually_enumerated() -> None:
    """🔒 양성 대조 — 열거가 0건이면 아래 전부가 공허하다."""
    sources = web_sources()
    assert len(sources) >= 100, f"웹 소스를 {len(sources)}개만 읽었다 — 열거가 어긋났다."
    assert "web/lib/dossier-actions.ts" in sources, "준비실 조치 모듈을 못 찾았다."


def test_the_start_button_is_rendered_by_a_screen() -> None:
    """🔴 **import 는 렌더가 아니다.**

    이 레포는 폼 컴포넌트를 페이지에서 떼어 냈는데 센서가 조용했던 적이 있다 — 그 문자열이
    컴포넌트 파일 안에 그대로 있었기 때문이다. 그래서 `<Name` 으로 실제 렌더를 센다.
    """
    screens = mounted("GrantDossierStart")
    assert screens, "'서류 준비 시작' 을 그리는 화면이 없다 — 준비실이 다시 도달 불가가 된다."
    assert any("grants" in path for path in screens), (
        f"지원사업 밖에서만 그려진다: {screens}. 공고 상세가 그 자리다."
    )


def test_the_create_door_is_called_from_code_a_screen_reaches() -> None:
    """생성 호출이 **화면에서 닿는** 파일 안에 있다."""
    reachable = reachable_from_screens()
    assert len(reachable) >= 20, f"닿는 파일이 {len(reachable)}개뿐 — 추적이 어긋났다."
    callers = sorted(
        path
        for path in reachable
        if _CREATE_DOOR in strip_imports((_ROOT / path).read_text(encoding="utf-8"))
    )
    assert callers, (
        "준비실을 만드는 호출이 화면에서 닿지 않는다. 파일에 있어도 그리지 않으면 없는 것이다."
    )


def test_starting_lands_in_the_dossier_room() -> None:
    """🔒 만들고 **데려간다.**

    🔴 만들기만 하고 안 데려가면 점주는 `case_id` 를 알 방법이 없다 — 그것이 이 표면이
       오래 도달 불가였던 이유 그 자체다. 생성과 이동은 한 쌍이라 함께 단언한다.
    """
    start = strip_imports(code(_ROOT / "web" / "components" / "GrantDossierStart.tsx"))
    # 🔒 경로 조립은 `lib/dossier-actions.ts` 가 한다(위 검사가 그것이 닿는지 본다).
    #    여기서 묻는 것은 **만든 다음 어디로 가는가** 하나다.
    assert _DOSSIER_SCREEN in start, "만든 뒤 준비실로 데려가지 않는다."
    assert "router.push" in start, "이동이 아니라 새로고침만 하면 그 자리에 남는다."


def test_the_registered_gap_was_removed_when_it_was_filled() -> None:
    """🔒 **낡은 면제는 거짓말이다.**

    Phase 5 는 준비실을 `_REACHED_OTHERWISE` 에 *"아직 문이 없다"* 로 등재했다. 문이
    생겼으니 그 줄은 사라져야 한다 — 남아 있으면 다음 사람이 여전히 문이 없다고 읽는다.
    (그 센서는 고아만 세므로 낡은 면제를 스스로 잡지 못한다.)
    """
    assert _DOSSIER_SCREEN not in code(_EXEMPTION), (
        "준비실 면제가 아직 남아 있다 — 문이 생겼으니 그 줄을 지워라."
    )
