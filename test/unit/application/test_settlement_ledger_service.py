"""P71-F024: 정산 원장 유스케이스. 저장소는 메모리 대역이고 권한 판정은 저장소 몫이다.

유스케이스가 책임지는 것은 입력 검증을 저장소 호출 전에 끝내는 것, 영업일 규칙을 적용해 행을
만드는 것, 조회 범위를 제한하는 것, 서울 기준 오늘로 대사를 계산하는 것이다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from src.application.use_cases.settlement_ledger import SettlementLedgerService
from src.domain.interfaces.ports.settlement_ledger import (
    LedgerSlice,
    RecordedEntry,
    SettlementActor,
)
from src.domain.services.korea_time import KST
from src.domain.services.settlement_reconciliation import SettlementStatus
from src.domain.value_objects.settlement import (
    DepositEntry,
    EntryKind,
    ExpectedSettlementEntry,
    SettlementEntryConflict,
    SettlementError,
    SettlementRejected,
    StoredDeposit,
    StoredExpectation,
)

NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)
ACTOR = SettlementActor(tenant_id="t1", actor_id="owner-1", role="owner", store_id="s1")


def kst(month: int, day: int, hour: int = 0):
    return datetime(2026, month, day, hour, tzinfo=KST)


class FakeStore:
    def __init__(self) -> None:
        self.expected: list[ExpectedSettlementEntry] = []
        self.deposits: list[DepositEntry] = []
        self.ranges: list[tuple[str, date, date]] = []
        self.slice = LedgerSlice(expectations=(), deposits=())
        self.cutoffs: dict[str, int] = {}

    def read_business_day_cutoff(self, actor, *, store_id):
        return self.cutoffs.get(store_id, 0)

    def resolve_expected_cutoff(self, actor, *, store_id, source_label_key, source_ref):
        for entry in self.expected:
            if (entry.source_label_key, entry.source_ref) == (source_label_key, source_ref):
                return entry.cutoff_hour
        return self.cutoffs.get(store_id, 0)

    def set_business_day_cutoff(self, actor, *, store_id, cutoff_hour, expected_cutoff_hour):
        if self.read_business_day_cutoff(actor, store_id=store_id) != expected_cutoff_hour:
            raise SettlementEntryConflict()
        self.cutoffs[store_id] = cutoff_hour
        return cutoff_hour

    def record_expected(self, actor, *, store_id, entry, entry_id, recorded_at):
        self.expected.append(entry)
        return RecordedEntry(
            entry_id=entry_id,
            kind=EntryKind.EXPECTED_SETTLEMENT,
            store_id=store_id,
            source_label=entry.source_label,
            source_ref=entry.source_ref,
            created_at=recorded_at,
            deduplicated=False,
        )

    def record_deposit(self, actor, *, store_id, entry, entry_id, recorded_at):
        self.deposits.append(entry)
        return RecordedEntry(
            entry_id=entry_id,
            kind=EntryKind.DEPOSIT,
            store_id=store_id,
            source_label=entry.source_label,
            source_ref=entry.source_ref,
            created_at=recorded_at,
            deduplicated=False,
        )

    def read_range(self, actor, *, store_id, date_from, date_to):
        self.ranges.append((store_id, date_from, date_to))
        return self.slice


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def service(store: FakeStore) -> SettlementLedgerService:
    return SettlementLedgerService(store, clock=lambda: NOW)


def expected_args(**overrides):
    values = {
        "source_label": "합성 카드사",
        "source_ref": "stmt-1",
        "currency": "KRW",
        "gross_minor": 100_000,
        "cancel_minor": 0,
        "fee_minor": 3_000,
        "expected_net_minor": 97_000,
        "period_start_at": kst(10, 1),
        "period_end_at": kst(10, 2),
    }
    return values | overrides


def test_recording_a_statement_applies_the_business_day_rule_before_storing(service, store):
    result = service.record_expected_settlement(
        ACTOR, store_id="s1", **expected_args(cutoff_hour=5)
    )
    assert result.kind is EntryKind.EXPECTED_SETTLEMENT
    assert result.entry_id
    stored = store.expected[0]
    assert stored.first_business_date == date(2026, 9, 30)
    assert stored.period_aligned is False
    assert result.created_at == NOW


def test_an_invalid_statement_never_reaches_the_store(service, store):
    with pytest.raises(SettlementRejected) as caught:
        service.record_expected_settlement(
            ACTOR, store_id="s1", **expected_args(expected_net_minor=1)
        )
    assert caught.value.code is SettlementError.NET_DOES_NOT_ADD_UP
    assert store.expected == []


def test_the_clock_decides_whether_a_period_has_ended(service, store):
    with pytest.raises(SettlementRejected) as caught:
        service.record_expected_settlement(
            ACTOR,
            store_id="s1",
            **expected_args(period_start_at=kst(10, 10), period_end_at=kst(10, 11)),
        )
    assert caught.value.code is SettlementError.PERIOD_IN_FUTURE


def test_recording_a_deposit_uses_the_bank_date_in_seoul(service, store):
    service.record_deposit(
        ACTOR,
        store_id="s1",
        source_label="합성 은행",
        source_ref="bank-1",
        currency="KRW",
        amount_minor=40_000,
        deposited_at=datetime(2026, 10, 3, 15, 30, tzinfo=UTC),
        settles_label="합성 카드사",
        settles_ref="stmt-1",
    )
    stored = store.deposits[0]
    assert stored.deposited_on == date(2026, 10, 4)
    assert stored.settles_ref == "stmt-1"


def test_a_deposit_in_the_future_never_reaches_the_store(service, store):
    with pytest.raises(SettlementRejected):
        service.record_deposit(
            ACTOR,
            store_id="s1",
            source_label="합성 은행",
            source_ref="bank-1",
            currency="KRW",
            amount_minor=1,
            deposited_at=NOW + timedelta(hours=1),
        )
    assert store.deposits == []


def test_each_recorded_entry_gets_its_own_id(service):
    first = service.record_expected_settlement(ACTOR, store_id="s1", **expected_args())
    second = service.record_expected_settlement(
        ACTOR, store_id="s1", **expected_args(source_ref="stmt-2")
    )
    assert first.entry_id != second.entry_id


def test_reconciliation_rejects_reversed_and_too_long_ranges(service, store):
    with pytest.raises(SettlementRejected):
        service.reconciliation(
            ACTOR, store_id="s1", date_from=date(2026, 10, 5), date_to=date(2026, 10, 4)
        )
    with pytest.raises(SettlementRejected):
        service.reconciliation(
            ACTOR, store_id="s1", date_from=date(2026, 7, 1), date_to=date(2026, 9, 2)
        )
    assert store.ranges == []
    service.reconciliation(
        ACTOR, store_id="s1", date_from=date(2026, 7, 1), date_to=date(2026, 9, 1)
    )
    assert store.ranges == [("s1", date(2026, 7, 1), date(2026, 9, 1))]


def test_reconciliation_uses_the_seoul_date_of_the_clock_for_overdue_warnings(store):
    # 서울 2026-10-04 00:30 은 UTC 로는 10-03 이다. 예정일 10-03 은 이미 지난 날이다.
    late_clock = datetime(2026, 10, 3, 15, 30, tzinfo=UTC)
    service = SettlementLedgerService(store, clock=lambda: late_clock)
    store.slice = LedgerSlice(
        expectations=(
            StoredExpectation(
                id="e1",
                source_label="합성 카드사",
                source_label_key="합성 카드사",
                source_ref="stmt-1",
                currency="KRW",
                gross_minor=100,
                cancel_minor=0,
                fee_minor=0,
                expected_net_minor=100,
                period_start_at=kst(10, 1),
                period_end_at=kst(10, 2),
                first_business_date=date(2026, 10, 1),
                last_business_date=date(2026, 10, 1),
                period_aligned=True,
                cutoff_hour=0,
                expected_deposit_on=date(2026, 10, 3),
            ),
        ),
        deposits=(),
    )
    report = service.reconciliation(
        ACTOR, store_id="s1", date_from=date(2026, 10, 1), date_to=date(2026, 10, 4)
    )
    assert report.lines[0].status is SettlementStatus.AWAITING_DEPOSIT
    assert [w.value for w in report.lines[0].warnings] == ["deposit_overdue"]


def test_reconciliation_passes_the_stored_deposits_to_the_calculation(service, store):
    store.slice = LedgerSlice(
        expectations=(),
        deposits=(
            StoredDeposit(
                id="d1",
                source_label="합성 은행",
                source_label_key="합성 은행",
                source_ref="bank-1",
                currency="KRW",
                amount_minor=5,
                deposited_at=kst(10, 3, 9),
                deposited_on=date(2026, 10, 3),
                settles_label_key=None,
                settles_ref=None,
            ),
        ),
    )
    report = service.reconciliation(
        ACTOR, store_id="s1", date_from=date(2026, 10, 1), date_to=date(2026, 10, 4)
    )
    assert [d.id for d in report.unlinked_deposits] == ["d1"]
