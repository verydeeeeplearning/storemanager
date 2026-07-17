from __future__ import annotations

from datetime import datetime, tzinfo
from typing import Never

import pytest
from src.infrastructure.kernel.approval_expiry import PostgresApprovalExpirySweeper


def _unreachable_connection() -> Never:
    raise AssertionError("invalid input must be rejected before connecting")


class _NonResolvingTimezone(tzinfo):
    def utcoffset(self, _value: datetime | None) -> None:
        return None


def test_sweeper_rejects_datetime_with_non_resolving_timezone() -> None:
    sweeper = PostgresApprovalExpirySweeper(_unreachable_connection)

    with pytest.raises(ValueError, match="timezone-aware"):
        sweeper.sweep(
            "11111111-1111-1111-1111-111111111111",
            now=datetime(2026, 7, 14, tzinfo=_NonResolvingTimezone()),
        )


@pytest.mark.parametrize("batch_size", [True, 0, 1001])
def test_sweeper_rejects_invalid_batch_size(batch_size: int) -> None:
    with pytest.raises(ValueError, match="between one and 1000"):
        PostgresApprovalExpirySweeper(_unreachable_connection, batch_size=batch_size)
