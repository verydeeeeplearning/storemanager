"""서울의 호출 소비 표와 만료 가능한 응답. 요청 본문·키는 저장하지 않습니다."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.errors import InvalidValue, PermissionDenied


class PostgresCallLedger:
    def __init__(self, connect: Callable[[], Any], scope: Any):
        self.connect, self.scope = connect, scope

    def begin(self, call_id: str, digest: str, expires_at: datetime, scope: dict[str, Any]) -> bool:
        if scope["tenant_id"] != self.scope.tenant_id:
            raise PermissionDenied("call tenant differs from database scope")
        with self.connect() as conn, conn.transaction():
            self.scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "INSERT INTO agent_remote_calls(tenant_id,call_id,run_id,"
                    "operation_ref,store_id,"
                    "method,request_sha256,expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT DO NOTHING RETURNING call_id",
                    (
                        scope["tenant_id"],
                        call_id,
                        scope["run_id"],
                        scope["operation_ref"],
                        scope["store_id"],
                        scope["method"],
                        digest,
                        expires_at,
                    ),
                )
                if cur.fetchone() is not None:
                    return True
                cur.execute(
                    "SELECT * FROM agent_remote_calls WHERE tenant_id=%s AND call_id=%s",
                    (scope["tenant_id"], call_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise PermissionDenied("call receipt unavailable")
                if row["request_sha256"] != digest or self._scope(row) != scope:
                    raise InvalidValue("call identity cannot be rebound")
        return False

    @staticmethod
    def _scope(row: Any) -> dict[str, Any]:
        return {
            name: str(row[name])
            for name in ("tenant_id", "store_id", "run_id", "operation_ref", "method")
        }

    def finish(self, call_id: str, reply: dict[str, Any]) -> None:
        with self.connect() as conn, conn.transaction():
            self.scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM agent_remote_calls WHERE tenant_id=%s AND call_id=%s "
                    "AND state='running' FOR UPDATE",
                    (self.scope.tenant_id, call_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise PermissionDenied("call receipt is not running")
                cur.execute(
                    "INSERT INTO agent_remote_call_payloads(tenant_id,call_id,run_id,store_id,"
                    "reply,expires_at) VALUES (%s,%s,%s,%s,%s,%s)",
                    (
                        self.scope.tenant_id,
                        call_id,
                        row["run_id"],
                        row["store_id"],
                        Jsonb(reply),
                        row["expires_at"],
                    ),
                )
                cur.execute(
                    "UPDATE agent_remote_calls SET state='done',completed_at=clock_timestamp() "
                    "WHERE tenant_id=%s AND call_id=%s",
                    (self.scope.tenant_id, call_id),
                )

    def uncertain(self, call_id: str) -> None:
        with self.connect() as conn, conn.transaction():
            self.scope.apply(conn)
            conn.execute(
                "UPDATE agent_remote_calls SET state='uncertain' "
                "WHERE tenant_id=%s AND call_id=%s AND state='running'",
                (self.scope.tenant_id, call_id),
            )

    def read(self, call_id: str, *, now: datetime) -> dict[str, Any]:
        with self.connect() as conn, conn.transaction():
            self.scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT c.*,CASE WHEN p.expires_at > clock_timestamp() AND p.expires_at > %s "
                    "THEN p.reply ELSE NULL END AS reply FROM agent_remote_calls c "
                    "LEFT JOIN agent_remote_call_payloads p ON p.tenant_id=c.tenant_id "
                    "AND p.call_id=c.call_id "
                    "WHERE c.tenant_id=%s AND c.call_id=%s",
                    (now, self.scope.tenant_id, call_id),
                )
                row = cur.fetchone()
        if row is None:
            raise PermissionDenied("call receipt unavailable")
        return {"state": row["state"], "scope": self._scope(row), "reply": row["reply"]}

    def expire(self, *, now: datetime) -> int:
        with self.connect() as conn, conn.transaction():
            self.scope.apply(conn)
            result = conn.execute(
                "DELETE FROM agent_remote_call_payloads WHERE tenant_id=%s "
                "AND expires_at<=%s AND expires_at<=clock_timestamp()",
                (self.scope.tenant_id, now),
            )
            return result.rowcount
