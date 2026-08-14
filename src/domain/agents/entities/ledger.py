"""원장 레코드.

설계서 3.1 / 7장: 원장은 에이전트가 못 쓴다. ReviewGate만 쓴다.
쓸 수 있으면 "기각했다고 쓰고 실제로는 발송"이 가능해진다.

원장은 append-only다. 이 레코드가 두 가지를 동시에 떠받친다 —
사장님에게 "왜 안 알려줬냐"를 답하는 근거, 그리고 오프라인 Reviewer의 학습 입력.
그래서 처분만이 아니라 **후보 전체**를 함께 남긴다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.domain.agents.entities.disposition import Disposition
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.errors import InvalidLedgerEntryError
from src.domain.agents.value_objects.ids import CaseId, StoreId


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    """처분 한 건의 불변 기록."""

    store_id: StoreId
    case_id: CaseId
    candidate: JudgmentCandidate
    disposition: Disposition
    decided_at: datetime

    def __post_init__(self) -> None:
        if self.decided_at.tzinfo is None:
            msg = (
                f"decided_at에 timezone이 없습니다: {self.decided_at!r}. "
                "원장은 시간순 집계의 근거이므로 naive datetime을 받지 않습니다."
            )
            raise InvalidLedgerEntryError(msg)
