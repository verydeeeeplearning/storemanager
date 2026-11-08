"""P71-F024: 정산 예정과 입금의 대사 계산.

정산 행마다 연결된 입금 행을 모아 입금 합계와 차이를 구하고, 상태 하나를 붙인다. 이 계산은 점주가
입력한 정산서와 입금 내역만 본다. 은행 계좌 전체와 대조하지 않으므로 다음 주장은 하지 않는다.

- `cash_reconciled`(현금 대사 완료)와 `operating_profit`(영업이익)은 항상 금지한다.
- `settlement_complete`(정산 완료)는 범위 안의 모든 정산 행이 입금과 정확히 일치하고, 어느
  정산 행에도 연결되지 않은 입금이 없을 때만 풀린다.
- `deposit_confirmed`(입금 확인)는 상태가 일치인 정산 행 하나에 대해서만 말할 수 있다.

상태 이름에는 위 주장 문자열을 쓰지 않는다. 상태 이름이 곧 주장으로 읽히는 것을 막기 위해서다.
마진 응답의 금지 목록(`finance.py`의 `forbidden_claims`)은 이 모듈이 바꾸지 않는다.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Final

from src.domain.value_objects.settlement import StoredCorrection, StoredDeposit, StoredExpectation

CLAIM_CASH_RECONCILED: Final = "cash_reconciled"
CLAIM_OPERATING_PROFIT: Final = "operating_profit"
CLAIM_SETTLEMENT_COMPLETE: Final = "settlement_complete"
CLAIM_DEPOSIT_CONFIRMED: Final = "deposit_confirmed"

FORBIDDEN_ALWAYS: Final = (CLAIM_CASH_RECONCILED, CLAIM_OPERATING_PROFIT)

REASON_NO_REFERENCE: Final = "no_settlement_reference"
REASON_NOT_FOUND: Final = "settlement_not_found"


class SettlementStatus(StrEnum):
    AWAITING_DEPOSIT = "awaiting_deposit"
    PARTIALLY_DEPOSITED = "partially_deposited"
    MATCHED = "matched"
    OVERDEPOSITED = "overdeposited"
    CURRENCY_MISMATCH = "currency_mismatch"
    NOTHING_DUE = "nothing_due"


class SettlementWarning(StrEnum):
    PERIOD_MISALIGNED = "period_misaligned"
    DEPOSIT_OVERDUE = "deposit_overdue"
    DEPOSIT_BEFORE_PERIOD_END = "deposit_before_period_end"
    MIXED_BUSINESS_DAY_RULES = "mixed_business_day_rules"


@dataclass(frozen=True)
class LinkedDeposit:
    id: str
    source_label: str
    source_ref: str
    amount_minor: int
    currency: str
    deposited_at: datetime
    deposited_on: date
    #: 정산 행과 통화가 같아 합계에 들어갔는가. 다른 통화는 표시만 한다.
    counted: bool


@dataclass(frozen=True)
class UnlinkedDeposit:
    id: str
    source_label: str
    source_ref: str
    amount_minor: int
    currency: str
    deposited_at: datetime
    deposited_on: date
    settles_label: str | None
    settles_ref: str | None
    reason: str


@dataclass(frozen=True)
class SettlementLine:
    expectation_id: str
    source_label: str
    source_ref: str
    currency: str
    period_start_at: datetime
    period_end_at: datetime
    first_business_date: date
    last_business_date: date
    gross_minor: int
    cancel_minor: int
    fee_minor: int
    expected_net_minor: int
    expected_deposit_on: date | None
    cutoff_hour: int
    deposits: tuple[LinkedDeposit, ...]
    deposited_minor: int
    difference_minor: int
    status: SettlementStatus
    warnings: tuple[SettlementWarning, ...]
    confirmed_claims: tuple[str, ...]


@dataclass(frozen=True)
class CurrencyTotals:
    currency: str
    expected_net_minor: int
    deposited_minor: int
    difference_minor: int


@dataclass(frozen=True)
class SettlementReport:
    lines: tuple[SettlementLine, ...]
    unlinked_deposits: tuple[UnlinkedDeposit, ...]
    totals: tuple[CurrencyTotals, ...]
    warnings: tuple[SettlementWarning, ...]
    forbidden_claims: tuple[str, ...]
    corrections: tuple[StoredCorrection, ...] = ()


def _unique_deposits(deposits: Iterable[StoredDeposit]) -> list[StoredDeposit]:
    seen: set[str] = set()
    unique: list[StoredDeposit] = []
    for deposit in deposits:
        if deposit.id not in seen:
            seen.add(deposit.id)
            unique.append(deposit)
    return sorted(
        unique, key=lambda item: (item.deposited_at, item.source_label_key, item.source_ref)
    )


def _status(
    expected_net: int, deposited: int, *, any_deposit: bool, mismatch: bool
) -> SettlementStatus:
    if mismatch:
        return SettlementStatus.CURRENCY_MISMATCH
    if not any_deposit:
        return (
            SettlementStatus.NOTHING_DUE if expected_net == 0 else SettlementStatus.AWAITING_DEPOSIT
        )
    if deposited < expected_net:
        return SettlementStatus.PARTIALLY_DEPOSITED
    if deposited == expected_net:
        return SettlementStatus.MATCHED
    return SettlementStatus.OVERDEPOSITED


def _line(
    expectation: StoredExpectation, linked: Sequence[StoredDeposit], *, today: date
) -> SettlementLine:
    counted = [d for d in linked if d.currency == expectation.currency]
    mismatch = len(counted) != len(linked)
    deposited = sum(d.amount_minor for d in counted)
    status = _status(
        expectation.expected_net_minor, deposited, any_deposit=bool(linked), mismatch=mismatch
    )
    warnings: list[SettlementWarning] = []
    if not expectation.period_aligned:
        warnings.append(SettlementWarning.PERIOD_MISALIGNED)
    if (
        expectation.expected_deposit_on is not None
        and expectation.expected_deposit_on < today
        and status not in (SettlementStatus.MATCHED, SettlementStatus.NOTHING_DUE)
    ):
        warnings.append(SettlementWarning.DEPOSIT_OVERDUE)
    if any(d.deposited_at < expectation.period_end_at for d in counted):
        warnings.append(SettlementWarning.DEPOSIT_BEFORE_PERIOD_END)
    return SettlementLine(
        expectation_id=expectation.id,
        source_label=expectation.source_label,
        source_ref=expectation.source_ref,
        currency=expectation.currency,
        period_start_at=expectation.period_start_at,
        period_end_at=expectation.period_end_at,
        first_business_date=expectation.first_business_date,
        last_business_date=expectation.last_business_date,
        gross_minor=expectation.gross_minor,
        cancel_minor=expectation.cancel_minor,
        fee_minor=expectation.fee_minor,
        expected_net_minor=expectation.expected_net_minor,
        expected_deposit_on=expectation.expected_deposit_on,
        cutoff_hour=expectation.cutoff_hour,
        deposits=tuple(
            LinkedDeposit(
                id=d.id,
                source_label=d.source_label,
                source_ref=d.source_ref,
                amount_minor=d.amount_minor,
                currency=d.currency,
                deposited_at=d.deposited_at,
                deposited_on=d.deposited_on,
                counted=d.currency == expectation.currency,
            )
            for d in linked
        ),
        deposited_minor=deposited,
        difference_minor=expectation.expected_net_minor - deposited,
        status=status,
        warnings=tuple(warnings),
        confirmed_claims=(CLAIM_DEPOSIT_CONFIRMED,) if status is SettlementStatus.MATCHED else (),
    )


def reconcile_settlements(
    expectations: Sequence[StoredExpectation],
    deposits: Sequence[StoredDeposit],
    *,
    today: date,
) -> SettlementReport:
    """정산 예정 행과 입금 행을 연결해 대사 결과를 만든다.

    입금은 (정산 원천 이름 키, 정산 참조)가 정산 행의 (원천 이름 키, 참조)와 같을 때 연결된다.
    """

    unique = _unique_deposits(deposits)
    by_key: dict[tuple[str, str], StoredExpectation] = {
        (e.source_label_key, e.source_ref): e for e in expectations
    }
    linked: dict[str, list[StoredDeposit]] = {e.id: [] for e in expectations}
    unlinked: list[UnlinkedDeposit] = []
    for deposit in unique:
        target = (
            None
            if deposit.settles_ref is None or deposit.settles_label_key is None
            else by_key.get((deposit.settles_label_key, deposit.settles_ref))
        )
        if target is not None:
            linked[target.id].append(deposit)
            continue
        unlinked.append(
            UnlinkedDeposit(
                id=deposit.id,
                source_label=deposit.source_label,
                source_ref=deposit.source_ref,
                amount_minor=deposit.amount_minor,
                currency=deposit.currency,
                deposited_at=deposit.deposited_at,
                deposited_on=deposit.deposited_on,
                settles_label=deposit.settles_label_key,
                settles_ref=deposit.settles_ref,
                reason=REASON_NO_REFERENCE if deposit.settles_ref is None else REASON_NOT_FOUND,
            )
        )

    ordered = sorted(
        expectations, key=lambda e: (e.first_business_date, e.source_label_key, e.source_ref)
    )
    lines = tuple(_line(e, linked[e.id], today=today) for e in ordered)

    totals: dict[str, list[int]] = {}
    for line in lines:
        bucket = totals.setdefault(line.currency, [0, 0])
        bucket[0] += line.expected_net_minor
        bucket[1] += line.deposited_minor
    currency_totals = tuple(
        CurrencyTotals(
            currency=code,
            expected_net_minor=expected,
            deposited_minor=deposited,
            difference_minor=expected - deposited,
        )
        for code, (expected, deposited) in sorted(totals.items())
    )

    warnings: list[SettlementWarning] = []
    if len({line.cutoff_hour for line in lines}) > 1:
        warnings.append(SettlementWarning.MIXED_BUSINESS_DAY_RULES)

    complete = (
        bool(lines)
        and not unlinked
        and all(
            line.status in (SettlementStatus.MATCHED, SettlementStatus.NOTHING_DUE)
            for line in lines
        )
        and any(line.status is SettlementStatus.MATCHED for line in lines)
    )
    forbidden = FORBIDDEN_ALWAYS if complete else (*FORBIDDEN_ALWAYS, CLAIM_SETTLEMENT_COMPLETE)
    return SettlementReport(
        lines=lines,
        unlinked_deposits=tuple(unlinked),
        totals=currency_totals,
        warnings=tuple(warnings),
        forbidden_claims=forbidden,
    )
