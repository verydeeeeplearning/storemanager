"""브리핑 매장 수를 **한 곳에서만** 센다 (PLAN_54 C1 Phase 1).

🔴 **왜 필요한가** (2026-08-21 실측). 한 화면군의 두 장이 정상 매장 수를 다르게 말했다:

     `/today`         "매장 12곳 중 3곳만 확인하면 됩니다."   ← 9곳이 정상
     `/notifications` "정상 운영 매장 12곳 …"                 ← 12곳이 정상

   각자 렌더에 성공하고 각자만 보면 멀쩡하다. **나란히 놓아야** 보이는 결함이라, 화면
   테스트를 화면마다 따로 쓰는 것으로는 못 잡는다 — 두 테스트가 각자의 문장을 그대로
   적어 두면 둘 다 초록이면서 서로 다른 말을 한다.

🔒 그래서 두 가지를 함께 건다:
   ① `briefing-scope.ts` 를 흔들면 **두 화면의 렌더 테스트가 함께** 빨개진다
      (`BriefingBoard.test.tsx` · `InboxInfoPanel.test.tsx` — 뮤테이션 1회로 실증했다).
   ② 그리고 **아무도 그 밖에서 다시 세지 않는다** — 그것이 이 파일이다.

⚠️ ①만 있으면 새 화면이 자기 셈을 들고 나타나는 것을 막지 못한다. ②만 있으면 셈이
   한 곳이어도 그 셈이 틀린 것을 막지 못한다. 둘이 짝이다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web"
_SINGLE_SOURCE = _WEB / "lib" / "briefing-scope.ts"

# 이 셈을 하는 표현들. 하나라도 `briefing-scope.ts` 밖에 나타나면 셈이 갈린 것이다.
_COUNTING_EXPRESSIONS = (
    "store_scope.length",
    "normal_summary.store_count",
    "normal_summary?.store_count",
)

_SEARCHED = ("*.ts", "*.tsx")
_SKIP_DIRS = {"node_modules", ".next", "api"}


def _web_sources() -> list[Path]:
    found: list[Path] = []
    for pattern in _SEARCHED:
        for path in _WEB.rglob(pattern):
            if any(part in _SKIP_DIRS for part in path.parts):
                continue
            # 테스트는 일부러 옛 필드를 짚어 "더 이상 말하지 않는다"를 단언한다.
            if path.name.endswith((".test.ts", ".test.tsx")):
                continue
            found.append(path)
    return found


def _strip_comments(source: str) -> str:
    """⚠️ 설명은 대상 안에 산다 — 이 레포의 주석은 옛 필드명을 그대로 인용한다."""
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", source)


def test_the_search_surface_is_not_empty() -> None:
    """🔒 열거 0건이면 아래 검사는 전부 공허하다."""
    sources = _web_sources()
    assert len(sources) > 100, f"웹 소스를 {len(sources)}개밖에 못 찾았다 — 탐색이 죽었다"
    assert _SINGLE_SOURCE in sources


def test_the_counting_expressions_live_only_in_the_single_source() -> None:
    body = _strip_comments(_SINGLE_SOURCE.read_text(encoding="utf-8"))
    # 🔒 양성 대조 — 정본 자신이 그 셈을 하고 있어야 한다. 안 그러면 "아무 데도 없다"가
    #    되어 아래 차집합이 공허하게 통과한다.
    assert "store_scope.length" in body, (
        "`briefing-scope.ts` 가 더 이상 `store_scope.length` 로 세지 않는다 — "
        "정본이 옮겨 갔다면 이 센서의 대상도 함께 옮겨라."
    )

    offenders: dict[str, list[str]] = {}
    for path in _web_sources():
        if path == _SINGLE_SOURCE:
            continue
        source = _strip_comments(path.read_text(encoding="utf-8"))
        hits = [expr for expr in _COUNTING_EXPRESSIONS if expr in source]
        if hits:
            offenders[str(path.relative_to(_ROOT))] = hits

    assert not offenders, (
        f"매장 수를 `briefing-scope.ts` 밖에서 다시 센다: {offenders}. "
        f"셈이 둘이면 두 화면이 다른 숫자를 말하게 되고, 그 어긋남은 두 화면을 나란히 "
        f"놓아야 보인다 — 화면별 테스트는 둘 다 초록인 채로 서로 다른 말을 한다."
    )


def test_both_screens_render_from_the_single_source() -> None:
    """🔒 셈이 한 곳이어도 **화면이 그것을 안 쓰면** 아무 의미가 없다."""
    for relative in (
        "web/components/BriefingBoard.tsx",
        "web/components/InboxInfoPanel.tsx",
    ):
        source = _strip_comments((_ROOT / relative).read_text(encoding="utf-8"))
        assert "briefing-scope" in source, f"{relative} 가 단일 출처를 부르지 않는다"

    # 두 화면의 렌더 테스트가 실재해야 뮤테이션이 둘을 함께 빨갛게 만든다.
    for relative in (
        "web/components/BriefingBoard.test.tsx",
        "web/components/InboxInfoPanel.test.tsx",
    ):
        assert (_ROOT / relative).exists(), (
            f"{relative} 가 없다 — 단일 출처를 흔들어도 그 화면은 조용하다."
        )
