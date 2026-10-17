from decimal import Decimal

import pytest
from pydantic import ValidationError
from src.infrastructure.api.internal_operations import InventorySupplierEventBody


def body(**changes):
    return {
        "kind": "cancelled",
        "occurredAt": "2026-10-16T10:00:00+09:00",
        "sourceRef": "통화",
        "idempotencyKey": "supplier:1",
    } | changes


def test_fractional_cancellation_is_exact_and_never_accepts_authority_claims():
    amount = "0.000000000000000000001"
    assert InventorySupplierEventBody(**body(quantity=amount, unit="kg")).quantity == Decimal(
        amount
    )
    for changes in (
        {"quantity": "1"},
        {"unit": "kg"},
        {"quantity": "1000000.000000000000000000001", "unit": "kg"},
        {"actor_id": "forged"},
        {"occurredAt": "2026-10-16T10:00:00"},
    ):
        with pytest.raises(ValidationError):
            InventorySupplierEventBody(**body(**changes))


def test_partial_acceptance_names_the_cumulative_accepted_quantity():
    fact = InventorySupplierEventBody(**body(kind="accepted", quantity="1.25", unit="kg"))
    assert fact.quantity == Decimal("1.25") and fact.unit == "kg"
