from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.services.manager_next_check_display import NextCheckConsumerState
from src.infrastructure.composition import parts
from src.infrastructure.persistence import manager_worker_heartbeat as heartbeat

DB_NOW = datetime(2026, 10, 5, 3, tzinfo=UTC)


class HeartbeatRead:
    """The DB owns both timestamps; a SELECT without its clock returns only the old value."""

    def __init__(self, last_success_at):
        self.last_success_at = last_success_at
        self.statements = []

    def connect(self):
        return nullcontext(self)

    def transaction(self):
        return nullcontext()

    def execute(self, statement):
        self.statements.append(statement)
        assert "app.manager_worker_last_success()" in statement
        if "clock_timestamp()" in statement:
            self.result = (self.last_success_at, DB_NOW)
        else:
            self.result = (self.last_success_at,)
        return self

    def fetchone(self):
        return self.result


def configured_liveness(monkeypatch, last_success_at, host_skew):
    database = HeartbeatRead(last_success_at)

    class HostClock(datetime):
        reads = 0

        @classmethod
        def now(cls, _zone):
            cls.reads += 1
            return DB_NOW + host_skew

    monkeypatch.setattr(parts, "datetime", HostClock)
    monkeypatch.setattr(parts, "manager_message_worker_configured", lambda: True)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "test:heartbeat")
    monkeypatch.setattr(parts.config, "_conn_factory", lambda _dsn: database.connect)
    monkeypatch.delenv("MANAGER_WORKER_STALE_SECONDS", raising=False)
    return database, HostClock


@pytest.mark.parametrize(
    "enabled,configured,delayed,expected",
    [
        (False, True, False, NextCheckConsumerState.DISCONNECTED),
        (True, False, False, NextCheckConsumerState.DISCONNECTED),
        (True, True, True, NextCheckConsumerState.DELAYED),
        (True, True, False, NextCheckConsumerState.HEALTHY),
    ],
)
def test_only_an_assembled_live_worker_makes_a_recheck_promise(
    monkeypatch, enabled, configured, delayed, expected
):
    monkeypatch.setenv("MANAGER_WAKEUPS_ENABLED", "1" if enabled else "0")
    monkeypatch.setattr(parts, "manager_message_worker_configured", lambda: configured)
    monkeypatch.setattr(parts, "manager_worker_delayed", lambda: delayed)
    assert parts.manager_next_check_consumer() is expected


@pytest.mark.parametrize("host_skew", [timedelta(minutes=-15), timedelta(minutes=15)])
@pytest.mark.parametrize(
    "last_success_at,expected",
    [
        (DB_NOW - timedelta(minutes=6), True),
        (DB_NOW - timedelta(minutes=1), False),
        (None, True),
        (DB_NOW + timedelta(seconds=1), True),
    ],
)
def test_worker_liveness_uses_the_database_observation_under_host_clock_skew(
    monkeypatch, host_skew, last_success_at, expected
):
    database, host = configured_liveness(monkeypatch, last_success_at, host_skew)
    assert parts.manager_worker_delayed() is expected
    assert host.reads == 0, "host time cannot decide whether a DB heartbeat is current"
    assert len(database.statements) == 1
    assert "clock_timestamp()" in database.statements[0]


@pytest.mark.parametrize("last_success_at", [None, DB_NOW - timedelta(minutes=6)])
def test_the_adapter_pairs_last_success_and_database_clock_in_one_read(last_success_at):
    database = HeartbeatRead(last_success_at)
    observed = heartbeat.manager_worker_liveness_snapshot(database.connect)
    assert observed.last_success_at == last_success_at
    assert observed.observed_at == DB_NOW
    assert len(database.statements) == 1


def test_the_legacy_last_success_reader_keeps_its_return_contract():
    database = HeartbeatRead(DB_NOW)
    assert heartbeat.manager_worker_last_success(database.connect) == DB_NOW
    assert database.statements == ["SELECT app.manager_worker_last_success()"]


def test_a_disabled_worker_does_not_probe_liveness_or_validate_its_staleness(monkeypatch):
    monkeypatch.setattr(parts, "manager_message_worker_configured", lambda: False)
    monkeypatch.setenv("MANAGER_WORKER_STALE_SECONDS", "0")
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: pytest.fail("disabled DB probe"))
    assert parts.manager_worker_delayed() is False


def test_a_configured_worker_without_a_dsn_is_delayed_without_connecting(monkeypatch):
    monkeypatch.setattr(parts, "manager_message_worker_configured", lambda: True)
    monkeypatch.delenv("MANAGER_WORKER_STALE_SECONDS", raising=False)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: None)
    monkeypatch.setattr(parts.config, "_conn_factory", lambda _: pytest.fail("missing DSN probe"))
    assert parts.manager_worker_delayed() is True


@pytest.mark.parametrize("setting", ["0", "false", "59", "86401"])
def test_invalid_staleness_still_fails_before_reading_the_database(monkeypatch, setting):
    database, _ = configured_liveness(monkeypatch, DB_NOW, timedelta())
    monkeypatch.setenv("MANAGER_WORKER_STALE_SECONDS", setting)
    with pytest.raises(RuntimeError, match="MANAGER_WORKER_STALE_SECONDS"):
        parts.manager_worker_delayed()
    assert database.statements == []


@pytest.mark.parametrize("setting,seconds", [("", 300), ("60", 60), ("86400", 86400)])
def test_staleness_default_and_valid_bounds_keep_the_inclusive_success_boundary(
    monkeypatch, setting, seconds
):
    database, _ = configured_liveness(monkeypatch, DB_NOW - timedelta(seconds=seconds), timedelta())
    monkeypatch.setenv("MANAGER_WORKER_STALE_SECONDS", setting)
    assert parts.manager_worker_delayed() is False
    database.last_success_at -= timedelta(microseconds=1)
    assert parts.manager_worker_delayed() is True
