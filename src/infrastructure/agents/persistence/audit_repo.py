"""원장 복기 어댑터 — `LedgerAuditPort` 구현.

원장의 처분 레코드(dict)를 도메인 `AuditRecord`로 옮긴다. 읽기 전용이다 — 복기는
원장을 수정하지 않는다(설계서 9.3, append-only). 배송 레코드는 처분이 아니므로
`read_entries`가 이미 걸러 준다.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from langgraph.store.base import BaseStore

from src.domain.agents.value_objects.enums import DispositionReason, Verdict
from src.domain.agents.value_objects.ids import StoreId
from src.domain.agents.value_objects.metrics import AuditRecord
from src.infrastructure.agents.persistence.ledger_repo import read_entries


class StoreLedgerAudit:
    """`LedgerAuditPort` 구현. 원장 처분 레코드를 결정 순서대로 `AuditRecord`로."""

    def __init__(self, store: BaseStore) -> None:
        self._store = store

    def records(self, store_id: str) -> list[AuditRecord]:
        rows = [_to_record(row) for row in read_entries(self._store, StoreId(store_id))]
        # 결정 순서로 정렬 — 사후 후회(기각→통과)는 시간 순서에 의존한다.
        return sorted(rows, key=lambda record: record.decided_at)


def _to_record(row: Mapping[str, Any]) -> AuditRecord:
    """원장 dict → AuditRecord. read_entries가 처분 레코드만 주므로 형식은 보장된다."""
    disposition = row["disposition"]
    candidate = row["candidate"]
    return AuditRecord(
        verdict=Verdict(disposition["verdict"]),
        claim=str(candidate.get("claim", "")),
        decided_at=datetime.fromisoformat(str(row["decided_at"])),
        reason=DispositionReason(disposition["reason"]),
    )
