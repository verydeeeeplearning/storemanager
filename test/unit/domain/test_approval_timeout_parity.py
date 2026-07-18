"""frozen timeout 판독 규칙의 **구현 간 패리티** 센서 (진단 #21).

같은 규칙이 네 지점에 있는데, 그중 만료 청소기만 SQL이라 Python 정본을 공유할 수 없다.
공유가 불가능하면 최소한 **등가성을 테스트로 고정**한다 — 실제로 이 센서가 없던 동안
api 노출 측이 `.isdecimal()`로 느슨해져, 청소기가 만료 종결하는 값에 승인 버튼이 뜨는
발산이 생겼다(쓰기 게이트 덕에 도달은 없었다).

Python 세 지점(`run_state_store`·`run_context`·`approval_action_policy`)은 이제 모두
`parse_frozen_timeout_ms` 하나를 호출하므로 구조적으로 갈라질 수 없다. 남은 축은
SQL ↔ 도메인이고, 이 파일이 그 축을 지킨다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.domain.interfaces.ports.runtime_control import (
    MAX_HITL_APPROVAL_TIMEOUT_MS,
    MIN_HITL_APPROVAL_TIMEOUT_MS,
)
from src.domain.services.approval_action_policy import parse_frozen_timeout_ms

_SWEEPER = Path("src/infrastructure/kernel/approval_expiry.py")
_SQL_PATTERN = re.compile(r"~ '(\^\[1-9\].*?\$)' THEN")

#: 판독이 갈라지기 쉬운 지점들. 과거 실제 발산은 처음 두 개에서 났다.
SPELLINGS = [
    "60000",
    "0060000",
    "٦٠٠٠٠٠",
    " 60000",
    "60000 ",
    "+60000",
    "-60000",
    "60000.0",
    "6e4",
    "",
    "0",
    "59999",
    str(MIN_HITL_APPROVAL_TIMEOUT_MS),
    str(MAX_HITL_APPROVAL_TIMEOUT_MS),
    str(MAX_HITL_APPROVAL_TIMEOUT_MS + 1),
    "9" * 12,
]


def _sweeper_regex() -> re.Pattern[str]:
    """만료 청소기 SQL에서 timeout 판독 정규식을 그대로 읽어온다.

    복사해두면 SQL이 바뀌어도 센서가 눈치채지 못하므로 원본에서 뽑는다.
    """
    source = _SWEEPER.read_text(encoding="utf-8")
    match = _SQL_PATTERN.search(source)
    assert match is not None, (
        f"{_SWEEPER}에서 timeout 판독 정규식을 찾지 못했다 — SQL이 바뀌었다면 "
        "이 센서의 추출 패턴도 함께 갱신해야 한다"
    )
    return re.compile(match.group(1).replace("$", r"\Z"))


def _sweeper_accepts(raw: str) -> bool:
    """SQL 측 판정: 정규식 통과 + BETWEEN 상·하한."""
    if not _sweeper_regex().fullmatch(raw):
        return False
    return MIN_HITL_APPROVAL_TIMEOUT_MS <= int(raw) <= MAX_HITL_APPROVAL_TIMEOUT_MS


@pytest.mark.parametrize("raw", SPELLINGS)
def test_sweeper_sql_and_domain_agree_on_every_spelling(raw: str) -> None:
    """도메인이 받는 값과 청소기가 받는 값이 정확히 같아야 한다.

    도메인이 더 느슨하면: 청소기가 만료 종결 중인 승인에 버튼이 뜬다.
    도메인이 더 엄격하면: 살아있는 승인의 버튼이 사라진다.
    """
    assert (parse_frozen_timeout_ms(raw) is not None) == _sweeper_accepts(raw), (
        f"{raw!r}에서 SQL 청소기와 도메인 판정이 갈라졌다"
    )


def test_the_sweeper_regex_is_still_where_the_sensor_looks() -> None:
    """추출 자체가 조용히 실패해 센서가 무력화되는 것을 막는다."""
    assert _sweeper_regex().fullmatch("60000")
    assert not _sweeper_regex().fullmatch("0060000")
