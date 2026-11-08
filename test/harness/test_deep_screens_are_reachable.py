"""깊은 화면에 **들어오는 길이 있는가** (PLAN_54 C5 Phase 5).

## 🔴 무엇이 있었나 (실측 2026-08-23)

C5 Phase 3 이 점검 세션 화면(`/ops/sessions/[sessionId]`)을 만들었는데 **그리로 링크하는
곳이 0건**이었다. 주소를 직접 치지 않으면 도달할 수 없는 화면이 하나 생긴 것이다.

이 레포는 정확히 반대 방향의 센서를 이미 갖고 있다 — `test_case_exit_paths` 는 케이스
상세에서 **나가는** 길을 본다. 그때의 교훈이 *"게이트는 해제되는데 눌러서 갈 곳이 없었다"*
(§7.5 D-2)였는데, 이번에는 **갈 곳은 있는데 들어올 문이 없는** 모양이다.

🔒 **`build` 도 `tsc` 도 이것을 못 잡는다.** 화면은 정상 렌더되고 라우트도 실재한다.
   증상이 "실패" 가 아니라 **"아무도 오지 않음"** 이라 어떤 테스트도 울리지 않는다.

## 크기를 맞춘다

레포 전 화면을 뒤지지 않는다 — 최상위 탭(`/today`·`/ops`·`/store`…)은 네비게이션이
데려가므로 링크가 없어도 정상이다. **깊은 화면**만 본다: 동적 세그먼트를 가졌거나
경로가 두 칸 이상인 화면. 그런 화면은 눌러 들어오는 것 말고 도달 방법이 없다.

⚠️ **정적 깊은 화면까지 넓힌 이유**(2026-08-23, C5 Phase 6). 처음엔 동적 세그먼트만
   봤는데, 바로 다음 Phase 가 만든 `/ops/tasks` 가 **정적이라 그 그물을 빠져나갔다.**
   넓히는 순간 실측으로 확인했다 — 깊은 정적 화면 26장 중 링크 없는 것은 그 하나뿐이라,
   넓히는 데 드는 비용이 0이고 잡는 것은 실재했다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_APP = _ROOT / "web" / "app"
_COMPONENTS = _ROOT / "web" / "components"
_LIB = _ROOT / "web" / "lib"

_LINE_COMMENT = re.compile(r"//[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)

#: 링크 없이도 정상인 깊은 화면 — **이유를 함께 적는다.**
#:
#: 🔒 여기에 이름을 넣는 것은 *"이 화면은 목록에서 도달하지 않는다"* 는 선언이다.
_REACHED_OTHERWISE: dict[str, str] = {
    "/dev/manager-motion": "개발용 제작 검사이며 운영 build에서는 notFound로 차단한다",
    "/manager/context": "기존 북마크 호환 경로이며 메뉴의 /store와 같은 StorePage를 내보낸다",
    # 외부에서 받은 링크로 들어온다 — 앱 안에 링크가 있으면 오히려 이상하다.
    "/invite/[token]": "초대 링크(외부 전달)로만 들어온다",
    # 표면 프로토타입 라우트. 네비가 아니라 레지스트리가 데려간다.
    "/[surface]": "구 프로토타입 표면 레지스트리",
    # 🔒 목록 행이 **계산된 href**(`${detailPath}/${id}`)로 데려간다. 리터럴이 없어
    #    이 센서의 그물에는 안 걸리지만 링크가 없는 것은 아니다 — 그 배선은
    #    `test_list_detail_links_land.py` 가 목록·화면·상류·복귀까지 네 겹으로 고정한다.
    #    여기를 지우려면 그 파일을 함께 봐라(둘 중 하나만 남으면 감시가 사라진다).
    "/store/incidents/[incidentId]": "사고 목록 행에서 계산된 링크로 들어온다",
    "/store/inquiries/[caseId]": "문의 목록 행에서 계산된 링크로 들어온다",
    "/store/grants/[opportunityId]": "지원사업 목록 행에서 계산된 링크로 들어온다",
    # 🔒 직원 점검 목록(`StaffInspections` → `InspectionSessionList`,
    #    `detailBase="/work/inspections"`)이 `${detailBase}/${sessionId}?storeId=…` 로
    #    데려간다. 그 href 는
    #    `web/components/InspectionSessionListStaff.test.tsx` 가 고정한다.
    #    (2026-10-07 PLAN_70 W5 전까지는 지운 `activeStaffTab` 의 경로 비교 문자열이
    #    우연히 이 센서를 통과시키고 있었다.)
    "/work/inspections/[sessionId]": "직원 점검 목록 행에서 계산된 링크로 들어온다",
}


def test_old_manager_context_keeps_the_canonical_store_page() -> None:
    source = (_APP / "manager/context/page.tsx").read_text(encoding="utf-8")
    assert "import StorePage from '../../store/page'" in source
    assert "export default StorePage" in source


def _code(path: Path) -> str:
    """주석을 걷어낸 본문 — 설명문에 걸려 헛맞지 않게."""

    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", path.read_text(encoding="utf-8")))


def _deep_screens() -> dict[str, Path]:
    """**깊은** page 라우트 → 그 경로 (동적 세그먼트 또는 두 칸 이상).

    최상위 탭(`/today`·`/ops`)은 네비게이션이 데려가므로 제외한다.
    """

    screens: dict[str, Path] = {}
    for page in _APP.rglob("page.tsx"):
        route = "/" + page.parent.relative_to(_APP).as_posix()
        if route.startswith("/api"):
            continue
        if "[" in route or route.count("/") >= 2:
            screens[route] = page
    return screens


def _link_targets() -> str:
    """화면·컴포넌트·**레지스트리**가 만들어 내는 모든 링크 문자열(주석 제거).

    🔴 `web/lib` 을 빼먹고 있었다(2026-08-23 실측). 이 레포는 목적지를 컴포넌트에 박지
       않고 레지스트리에 모아 둔다 — `ops-areas.ts` 의 `href`, `settings-nav.ts`,
       `surfaces.ts`. 그것을 안 읽으면 **정상적으로 링크된 화면 23장이 고아로 잡힌다.**
       반대 방향의 거짓말이지만 결과는 같다: 아무도 안 믿게 되는 센서.
    """

    sources = [
        _code(path)
        for path in [*_APP.rglob("*.tsx"), *_COMPONENTS.rglob("*.tsx"), *_LIB.rglob("*.ts")]
        if not path.name.endswith((".test.tsx", ".test.ts"))
    ]
    return "\n".join(sources)


def _prefix(route: str) -> str:
    """링크가 실제로 쓰는 모양.

    `/ops/sessions/[sessionId]` → `/ops/sessions/` (동적 조각은 잘라 낸다)
    `/ops/tasks`               → `/ops/tasks` (정적은 통째로)
    """

    return route[: route.index("[")] if "[" in route else route


def test_every_deep_screen_has_a_way_in() -> None:
    screens = _deep_screens()

    # 🔒 공허하지 않다 — 열거가 0건이면 아래 순회가 무엇이든 통과한다.
    assert len(screens) >= 25, f"깊은 화면 열거가 {len(screens)}장으로 줄었다: {sorted(screens)}"

    links = _link_targets()
    orphans = {
        route
        for route in screens
        if route not in _REACHED_OTHERWISE and _prefix(route) not in links
    }

    assert orphans == set(), (
        f"들어오는 링크가 없는 화면: {sorted(orphans)}. 주소를 직접 쳐야만 도달할 수 있다는 "
        f"뜻이고, build·tsc·렌더 테스트는 이것을 잡지 못한다(화면은 정상이다). 목록에서 "
        f"링크를 걸거나 `_REACHED_OTHERWISE` 에 이유와 함께 등재해라."
    )


def test_the_inspection_session_screen_is_linked_from_the_list() -> None:
    """🔒 위 검사가 **무엇을 지키는지** 못박는다.

    차집합 검사는 화면이 **사라져도** 통과한다(양쪽에서 함께 빠지므로). C5 가 만든 문은
    이름으로 직접 고정한다.
    """

    links = _link_targets()

    assert "/ops/sessions/" in links, (
        "점검 세션 상세로 들어가는 링크가 사라졌다 — Phase 3 이 만든 화면이 다시 고아가 됐다"
    )


def test_the_allowlist_says_why() -> None:
    """⬜ 링크 없이 도달하는 화면은 **이유**를 갖는다. 빈 문자열은 등재가 아니다."""

    for route, reason in _REACHED_OTHERWISE.items():
        assert len(reason) >= 8, f"{route}: 이유가 부실하다 — {reason!r}"
