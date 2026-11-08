"""P71-F014: 브리핑의 정렬과 비긴급 상한이 중대 예외를 가리지 않는다.

상한은 점주가 결정할 항목이 많을 때 소음을 줄이려는 장치다. 급하거나 즉시 봐야 하는 항목이 상한에
걸려 사라지면 상한이 오히려 중대 예외를 숨긴다. 숨긴 건수는 정직하게 세어 내보내야 한다.
항목은 정렬과 상한이 읽는 필드만 채워 만든다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.infrastructure.api.manager import _briefing_order, _cap_nonurgent
from src.infrastructure.api.manager_contracts import BriefingItemDTO

_NOW = datetime(2026, 10, 18, 3, 0, tzinfo=UTC)


def _item(
    item_id: str,
    *,
    severity: str = "attention",
    attention: str = "decision",
    due_in_hours: float | None = None,
    next_check_in_hours: float | None = None,
) -> BriefingItemDTO:
    return BriefingItemDTO.model_construct(
        id=item_id,
        severity=severity,
        user_attention=attention,
        due_at=None if due_in_hours is None else _NOW + timedelta(hours=due_in_hours),
        next_check_at=(
            None if next_check_in_hours is None else _NOW + timedelta(hours=next_check_in_hours)
        ),
    )


def _ids(items) -> list[str]:
    return [item.id for item in items]


def test_order_puts_immediate_before_decision_before_digest() -> None:
    items = [
        _item("digest", attention="digest"),
        _item("decision", attention="decision"),
        _item("immediate", attention="immediate"),
        _item("none", attention="none"),
    ]
    assert _ids(sorted(items, key=_briefing_order)) == ["immediate", "decision", "digest", "none"]


def test_order_puts_more_severe_first_within_the_same_attention() -> None:
    items = [
        _item(f"s-{name}", severity=name)
        for name in ("info", "critical", "normal", "urgent", "attention")
    ]
    assert _ids(sorted(items, key=_briefing_order)) == [
        "s-critical",
        "s-urgent",
        "s-attention",
        "s-info",
        "s-normal",
    ]


def test_order_uses_the_earlier_deadline_and_falls_back_to_the_next_check() -> None:
    items = [
        _item("late", due_in_hours=48),
        _item("none"),
        _item("soon", due_in_hours=2),
        _item("check", next_check_in_hours=10),
    ]
    assert _ids(sorted(items, key=_briefing_order)) == ["soon", "check", "late", "none"]


def test_order_is_deterministic_when_everything_else_ties() -> None:
    items = [_item("b"), _item("c"), _item("a")]
    assert _ids(sorted(items, key=_briefing_order)) == ["a", "b", "c"]
    assert _ids(sorted(reversed(items), key=_briefing_order)) == ["a", "b", "c"]


@pytest.mark.parametrize("severity", ["urgent", "critical"])
def test_urgent_items_are_never_suppressed_however_many_there_are(severity: str) -> None:
    urgent = [_item(f"u{i}", severity=severity) for i in range(8)]
    quiet = [_item(f"q{i}", severity="info") for i in range(8)]

    kept, suppressed = _cap_nonurgent(sorted(urgent + quiet, key=_briefing_order))

    assert [item.id for item in kept if item.id.startswith("u")] == [i.id for i in urgent]
    assert suppressed == 5


def test_immediate_items_below_urgent_count_toward_the_cap_and_are_counted_when_hidden() -> None:
    """현재 규칙의 고정. 즉시 주목이어도 심각도가 urgent 미만이면 비긴급 상한에 센다.

    ⬜ 제품 결정 대기: 즉시 주목 항목을 상한에서 빼야 하는가. 기존 12건 정답 시험
    (`test_briefing_exception_ranking_pg.py`)이 현재 규칙을 정답으로 적고 있어 임의로 바꾸지
    않았다. 바꾸면 이 시험과 그 시험의 정답이 함께 바뀐다. 어느 쪽이든 숨긴 건수는 정확히 센다.
    """
    immediate = [_item(f"i{i}", attention="immediate", severity="attention") for i in range(5)]

    kept, suppressed = _cap_nonurgent(sorted(immediate, key=_briefing_order))

    assert _ids(kept) == ["i0", "i1", "i2"]
    assert suppressed == 2


def test_the_cap_keeps_the_first_three_nonurgent_in_rank_order_and_counts_the_rest() -> None:
    items = sorted(
        [_item(f"d{i}", severity="attention", due_in_hours=i) for i in range(7)],
        key=_briefing_order,
    )
    kept, suppressed = _cap_nonurgent(items)
    assert _ids(kept) == ["d0", "d1", "d2"]
    assert suppressed == 4


def test_kept_plus_suppressed_always_equals_the_input() -> None:
    items = sorted(
        [
            _item("a", severity="critical"),
            _item("b", attention="immediate", severity="info"),
            *[_item(f"c{i}", severity="info") for i in range(6)],
        ],
        key=_briefing_order,
    )
    kept, suppressed = _cap_nonurgent(items)
    assert len(kept) + suppressed == len(items)
    assert _ids(kept) == [i for i in _ids(items) if i in set(_ids(kept))], "순서를 바꾸지 않는다"
