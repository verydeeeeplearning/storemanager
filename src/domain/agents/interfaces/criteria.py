"""기준 갱신 제안 포트.

설계서 9.1: 복기는 `/ledger/`를 읽어 `/store/criteria/` 갱신 **제안**만 낸다. 이 포트가
그 쓰기 경로다 — 원장 쓰기 포트는 여기 없다(원장은 append-only, 복기가 못 건드린다).
"""

from __future__ import annotations

from typing import Protocol

from src.domain.agents.value_objects.criteria_feedback import CriteriaProposal


class CriteriaProposalPort(Protocol):
    """기준 갱신 제안을 매장의 기준 경로에 남긴다."""

    def propose(self, store_id: str, proposal: CriteriaProposal) -> None: ...
