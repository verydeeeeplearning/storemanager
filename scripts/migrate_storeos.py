"""Apply Store OS state-plane migrations once per local database volume."""

from __future__ import annotations

import hashlib
import os
import string
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.infrastructure.persistence.lab01_rules import (  # noqa: E402
    lab01_trusted_reviewer_keys,
    load_reviewed_lab01_bundle,
    provision_reviewed_lab01_rules,
)

MIGRATIONS_DIR = ROOT / "src/infrastructure/persistence/migrations"
MIGRATION_LOCK_ID = 7_120_260_713


def production_app_password(env: Mapping[str, str] = os.environ) -> str:
    """Validate the runtime role credential before any production migration runs."""
    dsn = env.get("STOREOS_APP_DSN")
    if not dsn:
        raise RuntimeError("STOREOS_APP_DSN is required for production migration")
    from psycopg.conninfo import conninfo_to_dict

    try:
        credentials = conninfo_to_dict(dsn)
    except Exception as exc:  # psycopg deliberately owns all supported DSN formats
        raise RuntimeError("STOREOS_APP_DSN is invalid") from exc
    if credentials.get("user") != "app":
        raise RuntimeError("STOREOS_APP_DSN username must be exactly app")
    password = credentials.get("password", "")
    if not isinstance(password, str):
        raise RuntimeError("STOREOS_APP_DSN password must be text")
    classes = (
        any(char.islower() for char in password),
        any(char.isupper() for char in password),
        any(char.isdigit() for char in password),
        any(char in string.punctuation for char in password),
    )
    if (
        len(password) < 24
        or not all(classes)
        or password.casefold() in {"app", "password", "postgres", "storeos"}
    ):
        raise RuntimeError("STOREOS_APP_DSN requires a strong non-default password")
    return password


def provision_production_app_role(admin_dsn: str, password: str) -> None:
    """Create or rotate the non-bypass runtime role with a SCRAM verifier."""
    import psycopg
    from psycopg import sql

    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("SET password_encryption = 'scram-sha-256'")
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = 'app'").fetchone()
        if exists is None:
            conn.execute(
                sql.SQL(
                    "CREATE ROLE app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION PASSWORD {}"
                )
                .format(sql.Literal(password))
                .as_string()
            )
        else:
            conn.execute(
                sql.SQL(
                    "ALTER ROLE app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION PASSWORD {}"
                )
                .format(sql.Literal(password))
                .as_string()
            )
        role = conn.execute(
            "SELECT rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolreplication,"
            "rolpassword FROM pg_authid WHERE rolname = 'app'"
        ).fetchone()
        if role is None or any(bool(value) for value in role[:5]):
            raise RuntimeError("production app role privilege verification failed")
        if not str(role[5]).startswith("SCRAM-SHA-256$"):
            raise RuntimeError("production app role is not using a SCRAM verifier")


def migration_dsn(env: Mapping[str, str] = os.environ) -> str:
    """Return a migration DSN only after an environment-specific explicit opt-in.

    Production uses a dedicated Cloud Run Job identity. The API revision never sets
    either opt-in, so application startup cannot mutate schema.
    """
    production = env.get("APP_ENV", "dev").lower() in {"prod", "production"}
    authorization = "STOREOS_PRODUCTION_MIGRATIONS" if production else "STOREOS_LOCAL_MIGRATIONS"
    if env.get(authorization) != "1":
        raise RuntimeError(f"set {authorization}=1 to apply migrations")
    dsn = env.get("STOREOS_MIGRATION_DSN")
    if not dsn:
        raise RuntimeError("STOREOS_MIGRATION_DSN is required for migration")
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


def run_migrations(env: Mapping[str, str] = os.environ) -> tuple[list[str], list[str]]:
    dsn = migration_dsn(env)
    production = env.get("APP_ENV", "dev").lower() in {"prod", "production"}
    if production:
        provision_production_app_role(dsn, production_app_password(env))
    result = apply_migrations(dsn)
    if production:
        provision_reviewed_lab01_rules(
            dsn,
            load_reviewed_lab01_bundle(
                trusted_reviewer_keys=lab01_trusted_reviewer_keys(env)
            ),
        )
    return result


def main() -> None:
    applied, skipped = run_migrations()
    print(f"storeos migrations: applied={len(applied)} skipped={len(skipped)}")


if __name__ == "__main__":
    main()
