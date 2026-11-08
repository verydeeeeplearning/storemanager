"""합성 평가용 영속 호출 영수증. 소비 표와 삭제 가능한 응답을 분리합니다."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from src.domain.errors import InvalidValue, PermissionDenied


class SqliteCallLedger:
    def __init__(self, path: Path, *, evaluation_only: bool):
        if not evaluation_only:
            raise ValueError("SQLite call receipts are evaluation-only")
        self.path = path
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS calls (
                    id TEXT PRIMARY KEY, digest TEXT NOT NULL, scope TEXT NOT NULL,
                    expires_at TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'running');
                CREATE TABLE IF NOT EXISTS replies (
                    id TEXT PRIMARY KEY REFERENCES calls(id), value TEXT NOT NULL,
                    expires_at TEXT NOT NULL);
            """)

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5)

    def begin(self, call_id: str, digest: str, expires_at: datetime, scope: dict[str, Any]) -> bool:
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT digest,scope FROM calls WHERE id=?", (call_id,)).fetchone()
            encoded = json.dumps(scope, sort_keys=True)
            if row:
                if row != (digest, encoded):
                    raise InvalidValue("call identity cannot be rebound")
                return False
            db.execute(
                "INSERT INTO calls(id,digest,scope,expires_at) VALUES (?,?,?,?)",
                (call_id, digest, encoded, expires_at.isoformat()),
            )
        return True

    def finish(self, call_id: str, reply: dict[str, Any]) -> None:
        with closing(self.connect()) as db, db:
            row = db.execute(
                "SELECT expires_at FROM calls WHERE id=? AND state='running'", (call_id,)
            ).fetchone()
            if row is None:
                raise PermissionDenied("call receipt is not running")
            db.execute(
                "INSERT INTO replies(id,value,expires_at) VALUES (?,?,?)",
                (call_id, json.dumps(reply), row[0]),
            )
            db.execute("UPDATE calls SET state='done' WHERE id=?", (call_id,))

    def uncertain(self, call_id: str) -> None:
        with closing(self.connect()) as db, db:
            db.execute(
                "UPDATE calls SET state='uncertain' WHERE id=? AND state='running'", (call_id,)
            )

    def read(self, call_id: str, *, now: datetime) -> dict[str, Any]:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT c.state,c.expires_at,c.scope,r.value FROM calls c "
                "LEFT JOIN replies r ON c.id=r.id WHERE c.id=?",
                (call_id,),
            ).fetchone()
        if row is None:
            raise PermissionDenied("call receipt unavailable")
        live = now < datetime.fromisoformat(row[1])
        return {
            "state": row[0],
            "scope": json.loads(row[2]),
            "reply": json.loads(row[3]) if live and row[3] else None,
        }

    def expire(self, *, now: datetime) -> int:
        with closing(self.connect()) as db, db:
            ids = [
                row[0]
                for row in db.execute("SELECT id,expires_at FROM replies")
                if now >= datetime.fromisoformat(row[1])
            ]
            for call_id in ids:
                db.execute("DELETE FROM replies WHERE id=?", (call_id,))
        return len(ids)
