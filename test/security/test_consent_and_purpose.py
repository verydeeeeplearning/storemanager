"""Consent and purpose limitation checks."""

import pytest
from src.domain.services.release_gates import (
    can_reuse_for_purpose,
    can_use_staff_data_for_schedule,
)

pytestmark = [pytest.mark.security]


def test_unconsented_staff_data_is_not_used_for_schedule_generation():
    assert not can_use_staff_data_for_schedule(())
    assert can_use_staff_data_for_schedule(("consent:staff-1",))


def test_tax_or_sensitive_data_cannot_be_reused_for_unrelated_purpose():
    assert not can_reuse_for_purpose(
        data_class="restricted",
        collected_purpose="tax_filing",
        requested_purpose="marketing",
    )
    assert can_reuse_for_purpose(
        data_class="restricted",
        collected_purpose="tax_filing",
        requested_purpose="tax_filing",
    )
