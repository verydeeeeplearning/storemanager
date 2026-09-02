"""Create LangGraph checkpoint tables and install Store OS tenant RLS once per deploy."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.db.migrate_storeos import MIGRATION_LOCK_ID, migration_dsn  # noqa: E402
from src.infrastructure.runtime.checkpointer import (  # noqa: E402
    checkpoint_schema_ready,
    install_checkpoint_rls,
)


def setup_checkpointer(dsn: str) -> None:
    """Run PostgresSaver DDL and the Store OS RLS installer as the migration role."""
    import psycopg
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row

    with psycopg.connect(
        dsn,
        autocommit=True,
        prepare_threshold=None,
        row_factory=dict_row,
    ) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_LOCK_ID,))
        try:
            PostgresSaver(conn).setup()
            install_checkpoint_rls(conn)
            if not checkpoint_schema_ready(conn):
                raise RuntimeError("checkpoint schema or tenant RLS verification failed")
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (MIGRATION_LOCK_ID,))


def main() -> None:
    setup_checkpointer(migration_dsn())
    print("storeos checkpointer: schema and tenant RLS ready")


if __name__ == "__main__":
    main()
