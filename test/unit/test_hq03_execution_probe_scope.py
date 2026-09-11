"""The read-only HQ03 proof is limited to the existing seed and exact B fixture."""

import pytest
from scripts.e2e.hq03_execution_probe import (
    STORE_A_ID,
    STORE_B_ID,
    STORE_B_NAME,
    execution_store_is_test,
)


@pytest.mark.parametrize(
    ("store_id", "name", "allowed"),
    [
        (STORE_A_ID, "성수점", True),
        (STORE_A_ID, "E2E-LIVE-본점", True),
        (STORE_B_ID, STORE_B_NAME, True),
        (STORE_B_ID, "다른 매장", False),
        (STORE_B_ID, None, False),
        ("99999999-9999-4999-8999-999999999999", STORE_B_NAME, False),
        ("99999999-9999-4999-8999-999999999999", "E2E-LIVE-별도", False),
    ],
)
def test_execution_proof_checks_identity_before_display_name(store_id, name, allowed):
    assert execution_store_is_test(store_id, name) is allowed
