"""준비실에 **들어가는 문**이 아직 없다 — 등재된 공백 (PLAN_54 C9 Phase 5).

## 🔴 무엇이 있었나 (실측 2026-08-23)

준비실은 이 제품에서 가장 깊은 표면이다 — 읽기 모델 28필드, 쓰기 6종, 상태 9개, 전용
마이그레이션(`0060`)에 테이블 여섯과 RLS 트리거. 그런데 **웹에 파일이 한 줄도 없었다.**
라우트도 BFF 도 실재하는데 화면이 0장이라 그 전부가 도착한 적이 없다.

Phase 5 는 **읽는 화면**을 세웠다. 들어가는 문(동의 + `POST /v1/grants/{id}/dossiers`)은
Phase 6 이 붙인다. 그래서 지금 그 화면은 주소를 알아야만 열린다.

## 🔒 왜 문서가 아니라 테스트인가

*"곧 붙일 것"* 을 주석으로만 적으면, 붙인 뒤에도 그 주석이 남아 다음 사람에게 **아직
안 붙었다고 거짓말**한다. 그리고 `test_deep_screens_are_reachable` 의 면제 목록은
등재를 요구할 뿐 **낡은 등재를 잡지 못한다**(그 센서는 고아만 센다). 그래서 여기서
*"아직 없다"* 를 단언한다 — 문이 생기는 날 이 파일이 빨개지며 **면제를 지우라고** 말한다.

⚠️ 이 파일은 문이 없는 것을 **옳다고 말하지 않는다.** 상태를 고정할 뿐이다.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "test"))

from web_reachability import code, strip_imports, web_sources  # noqa: E402

_DOSSIER_SCREEN = "/store/grants/dossiers"
#: 준비를 **시작하는** 문. BFF 는 `web/app/api/grants/[opportunityId]/dossiers` 이므로
#: 클라이언트 경로는 공고 id 를 끼운 `/api/grants/<id>/dossiers` 다.
#: ⚠️ `/api/grants/` 만 보면 안 된다 — 구 프로토타입 표면(`LiveFeatureSurface`)이
#:    `/api/grants/dossiers/<uuid>` 로 준비실을 **읽고** 있어서 그것에 헛맞는다(실측).
_CREATE_DOOR = "}/dossiers"
_EXEMPTION = _ROOT / "test" / "harness" / "test_deep_screens_are_reachable.py"


def test_the_sources_are_actually_enumerated() -> None:
    """🔒 양성 대조 — 열거가 0건이면 아래 두 단언이 전부 공허하다."""
    sources = web_sources()
    assert len(sources) >= 100, f"웹 소스를 {len(sources)}개만 읽었다 — 열거가 어긋났다."
    # 이 표면의 파일들이 실제로 그 안에 있는지도 확인한다(경로가 바뀌면 조용히 빈다).
    assert "web/lib/grant-dossier.ts" in sources, "준비실 파서를 못 찾았다."
    assert "web/lib/grant-opportunity.ts" in sources, "공고 상세 파서를 못 찾았다."


def test_no_screen_links_into_the_dossier_room_yet() -> None:
    """🔴 문이 생기면 **여기가 먼저 빨개진다.**

    그때 할 일은 이 테스트를 지우고 `test_deep_screens_are_reachable` 의
    `_REACHED_OTHERWISE` 에서 준비실 줄을 빼는 것이다 — 둘은 한 쌍이다.
    """
    linking = sorted(
        path for path, source in web_sources().items() if _DOSSIER_SCREEN in strip_imports(source)
    )
    assert linking == [], (
        f"준비실로 가는 링크가 생겼다: {linking}. 이제 이 파일과 "
        f"`test_deep_screens_are_reachable._REACHED_OTHERWISE` 의 준비실 줄을 **함께** 지워라."
    )


def test_no_screen_creates_a_dossier_yet() -> None:
    """준비를 **시작하는** 쓰기도 아직 없다.

    🔒 링크와 따로 센다. 문을 만드는 방법이 둘이라(링크 vs 생성 후 이동) 하나만 보면
       나머지 하나로 열렸을 때 이 등재가 조용히 낡는다.

    ⚠️ **구 프로토타입 표면에는 준비실이 있다.** `LiveFeatureSurface` 는 점주가 UUID 를
       손으로 붙여 넣으면 `/api/grants/dossiers/<id>` 를 읽어 보여 준다. 그것이 이
       공백이 오래 안 보인 이유이기도 하다 — 어딘가에는 있었다. 다만 **아무도 그 UUID 를
       알 방법이 없다**(만드는 문이 없으므로). 그래서 읽기는 세지 않고 **생성**만 센다.
    """
    calling = sorted(
        path for path, source in web_sources().items() if _CREATE_DOOR in strip_imports(source)
    )
    assert calling == [], (
        f"준비실을 만드는 호출이 생겼다: {calling}. 이 파일을 지우고 면제도 함께 지워라."
    )


def test_the_exemption_it_pairs_with_is_still_there() -> None:
    """🔒 짝이 사라지면 이 파일 혼자 남아 아무 말도 하지 않는다.

    면제만 지우고 문을 안 만들면 `test_deep_screens_are_reachable` 이 빨개지므로 그쪽은
    스스로 알려 준다. 반대로 **면제가 지워졌는데 이 파일이 남아 있으면** 여기서 잡는다.
    """
    assert _DOSSIER_SCREEN in code(_EXEMPTION), (
        "준비실 면제가 사라졌다 — 문이 생겼다면 이 파일도 함께 지워야 한다."
    )
