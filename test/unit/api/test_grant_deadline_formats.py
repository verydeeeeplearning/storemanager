"""실 공고의 **하이픈 마감일**이 읽기 경로 전체를 지나가는가 (PLAN_54 C9 Phase 1).

## 🔴 무엇이 있었나 (실측 2026-08-23)

수집 쪽은 2026-08-16 에 이미 배웠다 — `bizinfo_source._DEADLINE_FORMATS` 주석:

    🚨 처음엔 `("%Y%m%d",)` 하나였고, 그 가정은 **틀렸다**. 실 키로 기업마당을 처음
    호출한 날 첫 공고에서 바로 깨졌다 — `reqstBeginEndDe`가 `2026-08-01 ~ 2026-08-28`
    처럼 **하이픈**을 쓴다. 대역(stub)으로는 영원히 못 보는 종류의 오류다.

**그 교훈이 읽기 경로로 오지 않았다.** 같은 값을 세 곳이 각자 해석한다:

1. `grants._grant()` — `_optional_text(..., limit=8)`. 10글자면 `InvalidValue` →
   **422**. 공고 하나가 목록 전체를 죽인다.
2. `grants._deadline()` — `len != 8 or not isdigit()` → **조용히 `None`**.
   마감일 없는 공고로 보이고, 마감 임박 알림에서 빠진다.
3. `grant_match.days_to_deadline()` — `strptime(..., "%Y%m%d")` → **`ValueError`**.
   잡는 곳이 없으니 500 이다.

시드는 `YYYYMMDD` 로 심어서 **로컬에서만 초록**이다. 그래서 화면부터 만들면 실 데이터에서
422 를 받고, 그 실패는 화면 결함처럼 보인다.

🔒 이 파일은 **읽기 경로의 세 지점 각각**에 하나씩 단언한다 — 한 곳만 고치면 나머지
   둘이 다른 증상으로 남기 때문이다(422 · 조용한 누락 · 500).
"""

from __future__ import annotations

from datetime import date

import pytest
from src.domain.services.grant_match import (
    GRANT_DEADLINE_FORMATS,
    days_to_deadline,
    parse_apply_end,
)
from src.infrastructure.api.grants import _deadline, _grant

#: 실 기업마당 응답에서 관측된 모양(수집 쪽 주석의 `2026-08-01 ~ 2026-08-28`).
_HYPHENATED = "2026-08-28"
_COMPACT = "20260828"


def _row(apply_end: str) -> dict[str, object]:
    return {
        "external_id": "PBLN-2026-0001",
        "title": "소상공인 경영개선 지원",
        "biz_type": "food",
        "region": "seoul",
        "apply_end": apply_end,
        "source_url": "https://www.bizinfo.go.kr/web/lay1/bbs/S1T122C128/AS/74/view.do",
        "confidence": 0.9,
    }


@pytest.mark.parametrize("apply_end", [_HYPHENATED, _COMPACT])
def test_the_row_mapper_accepts_both_shapes(apply_end: str) -> None:
    """🔴 여기서 막히면 공고 **하나가 목록 전체를 422** 로 만든다."""
    grant = _grant(_row(apply_end))
    assert grant.apply_end == apply_end


@pytest.mark.parametrize(
    ("apply_end", "expected"),
    [(_HYPHENATED, date(2026, 8, 28)), (_COMPACT, date(2026, 8, 28))],
)
def test_the_deadline_reader_sees_both_shapes(apply_end: str, expected: date) -> None:
    """🔴 여기서 `None` 이 되면 **조용히** 마감일 없는 공고가 된다 — 알림에서 빠진다."""
    assert _deadline(apply_end) == expected


@pytest.mark.parametrize("apply_end", [_HYPHENATED, _COMPACT])
def test_the_remaining_days_do_not_explode(apply_end: str) -> None:
    """🔴 여기서 `ValueError` 가 나면 잡는 곳이 없어 500 이다."""
    assert days_to_deadline(apply_end, today=date(2026, 8, 23)) == 5


def test_unknown_shapes_are_still_unknown() -> None:
    """🔒 관대해지는 것과 **삼키는 것**은 다르다.

    수집 쪽 주석이 같은 말을 한다 — *"여러 형식을 받되 모르는 형식은 여전히 예외다."*
    읽기 경로는 예외 대신 `None` 을 쓰지만(공고 하나가 목록을 죽이면 안 된다) **아무
    문자열이나 날짜로 만들지는 않는다.**
    """
    # `상시`(기업마당이 실제로 쓰는 "상시 모집") · 다른 구분자 · 없는 날짜.
    for junk in ("상시", "2026/08/28", "20260832", "", "2026.08.28"):
        assert parse_apply_end(junk) is None, junk
    assert days_to_deadline("상시", today=date(2026, 8, 23)) is None

    # 🔒 **0 을 안 채운 날짜는 읽는다.** `strptime` 이 `%Y-%m-%d` 로 `2026-8-28` 을
    #    받아들이고, 그것은 삼키는 것이 아니라 **읽는 것**이다 — 뜻이 하나로 정해진다.
    assert parse_apply_end("2026-8-28") == date(2026, 8, 28)


def test_the_two_layers_read_the_same_format_list() -> None:
    """🔒 **형식 목록이 하나여야 한다** — 이 결함의 원인이 사본 셋이었다.

    수집(`bizinfo_source`)이 아는 형식과 읽기(`grants`)가 아는 형식이 갈리면, 수집은
    되는데 조회가 422 인 상태가 다시 만들어진다. 그 증상은 화면 결함처럼 보인다.
    """
    from src.infrastructure.agents.batch import bizinfo_source

    assert bizinfo_source._DEADLINE_FORMATS is GRANT_DEADLINE_FORMATS, (
        "수집 쪽이 자기 형식 목록을 따로 들고 있다 — 도메인 정본을 import 하라."
    )
    assert set(GRANT_DEADLINE_FORMATS) == {"%Y-%m-%d", "%Y%m%d"}, (
        f"공고 마감 형식이 {GRANT_DEADLINE_FORMATS} 로 바뀌었다 — 세 지점이 따라오는지 확인하라."
    )
