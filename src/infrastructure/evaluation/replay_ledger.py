"""평가 전용 로컬 DB의 원자적인 replay 사용 이력. 업무 DB는 거부합니다."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from hashlib import sha256
from typing import Any

from src.domain.errors import PermissionDenied
from src.infrastructure.evaluation.product_path_runner import ISOLATED_DATABASE_PREFIX
from src.infrastructure.evaluation.replay_auth import (
    MAX_GRANT_LIFETIME,
    _require_aware,
    _require_text,
)


class PostgresReplayGrantLedger:
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory

    @contextmanager
    def _isolated(self) -> Iterator[Any]:
        with self._connect() as conn:
            info = conn.info
            hostaddr = getattr(info, "hostaddr", "")
            if (
                info.host not in {"127.0.0.1", "::1"}
                or (hostaddr and hostaddr not in {"127.0.0.1", "::1"})
                or not info.dbname.startswith(ISOLATED_DATABASE_PREFIX)
            ):
                raise PermissionDenied("replay ledger requires an isolated loopback evaluation DB")
            yield conn

    def initialize(self) -> None:
        """평가 서버 조립 전에 전용 DB의 관리자 연결로 한 번 호출합니다."""
        with self._isolated() as conn, conn.transaction():
            conn.execute("CREATE SCHEMA IF NOT EXISTS replay_eval")
            conn.execute("REVOKE ALL ON SCHEMA replay_eval FROM PUBLIC, app, authenticated")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS replay_eval.grant_consumptions ("
                "grant_digest text PRIMARY KEY CHECK (grant_digest ~ '^[0-9a-f]{64}$'),"
                "expires_at timestamptz NOT NULL)"
            )
            conn.execute(
                "REVOKE ALL ON replay_eval.grant_consumptions FROM PUBLIC, app, authenticated"
            )

    def consume(self, grant_id: str, *, expires_at: datetime, now: datetime) -> bool:
        _require_text(grant_id, "grant_id")
        _require_aware(expires_at, "expires_at")
        _require_aware(now, "now")
        if not now < expires_at <= now + MAX_GRANT_LIFETIME:
            return False
        with self._isolated() as conn, conn.transaction():
            conn.execute(
                "DELETE FROM replay_eval.grant_consumptions "
                "WHERE expires_at <= statement_timestamp()"
            )
            row = conn.execute(
                "INSERT INTO replay_eval.grant_consumptions (grant_digest, expires_at) "
                "SELECT %s, %s WHERE %s > statement_timestamp() "
                "ON CONFLICT (grant_digest) DO NOTHING RETURNING grant_digest",
                (sha256(grant_id.encode()).hexdigest(), expires_at, expires_at),
            ).fetchone()
            return row is not None
