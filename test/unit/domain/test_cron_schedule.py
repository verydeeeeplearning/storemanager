"""cron 판정 — 자동화 일정이 **실제로 그 시각에** 걸리는가 (PLAN_60 P2.7 · 진단 A4).

## 왜 이 테스트가 촘촘해야 하나

`automation_registry.cron_expr` 는 여태 **저장만 되고 읽힌 적이 없다.** 자동화 스케줄러가
그것을 처음 읽는 순간, 이 판정이 틀리면 증상은 둘 다 조용하다:

| 틀리는 방향 | 사용자가 보는 것 |
|---|---|
| 안 걸려야 할 때 걸린다 | 자동화가 **하루에 여러 번** 승인 요청을 낸다 |
| 걸려야 할 때 안 걸린다 | 자동화가 **영원히 안 돈다** — 오류가 아니라 침묵이다 |

⚠️ 뒤쪽이 특히 나쁘다. *"아직 트리거될 일이 없었다"* 와 구별되지 않는다.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.cron_schedule import cron_matches, parse_cron


def _at(month: int, day: int, hour: int, minute: int) -> datetime:
    """2026년 기준. 🔒 요일이 확정된 날짜를 쓴다 — 2026-08-31 은 **월요일**이다."""
    return datetime(2026, month, day, hour, minute)


@pytest.mark.parametrize(
    ("expr", "moment", "expected"),
    [
        ("* * * * *", _at(8, 31, 9, 0), True),
        ("0 9 * * *", _at(8, 31, 9, 0), True),
        ("0 9 * * *", _at(8, 31, 9, 1), False),
        ("0 9 * * *", _at(8, 31, 10, 0), False),
        ("*/15 * * * *", _at(8, 31, 9, 15), True),
        ("*/15 * * * *", _at(8, 31, 9, 20), False),
        ("0 9-18 * * *", _at(8, 31, 18, 0), True),
        ("0 9-18 * * *", _at(8, 31, 19, 0), False),
        ("0 9 1,15 * *", _at(8, 15, 9, 0), True),
        ("0 9 1,15 * *", _at(8, 16, 9, 0), False),
        # 요일: cron 은 일=0 이고 2026-08-31 은 **월요일**(=1)이다.
        ("0 9 * * 1", _at(8, 31, 9, 0), True),
        ("0 9 * * 0", _at(8, 31, 9, 0), False),
        ("0 9 * 8 *", _at(8, 31, 9, 0), True),
        ("0 9 * 7 *", _at(8, 31, 9, 0), False),
    ],
)
def test_matching(expr: str, moment: datetime, expected: bool) -> None:
    assert cron_matches(expr, moment) is expected


def test_day_and_weekday_are_or_not_and() -> None:
    """🔴 표준 cron 의 함정 — 일과 요일이 **둘 다** 지정되면 OR 다.

    ⚠️ AND 로 읽으면 `0 9 1 * 1`(1일 **또는** 월요일)이 *"1일이면서 월요일인 날"* 이 되어
    몇 년에 한 번만 발화한다. 그리고 그 증상은 *"자동화가 안 돈다"* 하나뿐이다.
    """
    expr = "0 9 1 * 1"
    assert cron_matches(expr, _at(8, 1, 9, 0)) is True, (
        "1일인데 안 걸렸다(요일이 아니어도 걸려야 한다)"
    )
    assert cron_matches(expr, _at(8, 31, 9, 0)) is True, "월요일인데 안 걸렸다(1일이 아니어도)"
    assert cron_matches(expr, _at(8, 12, 9, 0)) is False, "1일도 월요일도 아닌데 걸렸다"


def test_one_side_wildcard_uses_only_the_other() -> None:
    """🔒 한쪽이 `*` 면 나머지만 본다 — OR 규칙이 `*` 를 만나면 항상 참이 되면 안 된다."""
    assert cron_matches("0 9 15 * *", _at(8, 15, 9, 0)) is True
    assert cron_matches("0 9 15 * *", _at(8, 16, 9, 0)) is False, (
        "요일이 `*` 라서 OR 이 항상 참이 됐다 — 날짜 제한이 무력화된다"
    )


@pytest.mark.parametrize(
    "expr",
    [
        "",
        "0 9 * *",  # 4필드
        "0 9 * * * *",  # 6필드
        "0 9 * * MON",  # 요일 이름
        "0 9 L * *",  # 마지막 날
        "@daily",
        "0 9 * * 1#2",  # n번째 요일
        "99 9 * * *",  # 범위 밖
        "0 25 * * *",
        "0 9 * * 9",
        "0-9-9 * * * *",
        "*/0 * * * *",
    ],
)
def test_unsupported_syntax_is_refused_not_silently_false(expr: str) -> None:
    """🚨 지원하지 않는 문법은 **거절**한다 — *"안 맞음"* 으로 접지 않는다.

    🔴 접으면 사용자가 넣은 일정이 **영원히 발화하지 않으면서 아무도 말하지 않는다.**
    거절하면 스케줄러가 그것을 오류로 세고, 오류는 종료 코드에 도달한다.
    """
    with pytest.raises(InvalidValue):
        cron_matches(expr, _at(8, 31, 9, 0))


def test_parse_returns_the_actual_allowed_values() -> None:
    """🔒 양성 대조 — 파서가 *"무엇이든 통과"* 가 아니라 실제 집합을 만든다."""
    minutes, hours, days, months, weekdays = parse_cron("0,30 9-11 * * *")
    assert minutes == frozenset({0, 30})
    assert hours == frozenset({9, 10, 11})
    # `*` 는 전 범위 — 이것이 좁아지면 위 OR 규칙의 `len()` 판정이 함께 틀어진다.
    assert len(days) == 31
    assert len(months) == 12
    assert len(weekdays) == 7


def test_step_applies_within_a_range() -> None:
    """`a-b/n` 이 범위 안에서만 걸린다 — 전 범위로 새지 않는다."""
    hours = parse_cron("0 9-17/4 * * *")[1]
    assert hours == frozenset({9, 13, 17})


def test_the_write_path_uses_this_same_parser() -> None:
    """🚨 **저장 시점에 막는다** — 안 그러면 영원히 안 도는 자동화가 등록부에 남는다.

    🔴 `automation_registry.cron_expr` 는 여태 *"비어 있지 않다"* 만 검사받았다. 읽는 쪽이
    없어서 무해했는데, 스케줄러가 그것을 처음 읽는다. 쓰는 자리를 막지 않으면 사용자는
    *"등록됐다"* 를 보고 **아무 일도 일어나지 않는** 상태에 들어간다.

    🔒 **같은 파서**를 쓰는지까지 본다. 둘이 갈리면 저장은 되는데 안 도는 표현식이 다시
    생기고, 그 어긋남은 등록 화면에서 보이지 않는다([[list-agreement-is-not-correctness]]).
    """
    import ast
    from pathlib import Path

    source = Path("src/infrastructure/api/automation.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("cron_schedule")
        for alias in node.names
    }
    assert "parse_cron" in imported, (
        "등록 API 가 cron 파서를 import 하지 않는다 — 저장 시점 검증이 없거나 **다른 파서**를 쓴다"
    )

    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "parse_cron" in called, "파서를 import 만 하고 부르지 않는다 — 검증이 죽어 있다"
