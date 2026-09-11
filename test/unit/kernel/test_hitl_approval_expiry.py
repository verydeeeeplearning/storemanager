from __future__ import annotations

from datetime import UTC, datetime, tzinfo
from typing import Any, Never, cast

import pytest
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.infrastructure.kernel.approval_expiry import PostgresApprovalExpirySweeper


def _unreachable_connection() -> Never:
    raise AssertionError("invalid input must be rejected before connecting")


class _NonResolvingTimezone(tzinfo):
    def utcoffset(self, _value: datetime | None) -> None:
        return None

    def dst(self, _value: datetime | None) -> None:
        return None

    def tzname(self, _value: datetime | None) -> None:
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


class _Cursor:
    """Only selected rows are supplied; real SQL eligibility is covered by PG tests."""

    def __init__(self, orphans: list[dict[str, Any]], *, changed: bool = True) -> None:
        self.orphans = orphans
        self.changed = changed
        self.rows: list[dict[str, Any]] = []
        self.events: list[tuple[Any, ...]] = []
        self.rowcount = 0

    def __enter__(self) -> _Cursor:
        return self

    def __exit__(self, *_args: Any) -> None:
        return None

    def execute(self, sql: str, params: Any) -> None:
        self.rowcount = int(self.changed)
        if sql.startswith("SELECT"):
            self.rows = self.orphans if "FROM graph_runs AS run" in sql else []
        elif sql.startswith("INSERT INTO graph_checkpoints"):
            self.events.append(tuple(params))

    def fetchall(self) -> list[dict[str, Any]]:
        return self.rows


class _Connection:
    def __init__(self, cursor: _Cursor) -> None:
        self._cursor = cursor

    def __enter__(self) -> _Connection:
        return self

    def __exit__(self, *_args: Any) -> None:
        return None

    def transaction(self) -> _Connection:
        return self

    def cursor(self, **_kwargs: Any) -> _Cursor:
        return self._cursor

    def execute(self, *_args: Any) -> None:
        return None


@pytest.mark.parametrize("active", [True, False])
def test_zero_approval_run_is_requeued_or_fails_for_an_unavailable_snapshot(active: bool) -> None:
    cursor = _Cursor(
        [
            {
                "run_id": "run-1",
                "run_version": 3,
                "snapshot_schema_version": ACTIVE_SNAPSHOT_SCHEMA_VERSION if active else 1,
            }
        ]
    )
    report = PostgresApprovalExpirySweeper(lambda: cast(Any, _Connection(cursor))).sweep(
        "11111111-1111-1111-1111-111111111111", now=datetime.now(UTC)
    )
    assert report.orphan_requeued_runs == int(active)
    assert report.invalid_policy_runs == int(not active)
    assert report.timed_out_runs == 0
    assert len(cursor.events) == 1
    assert cursor.events[0][2] == (
        "approval.orphan_requeued" if active else "approval.orphan_version_unavailable"
    )


def test_lost_orphan_cas_does_not_report_a_recovery_or_write_an_event() -> None:
    cursor = _Cursor(
        [
            {
                "run_id": "run-1",
                "run_version": 3,
                "snapshot_schema_version": ACTIVE_SNAPSHOT_SCHEMA_VERSION,
            }
        ],
        changed=False,
    )
    report = PostgresApprovalExpirySweeper(
        lambda: cast(Any, _Connection(cursor)), batch_size=1
    ).sweep("11111111-1111-1111-1111-111111111111")
    assert report.orphan_requeued_runs == 0
    assert report.backlog_may_remain
    assert cursor.events == []
