"""케이스 상세에서 **나가는 길**이 실제로 그 일을 할 수 있는 화면인지 고정한다
(PLAN_54 C1 Phase 4).

🔴 케이스 상세는 나가는 링크가 **0개**였다. *"칠곡점 마진이 표준 대비 4.2%p 낮습니다"* 를
   눌러 들어오면 끝이었고, 그 마진을 자세히 보려면 좌측 네비로 나가 매장 → 마진을 다시
   찾아야 했다. 업무는 "본다 → 파고든다 → 조치한다" 인데 제품이 두 번째에서 끊었다.

🔒 **존재 검사로는 부족하다.** 이 레포는 링크 검증이 통과했는데 F02 가 매출 대시보드를
   가리킨 적이 있다 — `hasOwn(registry, key)` 는 *대상이 실재하는가*만 묻고, 두 화면 다
   렌더되니 눌러 봐도 404 가 안 난다. 그래서 여기서는 세 가지를 함께 본다:

     ① 매핑된 경로에 **실제 page 파일이 있다**
     ② 그 화면이 **선택 매장 쿠키를 읽는다** — 케이스 상세는 이동 전에 매장을 바꾸므로,
        안 읽는 화면으로 보내면 **다른 매장 데이터**를 이 케이스의 것으로 읽게 된다.
        이 실패는 이미 한 번 일어났다(칠곡점 케이스 → 광안점 마진).
     ③ 링크가 없는 기능이 **어떤 것인지 등재돼 있다** — 빈 칸이 의도인지 누락인지를
        코드가 말하게 한다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web"
_FEATURE_SCREENS = _WEB / "lib" / "feature-screens.ts"
_ENTITLEMENTS = _WEB / "lib" / "entitlements.ts"

# 🔒 **일부러 링크가 없는 기능.** F01 케이스는 브리핑에서 왔으므로 브리핑으로
#    돌려보내면 제자리다. 목록으로 못박아 두면, 누가 F03 를 지웠을 때 "의도된 공백"과
#    구별된다 — 문서에 적으면 그 구별이 사라진다.
_INTENTIONALLY_UNLINKED = frozenset({"F01"})


def _strip_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", source)


def _mapped_hrefs() -> dict[str, str]:
    """`FEATURE_SCREENS` 의 href 와 `OPS_SCREEN_HREF` 를 합친 실제 매핑."""
    source = _strip_comments(_FEATURE_SCREENS.read_text(encoding="utf-8"))

    mapping: dict[str, str] = {}
    for feature, href in re.findall(
        r"feature:\s*'(F\d{2})',[\s\S]{0,200}?href:\s*'([^']+)'", source
    ):
        mapping[feature] = href

    ops = re.search(
        r"const\s+OPS_SCREEN_HREF\s*:\s*Record<string,\s*string>\s*=\s*\{([^}]*)\}", source
    )
    assert ops, "`OPS_SCREEN_HREF` 를 찾지 못했다 — 센서가 공허하다"
    for feature, href in re.findall(r"(F\d{2})\s*:\s*'([^']+)'", ops.group(1)):
        mapping[feature] = href
    return mapping


def _all_features() -> set[str]:
    """정본은 `entitlements.ts` 의 기능 라벨표다 — 여기서 목록을 재구성하지 않는다."""
    source = _strip_comments(_ENTITLEMENTS.read_text(encoding="utf-8"))
    return set(re.findall(r"^\s*(F\d{2})\s*:\s*'", source, flags=re.MULTILINE))


def _reads_selected_store(page: Path) -> bool:
    """페이지가 직접 읽거나, **자기가 렌더하는 셸이** 읽으면 참.

    ⚠️ 한 홉을 따라가야 한다. `/store/*` 여섯 장은 전부 `FeatureScreenShell` 에 위임하고
       자기 파일에는 `loadStoreContext` 가 없다 — 페이지만 보면 여섯 장이 전부 위반으로
       잡힌다(실제로 그렇게 잡혔다). 그 거짓 양성을 없애려고 검사를 느슨하게 하면
       진짜 위반도 함께 놓친다.
    """
    source = _strip_comments(page.read_text(encoding="utf-8"))
    if "loadStoreContext" in source:
        return True
    for component in re.findall(r"from\s+'@/components/([A-Za-z0-9_]+)'", source):
        shell = _WEB / "components" / f"{component}.tsx"
        if shell.exists() and "loadStoreContext" in _strip_comments(
            shell.read_text(encoding="utf-8")
        ):
            return True
    return False


def test_the_extraction_is_not_empty() -> None:
    """🔒 열거 0건이면 아래가 전부 공허하게 통과한다."""
    assert len(_all_features()) == 10, f"기능 목록이 10개가 아니다: {sorted(_all_features())}"
    assert len(_mapped_hrefs()) == 9, (
        f"매핑이 9개가 아니다: {_mapped_hrefs()} — F05~F10 여섯 + F02~F04 셋이다."
    )


def test_every_feature_either_has_an_exit_or_is_registered_as_intentional() -> None:
    unlinked = _all_features() - set(_mapped_hrefs())
    assert unlinked == set(_INTENTIONALLY_UNLINKED), (
        f"링크 없는 기능이 {sorted(unlinked)} 다. 등재된 의도적 공백은 "
        f"{sorted(_INTENTIONALLY_UNLINKED)} — 늘었다면 그 기능의 케이스가 막다른 길이고, "
        f"줄었다면 목록을 갱신하라."
    )


def test_every_mapped_screen_exists() -> None:
    for feature, href in _mapped_hrefs().items():
        page = _WEB / "app" / href.lstrip("/") / "page.tsx"
        assert page.exists(), f"{feature} 가 {href} 를 가리키는데 {page} 가 없다"


def test_every_mapped_screen_reads_the_selected_store() -> None:
    """🔴 **이 실패는 이미 일어났다** — 칠곡점 케이스에서 링크를 눌렀더니 광안점 마진이 떴다.

    케이스 상세는 이동 **전에** `POST /api/stores/select` 로 매장을 바꾼다. 목적지가 그
    쿠키를 읽지 않으면 사용자는 **다른 매장의 숫자**를 이 케이스의 것으로 읽는다 —
    404 가 나지 않으므로 눌러 봐도 알 수 없다.
    """
    offenders: list[str] = []
    for feature, href in _mapped_hrefs().items():
        if not _reads_selected_store(_WEB / "app" / href.lstrip("/") / "page.tsx"):
            offenders.append(f"{feature} → {href}")

    assert not offenders, (
        f"선택 매장을 읽지 않는 목적지: {offenders}. 케이스 상세가 이동 전에 매장을 "
        f"바꾸므로, 이 화면들은 **바뀐 매장이 아닌 것**을 그린다."
    )


def test_the_case_detail_actually_uses_the_registry() -> None:
    """🔒 레지스트리가 옳아도 화면이 안 쓰면 아무 의미가 없다."""
    source = _strip_comments(
        (_WEB / "components" / "ManagerCaseDetailSurface.tsx").read_text(encoding="utf-8")
    )
    # import 1 + 이동 1 + 렌더 조건 1 = 3. 🔒 `in` 이 아니라 **개수**로 센다 —
    # `in` 은 "어딘가에 있다" 만 물어, 둘 중 하나를 지워도 초록이다.
    assert source.count("caseScreenHref") == 3, (
        f"케이스 상세의 `caseScreenHref` 사용이 3회(import·이동·렌더 조건)가 아니라 "
        f"{source.count('caseScreenHref')}회다. 이동과 렌더 조건 중 하나만 쓰면 버튼이 "
        f"보이는데 눌러도 안 가거나, 안 보이는데 갈 수 있다."
    )
