"""Known inquiry parent/child cannot become a generic approval without public scope."""

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.kernel.approval_reader import manager_contact_preview_from_approval


@pytest.mark.parametrize(
    "marker",
    [
        {"tool_name": "schedule_vacancy_inquire"},
        {"target_kind": "schedule_vacancy_inquire"},
        {"aggregate_steps": [{"tool_name": "manager_vacancy_contact"}]},
    ],
)
def test_known_inquiry_cannot_omit_its_typed_review(marker):
    with pytest.raises(InvalidValue):
        manager_contact_preview_from_approval(
            marker, tenant_id="11111111-1111-1111-1111-111111111111"
        )


def test_existing_schedule_parent_and_children_remain_legacy_without_contact_scope():
    assert (
        manager_contact_preview_from_approval(
            {
                "target_kind": "schedule_confirm",
                "aggregate_steps": [{"tool_name": "schedule_staff_notify"}],
            },
            tenant_id="11111111-1111-1111-1111-111111111111",
        )
        is None
    )
