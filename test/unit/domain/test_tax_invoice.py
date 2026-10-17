"""P71-F029 전자세금계산서 발행 요청 값 객체: 검증, 합계, 승인 결속 해시, 관리 키.

사업자등록번호는 모두 합성이다. 검사 숫자 규칙을 만족하도록 계산한 값이며 실제 사업자의 번호를
쓰지 않는다. 이 시험이 고정하는 것은 다음과 같다.

1. 사업자등록번호는 10자리이고 검사 숫자가 맞아야 한다. 하이픈은 허용하고 저장은 숫자만 쓴다.
2. 품목은 1개 이상이고 금액은 음수가 아니며, 영세율이면 세액이 0이다.
   공급자와 공급받는자는 달라야 한다.
3. 세액을 이 모듈이 계산하지 않는다. 호출자가 준 값을 합산할 뿐이다(세금 계산은 별도 규칙의 몫이다).
4. 승인에 묶는 해시는 내용이 하나라도 바뀌면 달라지고, 같은 내용이면 항상 같다.
5. 관리 키는 승인과 내용에서만 나오며, 길이와 문자가 제한된다.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects.tax_invoice import (
    TaxInvoiceDraft,
    TaxInvoiceLine,
    TaxInvoiceParty,
    TaxType,
    draft_payload_hash,
    management_key_for,
    validate_registration_number,
)

SUPPLIER_NO = "1234567891"
BUYER_NO = "1357902464"


def _party(number=SUPPLIER_NO, name="합성상회"):
    return TaxInvoiceParty(
        registration_number=number,
        name=name,
        representative="홍길동",
        email="biz@example.invalid",
    )


def _line(name="원두 납품", quantity=2, unit_price=50_000, supply=100_000, tax=10_000):
    return TaxInvoiceLine(
        item_name=name,
        quantity=quantity,
        unit_price_krw=unit_price,
        supply_krw=supply,
        tax_krw=tax,
    )


def _draft(**overrides):
    base = {
        "draft_id": "draft-1",
        "issue_date": date(2026, 10, 10),
        "supplier": _party(SUPPLIER_NO),
        "buyer": _party(BUYER_NO, "합성카페"),
        "lines": (_line(),),
        "tax_type": TaxType.TAXABLE,
        "memo": "",
    }
    return TaxInvoiceDraft(**(base | overrides))


@pytest.mark.parametrize(
    "value, expected",
    [(SUPPLIER_NO, SUPPLIER_NO), ("123-45-67891", SUPPLIER_NO), (" 1357902464 ", BUYER_NO)],
)
def test_valid_registration_numbers_are_normalized_to_digits(value, expected):
    assert validate_registration_number(value) == expected


@pytest.mark.parametrize(
    "value",
    ["", "123456789", "12345678901", "1234567890", "abcdefghij", "123-45-6789", None, 1234567891],
)
def test_invalid_registration_numbers_are_rejected(value):
    with pytest.raises(InvalidValue):
        validate_registration_number(value)


def test_totals_are_the_sum_of_the_caller_supplied_lines():
    draft = _draft(lines=(_line(), _line("라떼 시럽", 1, 20_000, 20_000, 2_000)))
    assert draft.supply_total_krw == 120_000
    assert draft.tax_total_krw == 12_000
    assert draft.total_krw == 132_000


def test_the_module_does_not_compute_tax():
    # 세액이 공급가액의 10%가 아니어도 이 값 객체는 거절하지 않는다. 세금 계산은 세무 규칙의 몫이다.
    draft = _draft(lines=(_line(supply=100_000, tax=9_999),))
    assert draft.tax_total_krw == 9_999


@pytest.mark.parametrize(
    "build",
    [
        lambda: _draft(lines=()),
        lambda: _draft(lines=tuple(_line(f"item-{i}") for i in range(100))),
        lambda: _draft(supplier=_party(SUPPLIER_NO), buyer=_party(SUPPLIER_NO, "같은번호")),
        lambda: _draft(draft_id=""),
        lambda: _draft(draft_id="x" * 65),
        lambda: _draft(memo="m" * 201),
        lambda: _draft(lines=(_line(supply=-1),)),
        lambda: _draft(lines=(_line(tax=-1),)),
        lambda: _draft(lines=(_line(unit_price=-5),)),
        lambda: _draft(lines=(_line(quantity=0),)),
        lambda: _draft(lines=(_line(name=""),)),
        lambda: _draft(lines=(_line(name="n" * 101),)),
        lambda: _draft(tax_type=TaxType.ZERO_RATED),
        lambda: _draft(issue_date="2026-10-10"),
    ],
)
def test_invalid_drafts_are_rejected(build):
    with pytest.raises(InvalidValue):
        build()


def test_zero_rated_invoices_need_zero_tax():
    ok = _draft(tax_type=TaxType.ZERO_RATED, lines=(_line(tax=0),))
    assert ok.tax_total_krw == 0


def test_party_fields_are_validated():
    with pytest.raises(InvalidValue):
        TaxInvoiceParty("1234567890", "이름", "대표")
    with pytest.raises(InvalidValue):
        TaxInvoiceParty(SUPPLIER_NO, "", "대표")
    with pytest.raises(InvalidValue):
        TaxInvoiceParty(SUPPLIER_NO, "이름", "대표", email="not-an-email")


def test_payload_hash_is_stable_and_sensitive_to_every_field():
    draft = _draft()
    assert draft_payload_hash(draft) == draft_payload_hash(_draft())
    changed = [
        replace(draft, draft_id="draft-2"),
        replace(draft, issue_date=date(2026, 10, 11)),
        replace(draft, buyer=_party(BUYER_NO, "다른상호")),
        replace(draft, lines=(_line(supply=100_001),)),
        replace(draft, memo="메모"),
        replace(draft, tax_type=TaxType.ZERO_RATED, lines=(_line(tax=0),)),
    ]
    hashes = {draft_payload_hash(item) for item in changed} | {draft_payload_hash(draft)}
    assert len(hashes) == len(changed) + 1


def test_management_key_comes_only_from_approval_and_content():
    payload_hash = draft_payload_hash(_draft())
    key = management_key_for("approval-1", payload_hash)
    assert key == management_key_for("approval-1", payload_hash)
    assert key != management_key_for("approval-2", payload_hash)
    assert key != management_key_for("approval-1", "0" * 64)
    assert 1 <= len(key) <= 24 and key.isalnum()
    with pytest.raises(InvalidValue):
        management_key_for("", payload_hash)
