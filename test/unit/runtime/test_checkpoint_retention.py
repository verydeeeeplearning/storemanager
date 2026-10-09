from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.runtime.checkpoint_retention import PostgresCheckpointSweeper

TENANT_ID = "11111111-1111-1111-1111-111111111111"
RUN_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
RUN_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


class _Rows:
    def __init__(self, rows: list[dict[str, str]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[dict[str, str]]:
        return self._rows


class _Transaction:
    def __enter__(self) -> None:
        return None

    def __exit__(self, *_args: object) -> None:
        return None


class _Connection:
    def __init__(self, rows: list[dict[str, str]]) -> None:
        self.rows = rows
        self.calls: list[tuple[str, Any]] = []

    def __enter__(self) -> _Connection:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def transaction(self) -> _Transaction:
        return _Transaction()

    def execute(self, query: str, params: Any = None) -> _Rows:
        self.calls.append((query, params))
        return _Rows([] if query.startswith("SELECT set_config") else self.rows)


class _SaverConnection:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class _Saver:
    def __init__(self, *, fail_on: str | None = None) -> None:
        self.conn = _SaverConnection()
        self.fail_on = fail_on
        self.deleted: list[str] = []

    def delete_thread(self, thread_id: str) -> None:
        if thread_id == self.fail_on:
            raise RuntimeError("delete failed")
        self.deleted.append(thread_id)


def test_sweep_deletes_only_sql_selected_terminal_threads_under_tenant_rls() -> None:
    conn = _Connection([{"run_id": RUN_A}, {"run_id": RUN_B}])
    saver = _Saver()
    sweeper = PostgresCheckpointSweeper(
        lambda: conn,
        lambda tenant: saver if tenant == TENANT_ID else pytest.fail("wrong tenant"),
        retention_days=30,
        batch_size=2,
    )

    report = sweeper.sweep(TENANT_ID, now=datetime(2026, 7, 14, tzinfo=UTC))

    assert saver.deleted == [f"{TENANT_ID}:{RUN_A}", f"{TENANT_ID}:{RUN_B}"]
    assert saver.conn.closed
    assert report.deleted_threads == 2
    assert report.backlog_may_remain is True

    assert conn.calls[0] == (
        "SELECT set_config('app.tenant_id', %s, true)",
        (TENANT_ID,),
    )
    query, params = conn.calls[1]
    assert "runs.status = ANY(%s)" in query
    assert "runs.lease_owner IS NULL" in query
    assert "runs.lease_expires_at IS NULL" in query
    assert "FOR UPDATE OF runs SKIP LOCKED" in query
    assert all(table in query for table in ("checkpoints", "checkpoint_writes", "checkpoint_blobs"))
    assert set(params[0]) == {status.value for status in TERMINAL_STATES}
    assert params[1] == datetime(2026, 6, 14, tzinfo=UTC)
    assert params[2] == 2


def test_sweep_propagates_failure_and_closes_tenant_bound_saver() -> None:
    conn = _Connection([{"run_id": RUN_A}])
    thread_id = f"{TENANT_ID}:{RUN_A}"
    saver = _Saver(fail_on=thread_id)
    sweeper = PostgresCheckpointSweeper(lambda: conn, lambda _tenant: saver)

    with pytest.raises(RuntimeError, match="delete failed"):
        sweeper.sweep(TENANT_ID)

    assert saver.deleted == []
    assert saver.conn.closed


def test_empty_sweep_does_not_open_a_checkpointer_connection() -> None:
    conn = _Connection([])
    calls = 0

    def make_saver(_tenant: str) -> object:
        nonlocal calls
        calls += 1
        return object()

    report = PostgresCheckpointSweeper(lambda: conn, make_saver).sweep(TENANT_ID)

    assert report.deleted_threads == 0
    assert report.backlog_may_remain is False
    assert calls == 0


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"retention_days": 0}, "retention_days"),
        ({"retention_days": True}, "retention_days"),
        ({"batch_size": 0}, "batch_size"),
        ({"batch_size": True}, "batch_size"),
    ],
)
def test_configuration_is_bounded(kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        PostgresCheckpointSweeper(lambda: object(), lambda _tenant: object(), **kwargs)


def test_noncanonical_tenant_is_rejected_before_database_access() -> None:
    calls = 0

    def connect() -> object:
        nonlocal calls
        calls += 1
        return object()

    sweeper = PostgresCheckpointSweeper(connect, lambda _tenant: object())
    with pytest.raises(ValueError, match="canonical UUID"):
        sweeper.sweep("AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA")
    assert calls == 0


def test_autonomous_private_source_expiry_has_an_early_terminal_checkpoint_boundary() -> None:
    conn = _Connection([])
    PostgresCheckpointSweeper(lambda: conn, lambda _tenant: object()).sweep(TENANT_ID)
    query = conn.calls[1][0]
    assert "manager_input_expires_at" in query
    assert "manager_stage" in query and "'agent'" in query
    assert "clock_timestamp()" in query
    assert "agent_manager_wakeups" not in query
    assert "agent_manager_message_publications" not in query
    assert "runs.status = ANY(%s)" in query and "runs.lease_owner IS NULL" in query
