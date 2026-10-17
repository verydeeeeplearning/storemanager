"""P71-F024: 정산 예정과 입금의 대사 계산과 금지 주장 계약.

대사는 정산 행마다 연결된 입금 행을 모아 차이를 구한다. 이 계산이 지켜야 하는 것은 다음과 같다.
- 부분 입금은 부분 입금으로 말한다. 일치로 말하지 않는다.
- 다른 통화의 입금은 합계에 넣지 않고 표시만 한다.
- 입금 확인 전에는 `settlement_complete`, `cash_reconciled` 같은 주장을 허용하지 않는다.
  `cash_reconciled`는 이 원장이 점주 입력 기반이라 입금이 모두 일치해도 계속 금지한다.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date, datetime
from itertools import count

import pytest
from src.domain.services.korea_time import KST
from src.domain.services.settlement_reconciliation import (
    CLAIM_CASH_RECONCILED,
    CLAIM_DEPOSIT_CONFIRMED,
    CLAIM_OPERATING_PROFIT,
    CLAIM_SETTLEMENT_COMPLETE,
    FORBIDDEN_ALWAYS,
    SettlementStatus,
    SettlementWarning,
    reconcile_settlements,
)
from src.domain.value_objects.settlement import StoredDeposit, StoredExpectation

TODAY = date(2026, 10, 10)
_ids = count(1)


def kst(month: int, day: int, hour: int = 0):
    return datetime(2026, month, day, hour, tzinfo=KST)


def exp(ref: str = "stmt-1", **overrides) -> StoredExpectation:
    values = {
        "id": f"exp-{next(_ids)}",
        "source_label": "합성 카드사",
        "source_label_key": "합성 카드사",
        "source_ref": ref,
        "currency": "KRW",
        "gross_minor": 1_000_000,
        "cancel_minor": 50_000,
        "fee_minor": 25_000,
        "expected_net_minor": 925_000,
        "period_start_at": kst(10, 1),
        "period_end_at": kst(10, 2),
        "first_business_date": date(2026, 10, 1),
        "last_business_date": date(2026, 10, 1),
        "period_aligned": True,
        "cutoff_hour": 0,
        "expected_deposit_on": date(2026, 10, 3),
    }
    return StoredExpectation(**(values | overrides))


def dep(amount: int, ref: str, *, to: str | None = "stmt-1", **overrides) -> StoredDeposit:
    values = {
        "id": f"dep-{next(_ids)}",
        "source_label": "합성 은행",
        "source_label_key": "합성 은행",
        "source_ref": ref,
        "currency": "KRW",
        "amount_minor": amount,
        "deposited_at": kst(10, 3, 9),
        "deposited_on": date(2026, 10, 3),
        "settles_label_key": None if to is None else "합성 카드사",
        "settles_ref": to,
    }
    return StoredDeposit(**(values | overrides))


def _string_values(value, found: set[str] | None = None) -> set[str]:
    found = set() if found is None else found
    if isinstance(value, dict):
        for item in value.values():
            _string_values(item, found)
    elif isinstance(value, list):
        for item in value:
            _string_values(item, found)
    elif isinstance(value, str):
        found.add(value)
    return found


def line_of(report, ref: str = "stmt-1"):
    return next(line for line in report.lines if line.source_ref == ref)


class TestStatuses:
    def test_without_deposits_the_settlement_awaits_its_deposit(self) -> None:
        report = reconcile_settlements([exp()], [], today=TODAY)
        line = line_of(report)
        assert line.status is SettlementStatus.AWAITING_DEPOSIT
        assert line.deposited_minor == 0
        assert line.difference_minor == 925_000
        assert line.confirmed_claims == ()

    def test_two_deposits_that_do_not_add_up_are_a_partial_deposit_with_both_ids(self) -> None:
        first, second = dep(400_000, "bank-1"), dep(300_000, "bank-2")
        line = line_of(reconcile_settlements([exp()], [first, second], today=TODAY))
        assert line.status is SettlementStatus.PARTIALLY_DEPOSITED
        assert line.deposited_minor == 700_000
        assert line.difference_minor == 225_000
        assert [d.id for d in line.deposits] == [first.id, second.id]
        assert line.confirmed_claims == ()

    def test_two_deposits_that_add_up_exactly_are_matched(self) -> None:
        line = line_of(
            reconcile_settlements(
                [exp()], [dep(400_000, "bank-1"), dep(525_000, "bank-2")], today=TODAY
            )
        )
        assert line.status is SettlementStatus.MATCHED
        assert line.difference_minor == 0
        assert line.confirmed_claims == (CLAIM_DEPOSIT_CONFIRMED,)

    def test_more_money_than_expected_is_an_overdeposit_with_a_negative_difference(self) -> None:
        line = line_of(reconcile_settlements([exp()], [dep(925_001, "bank-1")], today=TODAY))
        assert line.status is SettlementStatus.OVERDEPOSITED
        assert line.difference_minor == -1
        assert line.confirmed_claims == ()

    def test_a_deposit_in_another_currency_is_listed_but_never_added(self) -> None:
        usd = dep(925_000, "bank-usd", currency="USD")
        line = line_of(reconcile_settlements([exp()], [usd], today=TODAY))
        assert line.status is SettlementStatus.CURRENCY_MISMATCH
        assert line.deposited_minor == 0
        assert line.difference_minor == 925_000
        assert [(d.id, d.counted) for d in line.deposits] == [(usd.id, False)]
        assert line.confirmed_claims == ()

    def test_a_foreign_currency_deposit_blocks_a_match_even_if_the_numbers_agree(self) -> None:
        deposits = [dep(925_000, "bank-krw"), dep(1, "bank-usd", currency="USD")]
        line = line_of(reconcile_settlements([exp()], deposits, today=TODAY))
        assert line.status is SettlementStatus.CURRENCY_MISMATCH
        assert line.deposited_minor == 925_000
        assert line.confirmed_claims == ()

    def test_a_fully_cancelled_statement_has_nothing_due(self) -> None:
        zero = exp(gross_minor=80_000, cancel_minor=80_000, fee_minor=0, expected_net_minor=0)
        line = line_of(reconcile_settlements([zero], [], today=TODAY))
        assert line.status is SettlementStatus.NOTHING_DUE
        assert line.confirmed_claims == ()

    def test_a_deposit_for_a_nothing_due_statement_is_an_overdeposit(self) -> None:
        zero = exp(gross_minor=80_000, cancel_minor=80_000, fee_minor=0, expected_net_minor=0)
        line = line_of(reconcile_settlements([zero], [dep(10, "bank-1")], today=TODAY))
        assert line.status is SettlementStatus.OVERDEPOSITED


class TestLinking:
    def test_deposits_link_only_to_the_matching_source_and_reference(self) -> None:
        other = exp("stmt-2", source_label="합성 배달앱", source_label_key="합성 배달앱")
        report = reconcile_settlements(
            [exp("stmt-1"), other], [dep(925_000, "bank-1", to="stmt-1")], today=TODAY
        )
        assert line_of(report, "stmt-1").status is SettlementStatus.MATCHED
        assert line_of(report, "stmt-2").status is SettlementStatus.AWAITING_DEPOSIT

    def test_the_same_reference_from_another_source_is_not_linked(self) -> None:
        stray = dep(925_000, "bank-1", to="stmt-1", settles_label_key="합성 배달앱")
        report = reconcile_settlements([exp("stmt-1")], [stray], today=TODAY)
        assert line_of(report).status is SettlementStatus.AWAITING_DEPOSIT
        assert [d.id for d in report.unlinked_deposits] == [stray.id]
        assert report.unlinked_deposits[0].reason == "settlement_not_found"

    def test_a_deposit_without_a_reference_is_listed_as_unlinked(self) -> None:
        loose = dep(100_000, "bank-9", to=None)
        report = reconcile_settlements([exp()], [loose], today=TODAY)
        assert [(d.id, d.reason) for d in report.unlinked_deposits] == [
            (loose.id, "no_settlement_reference")
        ]

    def test_the_first_row_wins_when_the_same_deposit_is_given_twice(self) -> None:
        # 저장소는 같은 입금 참조를 한 행으로 만든다. 계산도 같은 id를 두 번 세지 않는다.
        row = dep(400_000, "bank-1")
        line = line_of(reconcile_settlements([exp()], [row, row], today=TODAY))
        assert line.deposited_minor == 400_000
        assert len(line.deposits) == 1


class TestWarnings:
    def test_a_misaligned_period_is_flagged(self) -> None:
        line = line_of(reconcile_settlements([exp(period_aligned=False)], [], today=TODAY))
        assert SettlementWarning.PERIOD_MISALIGNED in line.warnings

    def test_an_overdue_deposit_is_flagged_only_while_unsettled(self) -> None:
        late = exp(expected_deposit_on=date(2026, 10, 5))
        assert (
            SettlementWarning.DEPOSIT_OVERDUE
            in line_of(reconcile_settlements([late], [dep(1, "b")], today=TODAY)).warnings
        )
        done = line_of(reconcile_settlements([late], [dep(925_000, "b")], today=TODAY))
        assert SettlementWarning.DEPOSIT_OVERDUE not in done.warnings
        on_time = exp(expected_deposit_on=date(2026, 10, 10))
        assert (
            SettlementWarning.DEPOSIT_OVERDUE
            not in line_of(reconcile_settlements([on_time], [], today=TODAY)).warnings
        )

    def test_a_deposit_before_the_period_ended_is_flagged(self) -> None:
        early = dep(925_000, "bank-1", deposited_at=kst(10, 1, 12), deposited_on=date(2026, 10, 1))
        line = line_of(reconcile_settlements([exp()], [early], today=TODAY))
        assert SettlementWarning.DEPOSIT_BEFORE_PERIOD_END in line.warnings

    def test_mixed_cutoff_hours_in_one_report_are_flagged(self) -> None:
        report = reconcile_settlements(
            [exp("a"), exp("b", cutoff_hour=5, period_aligned=False)], [], today=TODAY
        )
        assert SettlementWarning.MIXED_BUSINESS_DAY_RULES in report.warnings


class TestTotals:
    def test_totals_are_kept_per_currency_and_ignore_mismatched_deposits(self) -> None:
        usd = exp(
            "usd-1",
            currency="USD",
            expected_net_minor=1000,
            gross_minor=1000,
            cancel_minor=0,
            fee_minor=0,
        )
        report = reconcile_settlements(
            [exp("krw-1"), usd],
            [
                dep(400_000, "b1", to="krw-1"),
                dep(1000, "b2", to="usd-1", currency="USD"),
                dep(5, "b3", to="krw-1", currency="USD"),
            ],
            today=TODAY,
        )
        totals = {t.currency: t for t in report.totals}
        assert totals["KRW"].expected_net_minor == 925_000
        assert totals["KRW"].deposited_minor == 400_000
        assert totals["KRW"].difference_minor == 525_000
        assert totals["USD"].deposited_minor == 1000
        assert totals["USD"].difference_minor == 0


class TestForbiddenClaims:
    def test_cash_reconciled_and_operating_profit_are_always_forbidden(self) -> None:
        scenarios = [
            reconcile_settlements([], [], today=TODAY),
            reconcile_settlements([exp()], [], today=TODAY),
            reconcile_settlements([exp()], [dep(400_000, "b1")], today=TODAY),
            reconcile_settlements([exp()], [dep(925_000, "b1")], today=TODAY),
            reconcile_settlements([exp()], [dep(925_001, "b1")], today=TODAY),
            reconcile_settlements([exp()], [dep(1, "b1", currency="USD")], today=TODAY),
        ]
        for report in scenarios:
            assert CLAIM_CASH_RECONCILED in report.forbidden_claims
            assert CLAIM_OPERATING_PROFIT in report.forbidden_claims
        assert set(FORBIDDEN_ALWAYS) == {CLAIM_CASH_RECONCILED, CLAIM_OPERATING_PROFIT}

    @pytest.mark.parametrize(
        "deposits",
        [
            [],
            [dep(400_000, "b1")],
            [dep(925_001, "b1")],
            [dep(925_000, "b1"), dep(1, "b2", currency="USD")],
            [dep(925_000, "b1"), dep(7, "b2", to=None)],
        ],
        ids=["none", "partial", "over", "foreign-currency", "stray-deposit"],
    )
    def test_settlement_complete_stays_forbidden_until_every_line_matches(self, deposits) -> None:
        report = reconcile_settlements([exp()], deposits, today=TODAY)
        assert CLAIM_SETTLEMENT_COMPLETE in report.forbidden_claims

    def test_settlement_complete_is_released_only_when_all_lines_match_and_nothing_is_stray(
        self,
    ) -> None:
        report = reconcile_settlements([exp()], [dep(925_000, "b1")], today=TODAY)
        assert CLAIM_SETTLEMENT_COMPLETE not in report.forbidden_claims
        assert CLAIM_CASH_RECONCILED in report.forbidden_claims

    def test_an_empty_report_never_releases_settlement_complete(self) -> None:
        assert (
            CLAIM_SETTLEMENT_COMPLETE in reconcile_settlements([], [], today=TODAY).forbidden_claims
        )

    def test_a_report_of_only_nothing_due_lines_never_releases_settlement_complete(self) -> None:
        zero = exp(gross_minor=80_000, cancel_minor=80_000, fee_minor=0, expected_net_minor=0)
        report = reconcile_settlements([zero], [], today=TODAY)
        assert CLAIM_SETTLEMENT_COMPLETE in report.forbidden_claims

    def test_no_value_in_the_report_asserts_a_forbidden_claim(self) -> None:
        """금지 주장 문자열이 상태·경고·확인된 주장 어디에도 값으로 나오지 않는다."""
        forbidden = {CLAIM_CASH_RECONCILED, CLAIM_OPERATING_PROFIT, CLAIM_SETTLEMENT_COMPLETE}
        scenarios = [
            reconcile_settlements([exp()], [], today=TODAY),
            reconcile_settlements([exp()], [dep(400_000, "b1")], today=TODAY),
            reconcile_settlements([exp()], [dep(925_000, "b1")], today=TODAY),
            reconcile_settlements([exp()], [dep(1, "b1", currency="USD")], today=TODAY),
        ]
        for report in scenarios:
            payload = asdict(report)
            payload.pop("forbidden_claims")
            seen = _string_values(json.loads(json.dumps(payload, default=str)))
            assert seen.isdisjoint(forbidden), seen & forbidden

    def test_deposit_confirmed_is_the_only_claim_a_line_can_carry(self) -> None:
        report = reconcile_settlements([exp()], [dep(925_000, "b1")], today=TODAY)
        assert line_of(report).confirmed_claims == (CLAIM_DEPOSIT_CONFIRMED,)
