"""다음에 물을 확인 카드 **하나** (PLAN_61 Phase 6.4).

🔴 **이것이 Q4 의 UX 쪽 절반이다.** 기준이 없는 고객에게 *"기준을 입력하세요"* 를 내밀면
빈 폼이고, 빈 폼은 안 채워진다. 그래서 우리가 먼저 관측을 보여 주고 **한 문장만** 묻는다.

🥇 **다섯 개를 한꺼번에 내면 그것이 곧 빈 폼이다.** 목록은 *"나중에 다 해야 하는 일"* 로
읽히고, 한 장은 *"지금 한 번 누르면 되는 일"* 로 읽힌다. 그래서 이 함수는 언제나 **하나**를
돌려준다 — 정렬을 화면에 맡기지 않는다.

🔒 **거절이 벌이 되면 안 된다.** ✗ 는 *"이 기준은 우리 매장과 안 맞는다"* 이지
*"다시 물어봐 주세요"* 가 아니다. 바로 다시 물으면 점주는 그 화면을 통째로 무시하게 되고,
그러면 확인 카드라는 장치가 죽는다. 반대로 **영원히** 안 물으면 그 항목은 M1 에 갇힌다.

외부 무의존(Clean Arch).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from src.domain.errors import InvalidValue

if TYPE_CHECKING:
    from src.domain.entities.grounding import Grounding

__all__ = ["DECLINE_COOLDOWN_DAYS", "CardCandidate", "next_card"]

#: 거절 뒤 다시 묻기까지의 간격. 🔒 짧으면 벌이 되고, 길면 점주가 마음을 바꿔도 물어볼
#: 자리가 없다. 2주는 *"다음 정산 주기"* 쯤이라 상황이 실제로 달라질 만한 간격이다.
DECLINE_COOLDOWN_DAYS = 14

#: 🔒 차단 후보를 먼저 묻는다 — 그것이 확인되어야 제품이 실제로 막는다(Q5).
_SEVERITY_RANK = {"critical": 0, "warning": 1, "info": 2}


@dataclass(frozen=True, slots=True)
class CardCandidate:
    """확인 카드 한 장의 재료.

    🔴 **관측이든 업종 기본값이든 보여 줄 것이 있어야 한다.** 둘 다 없으면 물을 것이
    *"기준을 입력하세요"* 뿐이고, 그것이 정확히 이 제품이 피하려는 화면이다.
    """

    template_id: str
    template_version: int
    item_id: str
    label: str
    severity_on_miss: str
    miss_count: int
    observation: Grounding | None = None
    default_source: str | None = None
    confirmed: bool = False
    declined_at: datetime | None = None

    def __post_init__(self) -> None:
        for name in ("item_id", "label"):
            if not str(getattr(self, name)).strip():
                raise InvalidValue(f"CardCandidate.{name} 가 비었다")
        if self.severity_on_miss not in _SEVERITY_RANK:
            raise InvalidValue(f"알 수 없는 심각도: {self.severity_on_miss!r}")
        if self.miss_count < 0:
            raise InvalidValue(f"누락 횟수가 음수다: {self.miss_count}")
        if self.observation is None and not (self.default_source or "").strip():
            raise InvalidValue(
                "보여 줄 것이 없는 카드는 만들 수 없다 — 관측도 업종 기본값도 없으면 "
                "빈 폼을 내미는 것이고, 그것이 이 제품이 피하려는 화면이다"
            )
        if self.declined_at is not None and self.declined_at.tzinfo is None:
            # 🔴 naive 는 서버 UTC 로 읽혀 KST 00~09시에 하루가 밀린다 — 그 결함은
            #    **낮에 확인하면 영원히 정상으로 보인다**([[timezone-boundary-defects]]).
            raise InvalidValue("declined_at 은 tz-aware 여야 한다")

    def _asks_now(self, now: datetime, cooldown_days: int) -> bool:
        if self.confirmed:
            return False
        if self.declined_at is None:
            return True
        return now - self.declined_at >= timedelta(days=cooldown_days)

    @property
    def _rank(self) -> tuple[int, int, str]:
        # 🔒 동점이면 `item_id` 로 가른다 — 새로고침마다 다른 카드가 나오면 신뢰를 잃는다.
        return (_SEVERITY_RANK[self.severity_on_miss], -self.miss_count, self.item_id)


def next_card(
    candidates: tuple[CardCandidate, ...],
    *,
    now: datetime,
    cooldown_days: int = DECLINE_COOLDOWN_DAYS,
) -> CardCandidate | None:
    """다음에 물을 카드 **하나**. 물을 것이 없으면 `None`.

    🔴 `None` 은 **정상 상태**다 — 전부 확인했거나 아직 아무것도 없다. 예외로 다루면
    신규 매장의 확인 화면이 통째로 fail-closed 된다.
    """
    askable = [card for card in candidates if card._asks_now(now, cooldown_days)]
    if not askable:
        return None
    return min(askable, key=lambda card: card._rank)
