from __future__ import annotations

from pathlib import Path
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
    assert "0041_soft_memory_subject_authority.sql" in names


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


def test_production_migration_provisions_only_the_exact_reviewed_lab01_bundle(
    monkeypatch,
) -> None:
    calls: list[object] = []
    bundle = object()
    monkeypatch.setattr(
        migrations,
        "provision_production_app_role",
        lambda dsn, password: calls.append(("role", dsn, password)),
    )
    monkeypatch.setattr(
        migrations,
        "apply_migrations",
        lambda dsn: calls.append(("migrations", dsn)) or (["0037.sql"], []),
    )
    monkeypatch.setattr(
        migrations,
        "load_reviewed_lab01_bundle",
        lambda **kwargs: calls.append(("load-review", kwargs)) or bundle,
    )
    monkeypatch.setattr(
        migrations,
        "provision_reviewed_lab01_rules",
        lambda dsn, loaded: calls.append(("rules", dsn, loaded)),
    )
    env = {
        "APP_ENV": "production",
        "STOREOS_PRODUCTION_MIGRATIONS": "1",
        "STOREOS_MIGRATION_DSN": "postgresql://admin/db",
        "STOREOS_APP_DSN": "user=app password=StrongAppRuntime-2026!Key",
        "LAB01_TRUSTED_REVIEWER_KEYS_JSON": (
            '{"reviewer-key":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="}'
        ),
    }

    assert migrations.run_migrations(env) == (["0037.sql"], [])
    assert calls == [
        ("role", "postgresql://admin/db", "StrongAppRuntime-2026!Key"),
        ("migrations", "postgresql://admin/db"),
        (
            "load-review",
            {
                "trusted_reviewer_keys": {
                    "reviewer-key": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
                }
            },
        ),
        ("rules", "postgresql://admin/db", bundle),
    ]


def test_api_image_contains_only_the_lab01_release_evidence_from_docs() -> None:
    dockerfile = Path("deploy/api/Dockerfile").read_text(encoding="utf-8")
    dockerignore = Path(".dockerignore").read_text(encoding="utf-8")

    assert "COPY docs/release/lab01 /app/docs/release/lab01" in dockerfile
    assert "docs/*" in dockerignore
    assert "!docs/release/lab01/**" in dockerignore


def test_api_runtime_uses_pinned_minimal_wolfi_python_as_numeric_non_root() -> None:
    dockerfile = Path("deploy/api/Dockerfile").read_text(encoding="utf-8")

    assert (
        "FROM cgr.dev/chainguard/wolfi-base@sha256:"
        "02dab76bd852a70556b5b2002195c8a5fdab77d323c433bf6642aab080489795 "
        "AS runtime"
    ) in dockerfile
    assert "python-3.12=3.12.13-r10" in dockerfile
    assert "tzdata=2026c-r0" in dockerfile
    assert "USER 65532:65532" in dockerfile
    assert "RUN useradd" not in dockerfile


def test_eval_gate_trigger_functions_pin_their_search_path() -> None:
    source = Path(
        "src/infrastructure/persistence/migrations/0038_eval_experiment_gate.sql"
    ).read_text(encoding="utf-8")

    # Seven trigger functions and two narrow app writer functions pin a catalog-first
    # search path.  Counting every definition prevents a later helper from silently
    # inheriting a caller-controlled path.
    assert source.count("SET search_path = pg_catalog, public") == 9
    for function_name in (
        "validate_eval_experiment_spec_actor",
        "validate_eval_experiment_review_actor",
        "validate_eval_experiment_evidence_insert",
        "reject_case_insert_into_frozen_eval_dataset",
        "require_new_promotion_experiment_evidence",
        "enforce_promotion_maker_checker",
        "enforce_promotion_proposal_immutability",
    ):
        assert f"REVOKE ALL ON FUNCTION {function_name}() FROM PUBLIC" in source
    assert "REVOKE ALL ON FUNCTION app.insert_eval_experiment_spec(" in source
    assert "REVOKE ALL ON FUNCTION app.insert_eval_experiment_review(" in source
