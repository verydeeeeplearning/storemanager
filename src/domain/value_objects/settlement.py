"""P71-F024: 정산 예정·입금 원장의 값 객체와 입력 계약.

원장의 행은 두 종류다.
- 정산 예정(`expected_settlement`): 카드사나 배달 앱의 정산서 한 건. 기간, 매출 총액, 취소액,
  수수료, 정산 예정액을 담는다. 예정액은 `총액 - 취소 - 수수료`와 같아야 한다.
- 입금(`deposit`): 은행 입금 한 건. 어느 정산서를 채우는 돈인지 (원천 이름, 참조)로 가리킬 수
  있다. 정산서보다 먼저 들어와도 저장되고, 대사에서 연결된다.

금액은 최소 통화 단위 정수와 통화 코드를 함께 다룬다. 부동소수를 쓰지 않는다. 통화가 다른 금액은
더하지 않는다. 영업일 규칙은 `services.business_day`가 정하고, 입금일에는 적용하지 않는다.
은행이 기록한 날짜가 입금일이기 때문이다.

이 모듈은 외부 라이브러리와 시계에 의존하지 않는다. 현재 시각은 `now` 인자로 받는다.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any, Final

from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.services.business_day import BusinessDayRule, business_period
from src.domain.services.korea_time import kst_date

#: 최소 단위 자릿수. 금액은 이 단위의 정수로 저장한다(KRW는 원, USD는 센트).
SUPPORTED_CURRENCIES: Final[dict[str, int]] = {"KRW": 0, "JPY": 0, "USD": 2, "EUR": 2, "CNY": 2}
MAX_AMOUNT_MINOR: Final = 10**13
MAX_LABEL_LENGTH: Final = 64
MAX_REFERENCE_LENGTH: Final = 200
MAX_PERIOD_DAYS: Final = 62
HASH_VERSION: Final = "settlement-ledger-v1"


class SettlementError(StrEnum):
    UNSUPPORTED_CURRENCY = "unsupported_currency"
    CURRENCY_MISMATCH = "currency_mismatch"
    NEGATIVE_AMOUNT = "negative_amount"
    AMOUNT_TOO_LARGE = "amount_too_large"
    NON_POSITIVE_DEPOSIT = "non_positive_deposit"
    CANCEL_EXCEEDS_GROSS = "cancel_exceeds_gross"
    FEE_EXCEEDS_SETTLEMENT = "fee_exceeds_settlement"
    NET_DOES_NOT_ADD_UP = "net_does_not_add_up"
    INVALID_PERIOD = "invalid_period"
    PERIOD_TOO_LONG = "period_too_long"
    PERIOD_IN_FUTURE = "period_in_future"
    PERIOD_OVERLAP = "period_overlap"
    INVALID_DEPOSIT_TIME = "invalid_deposit_time"
    DEPOSIT_IN_FUTURE = "deposit_in_future"
    INVALID_LABEL = "invalid_label"
    INVALID_REFERENCE = "invalid_reference"
    INCOMPLETE_SETTLEMENT_LINK = "incomplete_settlement_link"
    ENTRY_CONFLICT = "entry_conflict"
    INVALID_CORRECTION = "invalid_correction"
    READ_LIMIT_EXCEEDED = "read_limit_exceeded"


class SettlementRejected(InvalidValue):
    """입력을 원장에 쓸 수 없다. `code`는 화면과 API가 쓰는 안정된 이유 코드다."""

    def __init__(self, code: SettlementError, message: str | None = None) -> None:
        self.code = code
        super().__init__(message or code.value)


class SettlementEntryConflict(IllegalTransition):
    """같은 참조로 이미 저장된 행과 내용이 다르다. 금액을 두 번 세지 않으려고 거절한다."""

    def __init__(self) -> None:
        self.code = SettlementError.ENTRY_CONFLICT
        super().__init__(SettlementError.ENTRY_CONFLICT.value)


class EntryKind(StrEnum):
    EXPECTED_SETTLEMENT = "expected_settlement"
    DEPOSIT = "deposit"


def normalize_currency(code: str) -> str:
    if not isinstance(code, str):
        raise SettlementRejected(SettlementError.UNSUPPORTED_CURRENCY)
    normalized = code.strip().upper()
    if normalized not in SUPPORTED_CURRENCIES:
        raise SettlementRejected(SettlementError.UNSUPPORTED_CURRENCY)
    return normalized


def _whole_number(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidValue(f"{name} must be an integer in minor currency units")
    return value


@dataclass(frozen=True)
class Money:
    """통화가 붙은 금액(최소 통화 단위 정수). 음수는 차이를 나타낼 때만 쓴다."""

    amount_minor: int
    currency: str

    def __post_init__(self) -> None:
        _whole_number(self.amount_minor, "amount")
        object.__setattr__(self, "currency", normalize_currency(self.currency))

    def _same_currency(self, other: Money) -> None:
        if other.currency != self.currency:
            raise SettlementRejected(SettlementError.CURRENCY_MISMATCH)

    def __add__(self, other: Money) -> Money:
        self._same_currency(other)
        return Money(self.amount_minor + other.amount_minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same_currency(other)
        return Money(self.amount_minor - other.amount_minor, self.currency)


def normalize_source_label(label: str) -> tuple[str, str]:
    """원천 이름을 검증하고 (표시 이름, 비교 키)를 돌려준다."""

    text = unicodedata.normalize("NFC", label).strip() if isinstance(label, str) else ""
    if not 1 <= len(text) <= MAX_LABEL_LENGTH or not text.isprintable():
        raise SettlementRejected(SettlementError.INVALID_LABEL)
    return text, text.casefold()


def normalize_reference(reference: str) -> str:
    text = unicodedata.normalize("NFC", reference).strip() if isinstance(reference, str) else ""
    if not 1 <= len(text) <= MAX_REFERENCE_LENGTH or not text.isprintable():
        raise SettlementRejected(SettlementError.INVALID_REFERENCE)
    return text


def _non_negative(value: Any, name: str) -> int:
    amount = _whole_number(value, name)
    if amount < 0:
        raise SettlementRejected(SettlementError.NEGATIVE_AMOUNT, f"{name} cannot be negative")
    if amount > MAX_AMOUNT_MINOR:
        raise SettlementRejected(SettlementError.AMOUNT_TOO_LARGE, f"{name} is too large")
    return amount


def _aware(moment: datetime, code: SettlementError) -> datetime:
    if not isinstance(moment, datetime) or moment.tzinfo is None or moment.utcoffset() is None:
        raise SettlementRejected(code, "a timezone-aware time is required")
    return moment


def _hash(parts: list[Any]) -> str:
    return hashlib.sha256(
        json.dumps(
            [HASH_VERSION, *parts], ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def _instant(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


@dataclass(frozen=True)
class ExpectedSettlementEntry:
    kind: EntryKind
    source_label: str
    source_label_key: str
    source_ref: str
    currency: str
    gross_minor: int
    cancel_minor: int
    fee_minor: int
    expected_net_minor: int
    period_start_at: datetime
    period_end_at: datetime
    first_business_date: date
    last_business_date: date
    period_aligned: bool
    cutoff_hour: int
    expected_deposit_on: date | None
    content_hash: str


@dataclass(frozen=True)
class DepositEntry:
    kind: EntryKind
    source_label: str
    source_label_key: str
    source_ref: str
    currency: str
    amount_minor: int
    deposited_at: datetime
    deposited_on: date
    settles_label: str | None
    settles_label_key: str | None
    settles_ref: str | None
    content_hash: str


def build_expected_settlement(
    *,
    source_label: str,
    source_ref: str,
    currency: str,
    gross_minor: int,
    cancel_minor: int,
    fee_minor: int,
    expected_net_minor: int,
    period_start_at: datetime,
    period_end_at: datetime,
    now: datetime,
    cutoff_hour: int = 0,
    expected_deposit_on: date | None = None,
) -> ExpectedSettlementEntry:
    label, label_key = normalize_source_label(source_label)
    reference = normalize_reference(source_ref)
    code = normalize_currency(currency)
    gross = _non_negative(gross_minor, "gross")
    cancel = _non_negative(cancel_minor, "cancel")
    fee = _non_negative(fee_minor, "fee")
    net = _non_negative(expected_net_minor, "expected net")
    if cancel > gross:
        raise SettlementRejected(SettlementError.CANCEL_EXCEEDS_GROSS)
    if fee > gross - cancel:
        raise SettlementRejected(SettlementError.FEE_EXCEEDS_SETTLEMENT)
    if net != gross - cancel - fee:
        raise SettlementRejected(SettlementError.NET_DOES_NOT_ADD_UP)

    start = _aware(period_start_at, SettlementError.INVALID_PERIOD)
    end = _aware(period_end_at, SettlementError.INVALID_PERIOD)
    rule = BusinessDayRule(cutoff_hour=cutoff_hour)
    try:
        period = business_period(start, end, rule)
    except InvalidValue as exc:
        raise SettlementRejected(SettlementError.INVALID_PERIOD) from exc
    if period.day_count > MAX_PERIOD_DAYS:
        raise SettlementRejected(SettlementError.PERIOD_TOO_LONG)
    if end > _aware(now, SettlementError.PERIOD_IN_FUTURE):
        raise SettlementRejected(SettlementError.PERIOD_IN_FUTURE)
    if expected_deposit_on is not None:
        if isinstance(expected_deposit_on, datetime) or not isinstance(expected_deposit_on, date):
            raise InvalidValue("expected deposit date must be a date")
        if expected_deposit_on < period.first_date:
            raise SettlementRejected(
                SettlementError.INVALID_PERIOD, "expected deposit precedes the period"
            )

    return ExpectedSettlementEntry(
        kind=EntryKind.EXPECTED_SETTLEMENT,
        source_label=label,
        source_label_key=label_key,
        source_ref=reference,
        currency=code,
        gross_minor=gross,
        cancel_minor=cancel,
        fee_minor=fee,
        expected_net_minor=net,
        period_start_at=start,
        period_end_at=end,
        first_business_date=period.first_date,
        last_business_date=period.last_date,
        period_aligned=period.aligned,
        cutoff_hour=rule.cutoff_hour,
        expected_deposit_on=expected_deposit_on,
        content_hash=_hash(
            [
                EntryKind.EXPECTED_SETTLEMENT.value,
                label_key,
                reference,
                code,
                gross,
                cancel,
                fee,
                net,
                _instant(start),
                _instant(end),
                rule.cutoff_hour,
                None if expected_deposit_on is None else expected_deposit_on.isoformat(),
            ]
        ),
    )


def build_deposit(
    *,
    source_label: str,
    source_ref: str,
    currency: str,
    amount_minor: int,
    deposited_at: datetime,
    now: datetime,
    settles_label: str | None = None,
    settles_ref: str | None = None,
) -> DepositEntry:
    label, label_key = normalize_source_label(source_label)
    reference = normalize_reference(source_ref)
    code = normalize_currency(currency)
    amount = _whole_number(amount_minor, "deposit amount")
    if amount <= 0:
        raise SettlementRejected(SettlementError.NON_POSITIVE_DEPOSIT)
    amount = _non_negative(amount, "deposit amount")
    moment = _aware(deposited_at, SettlementError.INVALID_DEPOSIT_TIME)
    if moment > _aware(now, SettlementError.DEPOSIT_IN_FUTURE):
        raise SettlementRejected(SettlementError.DEPOSIT_IN_FUTURE)

    if (settles_label is None) != (settles_ref is None):
        raise SettlementRejected(SettlementError.INCOMPLETE_SETTLEMENT_LINK)
    link_label: str | None = None
    link_key: str | None = None
    link_ref: str | None = None
    if settles_label is not None and settles_ref is not None:
        link_label, link_key = normalize_source_label(settles_label)
        link_ref = normalize_reference(settles_ref)

    return DepositEntry(
        kind=EntryKind.DEPOSIT,
        source_label=label,
        source_label_key=label_key,
        source_ref=reference,
        currency=code,
        amount_minor=amount,
        deposited_at=moment,
        deposited_on=kst_date(moment),
        settles_label=link_label,
        settles_label_key=link_key,
        settles_ref=link_ref,
        content_hash=_hash(
            [
                EntryKind.DEPOSIT.value,
                label_key,
                reference,
                code,
                amount,
                _instant(moment),
                link_key,
                link_ref,
            ]
        ),
    )


@dataclass(frozen=True)
class StoredExpectation:
    """저장된 정산 예정 행(조회용)."""

    id: str
    source_label: str
    source_label_key: str
    source_ref: str
    currency: str
    gross_minor: int
    cancel_minor: int
    fee_minor: int
    expected_net_minor: int
    period_start_at: datetime
    period_end_at: datetime
    first_business_date: date
    last_business_date: date
    period_aligned: bool
    cutoff_hour: int
    expected_deposit_on: date | None


@dataclass(frozen=True)
class StoredDeposit:
    """저장된 입금 행(조회용)."""

    id: str
    source_label: str
    source_label_key: str
    source_ref: str
    currency: str
    amount_minor: int
    deposited_at: datetime
    deposited_on: date
    settles_label_key: str | None
    settles_ref: str | None


def correction_reason(value: str | None) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not 1 <= len(text) <= 1000 or not text.isprintable():
        raise SettlementRejected(SettlementError.INVALID_CORRECTION)
    return text


@dataclass(frozen=True)
class StoredCorrection:
    entry_id: str
    replaces_entry_id: str
    entry_kind: str
    source_label: str
    source_ref: str
    currency: str
    amount_minor: int
    previous_amount_minor: int
    reason: str
    is_void: bool
    created_by: str
    created_at: datetime
