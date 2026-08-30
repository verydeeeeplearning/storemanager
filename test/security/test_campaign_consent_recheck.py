"""Static sensor for the audience snapshot's mandatory exclusion policy."""

import inspect

import pytest
from src.infrastructure.api.growth import PostgresGrowthService

pytestmark = [pytest.mark.security]


def test_campaign_plan_snapshot_rechecks_current_consent_opt_out_and_frequency() -> None:
    active_query = inspect.getsource(PostgresGrowthService._active_customer_rows)
    snapshot = inspect.getsource(PostgresGrowthService._campaign_audience_snapshot)

    assert "consent.status='granted'" in active_query
    assert "consent.purpose='marketing'" in active_query
    assert "consent.channel='kakao_friendtalk'" in active_query
    assert "consent_missing_or_revoked" in snapshot
    assert 'bool(row["opted_out"])' in snapshot
    assert 'int(row["sends_in_period"]) >= frequency_cap' in snapshot
    assert "eligible_subject_refs" in snapshot
    assert "customer_ref" not in snapshot
