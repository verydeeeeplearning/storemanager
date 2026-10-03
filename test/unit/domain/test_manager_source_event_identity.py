"""Source delivery identity binds every K07 causal dimension, never transport time."""

from datetime import UTC, date, datetime

import pytest
from src.domain.entities.manager_events import ManagerEventType, manager_source_event_id
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import InvalidValue

SCOPE = ManagerWorkScope(
    "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
)


def identity(**changes):
    values = dict(
        scope=SCOPE,
        source="finance.menu_costs",
        business_date=date(2026, 10, 3),
        source_row_ref="menu-cost:natural-row-1",
        source_version=2,
        event_type=ManagerEventType.SOURCE_FACT_CHANGED,
    )
    values.update(changes)
    return manager_source_event_id(**values)


@pytest.mark.parametrize(
    "changes",
    [
        {"scope": ManagerWorkScope(SCOPE.tenant_id, "33333333-3333-3333-3333-333333333333")},
        {"scope": ManagerWorkScope("44444444-4444-4444-4444-444444444444", SCOPE.store_id)},
        {"business_date": date(2026, 10, 4)},
        {"source_row_ref": "menu-cost:natural-row-2"},
        {"source_version": 3},
        {"source": "finance.sales_entries"},
        {"event_type": ManagerEventType.SOURCE_REPLY_RECEIVED},
    ],
)
def test_source_dimensions_produce_distinct_replay_keys(changes):
    assert identity(**changes) != identity()


def test_redelivery_is_stable_and_numeric_version_serialization_is_canonical():
    assert identity() == identity() == identity(source_version="2")
    assert identity().startswith("source-v1:")


@pytest.mark.parametrize(
    "changes",
    [
        {"source_version": 0},
        {"source_version": True},
        {"source_version": ""},
        {"source_row_ref": ""},
        {"business_date": datetime(2026, 10, 3, tzinfo=UTC)},
        {"event_type": "source.fact_changed"},
    ],
)
def test_unbounded_or_ambiguous_source_identity_is_rejected(changes):
    with pytest.raises(InvalidValue):
        identity(**changes)
