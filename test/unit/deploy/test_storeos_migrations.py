from __future__ import annotations

from unittest.mock import Mock

import pytest
import scripts.migrate_storeos as migrations
from scripts.migrate_storeos import _reject_untracked_schema, migration_dsn, migration_files


def test_migration_bootstrap_requires_environment_specific_opt_in() -> None:
    with pytest.raises(RuntimeError, match="STOREOS_LOCAL_MIGRATIONS"):
        migration_dsn({"STOREOS_MIGRATION_DSN": "postgresql://local"})
    with pytest.raises(RuntimeError, match="STOREOS_PRODUCTION_MIGRATIONS"):
        migration_dsn(
            {
                "APP_ENV": "prod",
                "STOREOS_LOCAL_MIGRATIONS": "1",
                "STOREOS_MIGRATION_DSN": "postgresql://production",
            }
        )
    assert (
        migration_dsn(
            {
                "APP_ENV": "prod",
                "STOREOS_PRODUCTION_MIGRATIONS": "1",
                "STOREOS_MIGRATION_DSN": "postgresql://production",
            }
        )
        == "postgresql://production"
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


@pytest.mark.parametrize(
    "app_dsn",
    (
        None,
        "user=app password=app",
        "user=app password=Short1!",
        "user=runtime password=StrongAppRuntime-2026!Key",
    ),
)
def test_production_rejects_missing_default_weak_or_wrong_app_credentials_before_migration(
    monkeypatch, app_dsn
) -> None:
    called: list[str] = []
    monkeypatch.setattr(
        migrations,
        "apply_migrations",
        lambda _dsn: called.append("migrate") or ([], []),
    )
    env = {
        "APP_ENV": "prod",
        "STOREOS_PRODUCTION_MIGRATIONS": "1",
        "STOREOS_MIGRATION_DSN": "postgresql://admin/db",
    }
    if app_dsn is not None:
        env["STOREOS_APP_DSN"] = app_dsn

    with pytest.raises(RuntimeError, match="STOREOS_APP_DSN"):
        migrations.run_migrations(env)

    assert called == []


class _RoleResult:
    def __init__(self, row) -> None:
        self._row = row

    def fetchone(self):
        return self._row


class _RoleConnection:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    def __enter__(self):
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, query: str, params=None):
        self.calls.append((query, params))
        if query.startswith("SELECT 1 FROM pg_roles"):
            return _RoleResult(None)
        if query.startswith("SELECT rolsuper"):
            return _RoleResult(
                (False, False, False, False, False, "SCRAM-SHA-256$4096:salt$stored:server")
            )
        return _RoleResult(None)


def test_fresh_production_app_role_is_created_with_scram_and_no_bypass(monkeypatch) -> None:
    import psycopg

    conn = _RoleConnection()
    monkeypatch.setattr(psycopg, "connect", lambda *_a, **_kw: conn)
    password = "StrongAppRuntime-2026!Key"

    migrations.provision_production_app_role("postgresql://admin/db", password)

    assert conn.calls[0][0] == "SET password_encryption = 'scram-sha-256'"
    create = next(call for call in conn.calls if call[0].startswith("CREATE ROLE app"))
    assert "NOSUPERUSER NOBYPASSRLS" in create[0]
    assert "NOCREATEDB NOCREATEROLE NOREPLICATION" in create[0]
    assert f"PASSWORD '{password}'" in create[0]
