"""C07: 일회용 replay 표는 프로세스·연결을 넘어 한 번만 소비합니다."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.evaluation.replay_ledger import PostgresReplayGrantLedger

from test import conftest as pg_support

pytestmark = pytest.mark.integration


@pytest.fixture
def ledger(pg_migrated: Any) -> PostgresReplayGrantLedger:
    instance = PostgresReplayGrantLedger(lambda: psycopg.connect(pg_support._ADMIN_DSN))
    instance.initialize()
    return instance


def test_a_new_instance_cannot_consume_an_already_used_grant(ledger: Any) -> None:
    now = datetime.now(UTC)
    grant_id = str(uuid4())
    assert ledger.consume(grant_id, expires_at=now + timedelta(minutes=2), now=now)
    restarted = PostgresReplayGrantLedger(lambda: psycopg.connect(pg_support._ADMIN_DSN))
    assert not restarted.consume(grant_id, expires_at=now + timedelta(minutes=2), now=now)


def test_concurrent_consumers_have_exactly_one_winner(ledger: Any) -> None:
    now = datetime.now(UTC)
    grant_id = str(uuid4())
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(
                lambda _: ledger.consume(grant_id, expires_at=now + timedelta(minutes=2), now=now),
                range(8),
            )
        )
    assert results.count(True) == 1


def test_only_hashes_are_persisted_and_expired_grants_are_not_consumed(ledger: Any) -> None:
    now = datetime.now(UTC)
    grant_id = str(uuid4())
    assert not ledger.consume(grant_id, expires_at=now, now=now)
    assert ledger.consume(grant_id, expires_at=now + timedelta(minutes=2), now=now)
    with psycopg.connect(pg_support._ADMIN_DSN) as conn:
        rows = conn.execute("SELECT grant_digest FROM replay_eval.grant_consumptions").fetchall()
    assert rows and all(len(row[0]) == 64 and grant_id not in row[0] for row in rows)


def test_product_roles_cannot_change_the_consumption_history(ledger: Any) -> None:
    with psycopg.connect(pg_support._ADMIN_DSN) as conn:
        conn.execute("SET ROLE app")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM replay_eval.grant_consumptions")


def test_a_product_database_is_rejected_before_any_schema_write() -> None:
    class Connection:
        info = type("Info", (), {"host": "127.0.0.1", "dbname": "storeos_dev"})()

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

    instance = PostgresReplayGrantLedger(Connection)
    with pytest.raises(PermissionDenied, match="isolated loopback"):
        instance.initialize()
