"""PII transfer and trace storage policy."""

import pytest
from src.domain.services.release_gates import pii_policy_decision

pytestmark = [pytest.mark.security]


def test_pii_transmission_and_trace_policy():
    restricted = pii_policy_decision(
        data_class="restricted",
        provider_transfer=True,
        trace_payload=True,
    )
    public = pii_policy_decision(
        data_class="public",
        provider_transfer=True,
        trace_payload=True,
    )

    assert restricted == {
        "provider_raw_payload_allowed": False,
        "trace_raw_payload_allowed": False,
    }
    assert public == {
        "provider_raw_payload_allowed": True,
        "trace_raw_payload_allowed": True,
    }
