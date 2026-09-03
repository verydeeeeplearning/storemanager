"""확인 카드는 **한 번에 하나**를 묻는다 (PLAN_61 Phase 6.4).

🔴 **이것이 Q4 의 UX 쪽 절반이다.** 기준이 없는 고객에게 *"기준을 입력하세요"* 를 내밀면
빈 폼이고, 빈 폼은 안 채워진다. 그래서 우리가 먼저 **관측을 보여 주고** 한 문장만 묻는다.

🥇 **다섯 개를 한꺼번에 내면 그것이 곧 빈 폼이다.** 목록은 *"나중에 다 해야 하는 일"* 로
읽히고, 한 장은 *"지금 한 번 누르면 되는 일"* 로 읽힌다.

⚠️ **배치가 계획서와 다르다.** 계획서는 `test/unit/agents/` 를 적었는데 이것은 도너
에이전트가 아니라 **순수 도메인 규칙**이다(외부 의존 0, DB 0). `test/unit/domain/` 이 맞다.

## 🔒 거절이 벌이 되면 안 된다

✗ 는 *"이 기준은 우리 매장과 안 맞는다"* 이지 *"다시 물어봐 주세요"* 가 아니다. 바로 다시
물으면 점주는 그 화면을 통째로 무시하게 되고, 그러면 확인 카드라는 장치가 죽는다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.grounding import Grounding, GroundingKind, ObservedMetric
from src.domain.errors import InvalidValue
from src.domain.services.confirmation_cards import (
    DECLINE_COOLDOWN_DAYS,
    CardCandidate,
    next_card,
)

_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)


def _observed(lo: float = -12.0, hi: float = -8.0) -> Grounding:
    return Grounding(
        kind=GroundingKind.OBSERVED,
        observed_lo=lo,
        observed_hi=hi,
        observed_n=24,
        observed_window_days=30,
        observed_metric=ObservedMetric.MINUTES_FROM_DUE,
    )


def _candidate(
    item_id: str,
    *,
    severity: str = "warning",
    miss_count: int = 0,
    observation: Grounding | None = None,
    default_source: str | None = "industry:cafe",
    confirmed: bool = False,
    declined_at: datetime | None = None,
) -> CardCandidate:
    return CardCandidate(
        template_id="11111111-1111-1111-1111-111111111111",
        template_version=1,
        item_id=item_id,
        label=f"{item_id} 확인",
        severity_on_miss=severity,
        miss_count=miss_count,
        observation=observation,
        default_source=default_source,
        confirmed=confirmed,
        declined_at=declined_at,
    )


def test_the_card_carries_what_it_is_asking_about() -> None:
    """🔴 **빈 폼 금지.** 보여 줄 것이 하나도 없는 카드는 만들 수 없다.

    관측도 없고 업종 기본값도 없으면 물을 것이 *"기준을 입력하세요"* 뿐이고, 그것이
    정확히 이 제품이 피하려는 화면이다.
    """
    with pytest.raises(InvalidValue):
        _candidate("x", observation=None, default_source=None)


def test_the_observation_comes_first_when_there_is_one() -> None:
    """🥇 *"지난 30일 기한 12~8분 전에 하셨어요"* 가 먼저다 — 우리가 깐 숫자가 아니라."""
    card = next_card((_candidate("close_clean", observation=_observed()),), now=_NOW)

    assert card is not None
    assert card.observation is not None
    assert card.observation.observed_n == 24


def test_only_one_card_comes_back() -> None:
    """🔒 **한 번에 하나.** 다섯 개를 한꺼번에 내면 그것이 곧 빈 폼이다."""
    card = next_card(
        tuple(_candidate(f"item_{n}") for n in range(5)),
        now=_NOW,
    )

    assert card is not None
    assert isinstance(card.item_id, str)


def test_blocking_candidates_come_before_the_rest() -> None:
    """🔒 차단 후보(`critical`)를 먼저 묻는다 — 그것이 확인되어야 제품이 실제로 막는다."""
    card = next_card(
        (
            _candidate("a_info", severity="info", miss_count=99),
            _candidate("b_critical", severity="critical"),
            _candidate("c_warning", severity="warning", miss_count=50),
        ),
        now=_NOW,
    )

    assert card is not None
    assert card.item_id == "b_critical"


def test_within_a_severity_the_most_missed_comes_first() -> None:
    """🥇 자주 걸리는 항목이 먼저다 — 확인의 효과가 가장 큰 자리다."""
    card = next_card(
        (
            _candidate("a_rare", miss_count=1),
            _candidate("b_common", miss_count=12),
        ),
        now=_NOW,
    )

    assert card is not None
    assert card.item_id == "b_common"


def test_the_order_is_deterministic() -> None:
    """🔒 동점이면 `item_id` 로 가른다 — 새로고침마다 다른 카드가 나오면 신뢰를 잃는다."""
    candidates = (_candidate("b"), _candidate("a"), _candidate("c"))

    first = next_card(candidates, now=_NOW)
    again = next_card(tuple(reversed(candidates)), now=_NOW)

    assert first is not None and again is not None
    assert first.item_id == again.item_id == "a"


def test_an_already_confirmed_item_is_not_asked_again() -> None:
    """🔒 이미 확인한 것을 다시 물으면 *"내 대답이 안 남았나"* 로 읽힌다."""
    card = next_card(
        (_candidate("done", confirmed=True), _candidate("todo")),
        now=_NOW,
    )

    assert card is not None
    assert card.item_id == "todo"


def test_declining_a_card_does_not_re_ask_immediately() -> None:
    """🔒 ✗ 는 *"우리 매장과 안 맞는다"* 이지 *"다시 물어봐 주세요"* 가 아니다.

    🥇 그리고 **영원히 안 묻는 것도 아니다** — 아래 짝 단언이 그것을 고정한다.
    """
    just_declined = _candidate("no", declined_at=_NOW - timedelta(days=1))

    assert next_card((just_declined,), now=_NOW) is None


def test_a_declined_card_comes_back_after_the_cooldown() -> None:
    """🥇 **양성 대조.** 없으면 위 단언이 *"거절하면 영원히 사라진다"* 로도 통과한다.

    영원히 사라지면 그 항목은 M1 에 갇히고, 점주는 **되돌릴 화면이 없다**.
    """
    long_ago = _NOW - timedelta(days=DECLINE_COOLDOWN_DAYS + 1)

    card = next_card((_candidate("no", declined_at=long_ago),), now=_NOW)

    assert card is not None
    assert card.item_id == "no"


def test_nothing_to_ask_is_none_not_an_error() -> None:
    """🔴 물을 것이 없는 것은 **정상 상태**다 — 전부 확인했거나 아직 아무것도 없다."""
    assert next_card((), now=_NOW) is None
    assert next_card((_candidate("done", confirmed=True),), now=_NOW) is None
