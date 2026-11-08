"""P71-F024 정산 예정·입금 원장 저장소 포트.

권한 판정(역할, 매장 범위, 유료 기능)은 저장소 구현이 같은 트랜잭션 안에서 한다. 이 포트를
쓰는 유스케이스는 권한을 다시 판단하지 않고 `PermissionDenied`를 그대로 전달한다.

공개 계약은 `ports/__init__.py`에서 다시 내보냅니다. 소비자는 단일 포트 표면을 사용합니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from src.domain.value_objects.settlement import (
    DepositEntry,
    EntryKind,
    ExpectedSettlementEntry,
    StoredCorrection,
    StoredDeposit,
    StoredExpectation,
)


@dataclass(frozen=True)
class SettlementActor:
    tenant_id: str
    actor_id: str
    role: str
    store_id: str | None = None


@dataclass(frozen=True)
class RecordedEntry:
    """원장에 쓴(또는 이미 있던) 행 한 건의 영수증."""

    entry_id: str
    kind: EntryKind
    store_id: str
    source_label: str
    source_ref: str
    created_at: datetime
    deduplicated: bool = False


@dataclass(frozen=True)
class LedgerSlice:
    """조회 범위의 정산 행과, 그 정산 행 또는 범위에 속한 입금 행."""

    expectations: tuple[StoredExpectation, ...]
    deposits: tuple[StoredDeposit, ...]
    corrections: tuple[StoredCorrection, ...] = ()


class SettlementLedgerStore(Protocol):
    def correct_entry(
        self,
        actor: SettlementActor,
        *,
        store_id: str,
        target_entry_id: str,
        reason: str,
        replacement: ExpectedSettlementEntry | DepositEntry | None,
        entry_id: str,
        recorded_at: datetime,
    ) -> RecordedEntry:
        """원본을 보존하고 대체 또는 철회 행을 원자적으로 추가합니다.

        같은 대상·내용·사유의 재전송은 같은 영수증을 반환합니다. 분기 정정은 거절하며,
        원천·참조·통화·종류를 유지합니다. 철회된 행은 다시 정정할 수 없습니다.
        """
        ...

    def resolve_expected_cutoff(
        self, actor: SettlementActor, *, store_id: str, source_label_key: str, source_ref: str
    ) -> int:
        """재전송은 원래 정산서의 시각, 새 정산서는 현재 매장 시각을 사용합니다."""
        ...

    def read_business_day_cutoff(self, actor: SettlementActor, *, store_id: str) -> int:
        """현재 매장 마감 설정. 과거 원장의 영업일에는 적용하지 않습니다."""
        ...

    def set_business_day_cutoff(
        self, actor: SettlementActor, *, store_id: str, cutoff_hour: int, expected_cutoff_hour: int
    ) -> int:
        """현재 설정이 expected와 같을 때만 저장합니다. 충돌은 SettlementEntryConflict입니다."""
        ...

    def record_expected(
        self,
        actor: SettlementActor,
        *,
        store_id: str,
        entry: ExpectedSettlementEntry,
        entry_id: str,
        recorded_at: datetime,
    ) -> RecordedEntry:
        """정산 예정 행을 쓴다.

        같은 (매장, 원천, 참조)에 내용이 같으면 기존 행을 `deduplicated=True`로 돌려주고,
        내용이 다르면 `SettlementEntryConflict`를 낸다. 같은 매장·원천의 다른 정산 행과
        기간이 겹치면 `SettlementRejected(PERIOD_OVERLAP)`를 낸다.
        """
        ...

    def record_deposit(
        self,
        actor: SettlementActor,
        *,
        store_id: str,
        entry: DepositEntry,
        entry_id: str,
        recorded_at: datetime,
    ) -> RecordedEntry:
        """입금 행을 쓴다.

        같은 (매장, 입금 원천, 입금 참조)에 내용이 같으면 기존 행을 돌려주고 합계에 다시
        더하지 않는다. 내용이 다르면 `SettlementEntryConflict`를 낸다. 가리키는 정산 행이
        이미 있고 통화가 다르면 `SettlementRejected(CURRENCY_MISMATCH)`를 낸다.
        """
        ...

    def read_range(
        self, actor: SettlementActor, *, store_id: str, date_from: date, date_to: date
    ) -> LedgerSlice:
        """영업일과 연결된 모든 행을 반환하며 일부 행의 합계를 전체로 표시하지 않습니다.

        조회 한도를 넘으면 SettlementRejected(READ_LIMIT_EXCEEDED)를 발생시킵니다.
        """
        ...
