"""Apply Store OS state-plane migrations once per local database volume."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "src/infrastructure/persistence/migrations"
MIGRATION_LOCK_ID = 7_120_260_713


def migration_dsn(env: Mapping[str, str] = os.environ) -> str:
    """Return the explicitly opted-in local admin DSN, never a production one."""
    if env.get("APP_ENV", "dev").lower() in {"prod", "production"}:
        raise RuntimeError("local migration bootstrap is disabled in production")
    if env.get("STOREOS_LOCAL_MIGRATIONS") != "1":
        raise RuntimeError("set STOREOS_LOCAL_MIGRATIONS=1 to apply local migrations")
    dsn = env.get("STOREOS_MIGRATION_DSN")
    if not dsn:
        raise RuntimeError("STOREOS_MIGRATION_DSN is required for local migration bootstrap")
    return dsn


def migration_files(directory: Path = MIGRATIONS_DIR) -> list[Path]:
    return sorted(path for path in directory.glob("*.sql") if path.is_file())


def _reject_untracked_schema(conn: Any) -> None:
    """Do not guess a legacy schema's migration history or overwrite its data."""
    tracker = conn.execute("SELECT to_regclass('storeos_meta.schema_migrations')").fetchone()[0]
    state_schema = conn.execute("SELECT to_regclass('public.tenants')").fetchone()[0]
    if state_schema and not tracker:
        raise RuntimeError(
            "untracked Store OS schema detected; preserve it or reset the local volume "
            "before bootstrap"
        )


def apply_migrations(dsn: str, files: Sequence[Path] | None = None) -> tuple[list[str], list[str]]:
    """Apply unseen SQL files atomically and reject edited migration history."""
    import psycopg

    applied: list[str] = []
    skipped: list[str] = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_LOCK_ID,))
        try:
            _reject_untracked_schema(conn)
            conn.execute("CREATE SCHEMA IF NOT EXISTS storeos_meta")
            conn.execute("REVOKE ALL ON SCHEMA storeos_meta FROM PUBLIC")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS storeos_meta.schema_migrations (
                    filename text PRIMARY KEY,
                    checksum text NOT NULL,
                    applied_at timestamptz NOT NULL DEFAULT now()
                )
                """
            )
            for path in files if files is not None else migration_files():
                source = path.read_bytes()
                checksum = hashlib.sha256(source).hexdigest()
                row = conn.execute(
                    "SELECT checksum FROM storeos_meta.schema_migrations WHERE filename = %s",
                    (path.name,),
                ).fetchone()
                if row:
                    if row[0] != checksum:
                        raise RuntimeError(f"migration checksum changed: {path.name}")
                    skipped.append(path.name)
                    continue
                with conn.transaction():
                    conn.execute(source.decode("utf-8"))
                    conn.execute(
                        (
                            "INSERT INTO storeos_meta.schema_migrations "
                            "(filename, checksum) VALUES (%s, %s)"
                        ),
                        (path.name, checksum),
                    )
                applied.append(path.name)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (MIGRATION_LOCK_ID,))
    return applied, skipped


def main() -> None:
    applied, skipped = apply_migrations(migration_dsn())
    print(f"storeos migrations: applied={len(applied)} skipped={len(skipped)}")


if __name__ == "__main__":
    main()
