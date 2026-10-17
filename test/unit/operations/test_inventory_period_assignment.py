"""Period exclusion needs a conserved demand assignment, not merely a late date."""

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from src.application.use_cases.phase2_operations import recommend_order_with_policy
from src.domain.entities.inventory_supply_timing import InboundLot, inventory_supply_timing
from src.domain.errors import InvalidValue
from test.unit.operations.test_inventory_policy import _line, _policy


@pytest.mark.parametrize(
    "start,expected",
    [
        (datetime(2026, 10, 23, 14, 59, tzinfo=UTC), 0),
        (datetime(2026, 10, 23, 15, 0, tzinfo=UTC), 5),
    ],
)
def test_only_a_later_demand_outside_the_korean_half_open_period_frees_its_order_hold(
    start, expected
):
    lot = InboundLot(
        Decimal(5),
        Decimal(1),
        datetime(2026, 10, 20, tzinfo=UTC),
        assigned_from=start,
        assigned_quantity=Decimal(5),
        assigned_confirmed=Decimal(1),
    )
    policy = replace(
        _policy(),
        target_cover_days=7,
        lead_time_days=0,
        safety_stock_units=0,
        pack_size=1,
        min_order_qty=1,
    )
    line = replace(_line(), quantity=Decimal(2), daily_usage_units=1)
    result = recommend_order_with_policy(
        tenant_id="tenant-a",
        inventory=line,
        policy=policy,
        as_of=date(2026, 10, 17),
        confirmed_inbound=1,
        potential_inbound=4,
        inbound_lots=(lot,),
    )
    assert result.recommended_quantity == expected
    assert result.formula_inputs["recorded_order_balance_quantity"] == 5
    timing = inventory_supply_timing(
        (lot,),
        as_of=date(2026, 10, 17),
        observed_at=datetime(2026, 10, 17, tzinfo=UTC),
        horizon_days=7,
        target_quantity=Decimal(7),
        available_quantity=Decimal(2),
    )
    assert timing["scheduled_in_period_quantity"] == "5"
    assert timing["confirmed_in_period_quantity"] == ("0" if expected else "1")
    assert timing["uncovered_within_period_quantity"] == ("5" if expected else "4")


def test_a_late_unassigned_unknown_order_still_occupies_the_current_calculation():
    policy = replace(
        _policy(),
        target_cover_days=7,
        lead_time_days=0,
        safety_stock_units=0,
        pack_size=1,
        min_order_qty=1,
    )
    line = replace(_line(), quantity=Decimal(2), daily_usage_units=1)
    lot = InboundLot(Decimal(5), Decimal(1), datetime(2026, 11, 1, tzinfo=UTC))
    result = recommend_order_with_policy(
        tenant_id="tenant-a",
        inventory=line,
        policy=policy,
        as_of=date(2026, 10, 17),
        confirmed_inbound=1,
        potential_inbound=4,
        inbound_lots=(lot,),
    )
    assert result.recommended_quantity == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"assigned_quantity": Decimal(6)},
        {"assigned_quantity": Decimal(5), "assigned_confirmed": Decimal(0)},
        {"assigned_confirmed": Decimal(2)},
        {"assigned_from": None},
    ],
)
def test_assignment_cannot_exceed_its_source_or_lose_its_period(changes):
    with pytest.raises(InvalidValue):
        InboundLot(
            Decimal(5),
            Decimal(1),
            None,
            **{
                "assigned_from": datetime(2026, 11, 1, tzinfo=UTC),
                "assigned_quantity": Decimal(5),
                "assigned_confirmed": Decimal(1),
                **changes,
            },
        )
