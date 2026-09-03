"""세션마다 **자동으로 적재되는** 지침의 총량과 라우팅 무결성 센서.

## 왜 이 센서가 필요한가

Claude Code 는 `CLAUDE.md` 와 그것이 `@` 로 import 하는 파일을 **세션마다 전량 적재**한다.
그래서 이 사슬에 문단을 더하는 일은 문서 작업처럼 보이지만 실제로는 **모든 세션의 시작
비용을 올리는 일**이다. 그리고 그 비용은 아무 곳에도 표시되지 않는다.

🔴 **실제로 그렇게 자랐다.** 2026-09-03 이전 `AGENTS.md` 는 60,353 bytes 였고 그 중 399행이
E2E 실측 상세였다. 그 내용은 테스트를 실제로 돌릴 때만 필요한데, 문서를 열지 않는 세션까지
전부 그것을 실었다. `docs/HARNESS_PROTOCOL.md`(9,590 bytes)도 `@import` 로 함께 실렸다.

그래서 구조를 둘로 나눴다. 계층 1 은 `CLAUDE.md` → `AGENTS.md` 라우터이고, 계층 2 는
`docs/agents/*.md` 와 `docs/HARNESS_PROTOCOL.md` 이며 **경로로만 참조한다.**

## 이 파일이 고정하는 것

1. 자동 적재 사슬의 총 바이트가 예산 안에 있다.
2. 라우터가 가리키는 경로가 전부 실재한다. 끊어진 경로는 *"열지 않아도 되는 것"* 과
   구별되지 않으므로 조용히 무시된다.
3. `docs/agents/` 의 모든 문서가 라우터에서 도달 가능하다. 표에 없는 문서는 `e2e:live` 가
   그랬듯 **아무도 열지 않는다**([[register-gaps-as-sensors]]).

⚠️ **이 센서가 닿지 못하는 곳이 있다.** 사용자 메모리 색인(`~/.claude/.../MEMORY.md`)도
세션마다 적재되지만 레포 바깥이라 여기서 잴 수 없다([[sensor-cannot-reach-across-the-boundary]]).
그 파일의 규약은 자기 머리말이 스스로 적는다.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_ENTRY = Path("CLAUDE.md")

#: 자동 적재 사슬의 총 바이트 상한.
#:
#: 🔒 이 숫자는 API 한계가 아니라 **우리가 정한 예산**이다([[whose-limit-is-this]]).
#: 2026-09-03 분할 직후 실측은 12,992 bytes 였고, 여기에 약 54% 여유를 뒀다. 이것이
#: 빨개지면 답은 "상한을 올린다"가 아니라 **"그 문단을 계층 2 로 내린다"** 이다.
_BUDGET_BYTES = 20_000

#: `@import` 를 따라가는 최대 깊이. Claude Code 자신의 한계와 맞춘다.
_MAX_DEPTH = 5

#: 라우팅 표에서 경로를 뽑는 패턴. 백틱 안의 레포 상대 경로만 본다.
_PATH_IN_BACKTICKS = re.compile(r"`((?:docs|test|src|web|e2e|scripts)/[^`\s]+?\.(?:md|py|ts))`")

#: 계층 2 문서가 사는 곳.
_TIER2_DIR = Path("docs/agents")


def _imports(path: Path) -> list[Path]:
    """`@경로` 한 줄로 적힌 import 를 뽑는다."""
    found: list[Path] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("@"):
            continue
        target = stripped[1:].strip()
        if not target:
            continue
        # 🔒 `resolve()` 를 쓰지 않는다 — 절대경로가 되면 아래 사전의 키가 레포 상대경로와
        # 어긋나고, 그러면 양성 대조가 *"import 를 안 했다"* 로 오진한다(실측).
        candidate = Path(os.path.normpath(path.parent / target))
        found.append(candidate if candidate.is_file() else Path(target))
    return found


def _auto_loaded() -> dict[str, int]:
    """자동 적재되는 파일 -> 바이트. 진입점부터 `@import` 를 재귀로 따라간다."""
    sizes: dict[str, int] = {}
    frontier = [(_ENTRY, 0)]
    while frontier:
        current, depth = frontier.pop()
        if depth > _MAX_DEPTH or not current.is_file():
            continue
        key = current.as_posix()
        if key in sizes:
            continue
        sizes[key] = current.stat().st_size
        frontier.extend((child, depth + 1) for child in _imports(current))
    return sizes


def _router_text() -> str:
    return Path("AGENTS.md").read_text(encoding="utf-8")


def _referenced_paths(text: str) -> list[str]:
    return sorted(set(_PATH_IN_BACKTICKS.findall(text)))


def _dangling(paths: list[str]) -> list[str]:
    return [p for p in paths if not Path(p).exists()]


def test_the_scanner_actually_sees_the_chain() -> None:
    """🔒 양성 대조 — 아래 예산 단언이 *"파일을 하나도 못 찾았다"* 로 공허해지지 않게.

    ⚠️ `sum(...) <= 예산` 은 스캐너가 0개를 훑어도 통과한다. 실제 구성을 먼저 본다.
    """
    sizes = _auto_loaded()
    assert "CLAUDE.md" in sizes, f"진입점을 못 읽었다: {sorted(sizes)}"
    assert "AGENTS.md" in sizes, (
        f"`CLAUDE.md` 가 `AGENTS.md` 를 import 하지 않는다: {sorted(sizes)}\n"
        "import 를 지웠다면 공통 지침이 **어느 세션에도 적재되지 않는다.**"
    )
    assert sum(sizes.values()) > 1_000, f"합계가 비현실적으로 작다: {sizes}"


def test_auto_loaded_context_stays_within_budget() -> None:
    """🚨 **본문** — 세션마다 실리는 지침의 총량이 예산을 넘지 않는다.

    🥇 이것이 빨개졌다면 계층 1 에 문단을 더한 것이다. 할 일은 상한을 올리는 것이 아니라,
    그 문단을 `docs/agents/` 로 내리고 `AGENTS.md` 라우팅 표에 **언제 여는가** 한 줄을
    더하는 것이다.
    """
    sizes = _auto_loaded()
    total = sum(sizes.values())
    breakdown = "\n  ".join(f"{name}: {size:,} bytes" for name, size in sorted(sizes.items()))

    assert total <= _BUDGET_BYTES, (
        f"자동 적재 지침이 예산을 넘었다: {total:,} > {_BUDGET_BYTES:,} bytes\n  {breakdown}\n\n"
        "🔴 이 사슬은 **모든 세션**이 전량 싣는다. 특정 작업에서만 필요한 내용이라면 "
        "`docs/agents/` 로 내리고 `AGENTS.md` 의 라우팅 표에 트리거 한 줄을 더하라.\n"
        "⚠️ `@import` 를 새로 추가하는 것은 곧 그 파일을 매 세션 싣는 것이다."
    )


def test_every_path_the_router_names_exists() -> None:
    """라우터가 가리키는 경로가 전부 실재한다.

    🔴 끊어진 경로는 오류를 내지 않는다. 그냥 **아무도 열지 않는 문서**가 되고, 그것은
    *"열 필요가 없다"* 와 화면상 구별되지 않는다.
    """
    referenced = _referenced_paths(_router_text())
    assert len(referenced) >= 8, (
        f"라우터에서 경로를 {len(referenced)}개밖에 못 찾았다: {referenced}\n"
        "표 형식을 바꿨다면 이 센서의 `_PATH_IN_BACKTICKS` 를 함께 고쳐라 — 그러지 않으면 "
        "이 파일이 **아무것도 검사하지 않으면서 초록**이 된다."
    )

    dangling = _dangling(referenced)
    assert dangling == [], (
        "AGENTS.md 가 실재하지 않는 경로를 가리킨다:\n  " + "\n  ".join(dangling) + "\n\n"
        "파일을 옮겼다면 라우팅 표의 그 행도 함께 고쳐라."
    )


def test_a_dangling_route_is_actually_reported() -> None:
    """🔒 음성 대조 — 위 단언이 *"무엇이든 통과"* 가 아님을 **같은 로직으로** 보인다.

    ⚠️ 파일을 건드리지 않는다. 문자열 사본으로만 검사한다.
    """
    fabricated = _referenced_paths("`docs/agents/이런파일은없다.md` 를 연다")
    assert fabricated == ["docs/agents/이런파일은없다.md"], (
        f"패턴이 경로를 못 뽑았다: {fabricated} — 본문 단언이 공허하다."
    )
    assert _dangling(fabricated) == fabricated, "없는 경로를 검사가 잡아내지 못했다."


def test_every_tier2_doc_is_reachable_from_the_router() -> None:
    """계층 2 문서는 전부 라우터에 이름이 있어야 한다.

    🔴 표에 없는 문서는 **자동 적재도 안 되고 아무도 열지도 않아** 영원히 조용하다.
    `e2e:live` 스위트가 정확히 그 상태로 엿새를 보냈다([[register-gaps-as-sensors]]).
    """
    docs = sorted(p.as_posix() for p in _TIER2_DIR.glob("*.md"))
    assert len(docs) >= 3, f"계층 2 문서를 {len(docs)}개밖에 못 찾았다: {docs}"

    router = _router_text()
    unreachable = [d for d in docs if d not in router]
    assert unreachable == [], (
        "라우터에서 도달할 수 없는 계층 2 문서가 있다:\n  " + "\n  ".join(unreachable) + "\n\n"
        "🔴 이 문서들은 자동 적재되지 않으므로, 라우팅 표에 없으면 읽히지 않는다. "
        "표에 *언제 이것을 여는가* 와 함께 한 줄 더하라. 지우는 것으로 초록을 만들지 마라."
    )
