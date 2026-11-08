"""P71-F024 유스케이스: 정산 예정·입금 기록과 일 마감 대사 조회.

마감 시각을 생략하면 원래 정산서 또는 현재 매장 설정에서 정한다. 금액 검증과 영업일 계산은
원장 쓰기 전에 끝낸다. 권한과 트랜잭션은 `SettlementLedgerStore` 구현이 책임진다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta
from uuid import uuid4

from src.domain.interfaces.ports import (
    RecordedEntry,
    SettlementActor,
    SettlementLedgerStore,
)
from src.domain.services.business_day import BusinessDayRule
from src.domain.services.korea_time import kst_date
from src.domain.services.settlement_reconciliation import SettlementReport, reconcile_settlements
from src.domain.value_objects.settlement import (
    MAX_PERIOD_DAYS,
    SettlementError,
    SettlementRejected,
    build_deposit,
    build_expected_settlement,
    correction_reason,
    normalize_reference,
    normalize_source_label,
)


class SettlementLedgerService:
    def __init__(self, store: SettlementLedgerStore, *, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._clock = clock

    def read_business_day_cutoff(self, actor: SettlementActor, *, store_id: str) -> int:
        return self._store.read_business_day_cutoff(actor, store_id=store_id)

    def set_business_day_cutoff(
        self, actor: SettlementActor, *, store_id: str, cutoff_hour: int, expected_cutoff_hour: int
    ) -> int:
        BusinessDayRule(cutoff_hour)
        BusinessDayRule(expected_cutoff_hour)
        return self._store.set_business_day_cutoff(
            actor,
            store_id=store_id,
            cutoff_hour=cutoff_hour,
            expected_cutoff_hour=expected_cutoff_hour,
        )

    def record_expected_settlement(
        self,
        actor: SettlementActor,
        *,
        store_id: str,
        source_label: str,
        source_ref: str,
        currency: str,
        gross_minor: int,
        cancel_minor: int,
        fee_minor: int,
        expected_net_minor: int,
        period_start_at: datetime,
        period_end_at: datetime,
        cutoff_hour: int | None = None,
        expected_deposit_on: date | None = None,
        replaces_entry_id: str | None = None,
        reason: str | None = None,
    ) -> RecordedEntry:
        now = self._clock()
        if cutoff_hour is None:
            _, label_key = normalize_source_label(source_label)
            cutoff_hour = self._store.resolve_expected_cutoff(
                actor,
                store_id=store_id,
                source_label_key=label_key,
                source_ref=normalize_reference(source_ref),
            )
        entry = build_expected_settlement(
            source_label=source_label,
            source_ref=source_ref,
            currency=currency,
            gross_minor=gross_minor,
            cancel_minor=cancel_minor,
            fee_minor=fee_minor,
            expected_net_minor=expected_net_minor,
            period_start_at=period_start_at,
            period_end_at=period_end_at,
            now=now,
            cutoff_hour=cutoff_hour,
            expected_deposit_on=expected_deposit_on,
        )
        if replaces_entry_id is not None:
            return self._store.correct_entry(
                actor,
                store_id=store_id,
                target_entry_id=replaces_entry_id,
                reason=correction_reason(reason),
                replacement=entry,
                entry_id=str(uuid4()),
                recorded_at=now,
            )
        return self._store.record_expected(
            actor, store_id=store_id, entry=entry, entry_id=str(uuid4()), recorded_at=now
        )

    def record_deposit(
        self,
        actor: SettlementActor,
        *,
        store_id: str,
        source_label: str,
        source_ref: str,
        currency: str,
        amount_minor: int,
        deposited_at: datetime,
        settles_label: str | None = None,
        settles_ref: str | None = None,
        replaces_entry_id: str | None = None,
        reason: str | None = None,
    ) -> RecordedEntry:
        now = self._clock()
        entry = build_deposit(
            source_label=source_label,
            source_ref=source_ref,
            currency=currency,
            amount_minor=amount_minor,
            deposited_at=deposited_at,
            now=now,
            settles_label=settles_label,
            settles_ref=settles_ref,
        )
        if replaces_entry_id is not None:
            return self._store.correct_entry(
                actor,
                store_id=store_id,
                target_entry_id=replaces_entry_id,
                reason=correction_reason(reason),
                replacement=entry,
                entry_id=str(uuid4()),
                recorded_at=now,
            )
        return self._store.record_deposit(
            actor, store_id=store_id, entry=entry, entry_id=str(uuid4()), recorded_at=now
        )

    def void_entry(
        self, actor: SettlementActor, *, store_id: str, entry_id: str, reason: str
    ) -> RecordedEntry:
        return self._store.correct_entry(
            actor,
            store_id=store_id,
            target_entry_id=entry_id,
            reason=correction_reason(reason),
            replacement=None,
            entry_id=str(uuid4()),
            recorded_at=self._clock(),
        )

    def reconciliation(
        self, actor: SettlementActor, *, store_id: str, date_from: date, date_to: date
    ) -> SettlementReport:
        if date_from > date_to:
            raise SettlementRejected(SettlementError.INVALID_PERIOD, "date range is reversed")
        if date_to - date_from > timedelta(days=MAX_PERIOD_DAYS):
            raise SettlementRejected(SettlementError.PERIOD_TOO_LONG, "date range is too long")
        ledger = self._store.read_range(
            actor, store_id=store_id, date_from=date_from, date_to=date_to
        )
        return replace(
            reconcile_settlements(
                ledger.expectations, ledger.deposits, today=kst_date(self._clock())
            ),
            corrections=ledger.corrections,
        )
