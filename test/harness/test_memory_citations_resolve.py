"""`[[슬러그]]` 인용이 레포 안에서 해소되는가 (2026-09-05, MISS-1).

## 🔴 인용이 레포 밖만 가리켰다

`docs/` 의 계획서와 `src/` 의 주석은 실측 기록을 `[[슬러그]]` 로 인용한다. 실측 2026-09-05:
고유 슬러그 **71종**, 인용 **852건**이다. 그런데 그 실물은 이 기계의 에이전트 메모리
저장소에만 있고 레포에는 없었다. 그래서 다른 사람과 다른 에이전트에게 그 인용은
**따라갈 수 없는 문자열**이었다.

증상이 조용하다. 인용은 깨진 링크처럼 보이지 않고 그냥 낯선 낱말로 보인다. 읽는 사람은
자기가 모르는 용어라고 생각하고 넘어가며, 그 문장이 왜 그렇게 쓰였는지의 근거는 함께
사라진다.

## 🔒 이 센서가 보는 것

`docs/agents/memory-index.md` 가 **인용된 슬러그마다 한 줄**을 갖는지 본다. 색인은 본문이
아니고, 본문과 어긋나는지는 이 센서가 재지 못한다. 그것이 전문 이관 대신 색인을 고른 대가다
(이유는 색인 파일 머리말에 있다).

⚠️ **`[[...]]` 는 이 레포에서 두 가지 뜻으로 쓰인다.** OKF 말뭉치의 문서간 링크가 같은
   표기이고(`src/infrastructure/okf/backlinks.py`, 2026-10-07 PLAN_70 B6a 에서 삭제), 핸드북 산문은
   각주 번호를 `[[n]]` 으로
   쓴다. 그래서 케밥 토큰 **셋 이상**만 인용으로 본다. 그렇게 좁히지 않으면 `[[b]]`·`[[n]]`
   같은 것이 인용으로 잡혀 규칙이 오탐에 묻힌다.

🔴 **색인 자신은 인용 원본으로 세지 않는다.** 색인이 슬러그를 담고 있으므로, 그것을 인용으로
   세면 모든 행이 자기 자신에 의해 인용된 것이 되어 아래 낡음 검사가 공허해진다. 이 레포에서
   같은 함정을 두 번 밟았다([[register-gaps-as-sensors]] · 죽은 env 키 사유를 계획서에
   적었을 때).
"""

from __future__ import annotations

import re
import subprocess
from collections import Counter
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_INDEX = _ROOT / "docs" / "agents" / "memory-index.md"

#: 🔒 케밥 토큰 셋 이상. OKF 링크(`[[b]]`)와 핸드북 각주(`[[n]]`)를 인용으로 세지 않는다.
_CITATION = re.compile(r"\[\[([a-z][a-z0-9]*(?:-[a-z0-9]+){2,})\]\]")

#: 색인의 자료 행. 묶음 제목 행(인용 수 칸이 빈 행)은 잡히지 않는다.
_INDEX_ROW = re.compile(r"^\|\s*`([a-z0-9-]+)`\s*\|\s*\d+\s*\|\s*(.*?)\s*\|\s*$", re.M)

#: 인용 규약이 쓰이지 않는 트리. `archive/` 는 핸드북, `web/`·`e2e/` 는 제품 표면이다.
_OUT_OF_SCOPE = ("archive/", "web/", "e2e/")


def _tracked_text_files() -> list[str]:
    """추적 중인 `.md`·`.py` 중 인용 규약이 사는 것.

    🔒 `-z` 로 읽는다. 이 레포에는 한글·공백 경로가 409개 있고, 그것 없이는 `git ls-files`
       가 경로를 따옴표로 감싸 파일을 열지 못한다(`AGENTS.md` 검색 규약).

    🔴 **추적 중인 파일만 본다. 그래서 `git add` 전의 전체 실행은 이 규칙에 대해 초록이다**
       (실측 2026-09-06). 새 파일에 인용을 쓰고 커밋 전에 전체 스위트를 돌리면 통과하는데,
       커밋한 뒤 CI 에서 같은 스위트가 빨개진다. 원인이 코드가 아니라 **추적 여부**라서
       실패 메시지만으로는 그 차이가 보이지 않는다. 인용을 새로 쓴 파일이 있으면
       `git add` 를 먼저 하고 이 센서를 돌려라([[green-without-its-scope-is-not-evidence]]).
    """
    listed = subprocess.run(  # noqa: S603
        ["git", "ls-files", "-z"],  # noqa: S607
        capture_output=True,
        cwd=_ROOT,
        check=True,
    ).stdout
    nul = bytes(1)
    paths = [chunk.decode("utf-8") for chunk in listed.split(nul) if chunk]
    index_relative = _INDEX.relative_to(_ROOT).as_posix()
    return [
        path
        for path in paths
        if path.endswith((".md", ".py"))
        and not path.startswith(_OUT_OF_SCOPE)
        and path != index_relative  # 🔴 색인은 인용 원본이 아니다
    ]


def _citations() -> Counter[str]:
    """슬러그 → 인용 횟수. 판정을 함수로 뽑아 규칙과 대조가 같은 것을 부르게 한다."""
    found: Counter[str] = Counter()
    for relative in _tracked_text_files():
        text = (_ROOT / relative).read_text(encoding="utf-8", errors="replace")
        found.update(_CITATION.findall(text))
    return found


def _index_rows() -> dict[str, str]:
    """색인이 가진 (슬러그 → 한 줄 요약)."""
    return {slug: summary for slug, summary in _INDEX_ROW.findall(_INDEX.read_text("utf-8"))}


def test_both_sides_are_actually_read() -> None:
    """🔒 양성 대조. 한쪽이 비면 아래 규칙이 공허하게 통과한다."""
    citations = _citations()
    assert len(citations) >= 60, (
        f"고유 슬러그를 {len(citations)}종만 읽었다(실측 2026-09-05: 71). 탐색이 깨졌다"
    )
    assert sum(citations.values()) >= 700, (
        f"인용을 {sum(citations.values())}건만 읽었다(실측 2026-09-05: 852)"
    )
    rows = _index_rows()
    assert len(rows) >= 60, f"색인에서 행을 {len(rows)}개만 읽었다. 표 형식이 바뀌었다"


def test_the_citation_pattern_does_not_catch_the_okf_link_syntax() -> None:
    """🔒 음성 대조. **같은 표기를 쓰는 제품 기능**을 인용으로 세면 안 된다.

    🔴 `[[...]]` 는 OKF 말뭉치의 문서간 링크 표기이기도 하다. 좁히지 않고 세면 `[[b]]`·
       `[[x]]`·`[[n]]` 같은 것이 슬러그로 잡혀 색인에 없는 이름이 11개 생기고, 규칙은
       고쳐야 할 것 대신 오탐을 보고한다. 실제로 처음 잰 82종 중 10종이 그것이었다.
    """
    assert _CITATION.findall("[[grep-shaped-conclusions]]") == ["grep-shaped-conclusions"]
    assert _CITATION.findall("[[b]] [[n]] [[link]] [[other]]") == [], "OKF 링크를 인용으로 센다"
    assert _CITATION.findall("[[two-token]]") == [], "토큰 둘짜리는 인용 규약이 아니다"


def test_the_index_is_not_its_own_source() -> None:
    """🔒 음성 대조. 색인이 인용 원본에 섞이면 아래 낡음 검사가 공허해진다."""
    scanned = _tracked_text_files()
    assert _INDEX.relative_to(_ROOT).as_posix() not in scanned, (
        "색인 자신이 인용 원본에 들어 있다 - 모든 행이 스스로에 의해 인용된 것이 된다."
    )
    assert any(path.startswith("docs/plans/") for path in scanned), "계획서를 하나도 안 읽는다"


def test_every_cited_slug_has_a_row_in_the_index() -> None:
    """🚨 **정본 RED**: 인용된 슬러그는 레포 안에서 무엇을 주장하는지 읽을 수 있어야 한다.

    🔴 실측 2026-09-05(MISS-1). 852건의 인용이 전부 레포 밖만 가리켰다. 깨진 링크와 달리
       증상이 없다 - 읽는 사람은 낯선 낱말이라고 생각하고 넘어가고, 그 문장이 왜 그렇게
       쓰였는지의 근거는 함께 사라진다.

    인용을 새로 쓸 때 할 일은 하나다. `docs/agents/memory-index.md` 에 그 슬러그가 무엇을
    주장하는지 한 줄로 적는다.
    """
    dangling = sorted(set(_citations()) - set(_index_rows()))
    assert not dangling, (
        f"색인에 행이 없는 인용: {dangling}. "
        "`docs/agents/memory-index.md` 에 한 줄 요약과 함께 등재하라."
    )


def test_the_index_does_not_outlive_the_citations() -> None:
    """🚨 **정본 RED**: 아무도 인용하지 않는 행이 색인에 남으면 안 된다.

    🔴 색인은 인용을 따라가라고 있는 것이지 메모리 저장소의 사본이 아니다. 인용이 사라진
       행을 남기면 그만큼 이 파일이 저장소를 흉내 내기 시작하고, 그때부터 갈라진다.
    """
    stale = sorted(set(_index_rows()) - set(_citations()))
    assert not stale, (
        f"아무도 인용하지 않는 색인 행: {stale}. 인용이 사라졌다면 행도 지워라 - "
        "이 파일은 메모리 저장소의 사본이 아니라 인용의 색인이다."
    )


def test_every_index_row_says_something() -> None:
    """🔒 요약이 비면 행은 있는데 따라갈 것이 없다. 등재가 아니라 은폐다."""
    empty = sorted(slug for slug, summary in _index_rows().items() if len(summary) < 10)
    assert not empty, f"한 줄 요약이 비었거나 너무 짧은 행: {empty}"


#: 색인 행이 주장하는 인용 수. 위 `_INDEX_ROW` 는 이 칸을 버리므로 따로 읽는다.
_INDEX_COUNT = re.compile(r"^\|\s*`([a-z0-9-]+)`\s*\|\s*(\d+)\s*\|", re.M)

#: 머리말이 주장하는 총계.
_HEADER_TOTALS = re.compile(r"고유 슬러그 \*\*(\d+)종\*\*, 인용 \*\*(\d+)건\*\*")


def _index_counts() -> dict[str, int]:
    """색인이 적은 (슬러그 → 인용 수)."""
    return {slug: int(count) for slug, count in _INDEX_COUNT.findall(_INDEX.read_text("utf-8"))}


def test_the_index_counts_match_the_citations() -> None:
    """🚨 **정본 RED**: 색인이 적은 인용 수가 실물과 같아야 한다.

    🔴 실측 2026-09-06. 73행 중 **11행**의 숫자가 틀려 있었다(1~3 씩 어긋남). 인용이 늘 때
       행은 더하면서 숫자는 갱신하지 않으니 조용히 벌어진다. 아무도 그 칸을 재지 않았다.

    🔒 이 숫자는 *"이 근거가 얼마나 넓게 쓰이는가"* 를 말한다. 틀리면 읽는 사람이 영향
       범위를 잘못 가늠하고, 특히 **작다고 적힌 것을 가볍게 지운다.**

    ⚠️ 손으로 세지 않는다. `_citations()` 가 규칙·대조가 함께 쓰는 판정이고, 이 대조는
       그것을 그대로 부른다([[register-is-not-falsifiable]] 과 같은 부류다 - 적어 둔 수는
       주장이지 측정이 아니다).
    """
    actual = _citations()
    claimed = _index_counts()
    wrong = sorted(
        f"{slug}: 색인 {count} / 실제 {actual.get(slug, 0)}"
        for slug, count in claimed.items()
        if actual.get(slug, 0) != count
    )
    assert not wrong, (
        f"색인의 인용 수가 실물과 다르다: {wrong}. 색인을 실측으로 고쳐라 - "
        "이 칸은 손으로 세는 것이 아니라 이 센서가 재는 것이다."
    )


def test_the_header_totals_match_the_rows() -> None:
    """🔒 머리말의 총계도 같은 실물을 가리켜야 한다. 표는 맞는데 총계만 낡는 일이 흔하다."""
    match = _HEADER_TOTALS.search(_INDEX.read_text("utf-8"))
    assert match, (
        "머리말에서 총계 문장을 못 찾았다. 문장을 지웠다면 이 대조도 함께 지워라 - "
        "찾지 못하는 센서는 아무것도 지키지 않는다."
    )

    actual = _citations()
    slugs, cites = int(match.group(1)), int(match.group(2))
    assert slugs == len(actual), (
        f"머리말은 슬러그 {slugs}종이라 적었지만 실제는 {len(actual)}종이다"
    )
    assert cites == sum(actual.values()), (
        f"머리말은 인용 {cites}건이라 적었지만 실제는 {sum(actual.values())}건이다"
    )
