"""Use the driver's effective database name, including URI query overrides."""

from __future__ import annotations

import pytest
from scripts.e2e.reset_live_e2e import UnsafeReset, guard_dsn


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql://postgres:synthetic@127.0.0.1:15468/storeos_live"
        "?application_name=IAM%20V2%20%26%20%7C&connect_timeout=5&sslmode=disable",
        "host=127.0.0.1 port=15468 dbname=storeos_live user=postgres "
        "password=synthetic application_name='IAM V2 & | (local)'",
        "postgresql://127.0.0.1/storeos_live?dbname=storeos_qa",
    ],
)
def test_query_and_conninfo_forms_accept_the_effective_local_database(dsn: str) -> None:
    guard_dsn(dsn)


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql://postgres:synthetic@127.0.0.1:15468/storeos?application_name=local",
        "postgresql://postgres:synthetic@127.0.0.1:15468/storeos_live?dbname=postgres",
        "host=127.0.0.1 dbname=storeos_live dbname=postgres password=synthetic",
        "postgresql://postgres:synthetic@127.0.0.1:15468/storeos_live?bad_option=synthetic",
        "invalid connection string synthetic",
    ],
)
def test_unsafe_or_invalid_dsn_is_rejected_without_echoing_credentials(dsn: str) -> None:
    with pytest.raises(UnsafeReset) as error:
        guard_dsn(dsn)
    assert "synthetic" not in str(error.value)
