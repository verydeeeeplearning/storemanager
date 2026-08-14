"""검토 게이트가 의존하는 포트들.

설계서 7장의 4축 + 예산 경합이 필요로 하는 바깥 세계.
유스케이스는 이 인터페이스만 알고, 무엇이 꽂혔는지 모른다.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol

from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.entities.store_profile import StoreProfile
from src.domain.agents.value_objects.ids import CaseId, StoreId


class StoreProfilePort(Protocol):
    """적격 축의 입력."""

    def get(self, store_id: StoreId) -> StoreProfile: ...


class CaseSimilarityPort(Protocol):
    """중복 축. 최근 유사 케이스를 찾는다."""

    def find_recent_similar(self, store_id: StoreId, candidate: JudgmentCandidate) -> CaseId | None:
        """같은 사안으로 이미 열린 케이스가 있으면 그 ID. 없으면 `None`."""
        ...


class SignalBudgetPort(Protocol):
    """예산 경합의 입력."""

    def count_emitted(self, store_id: StoreId, on: date) -> int:
        """그날 실제로 나간 알림 수."""
        ...
