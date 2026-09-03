"""확인 카드와 이 매장의 기준 현황 (PLAN_61 Phase 6.4/6.13).

🔒 **얇다.** 재료를 모으는 것은 어댑터가, 고르는 것은 도메인이 한다. 여기가 하는 일은
둘을 잇는 것뿐이고, 그래야 *"왜 이 카드가 먼저 나왔나"* 를 DB 없이 물을 수 있다.

## 🔴 카드와 목록은 **같은 한 번의 조회**에서 나온다

화면은 둘 다 필요하다 — 물을 카드 한 장과, 이 매장의 기준이 지금 어떤 상태인지. 두 번
조회하면 그 사이에 확인이 들어와 **카드가 가리키는 항목이 목록에서는 이미 확인됨**으로
보일 수 있다. 한 화면 안에서 서로를 반박하는 두 진술은 결함처럼 보이지 않고 그냥
헷갈린다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from src.domain.services.confirmation_cards import (
    DECLINE_COOLDOWN_DAYS,
    CardCandidate,
    next_card,
)

if TYPE_CHECKING:
    from src.domain.interfaces.ports import ConfirmationCandidatesPort


@dataclass(frozen=True, slots=True)
class StandardsOverview:
    """확인 화면 한 장이 필요로 하는 전부.

    🔒 `standards` 는 **확인된 것도 포함**한다. 확인된 기준이 목록에서 사라지면 *"임시"*
    표시가 모든 줄에 붙게 되고, 그러면 그 표시는 장식이 되어 아무도 읽지 않는다.
    되돌릴 자리(철회)도 함께 사라진다.
    """

    card: CardCandidate | None
    standards: tuple[CardCandidate, ...]


def standards_overview(
    *,
    tenant_id: str,
    store_id: str,
    candidates: ConfirmationCandidatesPort,
    now: datetime,
    cooldown_days: int = DECLINE_COOLDOWN_DAYS,
) -> StandardsOverview:
    """이 매장의 기준 현황 + 다음에 물을 카드 한 장."""
    pending = candidates.pending(tenant_id=tenant_id, store_id=store_id, now=now)
    return StandardsOverview(
        card=next_card(pending, now=now, cooldown_days=cooldown_days),
        standards=pending,
    )


def next_confirmation_card(
    *,
    tenant_id: str,
    store_id: str,
    candidates: ConfirmationCandidatesPort,
    now: datetime,
    cooldown_days: int = DECLINE_COOLDOWN_DAYS,
) -> CardCandidate | None:
    """물을 것이 없으면 `None` — 🔴 그것은 **정상 상태**다(전부 확인했거나 아직 없다)."""
    return standards_overview(
        tenant_id=tenant_id,
        store_id=store_id,
        candidates=candidates,
        now=now,
        cooldown_days=cooldown_days,
    ).card
