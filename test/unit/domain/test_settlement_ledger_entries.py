"""P71-F024: 정산 예정·입금 원장 행의 입력 계약.

입력 값 객체가 막아야 하는 것은 세 가지다.
1. 매출·취소·수수료·정산 예정액이 서로 맞지 않는 정산 행(매출/정산 혼동).
2. 통화 코드나 금액 단위가 불분명한 행(통화 혼동).
3. 기간이 뒤집혔거나 너무 길거나 미래인 행, 은행 입금일을 영업일로 오해한 행(기간 혼동).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.korea_time import KST
from src.domain.value_objects.settlement import (
    EntryKind,
    Money,
    SettlementError,
    SettlementRejected,
    build_deposit,
    build_expected_settlement,
    normalize_source_label,
)

NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)


def kst(year: int, month: int, day: int, hour: int = 0, minute: int = 0):
    return datetime(year, month, day, hour, minute, tzinfo=KST)


def expected(**overrides):
    values = {
        "source_label": "합성 카드사",
        "source_ref": "stmt-1",
        "currency": "KRW",
        "gross_minor": 1_000_000,
        "cancel_minor": 50_000,
        "fee_minor": 25_000,
        "expected_net_minor": 925_000,
        "period_start_at": kst(2026, 10, 1),
        "period_end_at": kst(2026, 10, 2),
        "now": NOW,
    }
    return build_expected_settlement(**(values | overrides))


def deposit(**overrides):
    values = {
        "source_label": "합성 은행",
        "source_ref": "bank-1",
        "currency": "KRW",
        "amount_minor": 500_000,
        "deposited_at": kst(2026, 10, 3, 9, 30),
        "now": NOW,
    }
    return build_deposit(**(values | overrides))


def code_of(exc_info) -> SettlementError:
    return exc_info.value.code


class TestMoney:
    def test_same_currency_amounts_add_and_subtract(self) -> None:
        total = Money(700, "KRW") + Money(300, "KRW")
        assert total == Money(1000, "KRW")
        assert total - Money(1, "KRW") == Money(999, "KRW")

    def test_different_currencies_never_combine(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            Money(1000, "KRW") + Money(1000, "USD")
        assert code_of(caught) is SettlementError.CURRENCY_MISMATCH

    def test_amount_must_be_an_integer_in_minor_units(self) -> None:
        for bad in (1.5, "1000", True, None):
            with pytest.raises(InvalidValue):
                Money(bad, "KRW")  # type: ignore[arg-type]

    def test_unsupported_currency_is_rejected(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            Money(1, "XXX")
        assert code_of(caught) is SettlementError.UNSUPPORTED_CURRENCY


class TestSourceLabel:
    def test_label_is_trimmed_and_compared_case_insensitively(self) -> None:
        label, key = normalize_source_label("  Card Co  ")
        assert label == "Card Co"
        assert key == normalize_source_label("card co")[1]

    @pytest.mark.parametrize("bad", ["", "   ", "a" * 65, "two\nlines"])
    def test_bad_label_is_rejected(self, bad: str) -> None:
        with pytest.raises(SettlementRejected) as caught:
            normalize_source_label(bad)
        assert code_of(caught) is SettlementError.INVALID_LABEL


class TestExpectedSettlement:
    def test_a_consistent_statement_is_accepted_with_its_business_dates(self) -> None:
        entry = expected()
        assert entry.kind is EntryKind.EXPECTED_SETTLEMENT
        assert entry.currency == "KRW"
        assert (entry.first_business_date, entry.last_business_date) == (
            date(2026, 10, 1),
            date(2026, 10, 1),
        )
        assert entry.period_aligned is True
        assert entry.cutoff_hour == 0
        assert entry.expected_deposit_on is None

    def test_the_net_must_equal_gross_minus_cancellations_minus_fees(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            expected(expected_net_minor=930_000)
        assert code_of(caught) is SettlementError.NET_DOES_NOT_ADD_UP

    def test_cancellations_cannot_exceed_gross_sales(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            expected(cancel_minor=1_000_001, fee_minor=0, expected_net_minor=-1)
        assert code_of(caught) in {
            SettlementError.CANCEL_EXCEEDS_GROSS,
            SettlementError.NEGATIVE_AMOUNT,
        }

    def test_fees_cannot_exceed_what_is_left_after_cancellations(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            expected(gross_minor=100, cancel_minor=40, fee_minor=61, expected_net_minor=-1)
        assert code_of(caught) in {
            SettlementError.FEE_EXCEEDS_SETTLEMENT,
            SettlementError.NEGATIVE_AMOUNT,
        }

    def test_a_fully_cancelled_statement_has_zero_net(self) -> None:
        entry = expected(gross_minor=80_000, cancel_minor=80_000, fee_minor=0, expected_net_minor=0)
        assert entry.expected_net_minor == 0

    @pytest.mark.parametrize("field", ["gross_minor", "cancel_minor", "fee_minor"])
    def test_negative_amounts_are_rejected(self, field: str) -> None:
        with pytest.raises(SettlementRejected) as caught:
            expected(**{field: -1})
        assert code_of(caught) is SettlementError.NEGATIVE_AMOUNT

    def test_fractional_or_boolean_amounts_are_rejected(self) -> None:
        for bad in (1.5, True):
            with pytest.raises(InvalidValue):
                expected(gross_minor=bad)

    def test_amount_above_the_ledger_limit_is_rejected(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            expected(gross_minor=10**14, expected_net_minor=10**14 - 75_000)
        assert code_of(caught) is SettlementError.AMOUNT_TOO_LARGE

    def test_currency_code_is_normalised_and_must_be_supported(self) -> None:
        assert expected(currency=" krw ").currency == "KRW"
        with pytest.raises(SettlementRejected) as caught:
            expected(currency="ZZZ")
        assert code_of(caught) is SettlementError.UNSUPPORTED_CURRENCY

    def test_a_reversed_or_empty_period_is_rejected(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            expected(period_start_at=kst(2026, 10, 2), period_end_at=kst(2026, 10, 1))
        assert code_of(caught) is SettlementError.INVALID_PERIOD

    def test_a_period_longer_than_62_days_is_rejected(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            expected(period_start_at=kst(2026, 7, 1), period_end_at=kst(2026, 9, 2))
        assert code_of(caught) is SettlementError.PERIOD_TOO_LONG
        ok = expected(period_start_at=kst(2026, 7, 1), period_end_at=kst(2026, 9, 1))
        assert (ok.last_business_date - ok.first_business_date).days == 61

    def test_a_period_that_has_not_ended_yet_is_rejected(self) -> None:
        # NOW 는 서울 2026-10-10 12:00 이다.
        with pytest.raises(SettlementRejected) as caught:
            expected(period_start_at=kst(2026, 10, 10), period_end_at=kst(2026, 10, 11))
        assert code_of(caught) is SettlementError.PERIOD_IN_FUTURE
        assert expected(period_start_at=kst(2026, 10, 9), period_end_at=kst(2026, 10, 10))

    def test_a_period_without_a_timezone_is_rejected(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            expected(period_start_at=datetime(2026, 10, 1), period_end_at=datetime(2026, 10, 2))
        assert code_of(caught) is SettlementError.INVALID_PERIOD

    def test_a_night_rule_shifts_business_dates_and_flags_a_calendar_statement(self) -> None:
        entry = expected(
            cutoff_hour=5,
            period_start_at=kst(2026, 10, 1),
            period_end_at=kst(2026, 10, 2),
        )
        assert entry.first_business_date == date(2026, 9, 30)
        assert entry.last_business_date == date(2026, 10, 1)
        assert entry.period_aligned is False
        assert entry.cutoff_hour == 5

    def test_a_night_rule_aligned_statement_is_flagged_aligned(self) -> None:
        entry = expected(
            cutoff_hour=5,
            period_start_at=kst(2026, 10, 1, 5),
            period_end_at=kst(2026, 10, 2, 5),
        )
        assert entry.first_business_date == entry.last_business_date == date(2026, 10, 1)
        assert entry.period_aligned is True

    def test_invalid_cutoff_hour_is_rejected(self) -> None:
        with pytest.raises(InvalidValue):
            expected(cutoff_hour=12)

    def test_expected_deposit_date_cannot_precede_the_period(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            expected(expected_deposit_on=date(2026, 9, 30))
        assert code_of(caught) is SettlementError.INVALID_PERIOD
        assert expected(expected_deposit_on=date(2026, 10, 3)).expected_deposit_on == date(
            2026, 10, 3
        )

    def test_reference_must_be_a_short_printable_line(self) -> None:
        for bad in ("", "  ", "x" * 201, "a\tb"):
            with pytest.raises(SettlementRejected) as caught:
                expected(source_ref=bad)
            assert code_of(caught) is SettlementError.INVALID_REFERENCE


class TestDeposit:
    def test_a_deposit_uses_the_seoul_calendar_day_of_the_bank_record(self) -> None:
        # 서울 10-04 00:30 은 UTC 로는 10-03 이다. 은행 날짜는 서울 달력일이다.
        entry = deposit(deposited_at=datetime(2026, 10, 3, 15, 30, tzinfo=UTC))
        assert entry.kind is EntryKind.DEPOSIT
        assert entry.deposited_on == date(2026, 10, 4)

    def test_a_deposit_is_never_shifted_by_a_night_business_day_rule(self) -> None:
        # 입금 행에는 영업일 마감 시각 입력이 없다. 새벽 입금도 그날 달력일이다.
        entry = deposit(deposited_at=kst(2026, 10, 4, 2, 0))
        assert entry.deposited_on == date(2026, 10, 4)

    def test_deposit_must_be_positive(self) -> None:
        for bad in (0, -5):
            with pytest.raises(SettlementRejected) as caught:
                deposit(amount_minor=bad)
            assert code_of(caught) in {
                SettlementError.NEGATIVE_AMOUNT,
                SettlementError.NON_POSITIVE_DEPOSIT,
            }

    def test_a_deposit_in_the_future_is_rejected(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            deposit(deposited_at=NOW + timedelta(minutes=1))
        assert code_of(caught) is SettlementError.DEPOSIT_IN_FUTURE

    def test_a_deposit_without_a_timezone_is_rejected(self) -> None:
        with pytest.raises(SettlementRejected) as caught:
            deposit(deposited_at=datetime(2026, 10, 3, 9, 30))
        assert code_of(caught) is SettlementError.INVALID_DEPOSIT_TIME

    def test_the_settlement_link_needs_both_the_source_and_the_reference(self) -> None:
        for partial in ({"settles_label": "합성 카드사"}, {"settles_ref": "stmt-1"}):
            with pytest.raises(SettlementRejected) as caught:
                deposit(**partial)
            assert code_of(caught) is SettlementError.INCOMPLETE_SETTLEMENT_LINK
        linked = deposit(settles_label=" 합성 카드사 ", settles_ref="stmt-1")
        assert linked.settles_label_key == normalize_source_label("합성 카드사")[1]
        assert linked.settles_ref == "stmt-1"

    def test_an_unlinked_deposit_has_no_settlement_reference(self) -> None:
        entry = deposit()
        assert entry.settles_label_key is None and entry.settles_ref is None


class TestContentHash:
    def test_the_same_content_has_the_same_hash_even_if_the_display_label_differs(self) -> None:
        first = deposit(source_label="합성 은행")
        again = deposit(source_label="  합성 은행  ")
        assert first.content_hash == again.content_hash

    def test_any_amount_time_or_link_change_changes_the_hash(self) -> None:
        base = deposit()
        assert deposit(amount_minor=500_001).content_hash != base.content_hash
        assert deposit(deposited_at=kst(2026, 10, 3, 9, 31)).content_hash != base.content_hash
        assert deposit(currency="USD").content_hash != base.content_hash
        linked = deposit(settles_label="합성 카드사", settles_ref="stmt-1")
        assert linked.content_hash != base.content_hash

    def test_the_hash_does_not_depend_on_the_timezone_used_to_write_the_instant(self) -> None:
        utc_form = deposit(deposited_at=datetime(2026, 10, 3, 0, 30, tzinfo=UTC))
        kst_form = deposit(deposited_at=kst(2026, 10, 3, 9, 30))
        assert utc_form.content_hash == kst_form.content_hash

    def test_expected_settlement_hash_changes_with_fee_and_period(self) -> None:
        base = expected()
        assert (
            expected(fee_minor=24_000, expected_net_minor=926_000).content_hash != base.content_hash
        )
        assert expected(period_end_at=kst(2026, 10, 3)).content_hash != base.content_hash
        assert expected(cutoff_hour=5).content_hash != base.content_hash
