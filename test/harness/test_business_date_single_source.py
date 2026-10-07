"""서울 영업일(`YYYY-MM-DD`)을 **한 곳에서만** 만드는가.

## 왜 이 센서인가 (실측 2026-08-23)

`web/` 안에서 `Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' })` 를 직접 만드는
자리가 **아홉 군데**였다. 그중 여섯이 *"오늘"* 을 **네 가지 이름**으로 각자 계산했다 —
`seoulToday` · `koreaToday`(×2) · `koreaDate`(×2) · 이름 없는 인라인 하나. 나머지 셋은
월(`koreaMonth`) · 주(`koreaWeek`) · 인스턴트→날짜(`dayOf`) 로, 전부 같은 원시값에서
파생될 수 있는 것들이었다.

당시 아홉 곳이 전부 같은 식이었으므로 **결함은 없었다.** 위험한 것은 다음 사람이다:

🔒 **시간대를 틀려도 오류가 나지 않는다.** `new Date().toISOString().slice(0, 10)` 은
   완벽히 정상인 문자열을 돌려주고 KST 00:00~09:00 에만 하루 전 날짜가 된다. 하루 중
   9시간만 틀리고 15시간은 맞으므로 낮에 확인하면 영원히 정상으로 보이며, 화면에는
   **빈 목록**이 뜬다 — 빈 목록은 렌더에 성공한다. 실제로 2026-08-21 에 시드가 UTC
   날짜로 심어 마진 화면이 `blocked` 였고, 그때 `NOW.date()` 는 한 곳이 아니라 세 곳이었다.

여섯 곳이 같은 값을 만들면 그중 하나만 이렇게 바뀌어도 **그 화면 하나만** 하루씩 밀린다.
다른 다섯이 옳으므로 비교로도 드러나지 않는다.

## 무엇을 검사하는가

1. `en-CA` + `Asia/Seoul` 포맷터를 만드는 파일이 **정확히 하나** — `web/lib/business-date.ts`.
2. 🔒 **양성 대조** — 그 하나를 파서가 실제로 찾아내는가(못 찾으면 1번이 공허하다).
3. 소비자가 실재하는가 — *"파일 하나, 사용자 0명"* 이면 합친 것이 아니라 버린 것이다.
4. 그 파일의 **import 가 0개**인가. 공유 어휘가 무언가를 끌고 오면 그것을 쓰는 클라이언트
   컴포넌트 번들에 서버 전용 의존이 따라 들어간다([[import-pulls-the-whole-file]]).

⚠️ 주석·docstring 을 **먼저 걷어낸다.** 이 계약을 설명하는 글이 같은 낱말을 쓰기 때문에,
   날것으로 세면 설명이 대상 행세를 한다 — 이 레포에서 다섯 번 반복된 실패 모양이다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web"
_SOURCE = "web/lib/business-date.ts"
_SPECIFIER = "@/lib/business-date"

#: 빌드 산출물·의존성은 우리 소스가 아니다.
_SKIP_DIRS = {".next", "node_modules", "coverage", "playwright-report", "test-results"}


def _sources() -> tuple[Path, ...]:
    found = [
        path
        for pattern in ("**/*.ts", "**/*.tsx")
        for path in _WEB.glob(pattern)
        if not _SKIP_DIRS & set(path.relative_to(_WEB).parts)
    ]
    return tuple(sorted(found))


def _strip_comments(text: str) -> str:
    """주석을 지운다 — 문자열 리터럴 안의 `//` 는 건드리지 않는다.

    정규식 한 방으로 하면 `'https://…'` 를 주석 시작으로 읽는다. 그래서 인용 상태를
    들고 한 글자씩 지나간다. 느리지만 이 스위트에서 도는 파일 수는 수백 개다.
    """

    out: list[str] = []
    quote: str | None = None
    index = 0
    size = len(text)
    while index < size:
        char = text[index]
        if quote is not None:
            out.append(char)
            if char == "\\":
                if index + 1 < size:
                    out.append(text[index + 1])
                index += 2
                continue
            if char == quote:
                quote = None
            index += 1
            continue
        if char in "'\"`":
            quote = char
            out.append(char)
            index += 1
            continue
        if text.startswith("//", index):
            end = text.find("\n", index)
            index = size if end == -1 else end
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            index = size if end == -1 else end + 2
            out.append(" ")
            continue
        out.append(char)
        index += 1
    return "".join(out)


#: `Intl.DateTimeFormat('en-CA', …)` — `en-CA` 는 `YYYY-MM-DD` 를 뜻하는 이 레포의 관용이다.
_FORMATTER = re.compile(r"DateTimeFormat\(\s*['\"]en-CA['\"]\s*,")

#: 영업일 **키**를 이루는 세 조각. 셋이 함께 있어야 `YYYY-MM-DD` 가 나온다.
_DATE_PARTS = ("year", "month", "day")


def _option_object(body: str, at: int) -> str:
    """`DateTimeFormat('en-CA', { … })` 의 옵션 객체를 괄호 균형으로 떼어낸다."""

    start = body.find("{", at)
    if start == -1:
        return ""
    depth = 0
    for index in range(start, len(body)):
        if body[index] == "{":
            depth += 1
        elif body[index] == "}":
            depth -= 1
            if depth == 0:
                return body[start : index + 1]
    return body[start:]


def _builds_a_business_date(body: str) -> bool:
    """`en-CA` + 서울 + **연·월·일 전부** 인 포맷터가 있는가.

    🔴 종전에는 `en-CA` 이기만 하면 셌다. 그러자 화면 표기 단일 출처
       (`web/lib/display-date.ts`, PLAN_59 Phase 8)가 걸렸다 — 거기 `en-CA` 는
       **연도만**(`올해인가` 판정)과 **월일만**(차트 축)이라 영업일 키를 만들지
       않는다. 그 둘을 영업일로 세면 이 센서가 지키려던 문장이 흐려진다.

    🔒 그래서 세 조각이 **함께** 있을 때만 영업일로 센다 — 그것이 `YYYY-MM-DD` 를
       만드는 조건이고, 이 센서가 막으려는 것이 바로 그 값의 두 번째 생산자다.
    """

    if "Asia/Seoul" not in body:
        return False
    for match in _FORMATTER.finditer(body):
        options = _option_object(body, match.end())
        if all(f"{part}:" in options.replace(" ", "") for part in _DATE_PARTS):
            return True
    return False


def _formatter_files() -> tuple[str, ...]:
    hits = []
    for path in _sources():
        body = _strip_comments(path.read_text(encoding="utf-8"))
        if _builds_a_business_date(body):
            hits.append(path.relative_to(_ROOT).as_posix())
    return tuple(sorted(hits))


def test_the_detector_tells_a_business_date_from_a_date_part() -> None:
    """🔒 양성·음성 대조 — 탐지기가 넓으면 위 단언이 **없는 결함**에 발화한다."""

    whole = (
        "new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', "
        "year: 'numeric', month: '2-digit', day: '2-digit' })"
    )
    assert _builds_a_business_date(whole)

    # 음성 — 조각만 뽑는 포맷터는 영업일이 아니다. `display-date.ts` 의 `YEAR` 가 앞의 것을 쓴다.
    # 뒤의 것(월·일 조각)은 삭제된 `chartTick` 의 모양이며 탐지기 대조용으로만 남긴다.
    year_only = "new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric' })"
    tick = (
        "new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', "
        "month: '2-digit', day: '2-digit' })"
    )
    assert not _builds_a_business_date(year_only)
    assert not _builds_a_business_date(tick)

    # 음성 — 서울이 아니면 이 센서의 대상이 아니다.
    assert not _builds_a_business_date(
        "new Intl.DateTimeFormat('en-CA', { year: 'numeric', month: '2-digit', day: '2-digit' })"
    )


def test_the_display_single_source_is_not_counted_as_a_business_date() -> None:
    """🔒 **면제가 아니라 사실이다.** 화면 표기 단일 출처가 실재하고, 그것이 영업일을
    만들지 않는다는 것을 못박는다 — 나중에 거기서 연·월·일을 함께 뽑기 시작하면
    이 단언이 먼저 빨개진다.
    """

    display = _ROOT / "web/lib/display-date.ts"
    assert display.exists(), "화면 날짜 단일 출처가 사라졌다 — PLAN_59 Phase 8"
    body = _strip_comments(display.read_text(encoding="utf-8"))
    assert "Asia/Seoul" in body, "화면 표기가 서울 기준이 아니게 됐다"
    assert not _builds_a_business_date(body), (
        f"화면 표기 단일 출처가 영업일 키까지 만들기 시작했다 — `{_SPECIFIER}` 를 쓰라."
    )


def test_the_parser_finds_the_one_we_know_about() -> None:
    """🔒 양성 대조 — 못 찾는 파서는 아래 단언을 **공허하게** 통과시킨다."""

    assert _SOURCE in _formatter_files(), (
        f"`{_SOURCE}` 에서 서울 날짜 포맷터를 못 찾았다 — 파서가 고장 났거나 그 파일이 "
        "다른 방식으로 바뀌었다. 어느 쪽이든 이 센서의 전제가 무너졌다."
    )


def test_only_one_place_builds_a_seoul_business_date() -> None:
    others = [path for path in _formatter_files() if path != _SOURCE]
    assert others == [], (
        "서울 영업일을 만드는 자리가 또 생겼다:\n  "
        + "\n  ".join(others)
        + f"\n\n`{_SPECIFIER}` 의 `seoulToday`/`seoulDate`/`seoulMonth` 를 쓰라. 같은 값을 "
        "여러 곳에서 만들면 그중 하나만 UTC 로 바뀌어도 **그 화면 하나만** 하루씩 밀리고, "
        "나머지가 옳으므로 비교로도 드러나지 않는다."
    )


def test_the_single_source_actually_has_consumers() -> None:
    """*"파일 하나, 사용자 0명"* 이면 합친 것이 아니라 버린 것이다."""

    consumers = [
        path.relative_to(_ROOT).as_posix()
        for path in _sources()
        if path.relative_to(_ROOT).as_posix() != _SOURCE
        and _SPECIFIER in _strip_comments(path.read_text(encoding="utf-8"))
    ]
    assert len(consumers) >= 8, (
        f"`{_SPECIFIER}` 를 쓰는 파일이 {len(consumers)}개뿐이다 — 2026-08-23 통합 시점에 "
        f"9곳이었다. 줄었다면 누군가 자기 계산으로 되돌아간 것이다: {consumers}"
    )


def test_the_single_source_pulls_nothing_with_it() -> None:
    """공유 어휘가 무언가를 끌고 오면 클라이언트 번들이 그것을 함께 받는다."""

    body = _strip_comments((_ROOT / _SOURCE).read_text(encoding="utf-8"))
    imports = [line.strip() for line in body.splitlines() if line.strip().startswith("import ")]
    assert imports == [], (
        f"`{_SOURCE}` 가 무언가를 import 한다: {imports}. 이 파일은 클라이언트 컴포넌트 "
        "다섯 곳이 읽으므로, 서버 전용 의존이 하나만 붙어도 그 페이지들이 런타임에 500 이 "
        "된다 — 타입체크·유닛 테스트는 전부 통과하고 `pnpm --dir web build` 만 잡는다."
    )
    assert "require(" not in body, f"`{_SOURCE}` 가 `require` 를 쓴다 — 위와 같은 이유로 금지."
