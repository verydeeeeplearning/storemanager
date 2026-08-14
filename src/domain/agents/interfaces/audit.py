"""원장 복기 포트.

오프라인 Reviewer는 원장을 **읽기만** 한다(설계서 9.3: 원장은 append-only). 이 포트는
복기에 필요한 처분 레코드를 도메인 형태(`AuditRecord`)로 돌려준다 — 지표 계산이
저장 형식(dict)에 얽매이지 않게.
"""

from __future__ import annotations

from typing import Protocol

from src.domain.agents.value_objects.metrics import AuditRecord


class LedgerAuditPort(Protocol):
    """매장의 처분 레코드를 결정 순서대로 돌려준다(읽기 전용)."""

    def records(self, store_id: str) -> list[AuditRecord]: ...
