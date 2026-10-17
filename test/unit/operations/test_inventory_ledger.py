from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from src.domain.entities.inventory_ledger import (
    StockMovement,
    StockSnapshot,
    convert_stock_units,
    reconcile_stock,
)
from src.domain.errors import InvalidValue

NOW = datetime(2026, 10, 16, 0, tzinfo=UTC)


def snapshot(*, head=2, basis="physical_count", included=()):
    return StockSnapshot(
        "tenant", "store", "beans", Decimal(10), "kg", NOW, head, basis, frozenset(included)
    )


def movement(ref, revision, quantity, *, after=False, unit="kg"):
    return StockMovement(
        ref,
        "tenant",
        "store",
        "beans",
        Decimal(quantity),
        unit,
        NOW + timedelta(hours=1 if after else -1),
        revision,
    )


def test_counted_receipts_are_not_added_again_and_only_later_movements_change_stock():
    result = reconcile_stock(
        snapshot(), (movement("received", 1, "4"), movement("sold", 2, "-1", after=True))
    )
    assert result.on_hand == Decimal(9) and result.available == Decimal(9)
    assert result.state == "complete"


def test_a_late_backdated_receipt_requires_inclusion_evidence_not_a_second_addition():
    result = reconcile_stock(snapshot(head=1), (movement("late", 2, "4"),))
    assert result.on_hand == Decimal(10)
    assert result.available is None
    assert result.uncertain_refs == ("late",)
    assert result.state == "inclusion_unknown"
    counted_again = reconcile_stock(snapshot(head=2), (movement("late", 2, "4"),))
    assert counted_again.on_hand == Decimal(10)


def test_explicit_snapshot_inclusion_is_not_inferred_from_event_time():
    result = reconcile_stock(
        snapshot(basis="explicit", included=("one",)),
        (movement("one", 1, "4"), movement("two", 2, "2")),
    )
    assert result.available == Decimal(12)


def test_missing_inclusion_basis_never_becomes_a_certain_zero_or_double_count():
    result = reconcile_stock(snapshot(basis="unknown"), (movement("one", 1, "4"),))
    assert result.available is None and result.state == "inclusion_unknown"
    assert reconcile_stock(snapshot(basis="unknown"), ()).available == Decimal(10)


def test_unit_conversion_is_exact_and_unsupported_pack_contents_are_not_guessed():
    assert convert_stock_units(Decimal(500), "g", "kg") == Decimal("0.5")
    result = reconcile_stock(snapshot(head=0), (movement("small", 1, "500", after=True, unit="g"),))
    assert result.available == Decimal("10.5")
    with pytest.raises(InvalidValue, match="conversion"):
        convert_stock_units(Decimal(1), "box", "kg")


def test_reservations_and_negative_stock_cannot_create_available_supply():
    assert reconcile_stock(snapshot(), (), reserved=Decimal(3)).available == Decimal(7)
    assert reconcile_stock(snapshot(), (), reserved=Decimal(11)).state == "over_reserved"
    result = reconcile_stock(snapshot(), (movement("sold", 3, "-11", after=True),))
    assert result.on_hand == Decimal(-1) and result.available is None
    assert result.state == "negative_balance"


def test_foreign_stock_and_duplicate_receipts_are_rejected():
    other = StockMovement("other", "tenant", "other", "beans", Decimal(1), "kg", NOW, 1)
    with pytest.raises(InvalidValue, match="scope"):
        reconcile_stock(snapshot(), (other,))
    one = movement("one", 1, "1")
    with pytest.raises(InvalidValue, match="duplicate"):
        reconcile_stock(snapshot(), (one, one))
