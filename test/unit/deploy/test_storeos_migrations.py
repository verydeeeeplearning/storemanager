from __future__ import annotations

from unittest.mock import Mock

import pytest
from scripts.migrate_storeos import _reject_untracked_schema, migration_dsn, migration_files


def test_local_migration_bootstrap_requires_opt_in_and_never_allows_production() -> None:
    with pytest.raises(RuntimeError, match="STOREOS_LOCAL_MIGRATIONS"):
        migration_dsn({"STOREOS_MIGRATION_DSN": "postgresql://local"})
    with pytest.raises(RuntimeError, match="disabled in production"):
        migration_dsn(
            {
                "APP_ENV": "prod",
                "STOREOS_LOCAL_MIGRATIONS": "1",
                "STOREOS_MIGRATION_DSN": "postgresql://local",
            }
        )


def test_local_migration_bootstrap_discovers_ordered_sql_files() -> None:
    names = [path.name for path in migration_files()]
    assert names[0] == "0001_init.sql"
    assert names == sorted(names)
    assert "0015_phase2_platform.sql" in names


def test_local_migration_bootstrap_does_not_adopt_an_untracked_schema() -> None:
    tracker = Mock()
    tracker.fetchone.return_value = (None,)
    state_schema = Mock()
    state_schema.fetchone.return_value = ("tenants",)
    conn = Mock()
    conn.execute.side_effect = [tracker, state_schema]

    with pytest.raises(RuntimeError, match="untracked Store OS schema"):
        _reject_untracked_schema(conn)
