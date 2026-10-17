"""P71-F029 전자세금계산서 발행 요청 값 객체.

공급자(팝빌) 계약 전이므로 이 모듈은 공급자 중립이다. 발행 요청의 내용 검증, 합계, 승인에 묶는
해시, 공급자 쪽 관리 키만 정의한다. I/O, 데이터베이스, 시계를 쓰지 않는다.

- 세액은 이 모듈이 계산하지 않는다. 호출자가 준 값을 합산할 뿐이며, 세금 계산 규칙은 별도 세무
  규칙(PLAN71 F028)의 몫이다.
- 공급자 연결 사실, 법적 효력, 신고 완료를 주장하지 않는다. 홈택스 수집은 계약에 없다.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.value_objects.approval import canonical_payload_hash

PAYLOAD_VERSION = "tax-invoice-draft-v1"
KEY_VERSION = "tax-invoice-key-v1"
MAX_LINES = 99
MAX_MEMO = 200

_REGISTRATION_WEIGHTS = (1, 3, 7, 1, 3, 7, 1, 3, 5)
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class TaxType(StrEnum):
    TAXABLE = "taxable"
    ZERO_RATED = "zero_rated"


def validate_registration_number(value: object) -> str:
    """사업자등록번호를 검증해 숫자 10자리로 돌려준다. 하이픈과 앞뒤 공백은 허용한다."""

    if not isinstance(value, str):
        raise InvalidValue("registration number must be text")
    digits = value.strip().replace("-", "")
    if not re.fullmatch(r"[0-9]{10}", digits):
        raise InvalidValue("registration number must have 10 digits")
    total = sum(int(d) * w for d, w in zip(digits[:9], _REGISTRATION_WEIGHTS, strict=True))
    total += (int(digits[8]) * 5) // 10
    if (10 - total % 10) % 10 != int(digits[9]):
        raise InvalidValue("registration number check digit does not match")
    return digits


def _text(value: object, label: str, *, low: int, high: int) -> str:
    if not isinstance(value, str):
        raise InvalidValue(f"{label} must be text")
    text = value.strip()
    if not low <= len(text) <= high or not text.isprintable():
        raise InvalidValue(f"{label} length or characters are invalid")
    return text


@dataclass(frozen=True)
class TaxInvoiceParty:
    registration_number: str
    name: str
    representative: str
    email: str | None = None
    address: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "registration_number", validate_registration_number(self.registration_number)
        )
        object.__setattr__(self, "name", _text(self.name, "party name", low=1, high=100))
        object.__setattr__(
            self, "representative", _text(self.representative, "representative", low=1, high=50)
        )
        if self.email is not None:
            email = _text(self.email, "email", low=3, high=100)
            if not _EMAIL.fullmatch(email):
                raise InvalidValue("email is not valid")
            object.__setattr__(self, "email", email)
        if self.address is not None:
            object.__setattr__(self, "address", _text(self.address, "address", low=1, high=200))


@dataclass(frozen=True)
class TaxInvoiceLine:
    item_name: str
    quantity: int | Decimal
    unit_price_krw: int
    supply_krw: int
    tax_krw: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "item_name", _text(self.item_name, "item name", low=1, high=100))
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int | Decimal):
            raise InvalidValue("quantity must be a number")
        if self.quantity <= 0:
            raise InvalidValue("quantity must be positive")
        for label, value in (
            ("unit price", self.unit_price_krw),
            ("supply amount", self.supply_krw),
            ("tax amount", self.tax_krw),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise InvalidValue(f"{label} must be a non-negative integer")


@dataclass(frozen=True)
class TaxInvoiceDraft:
    draft_id: str
    issue_date: date
    supplier: TaxInvoiceParty
    buyer: TaxInvoiceParty
    lines: tuple[TaxInvoiceLine, ...]
    tax_type: TaxType
    memo: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "draft_id", _text(self.draft_id, "draft id", low=1, high=64))
        if not isinstance(self.issue_date, date) or isinstance(self.issue_date, datetime):
            raise InvalidValue("issue date must be a date")
        if self.supplier.registration_number == self.buyer.registration_number:
            raise InvalidValue("supplier and buyer must differ")
        if not 1 <= len(self.lines) <= MAX_LINES:
            raise InvalidValue(f"an invoice needs 1 to {MAX_LINES} lines")
        if (
            not isinstance(self.memo, str)
            or len(self.memo) > MAX_MEMO
            or not (self.memo == "" or self.memo.isprintable())
        ):
            raise InvalidValue("memo is too long or has control characters")
        if self.tax_type is TaxType.ZERO_RATED and any(line.tax_krw for line in self.lines):
            raise InvalidValue("zero-rated invoices need zero tax")

    @property
    def supply_total_krw(self) -> int:
        return sum(line.supply_krw for line in self.lines)

    @property
    def tax_total_krw(self) -> int:
        return sum(line.tax_krw for line in self.lines)

    @property
    def total_krw(self) -> int:
        return self.supply_total_krw + self.tax_total_krw

    def as_payload(self) -> dict[str, Any]:
        def party(item: TaxInvoiceParty) -> dict[str, Any]:
            return {
                "registration_number": item.registration_number,
                "name": item.name,
                "representative": item.representative,
                "email": item.email,
                "address": item.address,
            }

        return {
            "version": PAYLOAD_VERSION,
            "draft_id": self.draft_id,
            "issue_date": self.issue_date.isoformat(),
            "supplier": party(self.supplier),
            "buyer": party(self.buyer),
            "tax_type": self.tax_type.value,
            "memo": self.memo,
            "lines": [
                {
                    "item_name": line.item_name,
                    "quantity": str(line.quantity),
                    "unit_price_krw": line.unit_price_krw,
                    "supply_krw": line.supply_krw,
                    "tax_krw": line.tax_krw,
                }
                for line in self.lines
            ],
        }


def draft_payload_hash(draft: TaxInvoiceDraft) -> str:
    """승인에 묶는 해시. 내용이 하나라도 바뀌면 달라진다."""

    return canonical_payload_hash(draft.as_payload())


def management_key_for(approval_id: str, payload_hash: str) -> str:
    """공급자에게 보낼 문서 관리 키. 승인과 내용에서만 나오므로 같은 승인은 항상 같은 키다.

    영문 소문자와 숫자 24자다. 공급자가 같은 관리 키의 중복 발행을 막는다는 가정은 계약 때
    확인해야 하며, 이 시스템은 그 가정과 무관하게 원장으로 중복을 막는다.
    """

    approval = _text(approval_id, "approval id", low=1, high=128)
    digest = hashlib.sha256(f"{KEY_VERSION}:{approval}:{payload_hash}".encode()).hexdigest()
    return digest[:24]
