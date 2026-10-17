"""Derived quantities must survive JSON transport and ordinary decimal contexts."""

from decimal import Decimal

import pytest
from src.infrastructure.api.internal_operations import _stock_number, _stock_text


@pytest.mark.parametrize(
    "value,expected",
    [
        ("12.000", 12),
        ("0.000000000001", "0.000000000001"),
        ("10000000000000001", "10000000000000001"),
        ("10000000000000000.000000000001", "10000000000000000.000000000001"),
    ],
)
def test_wire_quantities_never_round_a_fraction_or_an_unsafe_json_integer(value, expected):
    assert _stock_number(Decimal(value)) == expected
    assert Decimal(_stock_text(Decimal(value))) == Decimal(value)
