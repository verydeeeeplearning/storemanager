"""진입점 문서가 **실재하지 않는 경로**를 광고하지 않는가 (2026-09-05).

## 🔴 무엇이 어긋나 있었나

`README.md:7` 은 아키텍처를 소개하면서 `src/domain/interfaces/ports.py` 를 contract-first
의 근거로 들었다. 그 파일은 없다. 실물은 `src/domain/interfaces/ports/` **패키지**이며,
`AGENTS.md` 는 그 사실을 정확히 적고 있었다. 즉 같은 레포의 두 진입점이 서로 다른 것을
가리켰고, 둘 다 사람이 먼저 여는 문서다. `CONTRIBUTING.md` 도 같은 이름을 세 번 더 썼다.

이 결함은 조용하다. 경로를 읽은 사람은 파일을 열지 못하고, 그 실패는 *"내가 잘못 찾았다"*
처럼 보인다. 문서가 틀렸다는 결론에 도달하기까지 한 단계가 더 필요하다.

## 🔒 이 센서가 보는 것

진입점 문서에서 **백틱으로 감싼 레포 경로**만 본다. 확장자가 붙은 것만 세므로 산문 속의
디렉터리 언급이나 개념어는 대상이 아니다.

⚠️ **취소선(`~~경로~~`)은 제외한다.** `TESTING.md` 는 제거된 테스트를
*"~~경로~~ (PLAN_44 제거 → PLAN_45 인수)"* 형태로 기록한다. 그것은 살아 있는 인용이
아니라 **지웠다는 기록**이므로, 세면 오탐이 24건 나온다(실측 2026-09-05, 처음에 그렇게
세었다).

⚠️ **문맥이 다른 뿌리를 가리키는 경우가 있다.** `AGENTS.md` 는 `archive/mobile/` 을 설명하며
`app/index.tsx` 를 쓰는데, 그 경로는 그 디렉터리 기준이다. 이런 자리는 아래 등재에 이유와
함께 적는다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

_ENTRY_POINTS = (
    "AGENTS.md",
    "CLAUDE.md",
    "README.md",
    "CONTRIBUTING.md",
    "docs/HARNESS_PROTOCOL.md",
    "TESTING.md",
)
"""사람과 에이전트가 먼저 여는 문서. 여기의 경로는 곧 탐색의 출발점이 된다."""

_CITED_PATH = re.compile(
    r"`([A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)+"
    r"\.(?:py|md|ts|tsx|mjs|json|yml|yaml|sql|toml))`"
)
_STRUCK_THROUGH = re.compile(r"~~[^~]*~~")

_PATHS_RESOLVED_AGAINST_ANOTHER_ROOT = {
    "app/index.tsx": (
        "`AGENTS.md` 가 `archive/mobile/` 을 설명하는 문맥에서 쓴다. 실물은 "
        "`archive/mobile/app/index.tsx` 이며 존재한다."
    ),
    "docs/release/plan71/HANDOFF_next_agent_20261019.md": (
        "`AGENTS.md` 라우팅 표가 W 작업 트리 문서를 가리킨다. 실물은 "
        "`C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/` 아래에 있다."
    ),
    "docs/release/plan76/HANDOFF_next_agent_20261101.md": (
        "`AGENTS.md` 라우팅 표가 W 작업 트리 문서를 가리킨다. 실물은 "
        "`C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/` 아래에 있다."
    ),
}
"""레포 루트가 아니라 문맥이 정한 다른 뿌리를 기준으로 읽는 경로.

🔒 면제가 아니라 **이유를 붙인 등재**다. 실물이 어디 있는지 적지 않으면 다음 사람이
   같은 자리에서 다시 멈춘다.
"""


def _live_citations(text: str) -> list[str]:
    """살아 있는 경로 인용. 취소선 구간은 제거된 기록이므로 뺀다."""
    found: list[str] = []
    for line in text.splitlines():
        for match in _CITED_PATH.finditer(_STRUCK_THROUGH.sub("", line)):
            found.append(match.group(1))
    return found


def _dangling_citations() -> list[str]:
    missing: list[str] = []
    for name in _ENTRY_POINTS:
        document = _ROOT / name
        if not document.exists():
            continue
        text = document.read_text(encoding="utf-8", errors="replace")
        for cited in _live_citations(text):
            if cited in _PATHS_RESOLVED_AGAINST_ANOTHER_ROOT:
                continue
            if not (_ROOT / cited).exists():
                missing.append(f"{name}: {cited}")
    return sorted(set(missing))


def test_the_citation_scan_actually_reads_the_documents() -> None:
    """🔒 양성 대조. 인용을 하나도 못 읽으면 아래 규칙이 공허하게 통과한다."""
    total = 0
    for name in _ENTRY_POINTS:
        document = _ROOT / name
        assert document.exists(), f"{name} 이 없다. 진입점 목록이 낡았다"
        total += len(_live_citations(document.read_text(encoding="utf-8", errors="replace")))
    assert total >= 100, f"진입점 문서에서 경로 인용을 {total}개만 읽었다. 정규식이 깨졌다"


def test_the_strikethrough_filter_keeps_live_citations() -> None:
    """🔒 음성·양성 대조. 필터가 너무 넓으면 살아 있는 인용까지 지운다."""
    both = "산 것은 `src/main.py` 이고 지운 것은 ~~`test/gone.py`~~ (제거)."
    assert _live_citations(both) == ["src/main.py"], (
        "취소선 필터가 살아 있는 인용을 함께 지우거나, 지운 기록을 살려 낸다."
    )
    assert _live_citations("경로가 없는 줄이다.") == [], "없는 인용을 만들어 낸다."
    assert _live_citations("`docs/plans/`") == [], (
        "확장자 없는 디렉터리를 경로 인용으로 센다. 규칙이 너무 넓다."
    )


def test_no_entry_point_cites_a_path_that_does_not_exist() -> None:
    """🚨 **정본 RED**: 진입점 문서가 없는 파일을 가리키면 안 된다.

    경로를 읽은 사람은 파일을 열지 못하고, 그 실패는 *"내가 잘못 찾았다"* 처럼 보인다.
    문서가 틀렸다는 결론에 이르기까지 한 단계가 더 필요하므로, 이 종류의 오류는 오래 산다.
    """
    dangling = _dangling_citations()
    assert not dangling, (
        f"진입점 문서가 실재하지 않는 경로를 가리킨다: {dangling}. "
        "경로를 실물에 맞추거나, 다른 뿌리를 기준으로 읽어야 한다면 실물 위치와 함께 "
        "`_PATHS_RESOLVED_AGAINST_ANOTHER_ROOT` 에 등재하라."
    )


def test_the_other_root_register_does_not_outlive_the_citation() -> None:
    """🔒 인용이 사라졌는데 등재가 남으면, 같은 경로가 다시 깨져도 조용히 통과한다."""
    cited: set[str] = set()
    for name in _ENTRY_POINTS:
        document = _ROOT / name
        if document.exists():
            cited.update(_live_citations(document.read_text(encoding="utf-8", errors="replace")))
    stale = sorted(set(_PATHS_RESOLVED_AGAINST_ANOTHER_ROOT) - cited)
    assert not stale, (
        f"등재된 경로가 더 이상 인용되지 않는다: {stale}. "
        "`_PATHS_RESOLVED_AGAINST_ANOTHER_ROOT` 에서 지워라."
    )
